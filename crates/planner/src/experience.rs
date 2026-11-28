//! Experience counts (docs/CARDNET.md 9.5.2 "useful information must get useful experience", and 9.6's "explore the
//! action"): per reader mechanism, how often CardNet's recorded decisions offered a move that uses a card ability
//! reading a property while that property held, how often the move played was one of them, and how much of the
//! search's visits they got. Read from CardNet records (crate::cardnet::record, formats 4 and 5: self-play, assisted
//! self-play and practice), with mechanisms.json (`lorcana-mechanisms/1`, the lab's planner/mechanisms.py) for what
//! each card ability reads. Bin `cardnet_counts`.
//!
//! # Reader mechanisms
//!
//! A read of a card ability (mechanisms.json `reads`) is counted under its key `prop:side>verb.quant.via` (the read's
//! own side: own, opponent, any or self), the reader half of a combination key (planner/combo_split.py `combo_key`,
//! whose side is where writer and reader meet). Only the reads combo_split links are counted: a read flagged negated,
//! only, ubiquitous, printed or tied is never a combination's reader, and an event read (quant `event`) is a trigger's
//! own event, not a state a decision sees. Every read not counted is listed with its reason (`MechTable::not_counted`).
//!
//! # The move that uses an ability (`UseMove`, by the ability's `use`)
//!
//! * cast and static: playing the card (move kinds 3 cast, 4 cast exerted, 5 shift, 6 duo, 15 play through a
//!   permission; a static applies once the card is in play);
//! * shift: playing it with Shift (5); sing: playing the song (3, 4, 7 sing, 8 sing all, 9 sing together, 15);
//! * quest: questing with it (10); `trigger:challenges` with an event read on the card itself: challenging with it
//!   (11); activate: activating it (13); the Boost keyword: boosting (14). A card with two activated abilities tells
//!   them apart by the move's ability index (`nums[4]` x 4): a native ability's index is its own; the engine's lab
//!   abilities are 160 + i, i the place among the abilities usable now in the card's order (engine lab_exec.rs
//!   `act_effects`), so i names the card's i-th activated ability when the record offers every one of them for that
//!   permanent; otherwise (one offered, or an ability another card grants) the move is counted for each of the card's
//!   activated abilities and in `ambiguous_activations`.
//!
//! Any other trigger (banished, turn end, another card played...) fires on an event, not on a move of its card: not
//! counted. The move's card is its source card (`MoveObs::cards[0]`).
//!
//! # When the property holds (`holds`, on the record's observation, before the move)
//!
//! Targets are the observation's entities of the read's side (own: the mover's; opponent; any; self: the card itself
//! in play, which is the move's actor when it acts from play, and the Shift base for a Shift, whose state the shifted
//! card takes) and type (Character, Item, Location; `card` any), passing the read's printed filter
//! (crate::scenarios::combos::passes on the card's printed attributes). A target carries:
//! * damaged: damage counters (entity `damage` x 10 >= 1); exerted: not ready; ready: ready; under: cards under it
//!   (`under` x 5 >= 1; a Shift puts the base under the card, so a self read holds for every Shift); board: in play;
//!   location: a character at a location (a Location type read: the location in play).
//! * discard: the cards of that side's discard (zones `discard_me`, `discard_opp`) passing the type and filter; hand:
//!   the mover's own hand (`hand_me`; the opponent's hand is not counted).
//!
//! The read holds when at least one target carries the property, or, with a threshold (`cmp`, `value`): the number of
//! targets for an `exists` or `count` read, the counters on one card (damage or cards under) for any other quantifier.
//! A card played from hand is not in play yet: a self read of it holds only for its own entering state (cast exerted:
//! exerted; cast: ready). A history read (quant `history`) reads this turn's history counts (`turn_me:` / `turn_opp:`
//! scalars, `lorcana_engine::CARDNET_HIST_NAMES`; self as own, an upper bound) against its threshold (at least 1 by
//! default).
//!
//! # Counts (`Tally`), per mechanism key, per property and per record origin
//!
//! * opportunities: decisions where some recorded move uses a card ability with a read of the key and the read holds;
//! * attempts: the move played (`ObsRecord::played`) is one of those moves (self-play only: practice plays no move);
//! * explored: the search's visit share on those moves at the opportunities (mean of the per-decision shares, and
//!   pooled: their visits over all visits);
//! * absent: decisions where such a move was available but no read of the key held (using it there may be the right
//!   choice or a waste), with the same attempts and visit shares: the contrast with opportunities;
//! * truncated: opportunities at decisions with more legal moves than recorded (`az::MAX_RECORDED_MOVES`): a move
//!   left out of the record can't be counted, so the counts are a lower bound there.
//!
//! Success and failure are not yet measured: the records hold the searched decisions only (self-play records a
//! quarter of its decisions, the full searches), so the next record of a game is generally not the position after
//! the move, and an attempt's outcome can't be read reliably from it.
use std::collections::{BTreeMap, BTreeSet, HashSet};

