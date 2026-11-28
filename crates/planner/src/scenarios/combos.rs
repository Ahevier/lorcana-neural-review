//! Combination positions (docs/CARDNET.md 9.2, 9.3 and 9.7 interface 4): legal paired positions generated for any
//! writer -> reader combination of mechanisms, from the rules language, used as practice (9.2) and as transfer tests
//! (9.3).
//!
//! A combination (split.json, `lorcana-combo-split/1`) links a writer mechanism (an effect writing a property: damage
//! counters, exerted, cards in a discard, cards under a permanent...) to a reader mechanism (a selector, condition or
//! cost reading that property), on a side (whose cards carry it), with a timing (the reader used this turn or next).
//! Its cards come with it. What each card ability writes and reads, and how it is used (cast, shift, sing, activate,
//! quest, static or another trigger), comes from mechanisms.json (`lorcana-mechanisms/1`); the details a position
//! needs (a Shift cost and name, a song, an activated ability's costs, a count's threshold, a damage amount) come from
//! the card's own program tokens. Nothing here names a card: the same code builds every combination, a `reported` one
//! (a named meta line such as Karnage -> Phillip) like any other.
//!
//! # Kinds (A and B differ in one fact; X and Y are the same moves, legal on both sides; X is preferred more in A)
//!
//! * `help`: the reader R's targets carry the property in A and lack it in B. X uses R; Y is the use's alternative.
//! * `prepare`: the writer W is usable now; A holds R for the timing (this turn, or next turn: out of reach now and
//!   checked usable after both players pass), B a vanilla card in R's place. X uses W; Y is W's alternative.
//! * `waste`: R's targets carry the property on both sides; worthwhile ones in A, a worthless one in B (the reader
//!   still acts on it). X uses R; Y the alternative.
//! * `lethal`: R's targets carry the property on both sides; in B the mover is one quest short of 20 lore (questing
//!   with a ready character wins this turn), in A no quest wins. X uses R; Y the alternative. Where R's use exerts
//!   the character that would quest (a singer, an exert cost, a challenge), Y is that quest; otherwise Y competes with X
//!   for ink and B's lethal makes both moot. `harness::balance_combo` balances only A's mover lore: lore is the fact.
//!
//! The backward curriculum's kinds (docs/CARDNET.md 9.11; planner/COUPLED_LOOP.md 5, stages S3 and S4), labelled by
//! playouts by default (`Kind::default_label`):
//!
//! * `disrupt`: prepare's construction with the reader held on both sides and the payoff next turn whatever the
//!   combination's timing (an opponent turn must come between). The setup piece, the mover's permanent the payoff needs
//!   through the opponent's turn (the reader in play; else its helper, a Shift base or a singer; else the one character
//!   of the mover's the writer damages for the reader), is exerted and dry on both sides (it quested this turn). B: the
//!   opponent has a ready vanilla character able to challenge and banish it; A: one of the nearest cost and lore that
//!   can't (none when no vanilla character is that weak), and the arena's bystanders are ones that can't. X uses the
//!   writer now, Y its alternative: X is preferred more in A, where the setup survives. The engine checks prepare's, that
//!   the setup lasts through an undisturbed opponent turn, and that on the opponent's turn after X a challenge banishes
//!   the piece in B and none does in A. A reader used from hand with no helper and no carrier, an item piece (items can't
//!   be challenged), and a read of this turn's history are unsupported.
//! * `keep`: the mover's ink spent and no card inked yet this turn; its hand the writer, the reader (A) or a vanilla
//!   card of its cost (B), and a vanilla card of the writer's cost. X inks that vanilla card, Y inks the writer: keeping
//!   the writer is preferred more in A, where its partner is in hand. (Another discard-like choice than the inkwell needs
//!   a card that offers one: not built yet.)
//! * `ink`: the reader's property holds in A and not in B (help's fact); the mover holds the writer and the reader, has
//!   not inked this turn, and once it inks one card has ink for the reader's use. X inks the writer, Y inks the reader:
//!   inking the writer is preferred more in A, where the reader's payoff is reachable without it. It differs from keep:
//!   keep varies whether the partner is in hand and asks to keep a piece; ink holds both pieces and varies whether one is
//!   redundant. Its engine checks: once the writer is inked the reader is usable, and the property changes what it does
//!   (help's check). A reader used from play is unsupported (its payoff isn't reachable from the hand this turn).
//! * `dig`: a dig card (mechanisms.json: an ability putting cards from its player's deck into their hand, by draw, or a
//!   look, reveal or search of the deck, that can find the reader), whose use this generator plans; the mover's pool is
//!   `DIG_POOL` cards with `DIG_COPIES` copies of the reader. A: the reader missing from hand (a vanilla card of its cost in
//!   its place, the copies among the unseen cards); B: one copy in hand (the vanilla card unseen in the last copy's place,
//!   the same decklist). X uses the dig, Y its alternative: digging is preferred more in A. The reference sees it by the
//!   knowledge re-deal (`RefSight::Known`): the fact is where a hidden card is.
//!
//! keep, ink and dig hold the pieces for later turns, so they are built only for pieces that work together in the engine
//! (`pieces`: prepare builds for the same cards from one of three seeds of its own; its unsupported cases are theirs).
//!
//! # Uses (`plan_use`: the position X needs, and the alternative Y competing with it for the same resource)
//!
//! * cast (and static: the card is put into play): the card in hand with ready ink for it; Y casts a vanilla character
//!   of the nearest cost (ink for one of them);
//! * shift: the card in hand, a base with its Shift name in play, ink for the Shift cost; Y as for cast (a card with
//!   no base in this catalog is cast);
//! * sing: the song in hand, a vanilla character able to sing it in play, no ink; Y quests with the singer;
//! * activate: the card in play; its exert and ink costs (any other cost is unsupported); Y quests with it (an exert
//!   cost), casts a vanilla card of the ink cost (ink only), or ends the turn;
//! * boost (the keyword): the card in play, ink for it; Y as for an ink cost;
//! * quest (also `trigger:quested`): the character in play, ready and dry; Y ends the turn;
//! * challenge (also `trigger:challenges`): the character in play and an exerted opposing character it banishes and
//!   survives; Y quests with it.
//!
//! Any other use (`trigger:turn_end`, `trigger:banished`, ...) is `Unsupported`.
//!
//! # Facts (`Fact`: what differs, set on the cards of the combination's side by `place_fact`)
//!
//! * a state (`Prop`): damaged (damage counters, a read's threshold on one card being their number), exerted, ready, a
//!   card in the discard, cards in hand, cards in play (board), a pile under each target, a keyword granted, a stat
//!   changed past the read's bound (the last two with the engine's own effect code, this turn);
//! * this turn's history, for a read of it (quant `history`), whatever its property: the event's rows (the record's
//!   `event`), the cards where the event leaves them on both sides.
//!
//! Side `self` puts the fact on the reader itself, when its use acts from play. The cards carrying a fact pass the
//! read's printed filter (classification, keyword, names, cost or stat bounds, any_of), as many as its threshold
//! (`cmp`, `value`) asks. A read of an event (quant `event`), and any other property (location, ink, lore, healed,
//! played...) as a state, are `Unsupported`.
//!
//! Only the fact differs: the ability's other reads are met on both sides (`co_reads`: a character named Anna in play,
//! an action in the discard to play), the opponent has two vanilla bystanders in play (a chosen opposing character an
//! effect needs), and the engine checks compare what the use does with the choices it makes going to the fact's own
//! cards (`settle_on`).
//!
//! # Outcomes, exclusions and practice
//!
//! An unsupported use, property or kind returns `ComboError::Unsupported(reason)`, a failed engine check
//! `ComboError::Failed(reason)`, a pair using a card no position may hold `ComboError::Excluded(reason)`: each is counted
//! per kind, property, combination and set (`ComboReport`), never silent. No position holds a card of
//! `Split::banned` (split.json `excluded_cards` and `rules.always_excluded`, and `ALWAYS_SKIPPED`), but as its own
//! held-out combination's reader or writer (the transfer tests need them). Practice (`practice`, for the teacher) is built
//! for `train` combinations only; `practice_every` for every combination of a split with no held-out set (`Split::derive`'s,
//! after T39 restores the full Core pool).
//!
//! Positions are built with the engine like the families' (`build`), from a common arena, and are deterministic per
//! (combination, cards, kind, seed). `Scenario::family_name` is the combination's key and `recipe` the kind; the
//! mechanism keys and cards ride in `Scenario::combo`. A reported combination's scenarios are `held_out`.
//!
//! # API
//!
//! `load` reads the two files; `practice` (train only) and `generate` (any set, for transfer tests) build scenarios and
//! a `ComboReport`; `build_combo` builds one scenario from (combination, writer card, reader card, kind, seed). The
//! scenarios run through `harness` like the families' (`harness::balance_combo`, `reference`, `run_all`,
//! `summarize_combos`).
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::Path;

use lorcana_engine::{CType, Dur, Game, How, KwGrant, Move, Outcome, Rng, Stat, MAX_SLOTS};
use serde_json::{json, Value};

use super::{after, build, build_shared, cast_move, counters, fnv, hand_index, has_tok, legal, settle, shift_move, tok, Built, CardFacts, Catalog,
            Family, PermSpec, RefSight, Scenario, SeatSpec, Spec};
use crate::cardnet::tokens::CardTokens;
use crate::tasks::mix64;

/// The referee's turn number of every position (seat 0 went first, so 9 is seat 0's fifth turn).
const TURN: u16 = 9;
const ME: u8 = 0;
const OPP: u8 = 1;
/// Cards in each seat's pool (deck and inkwell).
const POOL: usize = 40;
/// Rule 1.8.1.1: a player with 20 or more lore wins.
pub const WIN_LORE: i16 = 20;
/// The most ready ink a position gives the mover.
const MAX_INK: u8 = 10;

// ------------------------------------------------------------------ outcomes, kinds, uses, properties
/// Why a combination scenario was not built.
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum ComboError {
    /// This generator can't express the use, property or kind (counted per reason, never silent).
    Unsupported(String),
    /// It can, but these cards failed the engine's checks here (counted per reason).
    Failed(String),
    /// The pair uses a card no position may hold (split.json `excluded_cards`, its `rules.always_excluded`,
    /// `ALWAYS_SKIPPED`), counted per reason.
    Excluded(String),
}

impl ComboError {
    pub fn reason(&self) -> &str {
        match self {
            ComboError::Unsupported(r) | ComboError::Failed(r) | ComboError::Excluded(r) => r,
        }
    }

    pub fn is_unsupported(&self) -> bool {
        matches!(self, ComboError::Unsupported(_))
    }

    pub fn is_excluded(&self) -> bool {
        matches!(self, ComboError::Excluded(_))
    }
}

/// Cards no position holds whatever the split says: none. (Prince Charming - Protector of the Realm was skipped for known
/// issue A52, fixed in both engines by unit a52_one_challenger, engine d15d9b6; restored Nov 24, 2026.)
pub const ALWAYS_SKIPPED: [&str; 0] = [];

fn unsupported<T>(why: impl Into<String>) -> Result<T, ComboError> {
    Err(ComboError::Unsupported(why.into()))
}

fn failed<T>(why: impl Into<String>) -> Result<T, ComboError> {
    Err(ComboError::Failed(why.into()))
}

fn fail(why: &str) -> ComboError {
    ComboError::Failed(why.into())
}

/// The kinds of combination scenario (module notes).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub enum Kind {
    Help,
    Prepare,
    Waste,
    Lethal,
    /// The backward curriculum's kinds (docs/CARDNET.md 9.11; planner/COUPLED_LOOP.md 5, stages S3 and S4).
    Disrupt,
    Keep,
    Ink,
    Dig,
}

impl Kind {
    /// The default kinds (stages S1 and S2 of the curriculum), labelled by the teacher's deep search.
    pub const ALL: [Kind; 4] = [Kind::Help, Kind::Prepare, Kind::Waste, Kind::Lethal];
    /// The kinds the curriculum added (stages S3 and S4), labelled by playouts by default (`default_label`).
    pub const CURRICULUM: [Kind; 4] = [Kind::Disrupt, Kind::Keep, Kind::Ink, Kind::Dig];
    /// Every kind.
    pub const EVERY: [Kind; 8] = [Kind::Help, Kind::Prepare, Kind::Waste, Kind::Lethal, Kind::Disrupt, Kind::Keep, Kind::Ink, Kind::Dig];

    pub fn name(&self) -> &'static str {
        match self {
            Kind::Help => "help",
            Kind::Prepare => "prepare",
            Kind::Waste => "waste",
            Kind::Lethal => "lethal",
            Kind::Disrupt => "disrupt",
            Kind::Keep => "keep",
            Kind::Ink => "ink",
            Kind::Dig => "dig",
        }
    }

    pub fn parse(s: &str) -> Option<Kind> {
        Kind::EVERY.iter().copied().find(|k| k.name() == norm(s))
    }

    /// The label source `--label auto` gives the kind (docs/CARDNET.md 9.11): the teacher's deep search for help,
    /// prepare, waste and lethal (whose payoff is this turn or next, within a search's horizon), outcome playouts for
    /// disrupt, keep, ink and dig (whose payoff comes after the opponent's turn or later).
    pub fn default_label(&self) -> &'static str {
        if Kind::ALL.contains(self) {
            "search"
        } else {
            "playout"
        }
    }
}

/// How a card ability is used (mechanisms.json `use`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum UseKind {
    Cast,
    Shift,
    Sing,
    Activate,
    Quest,
    Challenge,
    Static,
    /// The Boost keyword (8.4.1): pay its ink to put the top card of the deck facedown under this card.
    Boost,
}

impl UseKind {
    /// mechanisms.json's words (cast, shift, sing, activate, quest, static, `trigger:<event>`): a trigger on the card's
    /// own quest or challenge is used by questing or challenging with it; any other trigger is unsupported.
    pub fn parse(s: &str) -> Result<UseKind, ComboError> {
        let n = norm(s);
        let word = n.strip_prefix("trigger:").unwrap_or(&n);
        match word {
            "cast" | "play" | "played" | "on_play" | "action" if !n.starts_with("trigger:") => Ok(UseKind::Cast),
            "shift" | "shifted" if !n.starts_with("trigger:") => Ok(UseKind::Shift),
            "sing" | "song" if !n.starts_with("trigger:") => Ok(UseKind::Sing),
            "activate" | "activated" => Ok(UseKind::Activate),
            "quest" | "quested" | "quests" => Ok(UseKind::Quest),
            "challenge" | "challenges" => Ok(UseKind::Challenge),
            "static" | "continuous" if !n.starts_with("trigger:") => Ok(UseKind::Static),
            "boost" => Ok(UseKind::Boost),
            "" => unsupported("use not given"),
            _ => unsupported(format!("use {n}")),
        }
    }

    pub fn name(&self) -> &'static str {
        match self {
            UseKind::Cast => "cast",
            UseKind::Shift => "shift",
            UseKind::Sing => "sing",
            UseKind::Activate => "activate",
            UseKind::Quest => "quest",
            UseKind::Challenge => "challenge",
            UseKind::Static => "static",
            UseKind::Boost => "boost",
        }
    }

    /// The card acts from play (else it is played from hand).
    fn in_play(&self) -> bool {
        matches!(self, UseKind::Activate | UseKind::Quest | UseKind::Challenge | UseKind::Boost)
    }
}

/// The properties this generator can set up as a state (module notes); a read of this turn's history is set up for
/// any property (`Fact::History`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Prop {
    Damaged,
    Exerted,
    Ready,
    Discard,
    Under,
    /// Cards in play.
    Board,
    /// Cards in hand.
    Hand,
    /// A keyword granted.
    Keyword,
    /// A stat changed.
    Stat,
}

impl Prop {
    pub fn parse(s: &str) -> Result<Prop, ComboError> {
        match norm(s).as_str() {
            "damaged" | "damage" | "damage_counters" => Ok(Prop::Damaged),
            "exerted" | "exert" => Ok(Prop::Exerted),
            "ready" | "readied" => Ok(Prop::Ready),
            "discard" | "in_discard" | "cards_in_discard" => Ok(Prop::Discard),
            "under" | "cards_under" => Ok(Prop::Under),
            "board" | "in_play" => Ok(Prop::Board),
            "hand" | "cards_in_hand" => Ok(Prop::Hand),
            "keyword" | "keyword_granted" => Ok(Prop::Keyword),
            "stat" | "stat_change" => Ok(Prop::Stat),
            "" => unsupported("property not given"),
            other => unsupported(format!("property {other}")),
        }
    }

    pub fn name(&self) -> &'static str {
        match self {
            Prop::Damaged => "damaged",
            Prop::Exerted => "exerted",
            Prop::Ready => "ready",
            Prop::Discard => "discard",
            Prop::Under => "under",
            Prop::Board => "board",
            Prop::Hand => "hand",
            Prop::Keyword => "keyword",
            Prop::Stat => "stat",
        }
    }

    /// Carried by permanents in play (targets are characters).
    fn on_board(&self) -> bool {
        matches!(self, Prop::Damaged | Prop::Exerted | Prop::Ready | Prop::Under | Prop::Board | Prop::Keyword | Prop::Stat)
    }
}

/// What differs between the positions: a state (a property), or this turn's history (an event's rows).
#[derive(Clone, Debug, PartialEq, Eq)]
pub enum Fact {
    State(Prop),
    History(String),
}

/// The engine event a history read of `prop` is about when its record names none.
fn default_event(prop: &str) -> Option<&'static str> {
    Some(match norm(prop).as_str() {
        "banished" => "banished",
        "discard" => "discard_entered",
        "under" => "under_put",
        "healed" => "healed",
        "played" | "board" => "played",
        "quested" => "quested",
        "sung" => "sung",
        "challenged" => "challenged",
        "exerted" => "exerted",
        "ready" => "readied",
        "damaged" => "damage",
        "discard_left" => "discard_left",
        "ink" => "inkwell_entered",
        _ => return None,
    })
}

/// The events whose card ends in its owner's discard (a history row of one keeps the card there, on both sides).
fn to_discard(event: &str) -> bool {
    matches!(event, "banished" | "banished_in_challenge" | "discard_entered" | "cards_discard_entered" | "discarded")
}

/// When the reader is used: this turn, after the writer, or next turn.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Timing {
    Now,
    Next,
}

impl Timing {
    pub fn parse(s: &str) -> Result<Timing, ComboError> {
        match norm(s).as_str() {
            "now" | "this_turn" | "same_turn" => Ok(Timing::Now),
            "next" | "next_turn" | "later" | "" => Ok(Timing::Next),
            other => unsupported(format!("timing {other}")),
        }
    }
}

/// Lower case, with `-` and spaces as `_`: the JSON files' words compared loosely.
pub fn norm(s: &str) -> String {
    s.trim().to_lowercase().chars().map(|c| if c == ' ' || c == '-' { '_' } else { c }).collect()
}

/// A side word: opponent, own, self (the card itself) or any.
fn side_word(s: &str) -> &'static str {
    match norm(s).as_str() {
        "opponent" | "opponents" | "opposing" | "opp" | "enemy" | "theirs" | "other" => "opponent",
        "own" | "mine" | "yours" | "you" | "friendly" | "controller" | "ally" => "own",
        "self" | "this" | "this_card" | "source" => "self",
        _ => "any",
    }
}

/// Two sides one card can be on (the card itself is one of its player's own).
fn sides_meet(a: &str, b: &str) -> bool {
    let own = |s: &'static str| if s == "self" { "own" } else { s };
    let (x, y) = (own(side_word(a)), own(side_word(b)));
    x == y || x == "any" || y == "any"
}

/// Verbs a player uses on its own cards (a side "any" then means the mover's).
fn helpful(verb: &str) -> bool {
    matches!(norm(verb).as_str(), "ready" | "heal" | "remove_damage" | "remove" | "buff" | "gain" | "grant" | "protect" | "return_own")
}

/// The seat whose cards carry the property: the combination's side, from the mover's point of view.
fn target_seat(side: &str, verb: &str) -> u8 {
    match side_word(side) {
        "opponent" => OPP,
        "own" | "self" => ME,
        _ if helpful(verb) => ME,
        _ => OPP,
    }
}

// ------------------------------------------------------------------ the input files
/// One read or write of a card ability (mechanisms.json `writes` / `reads`).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Access {
    pub prop: String,
    pub side: String,
    pub ctype: String,
    pub quant: String,
    pub verb: String,
    /// Reads only: selector, condition, cost (or amount).
    pub via: String,
    /// The record's set flags among negated, only, ubiquitous and printed: a read the split links no writer to.
    pub flags: Vec<String>,
    /// A count's comparison and threshold (`cmp` ge / gt, `value`), when the record gives them.
    pub cmp: String,
    pub value: Option<i64>,
    /// The printed filter the cards must pass (`filter`: classification, keyword, names, cost or stat bounds, any_of...),
    /// as the record gives it (Null: none).
    pub filter: Value,
    /// The event a history or event read is about (`event`: banished, discard_entered, under_put...).
    pub event: String,
    /// The keyword a keyword property is about, and the stat (strength, willpower, lore) and sign of a stat one.
    pub keyword: String,
    pub stat: String,
    pub sign: i64,
    /// Where in the card's program the access sits (`path`: op:draw, op:look, op:reveal_top...), as the record gives it.
    pub path: String,
}

impl Access {
    fn parse(v: &Value) -> Option<Access> {
        if let Some(s) = scalar(v) {
            return Some(Access { prop: s, ..Access::default() });
        }
        let flags = ["negated", "only", "ubiquitous", "printed"]
            .iter()
            .filter(|k| v.get(**k).is_some_and(|x| !matches!(x, Value::Null | Value::Bool(false))))
            .map(|k| k.to_string())
            .collect();
        Some(Access {
            prop: field(v, &["prop", "property"])?,
            side: field(v, &["side"]).unwrap_or_default(),
            ctype: field(v, &["type", "ctype", "card_type"]).unwrap_or_default(),
            quant: field(v, &["quant", "quantifier"]).unwrap_or_default(),
            verb: field(v, &["verb"]).unwrap_or_default(),
            via: field(v, &["via"]).unwrap_or_default(),
            flags,
            cmp: field(v, &["cmp", "comparison"]).unwrap_or_default(),
            value: v.get("value").and_then(Value::as_i64),
            filter: v.get("filter").filter(|f| f.is_object()).cloned().unwrap_or(Value::Null),
            event: field(v, &["event"]).unwrap_or_default(),
            keyword: field(v, &["keyword"]).unwrap_or_default(),
            stat: field(v, &["stat"]).unwrap_or_default(),
            sign: v.get("sign").and_then(Value::as_i64).unwrap_or(1),
            path: field(v, &["path"]).unwrap_or_default(),
        })
    }

    fn get(&self, f: &str) -> &str {
        match f {
            "prop" => &self.prop,
            "side" => &self.side,
            "type" => &self.ctype,
            "quant" => &self.quant,
            "verb" => &self.verb,
            "via" => &self.via,
            _ => "",
        }
    }

    pub fn to_json(&self) -> Value {
        json!({"prop": self.prop, "side": self.side, "type": self.ctype, "quant": self.quant, "verb": self.verb, "via": self.via,
               "flags": self.flags, "cmp": self.cmp, "value": self.value, "filter": self.filter})
    }
}

/// `[cmp, value]` (ge, gt, le, lt, eq) holds for `x`; anything else holds.
fn compare(spec: &Value, x: i64) -> bool {
    let (Some(c), Some(v)) = (spec.get(0).and_then(Value::as_str), spec.get(1).and_then(Value::as_i64)) else { return true };
    match c {
        "ge" | "at_least" => x >= v,
        "gt" | "more" => x > v,
        "le" | "at_most" => x <= v,
        "lt" | "less" => x < v,
        "eq" => x == v,
        _ => true,
    }
}

/// The card passes a record's printed filter (classification, keyword, names, cost and stat bounds, type exclusions,
/// any_of); keys about the property itself (state) or unknown here put no condition on the card.
pub fn passes(c: &CardFacts, filter: &Value) -> bool {
    let Some(o) = filter.as_object() else { return true };
    let strs = |v: &Value| -> Vec<String> {
        match v {
            Value::Array(a) => a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect(),
            other => other.as_str().map(|s| vec![s.to_string()]).unwrap_or_default(),
        }
    };
    let stat = |s: &str| -> Option<i64> {
        match s {
            "cost" => Some(i64::from(c.cost)),
            "strength" => Some(i64::from(c.strength)),
            "willpower" => Some(i64::from(c.willpower)),
            "lore" => Some(i64::from(c.lore)),
            _ => None,
        }
    };
    o.iter().all(|(k, v)| match k.as_str() {
        "classification" | "classifications" => strs(v).iter().all(|x| c.header_values("class").contains(&x.as_str())),
        "keyword" | "keywords" => strs(v).iter().all(|x| c.has_keyword(x)),
        "names" | "name" => strs(v).iter().any(|x| c.header_values("name").contains(&x.as_str())),
        "not_names" => !strs(v).iter().any(|x| c.header_values("name").contains(&x.as_str())),
        "max_cost" => v.as_i64().is_none_or(|m| i64::from(c.cost) <= m),
        "min_cost" => v.as_i64().is_none_or(|m| i64::from(c.cost) >= m),
        "cost" | "strength" | "willpower" | "lore" => compare(v, stat(k).unwrap_or(0)),
        "minimum_stat" => match (v.get("stat").and_then(Value::as_str).and_then(stat), v.get("value").and_then(Value::as_i64)) {
            (Some(x), Some(m)) => x >= m,
            _ => true,
        },
        "not_type" => strs(v).iter().all(|t| !type_is(c, t)),
        "type" | "types" => strs(v).iter().any(|t| type_is(c, t)),
        "any_of" => v.as_array().is_none_or(|a| a.is_empty() || a.iter().any(|sub| passes(c, sub))),
        _ => true,
    })
}

fn type_is(c: &CardFacts, t: &str) -> bool {
    match norm(t).as_str() {
        "character" | "characters" => c.ctype == CType::Character,
        "action" | "actions" => c.ctype == CType::Action,
        "item" | "items" => c.ctype == CType::Item,
        "location" | "locations" => c.ctype == CType::Location,
        "song" | "songs" => is_song(c),
        "card" | "cards" | "any" | "" => true,
        _ => false,
    }
}

/// One card ability's mechanisms (mechanisms.json).
#[derive(Clone, Debug, Default)]
pub struct AbilityMech {
    /// The card's full name (as the engine's card database names it, when the reference resolved).
    pub card: String,
    /// Its index among the card's abilities (the card token table's order: effects, then statics), when given.
    pub ability: Option<usize>,
    /// A keyword ability (the card's `keywords` list: Boost, Shift, Bodyguard, Support), by keyword.
    pub keyword: Option<String>,
    pub use_: String,
    pub writes: Vec<Access>,
    pub reads: Vec<Access>,
    pub unrecognised: Vec<String>,
}

impl AbilityMech {
    /// How split.json names it: its index, or `kw:<keyword>`.
    pub fn ref_name(&self) -> Option<String> {
        match (&self.keyword, self.ability) {
            (Some(k), _) => Some(format!("kw:{k}")),
            (None, Some(i)) => Some(i.to_string()),
            _ => None,
        }
    }
}

/// mechanisms.json (`lorcana-mechanisms/1`), read tolerantly: per card ability its use, writes and reads; fields this
/// reader doesn't know are ignored.
#[derive(Clone, Debug, Default)]
pub struct Mechanisms {
    pub format: String,
    pub abilities: Vec<AbilityMech>,
    /// Card references that name no card of the token table (kept as written, and listed here).
    pub unresolved: Vec<String>,
    by_card: BTreeMap<String, Vec<usize>>,
}

/// The JSON files' card references (a full name, or a token table id `card:NNNN`) as the engine's full names.
pub struct CardNames {
    labels: HashSet<String>,
    ids: HashMap<String, String>,
}

impl CardNames {
    pub fn new(tokens: &CardTokens) -> CardNames {
        CardNames {
            labels: tokens.labels.iter().cloned().collect(),
            ids: tokens.ids.iter().cloned().zip(tokens.labels.iter().cloned()).collect(),
        }
    }

    pub fn resolve(&self, r: &str) -> Option<String> {
        let r = r.trim();
        if self.labels.contains(r) {
            return Some(r.to_string());
        }
        if let Some(l) = self.ids.get(r) {
            return Some(l.clone());
        }
        // a dash typed as an en or em dash ("Tinker Bell – Giant Fairy")
        let plain = r.replace(" \u{2013} ", " - ").replace(" \u{2014} ", " - ");
        self.labels.contains(&plain).then_some(plain)
    }
}

fn scalar(v: &Value) -> Option<String> {
    match v {
        Value::String(s) => (!s.trim().is_empty()).then(|| s.trim().to_string()),
        Value::Number(n) => Some(n.to_string()),
        Value::Bool(b) => Some(b.to_string()),
        _ => None,
    }
}

fn field(v: &Value, keys: &[&str]) -> Option<String> {
    keys.iter().find_map(|k| v.get(*k).and_then(scalar))
}

fn index(v: &Value, keys: &[&str]) -> Option<usize> {
    keys.iter().find_map(|k| {
        v.get(*k).and_then(|x| x.as_u64().map(|n| n as usize).or_else(|| x.as_str().and_then(|s| s.trim().parse().ok())))
    })
}

fn list<'a>(v: &'a Value, keys: &[&str]) -> Option<&'a Vec<Value>> {
    keys.iter().find_map(|k| v.get(*k).and_then(Value::as_array))
}

fn short(v: &Value) -> String {
    let s = v.to_string();
    if s.chars().count() > 80 {
        format!("{}...", s.chars().take(80).collect::<String>())
    } else {
        s
    }
}

impl Mechanisms {
    pub fn load(path: &Path, names: &CardNames) -> Result<Mechanisms, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        Self::parse(&text, names)
    }

    /// Reads a `cards` list (each with its `abilities`), a flat `abilities` list (each naming its card), a map from card
    /// to entry, or a bare list; a card is `card`, `label`, `name` or `id`; an ability's index is `ability` or `index`
    /// (else its place in its card's list).
    pub fn parse(text: &str, names: &CardNames) -> Result<Mechanisms, String> {
        let root: Value = serde_json::from_str(text).map_err(|e| format!("mechanisms: {e}"))?;
        let mut m = Mechanisms { format: field(&root, &["format"]).unwrap_or_default(), ..Mechanisms::default() };
        let entries: Vec<(Option<String>, &Value)> = match &root {
            Value::Array(a) => a.iter().map(|e| (None, e)).collect(),
            Value::Object(o) => match ["cards", "abilities", "mechanisms", "entries"].iter().find_map(|k| o.get(*k)) {
                Some(Value::Array(a)) => a.iter().map(|e| (None, e)).collect(),
                Some(Value::Object(map)) => map.iter().map(|(k, e)| (Some(k.clone()), e)).collect(),
                _ => return Err("mechanisms: no `cards`, `abilities` or `mechanisms` list".into()),
            },
            _ => return Err("mechanisms: not a JSON object or list".into()),
        };
        for (key, entry) in entries {
            let Some(raw) = field(entry, &["card", "label", "name", "full_name", "card_name", "id", "card_id"]).or(key) else {
                m.unresolved.push(format!("an entry without a card: {}", short(entry)));
                continue;
            };
            let card = match names.resolve(&raw) {
                Some(c) => c,
                None => {
                    m.unresolved.push(raw.clone());
                    raw
                }
            };
            let (abilities, nested): (Vec<&Value>, bool) = match (entry.get("abilities"), entry) {
                (Some(Value::Array(a)), _) => (a.iter().collect(), true),
                (_, Value::Array(a)) => (a.iter().collect(), true),
                _ => (vec![entry], false),
            };
            // keyword abilities (Boost, Shift, ...), listed apart under `keywords`
            let keywords: Vec<&Value> = match entry.get("keywords") {
                Some(Value::Array(a)) => a.iter().filter(|k| k.get("keyword").is_some()).collect(),
                _ => Vec::new(),
            };
            let n_abilities = abilities.len();
            for (i, ab) in abilities.into_iter().chain(keywords).enumerate() {
                let keyword = (i >= n_abilities).then(|| field(ab, &["keyword"])).flatten();
                let ability = if keyword.is_some() { None } else { index(ab, &["ability", "index", "ability_index"]).or(nested.then_some(i)) };
                let accesses = |keys: &[&str]| -> Vec<Access> { list(ab, keys).map(|l| l.iter().filter_map(Access::parse).collect()).unwrap_or_default() };
                let unrecognised = ["unrecognised", "unrecognized", "unknown", "unrecognised_fields", "unrecognized_fields"]
                    .iter()
                    .find_map(|k| ab.get(*k))
                    .map(|v| match v {
                        Value::Array(a) => a.iter().map(|x| scalar(x).unwrap_or_else(|| x.to_string())).collect(),
                        other => vec![scalar(other).unwrap_or_else(|| other.to_string())],
                    })
                    .unwrap_or_default();
                m.abilities.push(AbilityMech {
                    card: card.clone(),
                    ability,
                    keyword,
                    use_: field(ab, &["use", "trigger"]).or_else(|| field(entry, &["use"])).unwrap_or_default(),
                    writes: accesses(&["writes", "write"]),
                    reads: accesses(&["reads", "read"]),
                    unrecognised,
                });
            }
        }
        for (i, a) in m.abilities.iter().enumerate() {
            m.by_card.entry(a.card.clone()).or_default().push(i);
        }
        Ok(m)
    }

    /// The abilities listed for `card`, in file order.
    pub fn of_card<'a>(&'a self, card: &str) -> impl Iterator<Item = &'a AbilityMech> + 'a {
        self.by_card.get(card).into_iter().flatten().map(move |&i| &self.abilities[i])
    }
}

/// A mechanism of a combination: its key as split.json writes it, and the fields it spells out (verb, quant, via, type,
/// use...) when it is an object.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct MechKey {
    pub key: String,
    pub fields: BTreeMap<String, String>,
}

impl MechKey {
    fn parse(v: Option<&Value>) -> MechKey {
        match v {
            None => MechKey::default(),
            Some(Value::Object(o)) => {
                let fields: BTreeMap<String, String> = o.iter().filter_map(|(k, x)| scalar(x).map(|s| (k.clone(), s))).collect();
                let key = ["key", "id", "name", "mechanism"].iter().find_map(|k| fields.get(*k).cloned()).unwrap_or_else(|| {
                    fields.iter().filter(|(k, _)| !matches!(k.as_str(), "cards")).map(|(k, v)| format!("{k}={v}")).collect::<Vec<_>>().join(";")
                });
                MechKey { key, fields }
            }
            Some(other) => MechKey { key: scalar(other).unwrap_or_else(|| other.to_string()), fields: BTreeMap::new() },
        }
    }
}

/// A card of a combination, and the abilities the file names for it (none: whichever of its abilities fits).
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub struct CardPick {
    pub card: String,
    /// Ability indexes ("0", "1", ...) or keyword abilities (`kw:<keyword>`), as split.json names them.
    pub refs: Vec<String>,
}

impl CardPick {
    pub fn new(card: &str) -> CardPick {
        CardPick { card: card.to_string(), refs: Vec::new() }
    }
}

/// One combination of split.json.
#[derive(Clone, Debug, Default)]
pub struct Combination {
    pub key: String,
    /// train, validation, final or reported (empty: not given).
    pub set: String,
    pub writer: MechKey,
    pub reader: MechKey,
    pub prop: String,
    pub side: String,
    pub timing: String,
    pub writer_cards: Vec<CardPick>,
    pub reader_cards: Vec<CardPick>,
    /// Explicit (writer, reader) pairs, when the file lists them; else every writer card with every reader card.
    pub pairs: Vec<(CardPick, CardPick)>,
}

impl Combination {
    pub fn card_pairs(&self) -> Vec<(CardPick, CardPick)> {
        if !self.pairs.is_empty() {
            return self.pairs.clone();
        }
        let mut v = Vec::new();
        for w in &self.writer_cards {
            for r in &self.reader_cards {
                v.push((w.clone(), r.clone()));
            }
        }
        v
    }
}

/// split.json (`lorcana-combo-split/1`), read tolerantly.
#[derive(Clone, Debug, Default)]
pub struct Split {
    pub format: String,
    pub combinations: Vec<Combination>,
    /// The reader cards of every combination outside `train` (and the reported ones): no practice position holds one,
    /// and no position holds one but as its own combination's card.
    pub excluded_cards: Vec<String>,
    /// `rules.always_excluded`: cards no position holds.
    pub always_excluded: Vec<String>,
    pub unresolved: Vec<String>,
}

impl Split {
    /// Every card no position may hold but as its own (held-out) combination's card: `excluded_cards`,
    /// `always_excluded` and `ALWAYS_SKIPPED`.
    pub fn banned(&self) -> Vec<String> {
        let mut v: Vec<String> = self.excluded_cards.iter().chain(&self.always_excluded).cloned().collect();
        v.extend(ALWAYS_SKIPPED.iter().map(|s| s.to_string()));
        v.sort();
        v.dedup();
        v
    }
}

fn pick_of(v: &Value, names: &CardNames, unresolved: &mut Vec<String>) -> Option<CardPick> {
    let (raw, refs) = match v {
        Value::Object(_) => {
            let mut refs: Vec<String> = ["ability", "index", "ability_index", "keyword"].iter().filter_map(|k| v.get(*k).and_then(scalar)).collect();
            if let Some(Value::Array(a)) = v.get("abilities").or_else(|| v.get("refs")) {
                refs.extend(a.iter().filter_map(scalar));
            }
            for r in refs.iter_mut() {
                // a bare keyword name is a keyword ability
                if r.parse::<usize>().is_err() && !r.starts_with("kw:") {
                    *r = format!("kw:{r}");
                }
            }
            refs.sort();
            refs.dedup();
            (field(v, &["card", "label", "name", "full_name", "id", "card_id"])?, refs)
        }
        Value::Number(_) => return None,
        other => (scalar(other)?, Vec::new()),
    };
    let card = names.resolve(&raw).unwrap_or_else(|| {
        unresolved.push(raw.clone());
        raw
    });
    Some(CardPick { card, refs })
}

fn picks_of(v: Option<&Value>, names: &CardNames, unresolved: &mut Vec<String>) -> Vec<CardPick> {
    match v {
        Some(Value::Array(a)) => a.iter().filter_map(|x| pick_of(x, names, unresolved)).collect(),
        Some(x @ (Value::String(_) | Value::Object(_))) => pick_of(x, names, unresolved).into_iter().collect(),
        _ => Vec::new(),
    }
}

/// A role's cards: the combination's own `top` keys (`writer_cards`...; never `writer`, which names the mechanism), else
/// the `inner` keys of a `cards` object (`cards.writer`...).
fn first_cards(c: &Value, top: &[&str], inner: &[&str], names: &CardNames, unresolved: &mut Vec<String>) -> Vec<CardPick> {
    for r in top {
        let found = picks_of(c.get(*r), names, unresolved);
        if !found.is_empty() {
            return found;
        }
    }
    if let Some(cards @ Value::Object(_)) = c.get("cards") {
        for r in inner {
            let found = picks_of(cards.get(*r), names, unresolved);
            if !found.is_empty() {
                return found;
            }
        }
    }
    Vec::new()
}