use serde_json::{json, Value};

use crate::cardnet::obs::{D_AT_LOCATION, D_DAMAGE, D_READY, D_TYPE_CHARACTER, D_TYPE_ITEM, D_TYPE_LOCATION, D_UNDER, SC_TURN, Z_DISCARD_ME,
                          Z_DISCARD_OPP, Z_HAND_ME};
use crate::cardnet::record::{ObsRecord, Origin, NO_MOVE};
use crate::cardnet::tokens::CardTokens;
use crate::cardnet::{CardIx, Entity, MoveObs, Obs, NO_CARD, NO_ENTITY};
use crate::scenarios::combos::passes;
use crate::scenarios::{CardFacts, Catalog};
use lorcana_engine::{CType, CARDNET_HIST_KINDS, CARDNET_HIST_NAMES};

pub const FORMAT: &str = "lorcana-cardnet-counts/1";

/// Properties `holds` reads as a state of the observation.
pub const STATE_PROPS: [&str; 8] = ["damaged", "exerted", "ready", "under", "board", "location", "discard", "hand"];

/// Why success and failure are not counted (module notes).
pub const SUCCESS_NOTE: &str = "not yet measured: the records hold only the searched decisions (self-play records its full searches, about a \
quarter of its decisions), so a game's next record is generally not the position after the move and an attempt's outcome can't be read \
reliably from it";

/// Flags of a read combo_split never links (planner/combo_split.py `UNLINKED_FLAGS`).
const UNLINKED: [&str; 5] = ["negated", "only", "ubiquitous", "printed", "tied"];
/// The engine's lab activated abilities start at this `Move::Activate` index (engine game.rs `LAB_ACT_BASE`).
const LAB_ACT_BASE: u8 = 160;

/// One counted read of a card ability.
#[derive(Clone, Debug, PartialEq)]
pub struct ReadSpec {
    /// `prop:side>verb.quant.via`.
    pub key: String,
    pub prop: String,
    pub side: String,
    pub ctype: String,
    pub quant: String,
    pub verb: String,
    pub via: String,
    pub cmp: String,
    pub value: Option<i64>,
    pub filter: Value,
    pub event: String,
}

/// The move that uses a card ability (module notes).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum UseMove {
    Play,
    Shift,
    Sing,
    Quest,
    Challenge,
    /// When the card has more than one activated ability: this one's index and the mask of the card's activated
    /// ability indexes (bit i: ability i); None: any activation of the card.
    Activate(Option<(u8, u64)>),
    Boost,
}

impl UseMove {
    /// Whether move `m` (kind and numbers) uses the ability; the second value marks an activation the move's index
    /// can't attribute (module notes), counted for every activated ability of the card. `offered`: how many distinct
    /// lab activation indexes (160 + i) the record offers for the move's permanent.
    pub fn matches(&self, m: &MoveObs, offered: usize) -> (bool, bool) {
        let k = m.kind;
        match self {
            UseMove::Play => (matches!(k, 3 | 4 | 5 | 6 | 15), false),
            UseMove::Shift => (k == 5, false),
            UseMove::Sing => (matches!(k, 3 | 4 | 7 | 8 | 9 | 15), false),
            UseMove::Quest => (k == 10, false),
            UseMove::Challenge => (k == 11, false),
            UseMove::Boost => (k == 14, false),
            UseMove::Activate(None) => (k == 13, false),
            UseMove::Activate(Some((a, mask))) => {
                if k != 13 {
                    return (false, false);
                }
                // move features' extras: nums[4] = the move's ability index / 4 for an activation
                let mine = mask.count_ones() as usize;
                match m.nums.get(4).map(|x| (x * 4.0).round()) {
                    // a native ability: its own index
                    Some(e) if (0.0..f32::from(LAB_ACT_BASE)).contains(&e) && e < 64.0 && mask & (1u64 << (e as u32)) != 0 => ((e as u8) == *a, false),
                    // a lab ability with every one of the card's activated abilities offered: the i-th of them
                    Some(e) if e >= f32::from(LAB_ACT_BASE) && offered == mine && ((e - f32::from(LAB_ACT_BASE)) as usize) < mine => {
                        let i = (e - f32::from(LAB_ACT_BASE)) as usize;
                        let nth = (0..64u32).filter(|b| mask & (1u64 << b) != 0).nth(i);
                        (nth == Some(u32::from(*a)), false)
                    }
                    _ => (true, true),
                }
            }
        }
    }

    /// The card acts from play (its actor is itself).
    fn in_play(&self) -> bool {
        matches!(self, UseMove::Quest | UseMove::Challenge | UseMove::Activate(_) | UseMove::Boost)
    }
}

/// One card ability with counted reads.
#[derive(Clone, Debug)]
pub struct AbilityReads {
    /// Its index ("0", "1", ...) or keyword ability (`kw:Boost`).
    pub ability: String,
    /// mechanisms.json's `use`.
    pub use_name: String,
    pub use_: UseMove,
    pub reads: Vec<ReadSpec>,
}

/// A counted mechanism key: its parts and the cards carrying it.
#[derive(Clone, Debug, Default)]
pub struct KeyInfo {
    pub prop: String,
    pub side: String,
    pub verb: String,
    pub quant: String,
    pub via: String,
    pub cards: BTreeSet<String>,
}

/// mechanisms.json read for the counts (module notes): per token-table row, its abilities with counted reads.
pub struct MechTable {
    pub format: String,
    /// Indexed by card token-table row (`CardIx`).
    pub by_ix: Vec<Vec<AbilityReads>>,
    pub keys: BTreeMap<String, KeyInfo>,
    /// Reads not counted, per reason.
    pub not_counted: BTreeMap<String, usize>,
    /// Up to five "card / ability / key" per reason.
    pub not_counted_examples: BTreeMap<String, Vec<String>>,
    /// Card labels the token table lacks.
    pub unknown_cards: Vec<String>,
    /// Printed facts per token-table row (None: not a Core card the catalog implements).
    facts: Vec<Option<CardFacts>>,
}

fn s(v: &Value, k: &str) -> String {
    v.get(k).and_then(Value::as_str).unwrap_or("").to_string()
}

/// The engine's history kind a history read of `event` (or, with none, of `prop`) counts (module notes).
pub fn hist_kind(event: &str, prop: &str, ctype: &str) -> Option<&'static str> {
    let ev = if event.is_empty() {
        match prop {
            "banished" => "banished",
            "discard" => "discard_entered",
            "under" => "under_put",
            "healed" => "healed",
            "played" | "board" => "played",
            "quested" => "quested",
            "sung" => "sung",
            "challenged" => "challenges",
            "exerted" => "exerted",
            "ready" => "readied",
            "damaged" => "damage",
            "discard_left" => "discard_left",
            "ink" => "inkwell_entered",
            _ => return None,
        }
    } else {
        event
    };
    Some(match ev {
        "played" => match ctype {
            "Character" => "played_character",
            "Action" => "played_action",
            "Item" => "played_item",
            "Location" => "played_location",
            _ => return None,
        },
        "quested" => "quested",
        "challenges" | "challenged" => "challenged",
        "banished" | "banished_in_challenge" | "banish_in_challenge" => "banished",
        "discard_entered" | "cards_discard_entered" => "discard_entered",
        "draw" => "drew",
        "inkwell_entered" => "inked",
        "healed" => "healed",
        "damage" | "damage_dealt" => "damaged",
        "moved" => "moved",
        "sung" => "sang",
        "boost_used" => "boosted",
        "exerted" => "exerted",
        "readied" => "readied",
        "under_put" => "under_put",
        "discarded" => "discarded",
        "discard_left" => "discard_left",
        _ => return None,
    })
}