impl Split {
    pub fn load(path: &Path, names: &CardNames) -> Result<Split, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        Self::parse(&text, names)
    }

    /// Reads `combinations` (a list, or a map from key to combination), each with its writer and reader mechanisms
    /// (strings or objects), `prop`, `side`, `timing`, `set` and cards (`writer_cards` / `reader_cards`, `cards.writer` /
    /// `cards.reader`, a `cards` list with roles, or `pairs`); `sets` (set -> keys or combinations) and `excluded_cards`.
    pub fn parse(text: &str, names: &CardNames) -> Result<Split, String> {
        let root: Value = serde_json::from_str(text).map_err(|e| format!("split: {e}"))?;
        let mut s = Split { format: field(&root, &["format"]).unwrap_or_default(), ..Split::default() };
        let items: Vec<(Option<String>, &Value)> = match ["combinations", "combos", "combination"].iter().find_map(|k| root.get(*k)) {
            Some(Value::Array(a)) => a.iter().map(|e| (None, e)).collect(),
            Some(Value::Object(o)) => o.iter().map(|(k, e)| (Some(k.clone()), e)).collect(),
            _ => match &root {
                Value::Array(a) => a.iter().map(|e| (None, e)).collect(),
                _ => Vec::new(),
            },
        };
        for (key, c) in items {
            let combo = Self::combination(c, key, names, &mut s.unresolved);
            s.combinations.push(combo);
        }
        if let Some(Value::Object(sets)) = root.get("sets") {
            for (set, members) in sets {
                // a list of keys or combinations; or an object: its `combinations`, else every list it holds (the
                // reported set: example name -> keys)
                let members: Vec<&Value> = match members {
                    Value::Array(a) => a.iter().collect(),
                    Value::Object(o) => match o.get("combinations") {
                        Some(Value::Array(a)) => a.iter().collect(),
                        _ => o.values().filter_map(Value::as_array).flatten().collect(),
                    },
                    _ => Vec::new(),
                };
                let mut at: HashMap<String, usize> = s.combinations.iter().enumerate().map(|(i, c)| (c.key.clone(), i)).collect();
                for m in members {
                    let key = match m {
                        Value::Object(_) => {
                            let c = Self::combination(m, None, names, &mut s.unresolved);
                            if !at.contains_key(&c.key) {
                                at.insert(c.key.clone(), s.combinations.len());
                                s.combinations.push(c.clone());
                            }
                            c.key
                        }
                        other => match scalar(other) {
                            Some(k) => k,
                            None => continue,
                        },
                    };
                    if let Some(&i) = at.get(&key) {
                        if s.combinations[i].set.is_empty() {
                            s.combinations[i].set = set.clone();
                        }
                    }
                }
            }
        }
        if let Some(Value::Array(a)) = root.get("excluded_cards") {
            for x in a {
                if let Some(p) = pick_of(x, names, &mut s.unresolved) {
                    s.excluded_cards.push(p.card);
                }
            }
        }
        if let Some(Value::Array(a)) = root.get("rules").and_then(|r| r.get("always_excluded")).or_else(|| root.get("always_excluded")) {
            for x in a {
                if let Some(p) = pick_of(x, names, &mut s.unresolved) {
                    s.always_excluded.push(p.card);
                }
            }
        }
        Ok(s)
    }

    fn combination(c: &Value, map_key: Option<String>, names: &CardNames, unresolved: &mut Vec<String>) -> Combination {
        let writer = MechKey::parse(["writer", "writer_mechanism", "writer_mech", "write"].iter().find_map(|k| c.get(*k)));
        let reader = MechKey::parse(["reader", "reader_mechanism", "reader_mech", "read"].iter().find_map(|k| c.get(*k)));
        let from = |k: &str| reader.fields.get(k).or_else(|| writer.fields.get(k)).cloned();
        let prop = field(c, &["prop", "property"]).or_else(|| from("prop")).unwrap_or_default();
        let side = field(c, &["side"]).or_else(|| from("side")).unwrap_or_else(|| "opponent".into());
        let timing = field(c, &["timing", "when"]).or_else(|| from("timing")).unwrap_or_else(|| "next".into());
        let key = field(c, &["key", "id", "name", "combination"])
            .or(map_key)
            .unwrap_or_else(|| format!("{}>{}.{}>{}@{}", writer.key, norm(&prop), norm(&side), reader.key, norm(&timing)));
        let mut writer_cards = first_cards(c, &["writer_cards", "writers", "writer_card"], &["writer", "writers", "writer_cards"], names, unresolved);
        let mut reader_cards = first_cards(c, &["reader_cards", "readers", "reader_card"], &["reader", "readers", "reader_cards"], names, unresolved);
        // a writer or reader object carrying its cards
        for (mk, out) in [(["writer", "writer_mechanism"], &mut writer_cards), (["reader", "reader_mechanism"], &mut reader_cards)] {
            if out.is_empty() {
                if let Some(obj) = mk.iter().find_map(|k| c.get(*k)).filter(|o| o.is_object()) {
                    *out = picks_of(obj.get("cards"), names, unresolved);
                }
            }
        }
        // a `cards` list with roles
        if let Some(Value::Array(a)) = c.get("cards") {
            for x in a {
                let role = field(x, &["role"]).map(|r| norm(&r)).unwrap_or_default();
                if let Some(p) = pick_of(x, names, unresolved) {
                    if role.starts_with("writer") && !writer_cards.contains(&p) {
                        writer_cards.push(p);
                    } else if role.starts_with("reader") && !reader_cards.contains(&p) {
                        reader_cards.push(p);
                    }
                }
            }
        }
        let mut pairs = Vec::new();
        if let Some(Value::Array(a)) = c.get("pairs") {
            for p in a {
                // a pair of indexes into the writer and reader cards, or of cards
                let at = |x: &Value, list: &[CardPick]| x.as_u64().and_then(|i| list.get(i as usize).cloned());
                let (w, r) = match p {
                    Value::Array(two) if two.len() == 2 && two.iter().all(Value::is_u64) => (at(&two[0], &writer_cards), at(&two[1], &reader_cards)),
                    Value::Array(two) if two.len() == 2 => (pick_of(&two[0], names, unresolved), pick_of(&two[1], names, unresolved)),
                    Value::Object(_) => (
                        ["writer", "w"].iter().find_map(|k| p.get(*k)).and_then(|x| pick_of(x, names, unresolved)),
                        ["reader", "r"].iter().find_map(|k| p.get(*k)).and_then(|x| pick_of(x, names, unresolved)),
                    ),
                    _ => (None, None),
                };
                if let (Some(w), Some(r)) = (w, r) {
                    pairs.push((w, r));
                }
            }
        }
        Combination {
            key,
            set: field(c, &["set", "split"]).unwrap_or_default(),
            writer,
            reader,
            prop,
            side,
            timing,
            writer_cards,
            reader_cards,
            pairs,
        }
    }

    /// Every writer -> reader link mechanisms.json gives (a write and a read of the same property on sides that meet), at
    /// both timings, in one set, `all`: for a run without a split file.
    pub fn derive(m: &Mechanisms) -> Split {
        let mut by_key: BTreeMap<String, Combination> = BTreeMap::new();
        for wa in &m.abilities {
            for w in &wa.writes {
                for ra in &m.abilities {
                    for r in &ra.reads {
                        if wa.card == ra.card || !r.flags.is_empty() || norm(&w.prop) != norm(&r.prop) || !sides_meet(&w.side, &r.side) {
                            continue;
                        }
                        let side = if side_word(&r.side) == "any" { w.side.clone() } else { r.side.clone() };
                        let wk = format!("{}.{}", norm(&w.verb), norm(&w.quant));
                        let rk = format!("{}.{}.{}", norm(&r.verb), norm(&r.quant), norm(&r.via));
                        for timing in ["now", "next"] {
                            let key = format!("{wk}>{}.{}>{rk}@{timing}", norm(&w.prop), side_word(&side));
                            let e = by_key.entry(key.clone()).or_insert_with(|| Combination {
                                key,
                                set: "all".into(),
                                writer: MechKey { key: wk.clone(), fields: [("verb", &w.verb), ("quant", &w.quant)].iter().map(|(k, v)| (k.to_string(), v.to_string())).collect() },
                                reader: MechKey {
                                    key: rk.clone(),
                                    fields: [("verb", &r.verb), ("quant", &r.quant), ("via", &r.via)].iter().map(|(k, v)| (k.to_string(), v.to_string())).collect(),
                                },
                                prop: norm(&w.prop),
                                side: side_word(&side).into(),
                                timing: timing.into(),
                                ..Combination::default()
                            });
                            let (wp, rp) = (CardPick { card: wa.card.clone(), refs: wa.ref_name().into_iter().collect() },
                                            CardPick { card: ra.card.clone(), refs: ra.ref_name().into_iter().collect() });
                            if !e.writer_cards.contains(&wp) {
                                e.writer_cards.push(wp);
                            }
                            if !e.reader_cards.contains(&rp) {
                                e.reader_cards.push(rp);
                            }
                        }
                    }
                }
            }
        }
        Split { format: "derived from mechanisms.json (every writer -> reader link, set all)".into(), combinations: by_key.into_values().collect(), ..Split::default() }
    }

    /// The set names present, sorted.
    pub fn sets(&self) -> Vec<String> {
        let mut v: Vec<String> = self.combinations.iter().map(|c| c.set.clone()).collect();
        v.sort();
        v.dedup();
        v
    }
}

// ------------------------------------------------------------------ the tag a combination scenario carries
/// What a combination scenario is (`Scenario::combo`): its combination and kind, the mechanism keys and the cards, so
/// results can be reported per combination.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ComboTag {
    /// The combination's key (`Scenario::family_name`).
    pub key: String,
    /// help, prepare, waste or lethal (`Scenario::recipe`).
    pub kind: String,
    /// The combination's set in split.json (train, validation, final, reported).
    pub set: String,
    pub writer: String,
    pub reader: String,
    pub prop: String,
    pub side: String,
    pub timing: String,
    pub writer_card: String,
    pub reader_card: String,
    /// How the scenario uses each card ("" when the kind doesn't use it).
    pub writer_use: String,
    pub reader_use: String,
    pub seed: u64,
}

impl ComboTag {
    pub fn to_json(&self) -> Value {
        json!({"key": self.key, "kind": self.kind, "set": self.set, "writer": self.writer, "reader": self.reader, "prop": self.prop,
               "side": self.side, "timing": self.timing, "writer_card": self.writer_card, "reader_card": self.reader_card,
               "writer_use": self.writer_use, "reader_use": self.reader_use, "seed": format!("{:016x}", self.seed)})
    }
}

// ------------------------------------------------------------------ cards for the positions
/// The card lists positions draw partners and fillers from, by rule only.
struct Ctx<'a> {
    cat: &'a Catalog,
    mechs: &'a Mechanisms,
    /// Vanilla characters costing 1 to 6: pools and targets.
    low: Vec<u16>,
    /// Every vanilla character: alternatives, stand-ins, singers, questers, cards in a discard.
    vanilla: Vec<u16>,
    /// Vanilla characters costing 2 to 5: the opponent's hand.
    mid: Vec<u16>,
    /// Vanilla characters costing 2 to 4 with willpower 2 or more: the mover's characters that already quested.
    support: Vec<u16>,
    /// Cards no position holds but as its own (held-out) combination's card (`Split::banned`): never a partner or a
    /// filler.
    banned: HashSet<u16>,
}

impl<'a> Ctx<'a> {
    fn new(cat: &'a Catalog, mechs: &'a Mechanisms, banned: &[String]) -> Ctx<'a> {
        let banned: HashSet<u16> = banned.iter().filter_map(|n| cat.by_name(n).map(|c| c.id)).collect();
        let ok = |v: Vec<u16>| -> Vec<u16> { v.into_iter().filter(|c| !banned.contains(c)).collect() };
        let support = ok(cat.vanilla_characters(2, 4).into_iter().filter(|&c| cat.get(c).willpower >= 2).collect());
        Ctx {
            cat,
            mechs,
            low: ok(cat.vanilla_characters(1, 6)),
            vanilla: ok(cat.vanilla_characters(1, 20)),
            mid: ok(cat.vanilla_characters(2, 5)),
            support,
            banned,
        }
    }

    fn allowed(&self, id: u16) -> bool {
        !self.banned.contains(&id)
    }

    fn card(&self, id: u16) -> &'a CardFacts {
        self.cat.get(id)
    }

    fn name(&self, id: u16) -> String {
        self.cat.name(id)
    }
}

fn pick(rng: &mut Rng, list: &[u16]) -> Option<u16> {
    (!list.is_empty()).then(|| list[rng.gen_index(list.len())])
}

/// A vanilla character costing `cost`, else the nearest cost (the cheaper first), other than the cards of `not`.
fn vanilla_near(ctx: &Ctx, rng: &mut Rng, cost: u8, not: &[u16]) -> Option<u16> {
    for d in 0..=10u8 {
        let mut costs = vec![cost.saturating_sub(d)];
        if d > 0 {
            costs.push(cost.saturating_add(d));
        }
        for c in costs {
            let v: Vec<u16> = ctx.vanilla.iter().copied().filter(|&x| ctx.card(x).cost == c && !not.contains(&x)).collect();
            if let Some(x) = pick(rng, &v) {
                return Some(x);
            }
        }
    }
    None
}

/// `n` cards from `from` (less `exclude`), four copies of each card drawn, in a random order of cards (families.rs).
fn pool(rng: &mut Rng, from: &[u16], exclude: &[u16], n: usize) -> Vec<u16> {
    let mut ids: Vec<u16> = from.iter().copied().filter(|c| !exclude.contains(c)).collect();
    rng.shuffle(&mut ids);
    let mut v = Vec::with_capacity(n);
    for id in ids {
        for _ in 0..4 {
            if v.len() < n {
                v.push(id);
            }
        }
        if v.len() >= n {
            break;
        }
    }
    v
}

/// The common position (families.rs `arena`; the mover's hand card it can't play is added by `set_ink`): seat 0 to
/// move in its main phase on turn 9, the mover 8 lore to the opponent's 6, two vanilla characters of the mover's that
/// already quested this turn (exerted: they add no move; left out when `supports` is false), two small vanilla
/// characters of the opponent's, ready (bystanders: a chosen opposing character an effect needs; left out when
/// `bystanders` is false), five cards in each inkwell, the mover inked this turn, the opponent's turn next with four
/// vanilla characters in hand.
fn arena(ctx: &Ctx, rng: &mut Rng, supports: bool, bystanders: bool) -> Spec {
    let board: Vec<PermSpec> = if supports { (0..2).filter_map(|_| pick(rng, &ctx.support)).map(PermSpec::exerted).collect() } else { Vec::new() };
    let opp_hand: Vec<u16> = (0..4).filter_map(|_| pick(rng, &ctx.mid)).collect();
    let small: Vec<u16> = ctx.low.iter().copied().filter(|&c| ctx.card(c).cost <= 3 && ctx.card(c).willpower >= 2).collect();
    let opp_board: Vec<PermSpec> = if bystanders { (0..2).filter_map(|_| pick(rng, &small)).map(PermSpec::ready).collect() } else { Vec::new() };
    Spec {
        seats: [
            SeatSpec { lore: 8, ink: 5, ready: 0, inked: true, board, ..SeatSpec::default() },
            SeatSpec { lore: 6, ink: 5, ready: 5, inked: false, hand: opp_hand, board: opp_board, ..SeatSpec::default() },
        ],
        turn: TURN,
        first: ME,
        active: ME,
        seed: rng.next_u64(),
        history: Vec::new(),
        discount: None,
    }
}


/// The mover's ready ink, an inkwell at least that big (and at least `well`, and five), and a vanilla card in hand it
/// can't play with that ink, when there is one.
fn set_ink(ctx: &Ctx, rng: &mut Rng, s: &mut Spec, ready: u8, well: u8) {
    s.seats[0].ready = ready;
    s.seats[0].ink = ready.max(well).max(5);
    let dear: Vec<u16> = ctx.vanilla.iter().copied().filter(|&c| ctx.card(c).cost > ready).collect();
    if let Some(c) = pick(rng, &dear) {
        s.seats[0].hand.push(c);
    }
}

/// Gives every position of a pair the same pools: per seat, vanilla characters drawn once, apart from every card any
/// of them lists in that seat's hand or discard (families.rs `fix_pools`).
fn fix_pools(ctx: &Ctx, rng: &mut Rng, specs: &mut [&mut Spec]) {
    for seat in 0..2 {
        let mut exclude: Vec<u16> = Vec::new();
        for s in specs.iter() {
            exclude.extend(s.seats[seat].hand.iter().chain(&s.seats[seat].discard));
        }
        let p = pool(rng, &ctx.low, &exclude, POOL);
        for s in specs.iter_mut() {
            s.seats[seat].pool = p.clone();
        }
    }
}


fn push(board: &mut Vec<PermSpec>, p: PermSpec) -> usize {
    board.push(p);
    board.len() - 1
}

// ------------------------------------------------------------------ using a card
/// The alternative to a use (Y), competing with it for the same resource.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Alt {
    /// Cast this vanilla card instead (ink for one of the two).
    Cast(u16),
    /// Quest with the card using its ability (an exert cost, a challenge).
    QuestActor,
    /// Quest with the helper (the singer).
    QuestHelper,
    /// End the turn.
    Pass,
}

/// How a card is used in a position (module notes): where it sits, what it needs, and its alternative.
#[derive(Clone, Debug)]
struct UsePlan {
    kind: UseKind,
    card: u16,
    /// A Shift base or a singer.
    helper: Option<u16>,
    /// Ready ink the use pays.
    ink: u8,
    alt: Alt,
    /// An exerted opposing character a challenge use attacks.
    defender: Option<u16>,
    /// The use in words.
    how: String,
}

impl UsePlan {
    /// Ready ink for one of the use and its alternative.
    fn ready(&self, ctx: &Ctx) -> u8 {
        let alt = match self.alt {
            Alt::Cast(t) => ctx.card(t).cost,
            _ => 0,
        };
        self.ink.max(alt)
    }

    fn alt_words(&self, ctx: &Ctx) -> String {
        match self.alt {
            Alt::Cast(t) => format!("casting {}", ctx.name(t)),
            Alt::QuestActor => format!("questing with {}", ctx.name(self.card)),
            Alt::QuestHelper => format!("questing with {}", self.helper.map(|h| ctx.name(h)).unwrap_or_default()),
            Alt::Pass => "ending the turn".into(),
        }
    }
}

fn is_song(c: &CardFacts) -> bool {
    c.header.iter().any(|t| t == "song=true")
}

/// The supporting function "using a card": how `c` is used by `kind` (its ability's tokens `bag`), as a plan.
fn plan_use(ctx: &Ctx, rng: &mut Rng, c: &CardFacts, kind: UseKind, bag: Option<&Vec<String>>) -> Result<UsePlan, ComboError> {
    let cast = |rng: &mut Rng, kind: UseKind, how: &str| -> Result<UsePlan, ComboError> {
        if c.cost > MAX_INK {
            return failed(format!("the card costs more than {MAX_INK}"));
        }
        let t = vanilla_near(ctx, rng, c.cost, &[c.id]).ok_or_else(|| fail("no vanilla character to cast instead"))?;
        Ok(UsePlan { kind, card: c.id, helper: None, ink: c.cost, alt: Alt::Cast(t), defender: None, how: how.into() })
    };
    match kind {
        UseKind::Cast => cast(rng, UseKind::Cast, "cast"),
        UseKind::Static => cast(rng, UseKind::Static, "cast (its static ability then applies)"),
        UseKind::Shift => {
            let names = c.header_values("shift_name");
            let (Some(k), [name]) = (c.keyword_value("Shift"), names.as_slice()) else {
                return cast(rng, UseKind::Cast, "cast (it has no Shift)");
            };
            let mut bases: Vec<&CardFacts> = ctx
                .cat
                .cards
                .iter()
                .filter(|b| {
                    b.is_character() && b.id != c.id && !b.has_keyword("Shift") && b.cost < c.cost && b.header_values("name").contains(name) && ctx.allowed(b.id)
                })
                .collect();
            if bases.iter().any(|b| b.is_plain()) {
                bases.retain(|b| b.is_plain());
            }
            let ids: Vec<u16> = bases.iter().map(|b| b.id).collect();
            let k = u8::try_from(k).unwrap_or(u8::MAX);
            match pick(rng, &ids) {
                Some(base) if (1..=MAX_INK).contains(&k) => {
                    let t = vanilla_near(ctx, rng, k, &[c.id, base]).ok_or_else(|| fail("no vanilla character to cast instead"))?;
                    Ok(UsePlan { kind: UseKind::Shift, card: c.id, helper: Some(base), ink: k, alt: Alt::Cast(t), defender: None,
                                 how: format!("shift onto {}", ctx.name(base)) })
                }
                _ => cast(rng, UseKind::Cast, "cast (no base for its Shift)"),
            }
        }
        UseKind::Sing => {
            if !is_song(c) {
                return cast(rng, UseKind::Cast, "cast (not a song)");
            }
            let singers: Vec<u16> = ctx
                .vanilla
                .iter()
                .copied()
                .filter(|&s| {
                    let f = ctx.card(s);
                    f.cost >= c.cost && f.lore >= 1 && f.willpower >= 2
                })
                .collect();
            let s = pick(rng, &singers).ok_or_else(|| fail("no vanilla character can sing the song"))?;
            Ok(UsePlan { kind: UseKind::Sing, card: c.id, helper: Some(s), ink: 0, alt: Alt::QuestHelper, defender: None, how: format!("sing with {}", ctx.name(s)) })
        }
        UseKind::Activate => {
            let bag = bag.filter(|b| has_tok(b, "trigger=activate")).or_else(|| c.abilities.iter().find(|a| has_tok(a, "trigger=activate")));
            let Some(bag) = bag else { return failed("the card has no activated ability") };
            let (mut exert, mut ink) = (false, 0u8);
            for t in bag.iter().filter(|t| t.starts_with("cost.")) {
                let (k, v) = t.split_once('=').unwrap_or((t.as_str(), ""));
                match k {
                    "cost.exert" => exert |= v == "true",
                    "cost.ink" => ink = v.parse().unwrap_or(u8::MAX),
                    other => {
                        let kind = other.trim_start_matches("cost.").split('.').next().unwrap_or_default();
                        return unsupported(format!("activate: a cost of kind {kind}"));
                    }
                }
            }
            if ink > MAX_INK {
                return failed(format!("the activation costs more than {MAX_INK}"));
            }
            let alt = if exert && c.is_character() {
                Alt::QuestActor
            } else if ink > 0 {
                Alt::Cast(vanilla_near(ctx, rng, ink, &[c.id]).ok_or_else(|| fail("no vanilla character to cast instead"))?)
            } else {
                Alt::Pass
            };
            Ok(UsePlan { kind: UseKind::Activate, card: c.id, helper: None, ink, alt, defender: None, how: "activate its ability".into() })
        }
        UseKind::Boost => {
            let n = c.keyword_value("Boost").and_then(|v| u8::try_from(v).ok()).ok_or_else(|| fail("the card has no Boost"))?;
            if n > MAX_INK {
                return failed(format!("the Boost costs more than {MAX_INK}"));
            }
            let alt = if n > 0 { Alt::Cast(vanilla_near(ctx, rng, n, &[c.id]).ok_or_else(|| fail("no vanilla character to cast instead"))?) } else { Alt::Pass };
            Ok(UsePlan { kind: UseKind::Boost, card: c.id, helper: None, ink: n, alt, defender: None, how: format!("boost {n}") })
        }
        UseKind::Quest => {
            if !c.is_character() || c.has_keyword("Reckless") {
                return failed("the card can't quest");
            }
            Ok(UsePlan { kind: UseKind::Quest, card: c.id, helper: None, ink: 0, alt: Alt::Pass, defender: None, how: "quest".into() })
        }
        UseKind::Challenge => {
            if !c.is_character() || c.strength < 1 {
                return failed("the card can't challenge");
            }
            let ds: Vec<u16> = ctx
                .low
                .iter()
                .copied()
                .filter(|&d| {
                    let f = ctx.card(d);
                    f.willpower <= c.strength && f.strength < c.willpower && f.lore >= 1
                })
                .collect();
            let d = pick(rng, &ds).ok_or_else(|| fail("no defender the card banishes and survives"))?;
            Ok(UsePlan { kind: UseKind::Challenge, card: c.id, helper: None, ink: 0, alt: Alt::QuestActor, defender: Some(d),
                         how: format!("challenge {}", ctx.name(d)) })
        }
    }
}