impl MechTable {
    /// Reads mechanisms.json (`cards`: label, `abilities` with index, use and reads; `keywords` with keyword, use and
    /// reads) for the card token table `tokens` and the catalog `cat` (printed facts for filters and types).
    pub fn parse(text: &str, tokens: &CardTokens, cat: &Catalog) -> Result<MechTable, String> {
        let root: Value = serde_json::from_str(text).map_err(|e| format!("mechanisms: {e}"))?;
        let cards = root.get("cards").and_then(Value::as_array).ok_or("mechanisms: no `cards` list")?;
        let row: BTreeMap<&str, usize> = tokens.labels.iter().enumerate().map(|(i, l)| (l.as_str(), i)).collect();
        let facts: Vec<Option<CardFacts>> = tokens.labels.iter().map(|l| cat.by_name(l).cloned()).collect();
        let mut t = MechTable {
            format: s(&root, "format"),
            by_ix: vec![Vec::new(); tokens.labels.len()],
            keys: BTreeMap::new(),
            not_counted: BTreeMap::new(),
            not_counted_examples: BTreeMap::new(),
            unknown_cards: Vec::new(),
            facts,
        };
        for c in cards {
            let label = c.get("label").or_else(|| c.get("card")).and_then(Value::as_str).unwrap_or("").to_string();
            let Some(&ix) = row.get(label.as_str()) else {
                t.unknown_cards.push(label);
                continue;
            };
            // the card's activated abilities (two or more: told apart by the move's index)
            let abilities: Vec<&Value> = c.get("abilities").and_then(Value::as_array).map(|a| a.iter().collect()).unwrap_or_default();
            let activated: Vec<u64> = abilities
                .iter()
                .enumerate()
                .filter(|(_, a)| s(a, "use") == "activate")
                .map(|(k, a)| a.get("index").and_then(Value::as_u64).unwrap_or(k as u64))
                .collect();
            let mask: u64 = activated.iter().filter(|&&i| i < 64).fold(0, |m, &i| m | (1u64 << i));
            let mut entries: Vec<(String, String, Vec<&Value>)> = Vec::new();
            for (k, a) in abilities.iter().enumerate() {
                let index = a.get("index").and_then(Value::as_u64).unwrap_or(k as u64);
                entries.push((index.to_string(), s(a, "use"), a.get("reads").and_then(Value::as_array).map(|r| r.iter().collect()).unwrap_or_default()));
            }
            for k in c.get("keywords").and_then(Value::as_array).into_iter().flatten() {
                let name = s(k, "keyword");
                let use_ = if name == "Boost" { "boost".to_string() } else { s(k, "use") };
                entries.push((format!("kw:{name}"), use_, k.get("reads").and_then(Value::as_array).map(|r| r.iter().collect()).unwrap_or_default()));
            }
            for (ability, use_name, reads) in entries {
                if reads.is_empty() {
                    continue;
                }
                let self_event = reads.iter().any(|r| s(r, "quant") == "event" && s(r, "side") == "self");
                let use_ = match use_name.as_str() {
                    "cast" | "static" => Some(UseMove::Play),
                    "shift" => Some(UseMove::Shift),
                    "sing" => Some(UseMove::Sing),
                    "quest" => Some(UseMove::Quest),
                    "trigger:challenges" if self_event => Some(UseMove::Challenge),
                    "boost" => Some(UseMove::Boost),
                    "activate" => Some(UseMove::Activate(if activated.len() > 1 { ability.parse::<u8>().ok().map(|a| (a, mask)) } else { None })),
                    _ => None,
                };
                let mut kept = Vec::new();
                for r in reads {
                    let spec = ReadSpec {
                        key: format!("{}:{}>{}.{}.{}", s(r, "prop"), s(r, "side"), s(r, "verb"), s(r, "quant"), s(r, "via")),
                        prop: s(r, "prop"),
                        side: s(r, "side"),
                        ctype: s(r, "type"),
                        quant: s(r, "quant"),
                        verb: s(r, "verb"),
                        via: s(r, "via"),
                        cmp: s(r, "cmp"),
                        value: r.get("value").and_then(Value::as_i64),
                        filter: r.get("filter").filter(|f| f.is_object()).cloned().unwrap_or(Value::Null),
                        event: s(r, "event"),
                    };
                    let flagged = UNLINKED.iter().any(|f| r.get(*f).is_some_and(|x| !matches!(x, Value::Null | Value::Bool(false))));
                    let reason = if flagged {
                        Some("flagged negated, only, ubiquitous, printed or tied: never a combination's reader".to_string())
                    } else if spec.quant == "event" {
                        Some("an event read: the trigger's own event, not a state a decision sees".to_string())
                    } else if use_.is_none() {
                        Some(format!("use {use_name}: fires on an event, not on a move of its card"))
                    } else if spec.quant == "history" {
                        hist_kind(&spec.event, &spec.prop, &spec.ctype).is_none().then(|| format!("a history of {} ({}): no history count",
                                                                                                   spec.prop, spec.event))
                    } else if !STATE_PROPS.contains(&spec.prop.as_str()) {
                        Some(format!("property {}: not read from the observation", spec.prop))
                    } else if spec.prop == "hand" && spec.side != "own" {
                        Some("the opponent's hand: not counted".to_string())
                    } else if spec.prop == "discard" && spec.side == "self" {
                        Some("the card itself in a discard: not counted".to_string())
                    } else {
                        None
                    };
                    match reason {
                        Some(why) => {
                            *t.not_counted.entry(why.clone()).or_default() += 1;
                            let e = t.not_counted_examples.entry(why).or_default();
                            if e.len() < 5 {
                                e.push(format!("{label} / {ability} / {}", spec.key));
                            }
                        }
                        None => {
                            let info = t.keys.entry(spec.key.clone()).or_insert_with(|| KeyInfo {
                                prop: spec.prop.clone(),
                                side: spec.side.clone(),
                                verb: spec.verb.clone(),
                                quant: spec.quant.clone(),
                                via: spec.via.clone(),
                                cards: BTreeSet::new(),
                            });
                            info.cards.insert(label.clone());
                            if !kept.iter().any(|k: &ReadSpec| *k == spec) {
                                kept.push(spec);
                            }
                        }
                    }
                }
                if let (false, Some(u)) = (kept.is_empty(), use_) {
                    t.by_ix[ix].push(AbilityReads { ability, use_name, use_: u, reads: kept });
                }
            }
        }
        Ok(t)
    }

    /// The printed facts of a token-table row.
    pub fn facts(&self, ix: CardIx) -> Option<&CardFacts> {
        self.facts.get(ix as usize).and_then(Option::as_ref)
    }
}

/// `n cmp value` (ge, gt, le, lt, eq, more, less); without a comparison, n >= 1.
pub fn compare(cmp: &str, value: Option<i64>, n: i64) -> bool {
    let Some(v) = value else { return n >= 1 };
    match cmp {
        "ge" | "at_least" => n >= v,
        "gt" | "more" => n > v,
        "le" | "at_most" => n <= v,
        "lt" | "less" => n < v,
        "eq" => n == v,
        _ => n >= 1,
    }
}

fn type_ok(ctype: &str, e: &Entity) -> bool {
    if ctype.is_empty() {
        return true;
    }
    ctype.split('|').any(|t| match t {
        "Character" => e.dyn_[D_TYPE_CHARACTER] > 0.5,
        "Item" => e.dyn_[D_TYPE_ITEM] > 0.5,
        "Location" => e.dyn_[D_TYPE_LOCATION] > 0.5,
        "card" | "any" => true,
        _ => false,
    })
}

fn card_type_ok(ctype: &str, f: &CardFacts) -> bool {
    if ctype.is_empty() {
        return true;
    }
    ctype.split('|').any(|t| match t {
        "Character" => f.ctype == CType::Character,
        "Item" => f.ctype == CType::Item,
        "Location" => f.ctype == CType::Location,
        "Action" => f.ctype == CType::Action,
        "card" | "any" => true,
        _ => false,
    })
}

/// The counters a damage or under read compares on one card.
fn amount(prop: &str, e: &Entity) -> i64 {
    match prop {
        "damaged" => (f64::from(e.dyn_[D_DAMAGE]) * 10.0).round() as i64,
        "under" => (f64::from(e.dyn_[D_UNDER]) * 5.0).round() as i64,
        _ => 0,
    }
}

/// Whether entity `e` carries the read's property (module notes).
fn carries(r: &ReadSpec, e: &Entity) -> bool {
    match r.prop.as_str() {
        "damaged" | "under" => amount(&r.prop, e) >= 1,
        "exerted" => e.dyn_[D_READY] < 0.5,
        "ready" => e.dyn_[D_READY] > 0.5,
        "board" => true,
        "location" => {
            if r.ctype == "Location" {
                e.dyn_[D_TYPE_LOCATION] > 0.5
            } else {
                e.dyn_[D_AT_LOCATION] > 0.5
            }
        }
        _ => false,
    }
}

/// Whether the read holds at the observation `o` for the move `m` using it (module notes).
pub fn holds(t: &MechTable, r: &ReadSpec, use_: UseMove, o: &Obs, m: &MoveObs) -> bool {
    let per_card = !matches!(r.quant.as_str(), "count" | "exists") && !r.cmp.is_empty() && matches!(r.prop.as_str(), "damaged" | "under");
    let count_ok = |n: i64| -> bool { if r.cmp.is_empty() { n >= 1 } else { compare(&r.cmp, r.value, n) } };
    if r.quant == "history" {
        let Some(kind) = hist_kind(&r.event, &r.prop, &r.ctype) else { return false };
        let Some(k) = CARDNET_HIST_NAMES.iter().position(|x| *x == kind) else { return false };
        let at = |side: usize| -> i64 {
            o.scalars.get(SC_TURN + side * CARDNET_HIST_KINDS + k).map_or(0, |&x| (f64::from(x) * 5.0).round() as i64)
        };
        let n = match r.side.as_str() {
            "opponent" => at(1),
            "any" => at(0) + at(1),
            _ => at(0),
        };
        return compare(&r.cmp, r.value, n);
    }
    let filter_ok = |card: CardIx| -> bool {
        if r.filter.is_null() {
            return true;
        }
        t.facts(card).is_some_and(|f| passes(f, &r.filter))
    };
    match r.prop.as_str() {
        "discard" | "hand" => {
            let zones: &[usize] = match (r.prop.as_str(), r.side.as_str()) {
                ("hand", _) => &[Z_HAND_ME],
                (_, "own") => &[Z_DISCARD_ME],
                (_, "opponent") => &[Z_DISCARD_OPP],
                _ => &[Z_DISCARD_ME, Z_DISCARD_OPP],
            };
            let n = zones
                .iter()
                .flat_map(|&z| o.zones[z].iter())
                .filter(|&&c| c != NO_CARD && t.facts(c).is_some_and(|f| card_type_ok(&r.ctype, f)) && filter_ok(c))
                .count() as i64;
            count_ok(n)
        }
        _ => {
            if r.side == "self" {
                // the card itself: in play (its actor), the Shift base, or a card entering play from hand
                let me = if use_.in_play() {
                    m.actor
                } else if m.kind == 5 {
                    m.target
                } else {
                    NO_ENTITY
                };
                if me == NO_ENTITY || usize::from(me) >= o.entities.len() {
                    // entering play from hand: undamaged, nothing under it, at no location; ready, or exerted when cast
                    // exerted (kind 4)
                    return match r.prop.as_str() {
                        "exerted" => m.kind == 4,
                        "ready" => matches!(m.kind, 3 | 6 | 15),
                        "board" => use_ == UseMove::Play,
                        _ => false,
                    };
                }
                let e = &o.entities[usize::from(me)];
                if r.prop == "under" && m.kind == 5 && !use_.in_play() {
                    // the base goes under the shifted card
                    let n = amount("under", e) + 1;
                    return if per_card { compare(&r.cmp, r.value, n) } else { n >= 1 };
                }
                if !carries(r, e) {
                    return false;
                }
                return if per_card { compare(&r.cmp, r.value, amount(&r.prop, e)) } else { true };
            }
            let n = o
                .entities
                .iter()
                .filter(|e| match r.side.as_str() {
                    "own" => e.mine,
                    "opponent" => !e.mine,
                    _ => true,
                })
                .filter(|e| type_ok(&r.ctype, e) && filter_ok(e.card) && carries(r, e))
                .filter(|e| !per_card || compare(&r.cmp, r.value, amount(&r.prop, e)))
                .count() as i64;
            if per_card {
                n >= 1
            } else {
                count_ok(n)
            }
        }
    }
}