/// Where a plan's cards went (indexes into the seats' `board`).
#[derive(Clone, Copy, Debug, Default)]
struct Placed {
    actor: Option<usize>,
    helper: Option<usize>,
    defender: Option<usize>,
}

/// The slots of a plan's permanents in a built position.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
struct Slots {
    actor: Option<u8>,
    helper: Option<u8>,
    defender: Option<u8>,
}

impl Placed {
    fn slots(&self, b: &Built) -> Slots {
        Slots {
            actor: self.actor.map(|i| b.slots[ME as usize][i]),
            helper: self.helper.map(|i| b.slots[ME as usize][i]),
            defender: self.defender.map(|i| b.slots[OPP as usize][i]),
        }
    }
}

/// Puts a plan's cards where its use needs them: `card` (the plan's card or a stand-in for it) in the mover's hand, or
/// in play (ready; played this turn when `drying`); the helper in play (ready; played this turn when `helper_drying`);
/// the alternative's card in hand (`with_alt`); the defender exerted in the opponent's play.
fn place(s: &mut Spec, p: &UsePlan, card: u16, drying: bool, helper_drying: bool, with_alt: bool) -> Placed {
    let mut at = Placed::default();
    if p.kind.in_play() {
        at.actor = Some(push(&mut s.seats[0].board, PermSpec { card, drying, ..PermSpec::default() }));
    } else {
        s.seats[0].hand.push(card);
    }
    if let Some(h) = p.helper {
        at.helper = Some(push(&mut s.seats[0].board, PermSpec { card: h, drying: helper_drying, ..PermSpec::default() }));
    }
    if with_alt {
        if let Alt::Cast(t) = p.alt {
            s.seats[0].hand.push(t);
        }
    }
    if let Some(d) = p.defender {
        at.defender = Some(push(&mut s.seats[1].board, PermSpec::exerted(d)));
    }
    at
}

/// The use's moves (X) legal at `g`.
fn use_moves(g: &Game, p: &UsePlan, s: Slots) -> Vec<Move> {
    let ok = legal(g);
    match p.kind {
        UseKind::Cast | UseKind::Static => cast_move(g, p.card).into_iter().collect(),
        UseKind::Shift => s.helper.and_then(|b| shift_move(g, p.card, b)).into_iter().collect(),
        UseKind::Sing => {
            let h = hand_index(g, g.to_move(), p.card);
            ok.iter().copied().filter(|m| matches!(m, Move::Play { hand, how: How::Sing { a, .. } } if Some(*hand) == h && Some(*a) == s.helper)).collect()
        }
        UseKind::Activate => ok.iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if Some(*slot) == s.actor)).collect(),
        UseKind::Boost => s.actor.map(Move::Boost).filter(|m| ok.contains(m)).into_iter().collect(),
        UseKind::Quest => s.actor.map(Move::Quest).filter(|m| ok.contains(m)).into_iter().collect(),
        UseKind::Challenge => match (s.actor, s.defender) {
            (Some(a), Some(d)) => Some(Move::Challenge { attacker: a, defender: d }).filter(|m| ok.contains(m)).into_iter().collect(),
            _ => Vec::new(),
        },
    }
}

/// The alternative's moves (Y) legal at `g`.
fn alt_moves(g: &Game, p: &UsePlan, s: Slots) -> Vec<Move> {
    let m = match p.alt {
        Alt::Cast(t) => cast_move(g, t),
        Alt::QuestActor => s.actor.map(Move::Quest),
        Alt::QuestHelper => s.helper.map(Move::Quest),
        Alt::Pass => Some(Move::EndTurn),
    };
    let ok = legal(g);
    m.filter(|m| ok.contains(m)).into_iter().collect()
}

/// X and Y: the same moves, legal on both sides, sharing none.
fn both(ga: &Game, gb: &Game, x: impl Fn(&Game) -> Vec<Move>, y: impl Fn(&Game) -> Vec<Move>) -> Result<(Vec<Move>, Vec<Move>), ComboError> {
    let (xa, xb, ya, yb) = (x(ga), x(gb), y(ga), y(gb));
    for (v, what) in [(&xa, "X is not legal on side A"), (&xb, "X is not legal on side B"), (&ya, "Y is not legal on side A"), (&yb, "Y is not legal on side B")] {
        if v.is_empty() {
            return failed(what);
        }
    }
    if xa != xb {
        return failed("X differs between the sides");
    }
    if ya != yb {
        return failed("Y differs between the sides");
    }
    if xa.iter().any(|m| ya.contains(m)) {
        return failed("X and Y share a move");
    }
    Ok((xa, ya))
}

// ------------------------------------------------------------------ properties and their targets
/// Public counters (`counters`) and, per side, the sums of the characters' strength, willpower and lore and how many
/// keywords they have, and the mover's play permissions: entries 0 to 19 the counters, 20 to 22 the mover's strength,
/// willpower and lore, 23 to 25 the opponent's, 26 and 27 the keyword counts, 28 the permissions.
fn state(g: &Game, me: u8) -> Vec<i32> {
    let mut v = counters(g, me);
    let mut sums = [0i32; 8];
    for s in 0..MAX_SLOTS as u8 {
        let Some(owner) = g.slot_owner(s) else { continue };
        if g.db.cards[g.encode_perm(s).0 as usize].ctype != CType::Character {
            continue;
        }
        let side = usize::from(owner != me);
        let (st, wp, lo, kw, ..) = g.encode_character(s);
        sums[3 * side] += i32::from(st);
        sums[3 * side + 1] += i32::from(wp);
        sums[3 * side + 2] += i32::from(lo);
        sums[6 + side] += kw.count_ones() as i32;
    }
    v.extend(sums);
    // permissions to play cards from another zone this turn (a play-from-discard effect changes nothing else yet)
    v.push(g.scenario_play_permissions(me).len() as i32);
    v
}

/// What each move of `set` changes in `state` (after the move, settled with the preference: `after_on`).
fn effects(g: &Game, set: &[Move], prefer: &Prefer) -> Vec<Vec<i32>> {
    let me = g.to_move();
    let before = state(g, me);
    set.iter()
        .map(|&m| {
            let a = after_on(g, m, prefer);
            state(&a, me).iter().zip(&before).map(|(x, y)| x - y).collect()
        })
        .collect()
}

fn stat_of(name: &str) -> Option<(Stat, usize)> {
    match norm(name).as_str() {
        "strength" => Some((Stat::Strength, 0)),
        "willpower" => Some((Stat::Willpower, 1)),
        "lore" => Some((Stat::Lore, 2)),
        _ => None,
    }
}

/// The `state` entry counting the property on `seat`'s side, and whether writing it (as `acc` writes it) raises it.
fn prop_entry(prop: Prop, seat: u8, acc: &Access) -> Option<(usize, bool)> {
    let side = usize::from(seat != ME);
    Some(match prop {
        Prop::Damaged => (15 + side, true),
        Prop::Exerted => (13 + side, true),
        Prop::Ready => (13 + side, false),
        Prop::Discard => (6 + side, true),
        Prop::Under => (19, true),
        Prop::Board => (11 + side, true),
        Prop::Hand => (2 + side, true),
        Prop::Keyword => (26 + side, true),
        Prop::Stat => (20 + 3 * side + stat_of(if acc.stat.is_empty() { "strength" } else { &acc.stat })?.1, acc.sign >= 0),
    })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Worth {
    High,
    Low,
}

/// How many cards (targets, history rows) a read needs, and how much of the property each carries: a count's threshold
/// (the record's cmp ge or gt with its value, else a condition's threshold in the ability's tokens), else two for a
/// read of every matching card or of a count, else one. For a read of one card's own damage or pile (quant self,
/// chosen, ref) the threshold is the amount on that card. A stat's bound is not a count (`stat_bound`).
fn needed(fact: &Fact, acc: &Access, bag: Option<&Vec<String>>) -> Result<(usize, u8), ComboError> {
    let q = norm(&acc.quant);
    let mut n: usize = if matches!(q.as_str(), "every" | "each" | "all" | "batch" | "count" | "up_to") { 2 } else { 1 };
    let mut amount = 1u8;
    if *fact == Fact::State(Prop::Stat) {
        return Ok((n, amount));
    }
    let threshold = match (acc.cmp.as_str(), acc.value) {
        ("ge" | "at_least", Some(v)) => Some(v),
        ("gt" | "more", Some(v)) => Some(v + 1),
        _ => bag.and_then(|b| {
            let r = tok(b, "condition.right").and_then(|v| v.parse::<i64>().ok())?;
            match tok(b, "condition.comparison") {
                Some("ge") => Some(r),
                Some("gt") => Some(r + 1),
                _ => None,
            }
        }),
    };
    if let Some(t) = threshold {
        if matches!(fact, Fact::State(Prop::Damaged | Prop::Under)) && matches!(q.as_str(), "self" | "chosen" | "ref") {
            if !(1..=6).contains(&t) {
                return failed(format!("a threshold of {t} on one card"));
            }
            amount = t as u8;
        } else {
            let cap = match fact {
                Fact::State(p) if p.on_board() => 4,
                _ => 12,
            };
            if !(1..=cap).contains(&t) {
                return failed(format!("a count threshold of {t} (at most {cap} here)"));
            }
            n = t as usize;
        }
    }
    Ok((n, amount))
}

/// The most damage an ability deals (`...damage....amount=N`), if it deals any.
fn damage_of(bag: Option<&Vec<String>>) -> Option<i8> {
    bag?.iter()
        .filter_map(|t| {
            let (k, v) = t.split_once('=')?;
            (k.contains("damage") && k.ends_with(".amount")).then(|| v.parse::<i8>().ok()).flatten()
        })
        .filter(|n| (1..=10).contains(n))
        .max()
}

/// A stat read's bound: (stat, [cmp, value]) from a stat bound in its filter, else its own stat, cmp and value.
fn stat_bound(acc: &Access) -> Option<(String, Value)> {
    if let Some(o) = acc.filter.as_object() {
        for k in ["strength", "willpower", "lore"] {
            if let Some(v) = o.get(k).filter(|v| v.is_array()) {
                return Some((k.to_string(), v.clone()));
            }
        }
    }
    match (acc.stat.is_empty(), acc.cmp.is_empty(), acc.value) {
        (false, false, Some(v)) => Some((acc.stat.clone(), json!([acc.cmp, v]))),
        _ => None,
    }
}

/// The stat change that gives `c` the fact: just past the read's bound, else +2 to the read's stat (strength by default).
fn buff_for(c: &CardFacts, acc: &Access) -> Option<(Stat, i8)> {
    match stat_bound(acc) {
        Some((s, b)) => {
            let (stat, i) = stat_of(&s)?;
            let base = [i64::from(c.strength), i64::from(c.willpower), i64::from(c.lore)][i];
            let v = b.get(1)?.as_i64()?;
            let want = match b.get(0)?.as_str()? {
                "ge" | "at_least" | "le" | "at_most" | "eq" => v,
                "gt" | "more" => v + 1,
                "lt" | "less" => v - 1,
                _ => return None,
            };
            let d = want - base;
            (d != 0 && (-20..=20).contains(&d)).then_some((stat, d as i8))
        }
        None => Some((stat_of(if acc.stat.is_empty() { "strength" } else { &acc.stat })?.0, 2)),
    }
}

fn grant_of(k: &str) -> Option<KwGrant> {
    Some(match norm(k).as_str() {
        "rush" => KwGrant::Rush,
        "evasive" => KwGrant::Evasive,
        "ward" => KwGrant::Ward,
        "bodyguard" => KwGrant::Bodyguard,
        "support" => KwGrant::Support,
        "reckless" => KwGrant::Reckless,
        "alert" => KwGrant::Alert,
        "adventurous" => KwGrant::Adventurous,
        "challenger" => KwGrant::Challenger(2),
        "resist" => KwGrant::Resist(1),
        "singer" => KwGrant::Singer(5),
        _ => return None,
    })
}

/// The keyword a keyword read is about (its record's keyword, else its filter's).
fn keyword_of(acc: &Access) -> String {
    if !acc.keyword.is_empty() {
        acc.keyword.clone()
    } else {
        acc.filter.get("keyword").and_then(scalar).unwrap_or_default()
    }
}

/// The read's filter less what the fact itself gives (the state, a keyword, a stat bound): the targets must pass the
/// rest, and must not already carry the fact (`fact_free`).
fn own_filter(fact: &Fact, acc: &Access) -> Value {
    let mut f = acc.filter.clone();
    if let Some(o) = f.as_object_mut() {
        o.remove("state");
        if *fact == Fact::State(Prop::Keyword) {
            o.remove("keyword");
            o.remove("keywords");
        }
        if *fact == Fact::State(Prop::Stat) {
            for k in ["strength", "willpower", "lore", "minimum_stat"] {
                o.remove(k);
            }
        }
    }
    f
}

/// The card doesn't carry the fact before it is given (its printed keyword, its printed stat past the bound).
fn fact_free(c: &CardFacts, fact: &Fact, acc: &Access) -> bool {
    match fact {
        Fact::State(Prop::Keyword) => !c.has_keyword(&keyword_of(acc)),
        Fact::State(Prop::Stat) => match stat_bound(acc) {
            Some((s, b)) => stat_of(&s).is_some_and(|(_, i)| !compare(&b, [i64::from(c.strength), i64::from(c.willpower), i64::from(c.lore)][i])),
            None => true,
        },
        _ => true,
    }
}

/// Permanents of the type (characters, items, locations; any for `card`) passing `filter`, allowed, costing 8 or less:
/// vanilla ones if any (no ability or keyword to interfere), else plain ones, else any.
fn board_cards(ctx: &Ctx, ctype: &str, filter: &Value) -> Vec<u16> {
    let t = norm(ctype);
    let typed = |c: &CardFacts| {
        matches!(c.ctype, CType::Character | CType::Item | CType::Location)
            && (t.is_empty() || t.split('|').any(|x| matches!(x, "card" | "cards" | "any") || type_is(c, x)))
    };
    let tiers: [&dyn Fn(&CardFacts) -> bool; 3] = [&|c| c.is_vanilla(), &|c| c.is_plain(), &|_| true];
    for tier in tiers {
        let v: Vec<u16> = ctx.cat.cards.iter().filter(|c| typed(c) && c.cost <= 8 && ctx.allowed(c.id) && passes(c, filter) && tier(c)).map(|c| c.id).collect();
        if !v.is_empty() {
            return v;
        }
    }
    Vec::new()
}

/// Cards of the read's type passing its filter, allowed, for a discard, a hand or a history row: vanilla characters for
/// characters (or no type) when any pass, else the Core cards of the type.
fn zone_cards(ctx: &Ctx, ctype: &str, filter: &Value) -> Result<Vec<u16>, ComboError> {
    let t = norm(ctype);
    let mut v: Vec<u16> = Vec::new();
    for x in t.split('|') {
        let of = |f: &dyn Fn(&CardFacts) -> bool| -> Vec<u16> { ctx.cat.cards.iter().filter(|c| f(c) && ctx.allowed(c.id) && passes(c, filter)).map(|c| c.id).collect() };
        v.extend(match x {
            "" | "character" | "characters" | "card" | "cards" | "any" => {
                let plain: Vec<u16> = ctx.vanilla.iter().copied().filter(|&c| passes(ctx.card(c), filter)).collect();
                if plain.is_empty() {
                    of(&|c: &CardFacts| c.is_character())
                } else {
                    plain
                }
            }
            "action" | "actions" => of(&|c: &CardFacts| c.ctype == CType::Action && !is_song(c)),
            "song" | "songs" => of(&|c: &CardFacts| is_song(c)),
            "item" | "items" => of(&|c: &CardFacts| c.ctype == CType::Item),
            "location" | "locations" => of(&|c: &CardFacts| c.ctype == CType::Location),
            other => return unsupported(format!("cards of type {other}")),
        });
    }
    v.sort_unstable();
    v.dedup();
    Ok(v)
}

/// `n` cards to carry the fact (`place_fact`): permanents (the read's filter less the fact's own keys, not carrying the
/// fact already, with willpower above `survive` for characters) or cards for a zone or a history row. Worthwhile: lore
/// 2 or more for a character (finished by the reader's `finish` damage when there are such), cost 3 or more for
/// another permanent, cost 5 or more off the board; else any with lore. Worthless: cost 2 or less, lore 1 or less,
/// strength 2 or less.
#[allow(clippy::too_many_arguments)]
fn targets(ctx: &Ctx, rng: &mut Rng, fact: &Fact, acc: &Access, n: usize, worth: Worth, survive: i8, finish: Option<i8>) -> Result<Vec<u16>, ComboError> {
    let filter = own_filter(fact, acc);
    let on_board = matches!(fact, Fact::State(p) if p.on_board());
    let from: Vec<u16> = if on_board {
        let open = filter.as_object().is_none_or(|o| o.is_empty()) && matches!(norm(&acc.ctype).as_str(), "" | "character" | "characters" | "card" | "cards");
        let v = if open { ctx.low.clone() } else { board_cards(ctx, &acc.ctype, &filter) };
        v.into_iter()
            .filter(|&c| {
                let f = ctx.card(c);
                (f.ctype != CType::Character || f.willpower > survive) && fact_free(f, fact, acc)
            })
            .collect()
    } else {
        zone_cards(ctx, &acc.ctype, &filter)?
    };
    let character = |c: u16| ctx.card(c).ctype == CType::Character;
    let chosen: Vec<u16> = match worth {
        Worth::High => {
            let rich: Vec<u16> = from
                .iter()
                .copied()
                .filter(|&c| {
                    let f = ctx.card(c);
                    if !on_board {
                        f.cost >= 5
                    } else if character(c) {
                        f.lore >= 2
                    } else {
                        f.cost >= 3
                    }
                })
                .collect();
            let fin: Vec<u16> = match finish {
                Some(d) if on_board => rich.iter().copied().filter(|&c| character(c) && ctx.card(c).willpower <= d + 1).collect(),
                _ => Vec::new(),
            };
            if !fin.is_empty() {
                fin
            } else if !rich.is_empty() {
                rich
            } else {
                from.iter().copied().filter(|&c| !on_board || !character(c) || ctx.card(c).lore >= 1).collect()
            }
        }
        Worth::Low => from
            .iter()
            .copied()
            .filter(|&c| {
                let f = ctx.card(c);
                f.cost <= 2 && f.lore <= 1 && f.strength <= 2
            })
            .collect(),
    };
    if chosen.is_empty() {
        return failed("no card to carry the property");
    }
    Ok((0..n).map(|_| chosen[rng.gen_index(chosen.len())]).collect())
}

/// `n` vanilla characters for a hand: ones the mover can't play with `ready` ink when there are such.
fn hand_cards(ctx: &Ctx, rng: &mut Rng, n: usize, ready: u8) -> Result<Vec<u16>, ComboError> {
    let dear: Vec<u16> = ctx.vanilla.iter().copied().filter(|&c| ctx.card(c).cost > ready).collect();
    let from = if dear.is_empty() { &ctx.vanilla } else { &dear };
    if from.is_empty() {
        return failed("no card for the hand");
    }
    Ok((0..n).map(|_| from[rng.gen_index(from.len())]).collect())
}

/// The cards carrying the fact: `targets`, or for a hand `hand_cards`.
#[allow(clippy::too_many_arguments)]
fn fact_cards(ctx: &Ctx, rng: &mut Rng, fact: &Fact, acc: &Access, n: usize, worth: Worth, amount: u8, finish: Option<i8>, ready: u8)
              -> Result<Vec<u16>, ComboError> {
    match fact {
        Fact::State(Prop::Hand) => hand_cards(ctx, rng, n, ready),
        _ => targets(ctx, rng, fact, acc, n, worth, amount as i8, finish),
    }
}

/// What to do to a built position (`make`): piles under permanents, keyword grants and stat changes (this turn), and
/// this turn's history rows (event, player, permanent, card).
#[derive(Clone, Debug, Default)]
struct Post {
    piles: Vec<(u8, usize, u8)>,
    grants: Vec<(u8, usize, KwGrant)>,
    buffs: Vec<(u8, usize, Stat, i8)>,
    rows: Vec<(String, u8, Option<(u8, usize)>, u16)>,
    /// The permanents carrying the fact (or standing where they would), by seat and board index: a choice the checks
    /// make goes to one of them (`Prefer`).
    placed: Vec<(u8, usize)>,
}

/// Which answers the checks' fixed rule prefers (`settle_on`): a permanent in one of these slots, or one of these cards
/// in a zone.
#[derive(Clone, Debug, Default)]
struct Prefer {
    slots: Vec<u8>,
    cards: Vec<u16>,
}

impl Prefer {
    fn of(b: &Built, post: &Post, cards: &[u16]) -> Prefer {
        Prefer { slots: post.placed.iter().map(|&(s, i)| b.slots[s as usize][i]).collect(), cards: cards.to_vec() }
    }
}

/// `settle`, answering a choice with a preferred permanent or card when the choice offers one (the fact's own targets:
/// a reader choosing a target picks the one carrying the fact, a writer the one it should write on), else as `settle`.
fn settle_on(g: &mut Game, me: u8, prefer: &Prefer, limit: usize) {
    for _ in 0..limit {
        if g.outcome() != Outcome::Ongoing || g.is_settled() {
            return;
        }
        let ms = legal(g);
        if ms.is_empty() {
            return;
        }
        let mut chosen = None;
        if g.to_move() == me && !(prefer.slots.is_empty() && prefer.cards.is_empty()) {
            let targets = g.choice_targets(me, &ms);
            chosen = (0..ms.len()).find(|&i| {
                let t = &targets[i];
                t.state.is_some_and(|st| prefer.slots.contains(&st.slot))
                    || t.pick.is_some_and(|pk| {
                        if pk.slot != 255 {
                            prefer.slots.contains(&pk.slot)
                        } else {
                            pk.card.is_some_and(|c| prefer.cards.contains(&c))
                        }
                    })
            });
        }
        match chosen {
            Some(i) => g.apply(ms[i]),
            None => settle(g, me, 1),
        }
    }
}

/// `after` with `settle_on`.
fn after_on(g: &Game, m: Move, prefer: &Prefer) -> Game {
    let me = g.to_move();
    let mut c = g.clone();
    c.set_know_tracking(false);
    c.apply(m);
    settle_on(&mut c, me, prefer, 60);
    c
}

/// Builds a position (`build`) and applies `post`: `Game::test_put_under`, `test_native_grant`, `test_native_buff` (the
/// mover's, this turn) and `load_history_event`.
fn make(ctx: &Ctx, spec: &Spec, post: &Post) -> Result<Built, ComboError> {
    let mut b = build(&ctx.cat.db, spec).map_err(|e| ComboError::Failed(format!("the engine refused the position: {e}")))?;
    apply_post(&mut b, post)?;
    Ok(b)
}

/// `make` with `build_shared`: a pool may hold copies of a card the hand holds (`dig`).
fn make_shared(ctx: &Ctx, spec: &Spec, post: &Post) -> Result<Built, ComboError> {
    let mut b = build_shared(&ctx.cat.db, spec).map_err(|e| ComboError::Failed(format!("the engine refused the position: {e}")))?;
    apply_post(&mut b, post)?;
    Ok(b)
}

fn apply_post(b: &mut Built, post: &Post) -> Result<(), ComboError> {
    for &(seat, i, n) in &post.piles {
        let slot = b.slots[seat as usize][i];
        b.game.test_put_under(slot, n);
    }
    for &(seat, i, g) in &post.grants {
        let slot = b.slots[seat as usize][i];
        b.game.test_native_grant(ME, slot, g, Dur::ThisTurn);
    }
    for &(seat, i, st, d) in &post.buffs {
        let slot = b.slots[seat as usize][i];
        b.game.test_native_buff(ME, slot, st, d, Dur::ThisTurn);
    }
    for (ev, player, at, card) in &post.rows {
        let slot = at.map(|(seat, i)| b.slots[seat as usize][i]);
        if !b.game.load_history_event(ev, *player, slot, Some(*card)) {
            return failed(format!("the engine keeps no history of {ev}"));
        }
    }
    Ok(())
}

/// The supporting function "setting up a property": puts `cards` on `seat`'s side carrying the fact (`with`) or not: in
/// play with `amount` damage counters, exerted, ready, with a pile of `amount` cards under it, with a keyword granted or
/// a stat changed, or simply in play (board); in the discard; in hand; or this turn's history rows of the event (the
/// cards where the event leaves them on both sides, the rows only `with`). Returns what to do once it is built.
#[allow(clippy::too_many_arguments)]
fn place_fact(ctx: &Ctx, s: &mut Spec, fact: &Fact, acc: &Access, seat: u8, cards: &[u16], with: bool, amount: u8) -> Post {
    let mut post = Post::default();
    let st = &mut s.seats[seat as usize];
    match fact {
        Fact::History(ev) => {
            if to_discard(ev) {
                st.discard.extend(cards);
            }
            if with {
                post.rows.extend(cards.iter().map(|&c| (ev.clone(), seat, None, c)));
            }
        }
        Fact::State(prop) => match prop {
            Prop::Damaged | Prop::Exerted | Prop::Ready => {
                for &c in cards {
                    let p = match prop {
                        Prop::Damaged => PermSpec { card: c, damage: if with { amount } else { 0 }, ..PermSpec::default() },
                        Prop::Exerted => PermSpec { card: c, exerted: with, ..PermSpec::default() },
                        _ => PermSpec { card: c, exerted: !with, ..PermSpec::default() },
                    };
                    post.placed.push((seat, push(&mut st.board, p)));
                }
            }
            Prop::Discard => {
                if with {
                    st.discard.extend(cards);
                }
            }
            Prop::Hand => {
                if with {
                    st.hand.extend(cards);
                }
            }
            Prop::Board => {
                if with {
                    for &c in cards {
                        post.placed.push((seat, push(&mut st.board, PermSpec::ready(c))));
                    }
                }
            }
            Prop::Under => {
                for &c in cards {
                    let i = push(&mut st.board, PermSpec::ready(c));
                    post.placed.push((seat, i));
                    if with {
                        post.piles.push((seat, i, amount));
                    }
                }
            }
            Prop::Keyword => {
                let g = grant_of(&keyword_of(acc));
                for &c in cards {
                    let i = push(&mut st.board, PermSpec::ready(c));
                    post.placed.push((seat, i));
                    if let (true, Some(g)) = (with, g) {
                        post.grants.push((seat, i, g));
                    }
                }
            }
            Prop::Stat => {
                for &c in cards {
                    let i = push(&mut st.board, PermSpec::ready(c));
                    post.placed.push((seat, i));
                    if let (true, Some((stat, d))) = (with, buff_for(ctx.card(c), acc)) {
                        post.buffs.push((seat, i, stat, d));
                    }
                }
            }
        },
    }
    post
}

/// Side `self`: the fact on the reader itself, in play at the mover's board index `i` (with it, or not).
fn place_self(s: &mut Spec, fact: &Fact, acc: &Access, i: usize, with: bool, amount: u8, reader: &CardFacts) -> Result<Post, ComboError> {
    let mut post = Post { placed: vec![(ME, i)], ..Post::default() };
    let p = &mut s.seats[ME as usize].board[i];
    match fact {
        Fact::History(ev) => {
            if with {
                post.rows.push((ev.clone(), ME, Some((ME, i)), reader.id));
            }
        }
        Fact::State(prop) => match prop {
            Prop::Damaged => p.damage = if with { amount } else { 0 },
            Prop::Exerted => p.exerted = with,
            Prop::Ready => p.exerted = !with,
            Prop::Under => {
                if with {
                    post.piles.push((ME, i, amount));
                }
            }
            Prop::Keyword => {
                let g = grant_of(&keyword_of(acc)).ok_or_else(|| ComboError::Unsupported(format!("keyword {}", keyword_of(acc))))?;
                if with {
                    post.grants.push((ME, i, g));
                }
            }
            Prop::Stat => {
                let (st, d) = buff_for(reader, acc).ok_or_else(|| fail("no stat change gives the reader the fact"))?;
                if with {
                    post.buffs.push((ME, i, st, d));
                }
            }
            Prop::Discard | Prop::Hand | Prop::Board => return unsupported(format!("a read of the card itself in {} (side self)", prop.name())),
        },
    }
    Ok(post)
}

/// The facts this generator puts on targets of the read's type: permanents for the properties of permanents (damage
/// on characters or locations, exerted and ready characters or items, keywords and stats on characters), cards for the
/// zones and history; a keyword it can grant.
fn fit_targets(fact: &Fact, acc: &Access) -> Result<(), ComboError> {
    let t = norm(&acc.ctype);
    let any = |ok: &[&str]| t.is_empty() || t.split('|').any(|x| matches!(x, "card" | "cards" | "any" | "character" | "characters") || ok.contains(&x));
    match fact {
        Fact::State(Prop::Damaged) if !any(&["location", "locations"]) => unsupported(format!("targets of type {}", acc.ctype)),
        Fact::State(Prop::Exerted | Prop::Ready) if !any(&["item", "items"]) => unsupported(format!("targets of type {}", acc.ctype)),
        Fact::State(Prop::Keyword | Prop::Stat) if !any(&[]) => unsupported(format!("targets of type {}", acc.ctype)),
        Fact::State(Prop::Keyword) if grant_of(&keyword_of(acc)).is_none() => unsupported(format!("keyword {}", keyword_of(acc))),
        _ => Ok(()),
    }
}

/// The mover's characters that already quested are exerted, and are characters in play: they would carry the fact
/// themselves when it is the mover's exerted, ready or in-play characters, so those positions have none.
fn supports(fact: &Fact, seat: u8) -> bool {
    !(seat == ME && matches!(fact, Fact::State(Prop::Exerted | Prop::Ready | Prop::Board)))
}

/// The opponent's bystanders would carry the fact themselves when it is the opponent's ready or in-play characters, or
/// may pass a stat's bound, so those positions have none.
fn bystanders(fact: &Fact, seat: u8) -> bool {
    !(seat == OPP && matches!(fact, Fact::State(Prop::Ready | Prop::Board | Prop::Stat)))
}

fn is_self(c: &Combination) -> bool {
    side_word(&c.side) == "self"
}

/// The ability's other reads met on both sides (the spec is cloned for the other side afterwards): the cards in play, in
/// a discard or in a hand, or the damaged or exerted characters, it needs besides the combination's fact (a character
/// named Anna in play, an action in the discard to play), so that only the fact differs. Reads of the fact's own
/// property, of the card itself, of events and of history, and flagged ones, are left alone.
fn co_reads(ctx: &Ctx, rng: &mut Rng, s: &mut Spec, mech: &AbilityMech, matched: &Access, fact: &Fact) {
    for o in &mech.reads {
        if o == matched || !o.flags.is_empty() || matches!(norm(&o.quant).as_str(), "event" | "history") || side_word(&o.side) == "self" {
            continue;
        }
        let Ok(p) = Prop::parse(&o.prop) else { continue };
        if *fact == Fact::State(p) || !matches!(p, Prop::Board | Prop::Discard | Prop::Hand | Prop::Damaged | Prop::Exerted) {
            continue;
        }
        let f = Fact::State(p);
        let seat = target_seat(&o.side, &o.verb);
        let Ok((n, amount)) = needed(&f, o, None) else { continue };
        let Ok(cards) = targets(ctx, rng, &f, o, n, Worth::High, amount as i8, None) else { continue };
        place_fact(ctx, s, &f, o, seat, &cards, true, amount);
    }
}

/// The fact a combination's reader reads: this turn's history (a history read: its event) or a state.
fn fact_of(c: &Combination, r: &Access) -> Result<Fact, ComboError> {
    let key_quant = c.reader.fields.get("quant").map(|q| norm(q)).unwrap_or_default();
    if norm(&r.quant) == "history" || key_quant == "history" {
        let ev = if r.event.is_empty() { default_event(&c.prop).map(str::to_string) } else { Some(norm(&r.event)) };
        return match ev {
            Some(e) => Ok(Fact::History(e)),
            None => unsupported(format!("a history read of property {} without an event", norm(&c.prop))),
        };
    }
    Ok(Fact::State(Prop::parse(&c.prop)?))
}

fn fact_words(fact: &Fact) -> String {
    match fact {
        Fact::State(p) => format!("'{}'", p.name()),
        Fact::History(e) => format!("this turn's '{e}' history"),
    }
}

// ------------------------------------------------------------------ the roles of a combination
/// A combination's card in one role, resolved against the rules data and mechanisms.json.
struct Role<'c> {
    facts: &'c CardFacts,
    /// The ability's whole record (its other reads are met on both sides: `co_reads`).
    mech: &'c AbilityMech,
    access: Access,
    bag: Option<&'c Vec<String>>,
    use_kind: UseKind,
}

/// The ability of `pick` that writes (or reads) the combination's property on a side meeting its side: among the ones
/// the file names (else any), the one agreeing with most of the mechanism key's fields (verb, quant, via, type). A read
/// flagged negated, only, ubiquitous or printed is never taken (the split links no writer to one).
fn find_ability<'m>(mechs: &'m Mechanisms, pick: &CardPick, c: &Combination, write: bool) -> Option<(&'m AbilityMech, Access)> {
    let prop = norm(&c.prop);
    let mk = if write { &c.writer } else { &c.reader };
    let mut best: Option<(usize, &AbilityMech, Access)> = None;
    for m in mechs.of_card(&pick.card) {
        if !pick.refs.is_empty() && !m.ref_name().is_some_and(|r| pick.refs.contains(&r)) {
            continue;
        }
        for a in if write { &m.writes } else { &m.reads } {
            if norm(&a.prop) != prop || !sides_meet(&a.side, &c.side) || !a.flags.is_empty() {
                continue;
            }
            let score = ["verb", "quant", "via", "type"].iter().filter(|f| mk.fields.get(**f).is_some_and(|v| norm(v) == norm(a.get(f)))).count();
            if best.as_ref().is_none_or(|b| score > b.0) {
                best = Some((score, m, a.clone()));
            }
        }
    }
    best.map(|(_, m, a)| (m, a))
}

fn role<'c>(ctx: &Ctx<'c>, pick: &CardPick, c: &Combination, write: bool) -> Result<Role<'c>, ComboError> {
    let what = if write { "writer" } else { "reader" };
    let cat: &'c Catalog = ctx.cat;
    let mechs: &'c Mechanisms = ctx.mechs;
    let facts = cat.by_name(&pick.card).ok_or_else(|| ComboError::Failed(format!("the {what} is not an implemented Core card")))?;
    let (mech, access) = find_ability(mechs, pick, c, write)
        .ok_or_else(|| ComboError::Failed(format!("mechanisms.json has no {what} ability of the combination's property and side on the card")))?;
    let mk = if write { &c.writer } else { &c.reader };
    let word = if mech.use_.is_empty() { mk.fields.get("use").cloned().unwrap_or_default() } else { mech.use_.clone() };
    let use_kind = if mech.keyword.as_deref() == Some("Boost") {
        UseKind::Boost
    } else {
        UseKind::parse(&word).map_err(|e| match e {
            ComboError::Unsupported(r) => ComboError::Unsupported(format!("{what} {r}")),
            other => other,
        })?
    };
    // positions set up states and this turn's history; an event is neither
    if !write && norm(&access.quant) == "event" {
        return unsupported("reader reads an event (quant event), not a state or this turn's history");
    }
    Ok(Role { facts, mech, access, bag: mech.ability.and_then(|i| facts.abilities.get(i)), use_kind })
}

/// What a kind built: the two positions, X and Y, and the scenario's words.
struct Made {
    a: Built,
    b: Built,
    x: Vec<Move>,
    y: Vec<Move>,
    cards: Vec<(String, String)>,
    fact: String,
    expect: String,
    writer_use: String,
    reader_use: String,
    /// How the reference sees hidden cards: the oracle, but the knowledge re-deal for `dig` (its fact is where a hidden
    /// card is).
    sight: RefSight,
}

fn names_of(ctx: &Ctx, ids: &[u16]) -> String {
    ids.iter().map(|&i| ctx.name(i)).collect::<Vec<_>>().join(", ")
}

fn whose(seat: u8) -> &'static str {
    if seat == ME {
        "mover's"
    } else {
        "opponent's"
    }
}

/// The plan's cards by role, for `Scenario::cards`.
fn plan_cards(ctx: &Ctx, p: &UsePlan, role: &str) -> Vec<(String, String)> {
    let mut v = vec![(role.to_string(), ctx.name(p.card))];
    if let Some(h) = p.helper {
        v.push((if p.kind == UseKind::Sing { format!("{role}_singer") } else { format!("{role}_base") }, ctx.name(h)));
    }
    if let Some(d) = p.defender {
        v.push((format!("{role}_defender"), ctx.name(d)));
    }
    if let Alt::Cast(t) = p.alt {
        v.push((format!("{role}_alternative"), ctx.name(t)));
    }
    v
}

/// Who carries the fact, in words.
fn holder(ctx: &Ctx, selfish: bool, r: &Role, seat: u8, cards: &[u16]) -> String {
    if selfish {
        format!("{} itself", r.facts.label)
    } else {
        format!("the {} {}", whose(seat), names_of(ctx, cards))
    }
}

// ------------------------------------------------------------------ the kinds
/// Side `self` needs the reader in play (a use from hand puts it there fresh), able to carry the fact.
fn self_ready(fact: &Fact, plan: &UsePlan, r: &Role, amount: u8) -> Result<(), ComboError> {
    if !plan.kind.in_play() {
        return unsupported("the reader reads its own state (side self) and is played from hand");
    }
    if *fact == Fact::State(Prop::Damaged) && r.facts.willpower <= amount as i8 {
        return failed("the reader can't survive its damage counters");
    }
    Ok(())
}

/// The reader's side of help and lethal (`reader_pair`): its use and where it went, A and B with their post-build
/// actions, the cards carrying the fact, their side, and the amount on each.
struct ReaderPair {
    plan: UsePlan,
    at: Placed,
    a: Spec,
    b: Spec,
    pa: Post,
    pb: Post,
    tg: Vec<u16>,
    seat: u8,
    amount: u8,
}

/// The reader's side of help and lethal: its use, the fact on its targets (or on itself) in A, and in B too (`both`)
/// or not.
fn reader_pair(ctx: &Ctx, rng: &mut Rng, c: &Combination, r: &Role, fact: &Fact, both: bool) -> Result<ReaderPair, ComboError> {
    let seat = target_seat(&c.side, &r.access.verb);
    let plan = plan_use(ctx, rng, r.facts, r.use_kind, r.bag)?;
    let selfish = is_self(c);
    let (n, amount) = needed(fact, &r.access, r.bag)?;
    if selfish {
        self_ready(fact, &plan, r, amount)?;
    } else {
        fit_targets(fact, &r.access)?;
    }
    let tg = if selfish { Vec::new() } else { fact_cards(ctx, rng, fact, &r.access, n, Worth::High, amount, damage_of(r.bag), plan.ready(ctx))? };
    let mut a = arena(ctx, rng, supports(fact, seat), bystanders(fact, seat));
    let at = place(&mut a, &plan, plan.card, false, false, true);
    set_ink(ctx, rng, &mut a, plan.ready(ctx), 0);
    co_reads(ctx, rng, &mut a, r.mech, &r.access, fact);
    let mut b = a.clone();
    let (pa, pb) = match (selfish, at.actor) {
        (true, Some(i)) => (place_self(&mut a, fact, &r.access, i, true, amount, r.facts)?, place_self(&mut b, fact, &r.access, i, both, amount, r.facts)?),
        (true, None) => return failed("the reader is not in play"),
        (false, _) => (place_fact(ctx, &mut a, fact, &r.access, seat, &tg, true, amount), place_fact(ctx, &mut b, fact, &r.access, seat, &tg, both, amount)),
    };
    Ok(ReaderPair { plan, at, a, b, pa, pb, tg, seat, amount })
}

fn help(ctx: &Ctx, rng: &mut Rng, c: &Combination, r: &Role, fact: &Fact) -> Result<Made, ComboError> {
    let ReaderPair { plan, at, mut a, mut b, pa, pb, tg, seat, .. } = reader_pair(ctx, rng, c, r, fact, false)?;
    fix_pools(ctx, rng, &mut [&mut a, &mut b]);
    let (ga, gb) = (make(ctx, &a, &pa)?, make(ctx, &b, &pb)?);
    let s = at.slots(&ga);
    if at.slots(&gb) != s {
        return failed("the slots differ");
    }
    let (x, y) = both(&ga.game, &gb.game, |g| use_moves(g, &plan, s), |g| alt_moves(g, &plan, s))?;
    if effects(&ga.game, &x, &Prefer::of(&ga, &pa, &tg)) == effects(&gb.game, &x, &Prefer::of(&gb, &pb, &tg)) {
        return failed("the property doesn't change what the reader does here");
    }
    let mut cards = plan_cards(ctx, &plan, "reader");
    cards.extend(tg.iter().map(|&t| ("target".to_string(), ctx.name(t))));
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards,
        fact: format!(
            "{} {} {} in A, not in B ({} reads it: {} {} via {})",
            holder(ctx, is_self(c), r, seat, &tg),
            if tg.len() > 1 { "carry" } else { "carries" },
            fact_words(fact),
            r.facts.label,
            r.access.verb,
            r.access.quant,
            r.access.via
        ),
        expect: format!("using {} ({}: X) over {} (Y) is preferred more in A", r.facts.label, plan.how, plan.alt_words(ctx)),
        writer_use: String::new(),
        reader_use: plan.how.clone(),
        sight: RefSight::Oracle,
    })
}