/// Counts of one group (module notes).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct Tally {
    pub opportunities: u64,
    pub attempts: u64,
    /// Sum over opportunities of the visit share on the qualifying moves.
    pub share_sum: f64,
    pub visits_on: u64,
    pub visits_all: u64,
    /// Opportunities at decisions with more legal moves than recorded.
    pub truncated: u64,
    /// Opportunities whose move played is not among the recorded moves (self-play only).
    pub played_unrecorded: u64,
    pub absent: u64,
    pub absent_attempts: u64,
    pub absent_share_sum: f64,
    pub games: HashSet<u64>,
}

impl Tally {
    fn add(&mut self, hit: &Hit, r: &ObsRecord) {
        let total: u64 = r.visits.iter().map(|&v| u64::from(v)).sum();
        let on: u64 = hit.moves.iter().map(|&i| u64::from(r.visits[i])).sum();
        let share = if total == 0 { 0.0 } else { on as f64 / total as f64 };
        let played = (r.played != NO_MOVE).then_some(usize::from(r.played));
        let attempt = played.is_some_and(|p| hit.moves.contains(&p));
        if hit.present {
            self.opportunities += 1;
            self.attempts += u64::from(attempt);
            self.share_sum += share;
            self.visits_on += on;
            self.visits_all += total;
            self.truncated += u64::from(usize::from(r.legal) > r.moves.len());
            self.played_unrecorded += u64::from(r.played == NO_MOVE && !r.origin.is_practice());
            self.games.insert(r.game);
        } else {
            self.absent += 1;
            self.absent_attempts += u64::from(attempt);
            self.absent_share_sum += share;
        }
    }

    fn merge(&mut self, o: &Tally) {
        self.opportunities += o.opportunities;
        self.attempts += o.attempts;
        self.share_sum += o.share_sum;
        self.visits_on += o.visits_on;
        self.visits_all += o.visits_all;
        self.truncated += o.truncated;
        self.played_unrecorded += o.played_unrecorded;
        self.absent += o.absent;
        self.absent_attempts += o.absent_attempts;
        self.absent_share_sum += o.absent_share_sum;
        self.games.extend(o.games.iter().copied());
    }

    pub fn to_json(&self, practice: bool) -> Value {
        let rate = |a: u64, n: u64| if n == 0 { Value::Null } else { json!(a as f64 / n as f64) };
        let mean = |x: f64, n: u64| if n == 0 { Value::Null } else { json!(x / n as f64) };
        json!({
            "opportunities": self.opportunities,
            "attempts": if practice { Value::Null } else { json!(self.attempts) },
            "attempt_rate": if practice { Value::Null } else { rate(self.attempts, self.opportunities) },
            "attempts_successful": Value::Null, "attempts_failed": Value::Null,
            "visit_share_mean": mean(self.share_sum, self.opportunities),
            "visit_share_pooled": rate(self.visits_on, self.visits_all),
            "games": self.games.len(),
            "truncated": self.truncated,
            "played_unrecorded": self.played_unrecorded,
            "absent": {"decisions": self.absent, "attempts": if practice { Value::Null } else { json!(self.absent_attempts) },
                       "attempt_rate": if practice { Value::Null } else { rate(self.absent_attempts, self.absent) },
                       "visit_share_mean": mean(self.absent_share_sum, self.absent)},
        })
    }
}

/// What one key found at one decision: whether the property held for some qualifying move, and those moves (else the
/// moves that use a reader of the key while it doesn't hold).
#[derive(Clone, Debug, Default)]
struct Hit {
    present: bool,
    moves: Vec<usize>,
}

/// Every key's hits at one record, and the activations the index couldn't attribute.
fn hits<'a>(t: &'a MechTable, r: &ObsRecord) -> (BTreeMap<&'a str, Hit>, u64) {
    // per key: (moves where it holds, moves where it doesn't)
    let mut per: BTreeMap<&str, (Vec<usize>, Vec<usize>)> = BTreeMap::new();
    let mut ambiguous = 0u64;
    // per permanent (actor): the distinct lab activation indexes the record offers
    let mut lab: BTreeMap<u16, BTreeSet<i64>> = BTreeMap::new();
    for m in r.moves.iter().filter(|m| m.kind == 13) {
        if let Some(e) = m.nums.get(4).map(|x| (f64::from(*x) * 4.0).round() as i64).filter(|&e| e >= i64::from(LAB_ACT_BASE)) {
            lab.entry(m.actor).or_default().insert(e);
        }
    }
    for (i, m) in r.moves.iter().enumerate() {
        let src = m.cards[0];
        if src == NO_CARD {
            continue;
        }
        for ab in t.by_ix.get(src as usize).into_iter().flatten() {
            let (used, amb) = ab.use_.matches(m, lab.get(&m.actor).map_or(0, BTreeSet::len));
            if !used {
                continue;
            }
            ambiguous += u64::from(amb);
            for rd in &ab.reads {
                let e = per.entry(rd.key.as_str()).or_default();
                if holds(t, rd, ab.use_, &r.obs, m) {
                    if !e.0.contains(&i) {
                        e.0.push(i);
                    }
                } else if !e.1.contains(&i) {
                    e.1.push(i);
                }
            }
        }
    }
    let out = per
        .into_iter()
        .map(|(k, (yes, no))| {
            let present = !yes.is_empty();
            let moves = if present { yes } else { no.into_iter().filter(|i| !yes.contains(i)).collect() };
            (k, Hit { present, moves })
        })
        .collect();
    (out, ambiguous)
}

/// The counts over a set of records (module notes): per key and per property, each per origin.
#[derive(Default)]
pub struct Counts {
    pub records: u64,
    pub by_origin_records: [u64; 4],
    pub truncated_records: u64,
    pub ambiguous_activations: u64,
    /// key -> per origin.
    pub keys: BTreeMap<String, [Tally; 4]>,
    /// prop -> per origin (a decision counts once per property: an opportunity if any of its keys held).
    pub props: BTreeMap<String, [Tally; 4]>,
    /// key -> card label -> (opportunities, attempts).
    pub cards: BTreeMap<String, BTreeMap<String, (u64, u64)>>,
}

impl Counts {
    /// Adds one record.
    pub fn add(&mut self, t: &MechTable, r: &ObsRecord, labels: &[String]) {
        let o = r.origin as usize;
        self.records += 1;
        self.by_origin_records[o] += 1;
        self.truncated_records += u64::from(usize::from(r.legal) > r.moves.len());
        let (hs, amb) = hits(t, r);
        self.ambiguous_activations += amb;
        let mut per_prop: BTreeMap<&str, Hit> = BTreeMap::new();
        for (key, h) in &hs {
            let info = &t.keys[*key];
            self.keys.entry(key.to_string()).or_default()[o].add(h, r);
            if h.present {
                let cards = self.cards.entry(key.to_string()).or_default();
                let played = (r.played != NO_MOVE).then_some(usize::from(r.played));
                let mut seen: BTreeSet<CardIx> = BTreeSet::new();
                for &i in &h.moves {
                    let c = r.moves[i].cards[0];
                    if seen.insert(c) {
                        let label = labels.get(c as usize).cloned().unwrap_or_else(|| format!("row {c}"));
                        let e = cards.entry(label).or_default();
                        e.0 += 1;
                        e.1 += u64::from(played == Some(i));
                    }
                }
            }
            let p = per_prop.entry(info.prop.as_str()).or_default();
            match (p.present, h.present) {
                (false, true) => *p = h.clone(),
                (true, true) | (false, false) => {
                    for &i in &h.moves {
                        if !p.moves.contains(&i) {
                            p.moves.push(i);
                        }
                    }
                }
                (true, false) => {}
            }
            p.present |= h.present;
        }
        for (prop, h) in per_prop {
            self.props.entry(prop.to_string()).or_default()[o].add(&h, r);
        }
    }