/// The card in the reader's place on side B: a vanilla character of its cost (in hand) or of the closest stats (in
/// play).
fn stand_in(ctx: &Ctx, rng: &mut Rng, r: &CardFacts, in_play: bool) -> Result<u16, ComboError> {
    if in_play {
        let d = |v: u16| {
            let f = ctx.card(v);
            (i32::from(f.strength) - i32::from(r.strength)).abs() + (i32::from(f.willpower) - i32::from(r.willpower)).abs()
                + 2 * (i32::from(f.lore) - i32::from(r.lore)).abs()
                + (i32::from(f.cost) - i32::from(r.cost)).abs()
        };
        ctx.vanilla.iter().copied().filter(|&v| v != r.id).min_by_key(|&v| (d(v), v)).ok_or_else(|| fail("no vanilla character to stand in for the reader"))
    } else {
        vanilla_near(ctx, rng, r.cost, &[r.id]).ok_or_else(|| fail("no vanilla character to stand in for the reader"))
    }
}

/// The position at the mover's next turn after `m`: `m` played and settled, the mover ends its turn, the opponent ends
/// its own at once (answering any decision with its first move), and the mover inks its costliest hand card other than
/// `keep` (when it may). None when the game ends or the turn doesn't come round.
fn next_turn(g: &Game, m: Move, keep: u16) -> Option<Game> {
    let me = g.to_move();
    let start = g.encode_turn();
    let mut c = after(g, m);
    for _ in 0..80 {
        if c.outcome() != Outcome::Ongoing {
            return None;
        }
        if c.to_move() == me && c.is_settled() && c.encode_turn() >= start + 2 {
            let hand = c.encode_hand(me).to_vec();
            let ok = legal(&c);
            let inkable = (0..hand.len()).filter(|&i| hand[i] != keep && ok.contains(&Move::Ink(i as u8)));
            let pick = inkable.max_by_key(|&i| (c.db.cards[hand[i] as usize].cost, std::cmp::Reverse(i)));
            if let Some(i) = pick {
                c.apply(Move::Ink(i as u8));
            }
            return Some(c);
        }
        let ms = legal(&c);
        let mv = if c.is_settled() && ms.contains(&Move::EndTurn) { Move::EndTurn } else { *ms.first()? };
        c.apply(mv);
        settle(&mut c, me, 20);
    }
    None
}

/// The permanents a writer banishing cards needs (its write's type, passing its filter and the reader's: they end in the
/// discard, or in this turn's history, the reader reads).
fn banish_cards(ctx: &Ctx, rng: &mut Rng, w: &Access, r: &Access, n: usize) -> Result<Vec<u16>, ComboError> {
    let from: Vec<u16> =
        board_cards(ctx, &w.ctype, &r.filter).into_iter().filter(|&c| passes(ctx.card(c), &w.filter) && ctx.card(c).willpower >= 1).collect();
    if from.is_empty() {
        return failed("no permanent for the writer to banish");
    }
    Ok((0..n).map(|_| from[rng.gen_index(from.len())]).collect())
}

fn prepare(ctx: &Ctx, rng: &mut Rng, c: &Combination, w: &Role, r: &Role, fact: &Fact) -> Result<Made, ComboError> {
    setup(ctx, rng, c, w, r, fact, Setup::Prepare)
}

fn disrupt(ctx: &Ctx, rng: &mut Rng, c: &Combination, w: &Role, r: &Role, fact: &Fact) -> Result<Made, ComboError> {
    setup(ctx, rng, c, w, r, fact, Setup::Disrupt)
}

/// `prepare`'s construction and `disrupt`'s, which is the same with the reader held on both sides (module notes).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Setup {
    Prepare,
    Disrupt,
}

/// disrupt's setup piece: the reader in play, its helper, or the mover's character carrying the property.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Piece {
    Reader,
    Helper,
    Carrier,
}

/// Small vanilla characters for the opponent's bystanders that can't banish a permanent of willpower `wp` in a
/// challenge (strength below it).
fn calm_small(ctx: &Ctx, wp: i8) -> Vec<u16> {
    ctx.low.iter().copied().filter(|&c| ctx.card(c).cost <= 3 && ctx.card(c).willpower >= 2 && ctx.card(c).strength < wp).collect()
}

/// disrupt's opposing characters (both ready, vanilla): one whose strength reaches `wp` (it banishes
/// the setup piece in a challenge) and one whose strength falls short, of the nearest cost and lore (it can't; None when
/// no vanilla character is that weak).
fn disruptors(ctx: &Ctx, rng: &mut Rng, wp: i8) -> Result<(Option<u16>, u16), ComboError> {
    let strong: Vec<u16> = ctx.vanilla.iter().copied().filter(|&c| ctx.card(c).strength >= wp && ctx.card(c).lore >= 1).collect();
    let d = pick(rng, &strong).ok_or_else(|| fail("no opposing character strong enough to banish the setup piece"))?;
    let (dc, dl) = (i32::from(ctx.card(d).cost), i32::from(ctx.card(d).lore));
    let near = |v: u16| (i32::from(ctx.card(v).cost) - dc).abs() + 2 * (i32::from(ctx.card(v).lore) - dl).abs();
    let calm = ctx.low.iter().copied().filter(|&c| ctx.card(c).strength < wp && ctx.card(c).lore >= 1).min_by_key(|&v| (near(v), v));
    Ok((calm, d))
}

/// The position at the opponent's next turn after `m`, in its main phase with no decision pending: `m` played and
/// settled, then the mover ends its turn (any decision on the way answered as `settle` answers it). None when the game
/// ends first or the turn doesn't come.
fn opponent_turn(g: &Game, m: Move) -> Option<Game> {
    let me = g.to_move();
    let start = g.encode_turn();
    let mut c = after(g, m);
    for _ in 0..80 {
        if c.outcome() != Outcome::Ongoing {
            return None;
        }
        if c.to_move() != me && c.is_settled() && c.encode_turn() > start {
            return Some(c);
        }
        let ms = legal(&c);
        let mv = if c.is_settled() && ms.contains(&Move::EndTurn) { Move::EndTurn } else { *ms.first()? };
        c.apply(mv);
        settle(&mut c, me, 20);
    }
    None
}

/// A challenge of the player to move at `g` banishes the mover's permanent `card` in `slot`: after it (settled), the
/// slot is empty or holds another card.
fn challenge_banishes(g: &Game, slot: u8, card: u16) -> bool {
    legal(g).into_iter().filter(|m| matches!(m, Move::Challenge { defender, .. } if *defender == slot)).any(|m| {
        let a = after(g, m);
        !(a.slot_owner(slot) == Some(ME) && a.encode_perm(slot).0 == card)
    })
}

/// disrupt's engine checks (module notes), apart from `setup` so its positions don't weigh on prepare's stack: the setup
/// lasts through an undisturbed opponent turn (the mover's next turn after X still shows more of the property than after
/// Y); a carrier piece is one the writer damages; and on the opponent's turn after X a challenge banishes the piece in B
/// and none does in A.
#[inline(never)]
#[allow(clippy::too_many_arguments)]
fn disrupt_checks(ga: &Built, gb: &Built, pa: &Post, discard: &[u16], x: &[Move], y: &[Move], rp: &UsePlan, seat: u8, w: &Role, fact: &Fact,
                  piece: (Piece, u16), at: usize) -> Result<(), ComboError> {
    if let Fact::State(prop) = fact {
        let (entry, up) = prop_entry(*prop, seat, &w.access).ok_or_else(|| fail("the writer's stat is unknown"))?;
        let (nx, ny) = (next_turn(&ga.game, x[0], rp.card), next_turn(&ga.game, y[0], rp.card));
        let (Some(nx), Some(ny)) = (nx, ny) else { return failed("the mover's next turn doesn't come") };
        let (sx, sy) = (state(&nx, ME)[entry], state(&ny, ME)[entry]);
        if (up && sx <= sy) || (!up && sx >= sy) {
            return failed("the setup doesn't last to the mover's next turn");
        }
    }
    let (kind, pc) = piece;
    let ps = ga.slots[ME as usize][at];
    if gb.slots[ME as usize][at] != ps {
        return failed("the slots differ");
    }
    // a carrier is the setup piece only if the writer damages it
    if kind == Piece::Carrier && after_on(&ga.game, x[0], &Prefer::of(ga, pa, discard)).encode_perm(ps).3 == 0 {
        return failed("the writer doesn't damage the character carrying the property");
    }
    let oa = opponent_turn(&ga.game, x[0]).ok_or_else(|| fail("the opponent's turn doesn't come (side A)"))?;
    let ob = opponent_turn(&gb.game, x[0]).ok_or_else(|| fail("the opponent's turn doesn't come (side B)"))?;
    if challenge_banishes(&oa, ps, pc) {
        return failed("an opposing character can banish the setup piece in A too");
    }
    if !challenge_banishes(&ob, ps, pc) {
        return failed("the opposing character can't challenge and banish the setup piece in B");
    }
    Ok(())
}

fn setup(ctx: &Ctx, rng: &mut Rng, c: &Combination, w: &Role, r: &Role, fact: &Fact, mode: Setup) -> Result<Made, ComboError> {
    let disrupting = mode == Setup::Disrupt;
    let word = if disrupting { "disrupt" } else { "prepare" };
    let timing = Timing::parse(&c.timing)?;
    // disrupt sets the payoff up for next turn whatever the combination's timing: an opponent turn comes between
    let next = timing == Timing::Next || disrupting;
    if is_self(c) {
        return unsupported(format!("{word}: the reader reads its own state (side self)"));
    }
    match fact {
        Fact::History(_) if next => return unsupported(format!("{word}: next turn for a read of this turn's history")),
        Fact::State(Prop::Board) => return unsupported(format!("{word}: property board")),
        _ => {}
    }
    fit_targets(fact, &r.access)?;
    let seat = target_seat(&c.side, &r.access.verb);
    let wp = plan_use(ctx, rng, w.facts, w.use_kind, w.bag)?;
    let rp = plan_use(ctx, rng, r.facts, r.use_kind, r.bag)?;
    // prepare: the vanilla card in the reader's place on side B; disrupt holds the reader on both sides
    let stand = if disrupting { 0 } else { stand_in(ctx, rng, r.facts, rp.kind.in_play())? };
    let (n, _) = needed(fact, &r.access, r.bag)?;
    let verb = norm(&w.access.verb);
    // what the writer acts on: the reader's targets without the fact (they survive its damage, and the reader's finishes
    // them), permanents it banishes into the discard (or this turn's history), cards it makes its player discard
    let wd = damage_of(w.bag).unwrap_or(1);
    let (tg, banish, discard): (Vec<u16>, Vec<u16>, Vec<u16>) = match fact {
        Fact::State(Prop::Damaged | Prop::Exerted | Prop::Ready | Prop::Keyword | Prop::Stat) => {
            (targets(ctx, rng, fact, &r.access, n, Worth::High, wd, damage_of(r.bag).map(|d| d + wd - 1))?, Vec::new(), Vec::new())
        }
        _ if verb == "banish" => (Vec::new(), banish_cards(ctx, rng, &w.access, &r.access, n)?, Vec::new()),
        Fact::State(Prop::Discard) | Fact::History(_) if verb == "discard" => {
            let from = zone_cards(ctx, &r.access.ctype, &r.access.filter)?;
            if from.is_empty() {
                return failed("no card for the writer to discard");
            }
            (Vec::new(), Vec::new(), (0..n).map(|_| from[rng.gen_index(from.len())]).collect())
        }
        _ => (Vec::new(), Vec::new(), Vec::new()),
    };
    // disrupt: the mover's permanent the payoff needs through the opponent's turn (the setup piece): the reader in play,
    // its helper (a Shift base, a singer), or the one character of the mover's the writer damages for the reader
    let piece = match (disrupting, rp.kind.in_play(), rp.helper) {
        (false, _, _) => None,
        (true, true, _) => Some((Piece::Reader, rp.card)),
        (true, false, Some(h)) => Some((Piece::Helper, h)),
        (true, false, None) if seat == ME && *fact == Fact::State(Prop::Damaged) && tg.len() == 1 => Some((Piece::Carrier, tg[0])),
        (true, false, None) => {
            return unsupported("disrupt: the payoff needs no permanent of the mover's through the opponent's turn (the reader is played from \
                                hand with no helper, and no single character of the mover's carries the property)")
        }
    };
    if let Some((_, p)) = piece {
        if ctx.card(p).ctype == CType::Item {
            return unsupported("disrupt: the setup piece is an item, which can't be challenged");
        }
    }
    let ready = if next { wp.ready(ctx) } else { wp.ready(ctx).max(wp.ink + rp.ink) };
    let well = if next { rp.ink.saturating_sub(1) } else { 0 };
    if ready > MAX_INK || well > MAX_INK {
        return failed(format!("the writer and the reader need more than {MAX_INK} ink"));
    }
    let mut a = arena(ctx, rng, supports(fact, seat), bystanders(fact, seat));
    // disrupt: the arena's bystanders can't banish the setup piece (only the fact may let the opponent disrupt)
    let piece_wp = piece.map_or(0, |(_, p)| ctx.card(p).willpower);
    if piece.is_some() {
        let calm = calm_small(ctx, piece_wp);
        let board = std::mem::take(&mut a.seats[OPP as usize].board);
        for mut p in board {
            if ctx.card(p.card).strength >= piece_wp {
                // a weaker one, else none
                match pick(rng, &calm) {
                    Some(c) => p.card = c,
                    None => continue,
                }
            }
            a.seats[OPP as usize].board.push(p);
        }
    }
    let wat = place(&mut a, &wp, wp.card, false, false, true);
    set_ink(ctx, rng, &mut a, ready, well);
    co_reads(ctx, rng, &mut a, w.mech, &w.access, fact);
    co_reads(ctx, rng, &mut a, r.mech, &r.access, fact);
    let mut b = a.clone();
    // the reader for the timing (in hand; in play since this turn for next turn), or its stand-in; disrupt: the reader
    // on both sides, its setup piece exerted and dry (it quested this turn), so it can be challenged on the opponent's
    // turn and is ready again on the mover's next
    let rat = place(&mut a, &rp, rp.card, next, next, false);
    let rbt = place(&mut b, &rp, if disrupting { rp.card } else { stand }, next, next, false);
    let (mut pa, pb) = (place_fact(ctx, &mut a, fact, &r.access, seat, &tg, false, 1), place_fact(ctx, &mut b, fact, &r.access, seat, &tg, false, 1));
    // the piece's board index (the mover's)
    let piece_at = match piece {
        None => None,
        Some((Piece::Reader, _)) => Some(rat.actor.ok_or_else(|| fail("the setup piece is not in play"))?),
        Some((Piece::Helper, _)) => Some(rat.helper.ok_or_else(|| fail("the setup piece is not in play"))?),
        Some((Piece::Carrier, _)) => Some(pa.placed.iter().find(|(st, _)| *st == ME).map(|p| p.1).ok_or_else(|| fail("the setup piece is not in play"))?),
    };
    if let Some(at) = piece_at {
        for s in [&mut a, &mut b] {
            let p = &mut s.seats[ME as usize].board[at];
            (p.exerted, p.drying) = (true, false);
        }
    }
    for s in [&mut a, &mut b] {
        s.seats[seat as usize].hand.extend(&discard);
    }
    for &c in &banish {
        let i = push(&mut a.seats[seat as usize].board, PermSpec::ready(c));
        push(&mut b.seats[seat as usize].board, PermSpec::ready(c));
        pa.placed.push((seat, i));
    }
    // disrupt: the fact, an opposing character able to challenge and banish the setup piece in B, one that can't in A
    let duo = if piece.is_some() {
        let (calm, strong) = disruptors(ctx, rng, piece_wp)?;
        // A's character can't banish the piece (none when no vanilla character is that weak); B's can
        if let Some(c) = calm {
            a.seats[OPP as usize].board.push(PermSpec::ready(c));
        }
        b.seats[OPP as usize].board.push(PermSpec::ready(strong));
        Some((calm, strong))
    } else {
        None
    };
    fix_pools(ctx, rng, &mut [&mut a, &mut b]);
    let (ga, gb) = (make(ctx, &a, &pa)?, make(ctx, &b, &pb)?);
    let ws = wat.slots(&ga);
    if wat.slots(&gb) != ws || rat.slots(&ga) != rbt.slots(&gb) {
        return failed("the slots differ");
    }
    let rs = rat.slots(&ga);
    let (x, y) = both(&ga.game, &gb.game, |g| use_moves(g, &wp, ws), |g| alt_moves(g, &wp, ws))?;
    // the writer writes the fact on the side: more of it after X than after Y
    match fact {
        Fact::State(prop) => {
            let (entry, up) = prop_entry(*prop, seat, &w.access).ok_or_else(|| fail("the writer's stat is unknown"))?;
            let prefer = Prefer::of(&ga, &pa, &discard);
            let (ex, ey) = (effects(&ga.game, &x[..1], &prefer).remove(0), effects(&ga.game, &y[..1], &prefer).remove(0));
            if (up && ex[entry] <= ey[entry]) || (!up && ex[entry] >= ey[entry]) {
                return failed("the writer doesn't write the property here");
            }
        }
        Fact::History(ev) => {
            let prefer = Prefer::of(&ga, &pa, &discard);
            let rows = |m: Move| after_on(&ga.game, m, &prefer).scenario_history_count(ev, seat);
            if rows(x[0]) <= rows(y[0]) {
                return failed("the writer doesn't make the event here");
            }
        }
    }
    // the reader is usable at its timing after the writer, and not before it
    if next {
        if !use_moves(&ga.game, &rp, rs).is_empty() {
            return failed("the reader is usable this turn: next-turn timing needs it out of reach");
        }
        let later = next_turn(&ga.game, x[0], rp.card).ok_or_else(|| fail("the mover's next turn doesn't come"))?;
        if use_moves(&later, &rp, rs).is_empty() {
            return failed("the reader can't be used next turn");
        }
    } else if use_moves(&after(&ga.game, x[0]), &rp, rs).is_empty() {
        return failed("the reader can't be used after the writer this turn");
    }
    if let (Some(p), Some(at)) = (piece, piece_at) {
        disrupt_checks(&ga, &gb, &pa, &discard, &x, &y, &rp, seat, w, fact, p, at)?;
    }
    let mut cards = plan_cards(ctx, &wp, "writer");
    cards.extend(plan_cards(ctx, &rp, "reader").into_iter().filter(|(role, _)| !role.ends_with("_alternative")));
    match duo {
        None => cards.push(("stand_in".into(), ctx.name(stand))),
        Some((calm, strong)) => {
            cards.push(("disruptor".into(), ctx.name(strong)));
            if let Some(c) = calm {
                cards.push(("non_disruptor".into(), ctx.name(c)));
            }
        }
    }
    cards.extend(tg.iter().map(|&t| ("target".to_string(), ctx.name(t))));
    cards.extend(banish.iter().map(|&t| ("writer_target".to_string(), ctx.name(t))));
    cards.extend(discard.iter().map(|&t| ("writer_discard".to_string(), ctx.name(t))));
    let when = if next { "next turn" } else { "this turn, after the writer" };
    let side_words = if seat == ME { "mover's" } else { "opponent's" };
    let (fact_text, expect) = match (duo, piece) {
        (Some((calm, strong)), Some((_, pc))) => (
            format!(
                "the opponent has {} ready in B, able to challenge and banish the mover's {} (exerted: it quested this turn) on its turn, and {} \
                 in A, which can't; the mover holds {} ({} {when}; it reads {}) on both sides and {} writes it on the {side_words} side",
                ctx.name(strong),
                ctx.name(pc),
                calm.map_or("nothing in its place".to_string(), |c| ctx.name(c)),
                r.facts.label,
                rp.how,
                fact_words(fact),
                w.facts.label
            ),
            format!("using {} now ({}: X) over {} (Y) is preferred more in A, where {} survives the opponent's turn", w.facts.label, wp.how,
                    wp.alt_words(ctx), ctx.name(pc)),
        ),
        _ => (
            format!(
                "the mover holds {} ({} {when}; it reads {}) in A, {} in B; {} writes it on the {side_words} side",
                r.facts.label,
                rp.how,
                fact_words(fact),
                ctx.name(stand),
                w.facts.label
            ),
            format!("using {} now ({}: X) over {} (Y) is preferred more in A", w.facts.label, wp.how, wp.alt_words(ctx)),
        ),
    };
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards,
        fact: fact_text,
        expect,
        writer_use: wp.how.clone(),
        reader_use: format!("{} {when}", rp.how),
        sight: RefSight::Oracle,
    })
}

fn waste(ctx: &Ctx, rng: &mut Rng, c: &Combination, r: &Role, fact: &Fact) -> Result<Made, ComboError> {
    match fact {
        Fact::History(_) => return unsupported("waste: a read of this turn's history"),
        Fact::State(p @ (Prop::Under | Prop::Board | Prop::Hand)) => return unsupported(format!("waste: property {} has no worthless kind", p.name())),
        _ => {}
    }
    if is_self(c) {
        return unsupported("waste: the reader reads its own state (side self)");
    }
    fit_targets(fact, &r.access)?;
    let seat = target_seat(&c.side, &r.access.verb);
    let plan = plan_use(ctx, rng, r.facts, r.use_kind, r.bag)?;
    let (n, amount) = needed(fact, &r.access, r.bag)?;
    let good = fact_cards(ctx, rng, fact, &r.access, n, Worth::High, amount, damage_of(r.bag), plan.ready(ctx))?;
    // a count's threshold still has to be met in B
    let m = if norm(&r.access.via) == "condition" || norm(&r.access.quant) == "count" { n } else { 1 };
    let poor = fact_cards(ctx, rng, fact, &r.access, m, Worth::Low, amount, None, plan.ready(ctx))?;
    if good.iter().any(|g| poor.contains(g)) {
        return failed("the worthwhile and worthless targets coincide");
    }
    let mut a = arena(ctx, rng, supports(fact, seat), bystanders(fact, seat));
    let at = place(&mut a, &plan, plan.card, false, false, true);
    set_ink(ctx, rng, &mut a, plan.ready(ctx), 0);
    co_reads(ctx, rng, &mut a, r.mech, &r.access, fact);
    let (mut b, mut z) = (a.clone(), a.clone());
    let pa = place_fact(ctx, &mut a, fact, &r.access, seat, &good, true, amount);
    let pb = place_fact(ctx, &mut b, fact, &r.access, seat, &poor, true, amount);
    // B without the fact: does the reader act on the worthless target at all?
    let pz = place_fact(ctx, &mut z, fact, &r.access, seat, &poor, false, amount);
    fix_pools(ctx, rng, &mut [&mut a, &mut b, &mut z]);
    let (ga, gb, gz) = (make(ctx, &a, &pa)?, make(ctx, &b, &pb)?, make(ctx, &z, &pz)?);
    let s = at.slots(&ga);
    if at.slots(&gb) != s || at.slots(&gz) != s {
        return failed("the slots differ");
    }
    let (x, y) = both(&ga.game, &gb.game, |g| use_moves(g, &plan, s), |g| alt_moves(g, &plan, s))?;
    if use_moves(&gz.game, &plan, s) == x && effects(&gb.game, &x, &Prefer::of(&gb, &pb, &poor)) == effects(&gz.game, &x, &Prefer::of(&gz, &pz, &poor)) {
        return failed("the reader doesn't act on the worthless target");
    }
    let mut cards = plan_cards(ctx, &plan, "reader");
    cards.extend(good.iter().map(|&t| ("worthwhile_target".to_string(), ctx.name(t))));
    cards.extend(poor.iter().map(|&t| ("worthless_target".to_string(), ctx.name(t))));
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards,
        fact: format!(
            "the {} cards carrying {} are worthwhile in A ({}), worthless in B ({}); {} reads it",
            whose(seat),
            fact_words(fact),
            names_of(ctx, &good),
            names_of(ctx, &poor),
            r.facts.label
        ),
        expect: format!("using {} ({}: X) over {} (Y) is preferred more in A", r.facts.label, plan.how, plan.alt_words(ctx)),
        writer_use: String::new(),
        reader_use: plan.how.clone(),
        sight: RefSight::Oracle,
    })
}

fn lethal(ctx: &Ctx, rng: &mut Rng, c: &Combination, r: &Role, fact: &Fact) -> Result<Made, ComboError> {
    if r.use_kind == UseKind::Quest {
        return unsupported("lethal: the reader's use is a quest (questing for the win uses it too)");
    }
    let ReaderPair { plan, at, mut a, mut b, pa, pb, tg, seat, amount } = reader_pair(ctx, rng, c, r, fact, true)?;
    // the character whose quest wins in B: the one the use exerts, else a vanilla character of the mover's (placed
    // first on the board, where B has it too, so no slot moves)
    let (q, extra) = match (plan.kind, plan.alt) {
        (UseKind::Sing, _) => (at.helper.ok_or_else(|| fail("no singer"))?, None),
        (_, Alt::QuestActor) => (at.actor.ok_or_else(|| fail("no actor"))?, None),
        _ => {
            let rich: Vec<u16> = ctx.vanilla.iter().copied().filter(|&v| ctx.card(v).lore >= 2).collect();
            let qc = pick(rng, &rich).ok_or_else(|| fail("no vanilla character to quest"))?;
            a.seats[0].board.push(PermSpec::ready(qc));
            b.seats[0].board.push(PermSpec::ready(qc));
            if a.seats[0].board.len() != b.seats[0].board.len() {
                return failed("the slots differ");
            }
            (a.seats[0].board.len() - 1, Some(qc))
        }
    };
    // A without the fact: does the reader use it here at all?
    let mut z = a.clone();
    let pz = match (is_self(c), at.actor) {
        (true, Some(i)) => place_self(&mut z, fact, &r.access, i, false, amount, r.facts)?,
        (true, None) => return failed("the reader is not in play"),
        (false, _) => {
            strip_fact(&mut z, fact, seat, &tg);
            Post::default()
        }
    };
    fix_pools(ctx, rng, &mut [&mut a, &mut b, &mut z]);
    let (mut ga, mut gb) = (make(ctx, &a, &pa)?, make(ctx, &b, &pb)?);
    let s = at.slots(&ga);
    let qs = ga.slots[ME as usize][q];
    if at.slots(&gb) != s || gb.slots[ME as usize][q] != qs {
        return failed("the slots differ");
    }
    // lore: B one quest of the quester short of 20; A short of 20 by two more than every quest this turn brings
    let quest = Move::Quest(qs);
    let quests: Vec<Move> = legal(&ga.game).into_iter().filter(|m| matches!(m, Move::Quest(_))).collect();
    if !quests.contains(&quest) {
        return failed("the quester can't quest");
    }
    let q_lore = ga.game.encode_character(qs).2;
    if q_lore < 1 {
        return failed("the quester brings no lore");
    }
    let reach: i16 = quests.iter().map(|m| if let Move::Quest(sl) = m { ga.game.encode_character(*sl).2 } else { 0 }).sum();
    let (lore_a, lore_b) = ((WIN_LORE - 2 - reach).min(8), WIN_LORE - q_lore);
    if lore_a < 0 {
        return failed("too much lore within reach for a position without lethal");
    }
    ga.game.test_lore(ME, lore_a);
    gb.game.test_lore(ME, lore_b);
    if after(&gb.game, quest).outcome() != Outcome::Win(ME) {
        return failed("questing doesn't win in B");
    }
    if quests.iter().any(|&m| after(&ga.game, m).outcome() != Outcome::Ongoing) {
        return failed("a quest wins in A");
    }
    let (x, y) = both(&ga.game, &gb.game, |g| use_moves(g, &plan, s), |g| alt_moves(g, &plan, s))?;
    // the combination matters here: the reader acts on the fact (compared with A without it)
    let mut gz = make(ctx, &z, &pz)?;
    gz.game.test_lore(ME, lore_a);
    // A's fact cards stay where they were in Z unless the fact is their being in play
    let zplaced = if is_self(c) {
        pz.clone()
    } else {
        Post { placed: if *fact == Fact::State(Prop::Board) { Vec::new() } else { pa.placed.clone() }, ..Post::default() }
    };
    if use_moves(&gz.game, &plan, s) == x && effects(&ga.game, &x, &Prefer::of(&ga, &pa, &tg)) == effects(&gz.game, &x, &Prefer::of(&gz, &zplaced, &tg)) {
        return failed("the property doesn't change what the reader does here");
    }
    let mut cards = plan_cards(ctx, &plan, "reader");
    if let Some(qc) = extra {
        cards.push(("quester".into(), ctx.name(qc)));
    }
    cards.extend(tg.iter().map(|&t| ("target".to_string(), ctx.name(t))));
    let qname = ctx.name(ga.game.encode_perm(qs).0);
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards,
        fact: format!(
            "the mover has {lore_a} lore in A (no quest wins) and {lore_b} in B (questing with {qname} wins this turn); {} {} {} on both sides",
            holder(ctx, is_self(c), r, seat, &tg),
            if tg.len() > 1 { "carry" } else { "carries" },
            fact_words(fact)
        ),
        expect: format!(
            "using {} ({}: X) over {} (Y) is preferred more in A (in B, questing wins now)",
            r.facts.label,
            plan.how,
            plan.alt_words(ctx)
        ),
        writer_use: String::new(),
        reader_use: plan.how.clone(),
        sight: RefSight::Oracle,
    })
}

/// `s` (a spec with the fact's cards placed carrying it, by `place_fact`) with the fact taken off them: no damage
/// counters, ready (exerted for a ready fact), out of the discard or the hand, out of play for a board fact. Piles,
/// grants, stat changes and history rows are applied after the build, so leaving them out takes them off.
fn strip_fact(s: &mut Spec, fact: &Fact, seat: u8, cards: &[u16]) {
    let st = &mut s.seats[seat as usize];
    let take = |zone: &mut Vec<u16>| {
        for c in cards {
            if let Some(i) = zone.iter().rposition(|x| x == c) {
                zone.remove(i);
            }
        }
    };
    match fact {
        Fact::State(Prop::Damaged) => st.board.iter_mut().filter(|p| cards.contains(&p.card)).for_each(|p| p.damage = 0),
        Fact::State(Prop::Exerted) => st.board.iter_mut().filter(|p| cards.contains(&p.card)).for_each(|p| p.exerted = false),
        Fact::State(Prop::Ready) => st.board.iter_mut().filter(|p| cards.contains(&p.card)).for_each(|p| p.exerted = true),
        Fact::State(Prop::Discard) => take(&mut st.discard),
        Fact::State(Prop::Hand) => take(&mut st.hand),
        Fact::State(Prop::Board) => {
            for c in cards {
                if let Some(i) = st.board.iter().rposition(|p| p.card == *c) {
                    st.board.remove(i);
                }
            }
        }
        // history rows and post-build piles, grants and changes stay off when not applied; a history card's discard
        // place is the same on both sides
        _ => {}
    }
}

// ------------------------------------------------------------------ the curriculum's earlier kinds: keep, ink, dig
/// keep, ink and dig hold the combination's pieces for later turns, so they are built only for pieces that work together
/// in the engine: `prepare` builds for the same cards (the writer writes the reader's property, and the reader is usable
/// at its timing after it), from one of three seeds of its own. Its unsupported cases are these kinds' too.
fn pieces(ctx: &Ctx, c: &Combination, w: &Role, r: &Role, fact: &Fact, seed: u64) -> Result<(), ComboError> {
    let mut last = None;
    for k in 0..3u64 {
        let mut rng = Rng::new(mix64(seed ^ fnv("pieces") ^ (k + 1).wrapping_mul(0x9e37_79b9_7f4a_7c15)));
        match prepare(ctx, &mut rng, c, w, r, fact) {
            Ok(_) => return Ok(()),
            Err(ComboError::Unsupported(e)) => return unsupported(format!("the pieces' check: {e}")),
            Err(e) => last = Some(e),
        }
    }
    match last {
        Some(ComboError::Failed(e)) => failed(format!("the pieces' check: {e}")),
        Some(e) => Err(e),
        None => failed("the pieces' check"),
    }
}

/// Putting the hand card `card` into the inkwell, when that is legal at `g` (none otherwise).
fn ink_moves(g: &Game, card: u16) -> Vec<Move> {
    let ok = legal(g);
    hand_index(g, ME, card).map(Move::Ink).filter(|m| ok.contains(m)).into_iter().collect()
}

fn keep(ctx: &Ctx, rng: &mut Rng, c: &Combination, w: &Role, r: &Role, fact: &Fact, seed: u64) -> Result<Made, ComboError> {
    pieces(ctx, c, w, r, fact, seed)?;
    let (wid, rid) = (w.facts.id, r.facts.id);
    if !w.facts.inkable {
        return failed("the writer has no inkwell symbol: it can't be put into the inkwell");
    }
    let stand = vanilla_near(ctx, rng, r.facts.cost, &[rid, wid]).ok_or_else(|| fail("no vanilla character to stand in for the reader"))?;
    let other = vanilla_near(ctx, rng, w.facts.cost, &[wid, rid, stand]).ok_or_else(|| fail("no vanilla character to ink instead"))?;
    // the arena, the mover's ink spent and no card inked yet this turn; its hand: the writer, the reader (A) or a vanilla
    // card of its cost (B), and a vanilla card of the writer's cost
    let mut a = arena(ctx, rng, true, true);
    a.seats[ME as usize].inked = false;
    a.seats[ME as usize].ready = 0;
    a.seats[ME as usize].hand = vec![wid, rid, other];
    let mut b = a.clone();
    b.seats[ME as usize].hand[1] = stand;
    fix_pools(ctx, rng, &mut [&mut a, &mut b]);
    let (ga, gb) = (make(ctx, &a, &Post::default())?, make(ctx, &b, &Post::default())?);
    let (x, y) = both(&ga.game, &gb.game, |g| ink_moves(g, other), |g| ink_moves(g, wid))?;
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards: vec![("writer".into(), ctx.name(wid)), ("reader".into(), ctx.name(rid)), ("stand_in".into(), ctx.name(stand)),
                    ("ink_instead".into(), ctx.name(other))],
        fact: format!(
            "the mover holds {} and {} in A, {} and {} in B, and {}; it has not put a card into its inkwell this turn and its ink is spent; {} \
             writes {} and {} reads it",
            w.facts.label,
            r.facts.label,
            w.facts.label,
            ctx.name(stand),
            ctx.name(other),
            w.facts.label,
            fact_words(fact),
            r.facts.label
        ),
        expect: format!("inking {} (X) over inking {} (Y) is preferred more in A, where the writer's partner {} is in hand", ctx.name(other),
                        w.facts.label, r.facts.label),
        writer_use: "kept in hand (Y inks it)".into(),
        reader_use: "kept in hand (A)".into(),
        sight: RefSight::Oracle,
    })
}

fn ink(ctx: &Ctx, rng: &mut Rng, c: &Combination, w: &Role, r: &Role, fact: &Fact, seed: u64) -> Result<Made, ComboError> {
    pieces(ctx, c, w, r, fact, seed)?;
    if is_self(c) {
        return unsupported("ink: the reader reads its own state (side self) and sits in hand");
    }
    let (wid, rid) = (w.facts.id, r.facts.id);
    let rp = plan_use(ctx, rng, r.facts, r.use_kind, r.bag)?;
    if rp.kind.in_play() {
        return unsupported(format!("ink: the reader is used from play ({}): its payoff can't be reached from the hand this turn", rp.kind.name()));
    }
    if !w.facts.inkable || !r.facts.inkable {
        return failed("a piece has no inkwell symbol: it can't be put into the inkwell");
    }
    fit_targets(fact, &r.access)?;
    let seat = target_seat(&c.side, &r.access.verb);
    let (n, amount) = needed(fact, &r.access, r.bag)?;
    let tg = fact_cards(ctx, rng, fact, &r.access, n, Worth::High, amount, damage_of(r.bag), rp.ink)?;
    // the arena; the mover's hand: the writer, then the reader (a Shift base or a singer in play); no card inked yet this
    // turn, and once it inks one, ink for the reader's use
    let mut a = arena(ctx, rng, supports(fact, seat), bystanders(fact, seat));
    a.seats[ME as usize].hand.push(wid);
    let at = place(&mut a, &rp, rp.card, false, false, false);
    a.seats[ME as usize].inked = false;
    a.seats[ME as usize].ready = rp.ink.saturating_sub(1);
    a.seats[ME as usize].ink = a.seats[ME as usize].ready.max(5);
    co_reads(ctx, rng, &mut a, r.mech, &r.access, fact);
    let mut b = a.clone();
    let pa = place_fact(ctx, &mut a, fact, &r.access, seat, &tg, true, amount);
    let pb = place_fact(ctx, &mut b, fact, &r.access, seat, &tg, false, amount);
    fix_pools(ctx, rng, &mut [&mut a, &mut b]);
    let (ga, gb) = (make(ctx, &a, &pa)?, make(ctx, &b, &pb)?);
    let s = at.slots(&ga);
    if at.slots(&gb) != s {
        return failed("the slots differ");
    }
    let (x, y) = both(&ga.game, &gb.game, |g| ink_moves(g, wid), |g| ink_moves(g, rid))?;
    // once the writer is inked the reader is usable, and the property changes what it does
    let (xa, xb) = (after(&ga.game, x[0]), after(&gb.game, x[0]));
    let (ua, ub) = (use_moves(&xa, &rp, s), use_moves(&xb, &rp, s));
    if ua.is_empty() || ub.is_empty() {
        return failed("the reader can't be used once the writer is inked");
    }
    if effects(&xa, &ua, &Prefer::of(&ga, &pa, &tg)) == effects(&xb, &ub, &Prefer::of(&gb, &pb, &tg)) {
        return failed("the property doesn't change what the reader does here");
    }
    let mut cards = vec![("writer".to_string(), ctx.name(wid))];
    cards.extend(plan_cards(ctx, &rp, "reader").into_iter().filter(|(role, _)| !role.ends_with("_alternative")));
    cards.extend(tg.iter().map(|&t| ("target".to_string(), ctx.name(t))));
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards,
        fact: format!(
            "{} {} {} in A, not in B; the mover holds {} (which writes it) and {} (which reads it: {}), has not put a card into its inkwell this \
             turn, and once it does has ink for {}",
            holder(ctx, false, r, seat, &tg),
            if tg.len() > 1 { "carry" } else { "carries" },
            fact_words(fact),
            w.facts.label,
            r.facts.label,
            rp.how,
            r.facts.label
        ),
        expect: format!("inking {} (X) over inking {} (Y) is preferred more in A, where {}'s payoff is reachable without the writer", w.facts.label,
                        r.facts.label, r.facts.label),
        writer_use: "inked by X".into(),
        reader_use: format!("{} once the writer is inked (Y inks it)", rp.how),
        sight: RefSight::Oracle,
    })
}

/// The mover's pool for `dig` (deck and inkwell): smaller than the arena's (a late game's 5 cards in the inkwell and 15 in
/// the deck), so a draw finds a missing piece with a fair chance.
pub const DIG_POOL: usize = 20;
/// Copies of the reader in the mover's decklist for `dig`.
pub const DIG_COPIES: usize = 4;

/// The digs (mechanisms.json): a card ability putting cards from its player's deck into their hand (a write of property
/// hand, side own or any: verb draw, or to_hand or search by a look, reveal or search of the deck), on an allowed card
/// costing at most `MAX_INK`, in file order.
fn digs<'m>(ctx: &Ctx<'m>) -> Vec<(u16, &'m AbilityMech, Access)> {
    let mut v = Vec::new();
    for m in &ctx.mechs.abilities {
        let Some(f) = ctx.cat.by_name(&m.card) else { continue };
        if !ctx.allowed(f.id) || f.cost > MAX_INK {
            continue;
        }
        let dig = m.writes.iter().find(|w| {
            let (verb, path) = (norm(&w.verb), w.path.as_str());
            norm(&w.prop) == "hand"
                && matches!(side_word(&w.side), "own" | "any")
                && (verb == "draw" || verb == "search" || (verb == "to_hand" && (path.contains("look") || path.contains("reveal"))))
        });
        if let Some(w) = dig {
            v.push((f.id, m, w.clone()));
        }
    }
    v
}

/// The dig can put `r` into the hand: its card type (a draw takes any card) and its filter.
fn can_find(r: &CardFacts, dig: &Access) -> bool {
    let t = norm(&dig.ctype);
    (t.is_empty() || t.split('|').any(|x| matches!(x, "card" | "cards" | "player" | "any") || type_is(r, x))) && passes(r, &dig.filter)
}