    /// Adds another set's counts (records counted apart, for example one file per thread).
    pub fn merge(&mut self, o: Counts) {
        self.records += o.records;
        for k in 0..4 {
            self.by_origin_records[k] += o.by_origin_records[k];
        }
        self.truncated_records += o.truncated_records;
        self.ambiguous_activations += o.ambiguous_activations;
        for (map, other) in [(&mut self.keys, o.keys), (&mut self.props, o.props)] {
            for (k, per) in other {
                let mine = map.entry(k).or_default();
                for (a, b) in mine.iter_mut().zip(per.iter()) {
                    a.merge(b);
                }
            }
        }
        for (k, cards) in o.cards {
            let mine = self.cards.entry(k).or_default();
            for (c, (n, a)) in cards {
                let e = mine.entry(c).or_default();
                e.0 += n;
                e.1 += a;
            }
        }
    }

    /// The report (module notes); `excluded`: cards no game deals (split.json `excluded_cards`), marked per key.
    pub fn to_json(&self, t: &MechTable, excluded: &BTreeSet<String>) -> Value {
        let tallies = |per: &[Tally; 4]| -> Value {
            let mut all = Tally::default();
            let mut selfplay = Tally::default();
            for (k, x) in per.iter().enumerate() {
                all.merge(x);
                if k < 2 {
                    selfplay.merge(x);
                }
            }
            json!({
                "all": all.to_json(false),
                "selfplay_and_assisted": selfplay.to_json(false),
                "by_origin": Origin::ALL.iter().map(|o| (o.name().to_string(), per[*o as usize].to_json(o.is_practice())))
                    .collect::<serde_json::Map<String, Value>>(),
            })
        };
        let empty: [Tally; 4] = Default::default();
        let keys: serde_json::Map<String, Value> = t
            .keys
            .iter()
            .map(|(k, info)| {
                let per = self.keys.get(k).unwrap_or(&empty);
                let mut top: Vec<(&String, &(u64, u64))> = self.cards.get(k).map(|m| m.iter().collect()).unwrap_or_default();
                top.sort_by(|a, b| b.1 .0.cmp(&a.1 .0).then(a.0.cmp(b.0)));
                let excl: Vec<&String> = info.cards.iter().filter(|c| excluded.contains(*c)).collect();
                let mut j = tallies(per);
                j["prop"] = json!(info.prop);
                j["side"] = json!(info.side);
                j["verb"] = json!(info.verb);
                j["quant"] = json!(info.quant);
                j["via"] = json!(info.via);
                j["reader"] = json!(format!("{}.{}.{}", info.verb, info.quant, info.via));
                j["cards"] = json!(info.cards.len());
                j["cards_excluded_by_split"] = json!(excl);
                j["top_cards"] = json!(top.iter().take(5).map(|(c, (n, a))| json!({"card": c, "opportunities": n, "attempts": a})).collect::<Vec<_>>());
                (k.clone(), j)
            })
            .collect();
        let props: serde_json::Map<String, Value> = self.props.iter().map(|(p, per)| (p.clone(), tallies(per))).collect();
        json!({
            "records": self.records,
            "records_by_origin": Origin::ALL.iter().map(|o| (o.name().to_string(), json!(self.by_origin_records[*o as usize])))
                .collect::<serde_json::Map<String, Value>>(),
            "truncated_records": self.truncated_records,
            "ambiguous_activations": self.ambiguous_activations,
            "success": SUCCESS_NOTE,
            "properties": props,
            "mechanisms": keys,
        })
    }
}

/// The definitions a counts file states (module notes, in short).
pub fn definitions() -> Value {
    json!({
        "mechanism": "a read of a card ability (mechanisms.json), keyed prop:side>verb.quant.via with the read's own side; only reads planner/combo_split.py links (no negated, only, ubiquitous, printed or tied flag; not an event read)",
        "uses": "cast and static: playing the card (move kinds 3, 4, 5, 6, 15); shift: 5; sing: 3, 4, 7, 8, 9, 15; quest: 10; trigger:challenges on the card itself: 11; activate: 13 (by ability index when the card has two); Boost: 14; any other trigger is not counted",
        "holds": "on the record's observation before the move: a target of the read's side (self: the card in play, the Shift base for a Shift) and type passing its printed filter carries the property (damage counters, exerted, ready, cards under, in play, at a location; discard and own hand cards of the type and filter); thresholds: the count of targets for exists/count reads, the counters on one card otherwise; history reads: this turn's history counts",
        "opportunity": "a decision where some recorded move uses a card ability with a read of the key and the read holds",
        "attempt": "the move played is one of those moves (self-play records; practice plays no move)",
        "explored": "the visit share of those moves at the opportunities: visit_share_mean (mean of per-decision shares) and visit_share_pooled (their visits over all visits)",
        "absent": "decisions where such a move was available but no read of the key held, with the same attempts and shares (the contrast)",
        "truncated": "opportunities at decisions with more legal moves than recorded (64 at most): a lower bound there",
        "retained_examples": "every counted decision is a training record: opportunities by origin are the retained examples (practice_value_only: value targets only)",
        "unassisted_use": "by_origin.selfplay.attempts",
    })
}