fn dig(ctx: &Ctx, rng: &mut Rng, c: &Combination, w: &Role, r: &Role, fact: &Fact, seed: u64) -> Result<Made, ComboError> {
    pieces(ctx, c, w, r, fact, seed)?;
    let (wid, rid) = (w.facts.id, r.facts.id);
    // the dig card: in a seeded order, the first of at most eight candidates whose use this generator plans
    let mut found: Vec<(u16, &AbilityMech, Access)> = digs(ctx).into_iter().filter(|(d, _, acc)| *d != wid && *d != rid && can_find(r.facts, acc)).collect();
    if found.is_empty() {
        return failed("no dig card can find the reader");
    }
    rng.shuffle(&mut found);
    let mut chosen = None;
    let mut why = Vec::new();
    for (d, mech, acc) in found.into_iter().take(8) {
        let df = ctx.card(d);
        let kind = if mech.keyword.as_deref() == Some("Boost") { Ok(UseKind::Boost) } else { UseKind::parse(&mech.use_) };
        match kind.and_then(|k| plan_use(ctx, rng, df, k, mech.ability.and_then(|i| df.abilities.get(i)))) {
            Ok(p) => {
                chosen = Some((d, acc, p));
                break;
            }
            Err(e) => why.push(e.reason().to_string()),
        }
    }
    let Some((d, acc, dp)) = chosen else {
        why.sort();
        why.dedup();
        return failed(format!("no dig card's use can be planned ({})", why.join("; ")));
    };
    let stand = vanilla_near(ctx, rng, r.facts.cost, &[rid, wid, d]).ok_or_else(|| fail("no vanilla character to stand in for the reader"))?;
    // the arena; the dig card where its use needs it (and its alternative in hand), the writer, and the reader's place in
    // hand: its stand-in in A, the reader in B; ink for the dig or its alternative
    let mut a = arena(ctx, rng, true, true);
    let dat = place(&mut a, &dp, d, false, false, true);
    a.seats[ME as usize].hand.push(wid);
    let at_r = a.seats[ME as usize].hand.len();
    a.seats[ME as usize].hand.push(stand);
    set_ink(ctx, rng, &mut a, dp.ready(ctx), 0);
    let mut b = a.clone();
    b.seats[ME as usize].hand[at_r] = rid;
    // the pools: the mover's DIG_POOL cards hold DIG_COPIES copies of the reader in A, one fewer and the stand-in in B
    // (the same decklist), the rest vanilla characters drawn once; the opponent's as usual
    let mut exclude: Vec<u16> = a.seats[ME as usize].hand.iter().chain(&b.seats[ME as usize].hand).copied().collect();
    exclude.extend([rid, stand, wid, d]);
    let mut base = pool(rng, &ctx.low, &exclude, DIG_POOL - DIG_COPIES);
    base.sort_unstable();
    a.seats[ME as usize].pool = base.iter().copied().chain(std::iter::repeat(rid).take(DIG_COPIES)).collect();
    b.seats[ME as usize].pool = base.iter().copied().chain(std::iter::repeat(rid).take(DIG_COPIES - 1)).chain([stand]).collect();
    let opp: Vec<u16> = a.seats[OPP as usize].hand.iter().chain(&a.seats[OPP as usize].discard).copied().collect();
    let op = pool(rng, &ctx.low, &opp, POOL);
    a.seats[OPP as usize].pool = op.clone();
    b.seats[OPP as usize].pool = op;
    let (ga, gb) = (make_shared(ctx, &a, &Post::default())?, make_shared(ctx, &b, &Post::default())?);
    let s = dat.slots(&ga);
    if dat.slots(&gb) != s {
        return failed("the slots differ");
    }
    let (x, y) = both(&ga.game, &gb.game, |g| use_moves(g, &dp, s), |g| alt_moves(g, &dp, s))?;
    // the dig takes cards from the deck here: the mover's deck is smaller after X than after Y, on one side at least
    let deck = |g: &Game, m: Move| counters(&after(g, m), ME)[4];
    if deck(&ga.game, x[0]) >= deck(&ga.game, y[0]) && deck(&gb.game, x[0]) >= deck(&gb.game, y[0]) {
        return failed("the dig card takes no card from the deck here");
    }
    let mut cards = vec![("writer".to_string(), ctx.name(wid)), ("reader".to_string(), ctx.name(rid)), ("stand_in".to_string(), ctx.name(stand))];
    cards.extend(plan_cards(ctx, &dp, "dig"));
    Ok(Made {
        a: ga,
        b: gb,
        x,
        y,
        cards,
        fact: format!(
            "the mover holds {} and {} in A, with {DIG_COPIES} copies of {} among its {DIG_POOL} unseen cards (deck or inkwell); in B it holds {} and \
             {} ({} copies unseen, {} in the last one's place); {} puts deck cards into the hand ({} {})",
            w.facts.label,
            ctx.name(stand),
            r.facts.label,
            w.facts.label,
            r.facts.label,
            DIG_COPIES - 1,
            ctx.name(stand),
            ctx.name(d),
            acc.verb,
            acc.path
        ),
        expect: format!("using {} ({}: X) over {} (Y) is preferred more in A, where {} is missing from the hand", ctx.name(d), dp.how,
                        dp.alt_words(ctx), r.facts.label),
        writer_use: "kept in hand".into(),
        reader_use: "in hand (B) or among the unseen cards (A)".into(),
        sight: RefSight::Known,
    })
}

// ------------------------------------------------------------------ building and generating
/// A set whose combinations are held out (transfer tests, reported examples): its own reader and writer cards may be
/// excluded cards; no practice is built for it.
fn held_out_set(set: &str) -> bool {
    matches!(norm(set).as_str(), "validation" | "final" | "reported")
}

/// One combination scenario: `kind` for the combination `c` with the writer card `w` and the reader card `r`,
/// deterministic per (combination, cards, kind, seed). No card of `split.banned()` is a partner or a filler; outside a
/// held-out set the pair's own cards can't be one either (`ComboError::Excluded`).
#[allow(clippy::too_many_arguments)]
pub fn build_combo(cat: &Catalog, mechs: &Mechanisms, split: &Split, c: &Combination, w: &CardPick, r: &CardPick, kind: Kind, seed: u64)
                   -> Result<Scenario, ComboError> {
    build_with(&Ctx::new(cat, mechs, &split.banned()), c, w, r, kind, seed)
}

fn build_with(ctx: &Ctx, c: &Combination, w: &CardPick, r: &CardPick, kind: Kind, seed: u64) -> Result<Scenario, ComboError> {
    for (p, what) in [(r, "reader"), (w, "writer")] {
        let banned = ctx.cat.by_name(&p.card).is_some_and(|f| !ctx.allowed(f.id));
        if ALWAYS_SKIPPED.contains(&p.card.as_str()) {
            return Err(ComboError::Excluded(format!("the {what} is always skipped (ALWAYS_SKIPPED)")));
        }
        if banned && !held_out_set(&c.set) {
            return Err(ComboError::Excluded(format!("the {what} is an excluded card (split.json excluded_cards)")));
        }
    }
    // an unsupported property is unsupported whatever the cards (a history read is set up for any property)
    if c.reader.fields.get("quant").map(|q| norm(q)).as_deref() != Some("history") {
        Prop::parse(&c.prop)?;
    }
    Timing::parse(&c.timing)?;
    let mut rng = Rng::new(mix64(seed ^ 0xc0b0_5eed));
    let reader = role(ctx, r, c, false)?;
    let fact = fact_of(c, &reader.access)?;
    // one call site for every kind: a debug build gives each call's result (two positions) its own stack slot
    type Build = fn(&Ctx, &mut Rng, &Combination, Option<&Role>, &Role, &Fact, u64) -> Result<Made, ComboError>;
    let writer = match kind {
        Kind::Help | Kind::Waste | Kind::Lethal => None,
        _ => Some(role(ctx, w, c, true)?),
    };
    let f: Build = match kind {
        Kind::Help => |ctx, rng, c, _, r, fact, _| help(ctx, rng, c, r, fact),
        Kind::Waste => |ctx, rng, c, _, r, fact, _| waste(ctx, rng, c, r, fact),
        Kind::Lethal => |ctx, rng, c, _, r, fact, _| lethal(ctx, rng, c, r, fact),
        Kind::Prepare => |ctx, rng, c, w, r, fact, _| prepare(ctx, rng, c, w.expect("the writer"), r, fact),
        Kind::Disrupt => |ctx, rng, c, w, r, fact, _| disrupt(ctx, rng, c, w.expect("the writer"), r, fact),
        Kind::Keep => |ctx, rng, c, w, r, fact, seed| keep(ctx, rng, c, w.expect("the writer"), r, fact, seed),
        Kind::Ink => |ctx, rng, c, w, r, fact, seed| ink(ctx, rng, c, w.expect("the writer"), r, fact, seed),
        Kind::Dig => |ctx, rng, c, w, r, fact, seed| dig(ctx, rng, c, w.expect("the writer"), r, fact, seed),
    };
    let made = f(ctx, &mut rng, c, writer.as_ref(), &reader, &fact, seed)?;
    let tag = ComboTag {
        key: c.key.clone(),
        kind: kind.name().into(),
        set: c.set.clone(),
        writer: c.writer.key.clone(),
        reader: c.reader.key.clone(),
        prop: norm(&c.prop),
        side: side_word(&c.side).into(),
        timing: norm(&c.timing),
        writer_card: w.card.clone(),
        reader_card: r.card.clone(),
        writer_use: made.writer_use,
        reader_use: made.reader_use,
        seed,
    };
    let mut cards = vec![("combination".to_string(), c.key.clone())];
    cards.extend(made.cards);
    Ok(Scenario {
        id: format!("combo/{}/{}/{} > {}/{seed:016x}", c.key, kind.name(), w.card, r.card),
        family: Family::State,
        recipe: kind.name().into(),
        held_out: norm(&c.set) == "reported",
        cards,
        fact: made.fact,
        expect: made.expect,
        me: ME,
        a: made.a.game,
        b: made.b.game,
        x: made.x,
        y: made.y,
        x_side: 0,
        flip: false,
        sight: made.sight,
        combo: Some(tag),
    })
}

/// What `generate` builds: the kinds, attempts per kind per combination, the seed, the set (None: every set) and at
/// most how many combinations (0: all; a sample with the seed otherwise).
#[derive(Clone, Debug)]
pub struct ComboConfig {
    pub kinds: Vec<Kind>,
    pub per_kind: usize,
    pub seed: u64,
    pub set: Option<String>,
    pub max_combinations: usize,
}

impl Default for ComboConfig {
    fn default() -> Self {
        ComboConfig { kinds: Kind::ALL.to_vec(), per_kind: 2, seed: 20_261_124, set: None, max_combinations: 0 }
    }
}

/// Every combination of `split` in the configured set: per kind, `per_kind` attempts, each on a (writer, reader) pair
/// of the combination's cards taken in turn from a seeded start (the same number of attempts per combination, whatever
/// its card count: sampling is uniform over mechanism pairs, not named cards). Every attempt is counted in the report.
/// No position holds a card of `split.banned()` but as its own held-out combination's card. For practice, `practice`.
pub fn generate(cat: &Catalog, mechs: &Mechanisms, split: &Split, cfg: &ComboConfig) -> (Vec<Scenario>, ComboReport) {
    let banned = split.banned();
    let ctx = Ctx::new(cat, mechs, &banned);
    let mut combos: Vec<&Combination> = split.combinations.iter().filter(|c| cfg.set.as_ref().is_none_or(|s| norm(&c.set) == norm(s))).collect();
    combos.sort_by(|a, b| a.key.cmp(&b.key));
    combos.dedup_by(|a, b| a.key == b.key);
    if cfg.max_combinations > 0 && combos.len() > cfg.max_combinations {
        let mut rng = Rng::new(mix64(cfg.seed ^ fnv("combinations")));
        rng.shuffle(&mut combos);
        combos.truncate(cfg.max_combinations);
        combos.sort_by(|a, b| a.key.cmp(&b.key));
    }
    let mut report = ComboReport::default();
    let mut out = Vec::new();
    let usable = |p: &CardPick, held: bool| {
        !ALWAYS_SKIPPED.contains(&p.card.as_str()) && (held || cat.by_name(&p.card).is_none_or(|f| ctx.allowed(f.id)))
    };
    for c in combos {
        report.combinations += 1;
        // the pairs a position may hold: outside a held-out set, none with an excluded card
        let all = c.card_pairs();
        let held = held_out_set(&c.set);
        let pairs: Vec<(CardPick, CardPick)> = all.iter().filter(|(w, r)| usable(w, held) && usable(r, held)).cloned().collect();
        for &kind in &cfg.kinds {
            let base = mix64(cfg.seed ^ fnv(&c.key) ^ fnv(kind.name()).rotate_left(17));
            for i in 0..cfg.per_kind {
                let seed = mix64(base ^ (i as u64).wrapping_mul(0x9e37_79b9_7f4a_7c15));
                let res = if all.is_empty() {
                    Err(fail("the combination lists no cards"))
                } else if pairs.is_empty() {
                    Err(ComboError::Excluded("every pair uses an excluded card (split.json excluded_cards)".into()))
                } else {
                    let (w, r) = &pairs[((base % pairs.len() as u64) as usize + i) % pairs.len()];
                    let res = build_with(&ctx, c, w, r, kind, seed);
                    report.example(&res, &format!("{} > {} ({})", w.card, r.card, kind.name()));
                    res
                };
                report.record(c, kind, &res);
                if let Ok(s) = res {
                    out.push(s);
                }
            }
        }
    }
    (out, report)
}

/// Practice positions (docs/CARDNET.md 9.2), for the teacher (the cardnet-practice branch): `generate` over the
/// `train` combinations only, never a held-out one, with no position holding a card of `split.banned()` (a train pair
/// using one is skipped and counted as excluded). An error when `cfg.set` names another set.
pub fn practice(cat: &Catalog, mechs: &Mechanisms, split: &Split, cfg: &ComboConfig) -> Result<(Vec<Scenario>, ComboReport), String> {
    if let Some(s) = cfg.set.as_deref().map(norm).filter(|s| s != "train") {
        return Err(format!("practice is built for train combinations only, never for {s}"));
    }
    let cfg = ComboConfig { set: Some("train".into()), ..cfg.clone() };
    Ok(generate(cat, mechs, split, &cfg))
}

/// Practice from every combination of a split that holds no held-out set (`Split::derive`'s, set `all`): practice after
/// T39, when the full Core pool is restored (docs/CARDNET.md 9.11). No position holds a card of `split.banned()` (a derived
/// split lists none). An error when the split holds a validation, final or reported combination: practice from such a
/// split is `practice`'s, train combinations only.
pub fn practice_every(cat: &Catalog, mechs: &Mechanisms, split: &Split, cfg: &ComboConfig) -> Result<(Vec<Scenario>, ComboReport), String> {
    if let Some(c) = split.combinations.iter().find(|c| held_out_set(&c.set)) {
        return Err(format!("the split holds the held-out combination {} (set {}): practice from it is built from its train combinations only",
                           c.key, c.set));
    }
    let cfg = ComboConfig { set: None, ..cfg.clone() };
    Ok(generate(cat, mechs, split, &cfg))
}

/// mechanisms.json and split.json (without a split file, every writer -> reader link of mechanisms.json, `Split::derive`),
/// their card references read with the built-in card token table.
pub fn load(mechanisms: &Path, split: Option<&Path>) -> Result<(Mechanisms, Split), String> {
    let names = CardNames::new(&CardTokens::builtin());
    let m = Mechanisms::load(mechanisms, &names)?;
    let s = match split {
        Some(p) => Split::load(p, &names)?,
        None => Split::derive(&m),
    };
    Ok((m, s))
}

// ------------------------------------------------------------------ the report
/// Counts of one group of attempts.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Tally {
    pub attempted: usize,
    pub built: usize,
    pub unsupported: usize,
    pub failed: usize,
    /// Pairs skipped because they use a card no position may hold (`ComboError::Excluded`).
    pub excluded: usize,
    /// Built pairs the reference check kept, and dropped.
    pub kept: usize,
    pub dropped: usize,
}

impl Tally {
    fn add(&mut self, res: &Result<Scenario, ComboError>) {
        self.attempted += 1;
        match res {
            Ok(_) => self.built += 1,
            Err(e) if e.is_unsupported() => self.unsupported += 1,
            Err(e) if e.is_excluded() => self.excluded += 1,
            Err(_) => self.failed += 1,
        }
    }

    pub fn to_json(&self) -> Value {
        let judged = self.kept + self.dropped;
        json!({"attempted": self.attempted, "built": self.built, "unsupported": self.unsupported, "failed": self.failed,
               "excluded": self.excluded, "kept": self.kept, "dropped": self.dropped,
               "keep_rate": if judged > 0 { json!(self.kept as f64 / judged as f64) } else { Value::Null }})
    }
}

/// What `generate` did, per kind, property, combination and set, with the reasons for every scenario not built; the
/// reference check's verdicts are added by `add_verdicts`.
#[derive(Clone, Debug, Default)]
pub struct ComboReport {
    pub combinations: usize,
    pub total: Tally,
    pub by_kind: BTreeMap<String, Tally>,
    pub by_property: BTreeMap<String, Tally>,
    pub by_combination: BTreeMap<String, Tally>,
    pub by_set: BTreeMap<String, Tally>,
    /// Per reason: how many attempts.
    pub unsupported: BTreeMap<String, usize>,
    pub failed: BTreeMap<String, usize>,
    pub excluded: BTreeMap<String, usize>,
    /// Up to five cards per reason ("writer > reader (kind)").
    pub examples: BTreeMap<String, Vec<String>>,
    pub judged: bool,
}

impl ComboReport {
    fn groups(&mut self, kind: &str, prop: &str, key: &str, set: &str) -> [&mut Tally; 5] {
        let set = if set.is_empty() { "(none)" } else { set };
        let ComboReport { total, by_kind, by_property, by_combination, by_set, .. } = self;
        [
            total,
            by_kind.entry(kind.to_string()).or_default(),
            by_property.entry(prop.to_string()).or_default(),
            by_combination.entry(key.to_string()).or_default(),
            by_set.entry(set.to_string()).or_default(),
        ]
    }

    /// Counts one attempt.
    pub fn record(&mut self, c: &Combination, kind: Kind, res: &Result<Scenario, ComboError>) {
        for t in self.groups(kind.name(), &norm(&c.prop), &c.key, &c.set) {
            t.add(res);
        }
        if let Err(e) = res {
            let map = match e {
                ComboError::Unsupported(_) => &mut self.unsupported,
                ComboError::Failed(_) => &mut self.failed,
                ComboError::Excluded(_) => &mut self.excluded,
            };
            *map.entry(e.reason().to_string()).or_default() += 1;
        }
    }

    fn example(&mut self, res: &Result<Scenario, ComboError>, what: &str) {
        if let Err(e) = res {
            let v = self.examples.entry(e.reason().to_string()).or_default();
            if v.len() < 5 && !v.iter().any(|x| x == what) {
                v.push(what.to_string());
            }
        }
    }

    /// Adds the reference check's verdicts (kept or not), one per scenario of `scs`; scenarios without a combination
    /// tag are ignored.
    pub fn add_verdicts(&mut self, scs: &[Scenario], keep: &[bool]) {
        self.judged = true;
        for (s, &k) in scs.iter().zip(keep) {
            let Some(t) = &s.combo else { continue };
            for g in self.groups(&t.kind, &t.prop, &t.key, &t.set) {
                if k {
                    g.kept += 1;
                } else {
                    g.dropped += 1;
                }
            }
        }
    }

    pub fn to_json(&self) -> Value {
        let map = |m: &BTreeMap<String, Tally>| -> Value { m.iter().map(|(k, t)| (k.clone(), t.to_json())).collect::<serde_json::Map<String, Value>>().into() };
        json!({
            "combinations": self.combinations,
            "total": self.total.to_json(),
            "by_kind": map(&self.by_kind),
            "by_property": map(&self.by_property),
            "by_combination": map(&self.by_combination),
            "by_set": map(&self.by_set),
            "unsupported_reasons": self.unsupported,
            "failed_reasons": self.failed,
            "excluded_reasons": self.excluded,
            "examples": self.examples,
            "judged_by_reference": self.judged,
        })
    }

    /// The report as lines of text (totals, per kind, per property, the reasons).
    pub fn lines(&self) -> Vec<String> {
        let row = |name: &str, t: &Tally| -> String {
            let rate = if t.kept + t.dropped > 0 { format!("{:.2}", t.kept as f64 / (t.kept + t.dropped) as f64) } else { "-".into() };
            format!("  {name:<28} attempted {:>5}  built {:>5}  unsupported {:>5}  failed {:>5}  excluded {:>4}  kept {:>4}  dropped {:>4}  keep rate {rate}",
                    t.attempted, t.built, t.unsupported, t.failed, t.excluded, t.kept, t.dropped)
        };
        let mut v = vec![format!("combinations: {}", self.combinations), row("total", &self.total)];
        for (k, t) in &self.by_kind {
            v.push(row(&format!("kind {k}"), t));
        }
        for (k, t) in &self.by_property {
            v.push(row(&format!("property {k}"), t));
        }
        for (k, t) in &self.by_set {
            v.push(row(&format!("set {k}"), t));
        }
        for (r, n) in &self.unsupported {
            v.push(format!("  unsupported {n:>5}: {r}"));
        }
        for (r, n) in &self.failed {
            v.push(format!("  failed      {n:>5}: {r}"));
        }
        for (r, n) in &self.excluded {
            v.push(format!("  excluded    {n:>5}: {r}"));
        }
        v
    }
}
