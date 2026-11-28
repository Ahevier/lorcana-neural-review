//! CardNet: a network that reads the cards (docs/CARDNET.md). Alex, Nov 23, 2026: "We need to show them abilities and
//! how to use them." The types here are the contract between the observation (`obs`, from a game) and the network
//! (`model`); both are built against them. Contract v3 (Nov 23, after an outside review): each pick in order with its
//! role (`Pick`), the keyword of a keyword's pending ability (`Pending::keyword`), and facedown cards the observer saw
//! before they went facedown (`KZ_UNDER` with `KnownCard::entity`, `KZ_PLAY_REST`).
//!
//! Card indexes (`CardIx`) are rows of the card token table (`tokens::CardTokens`, crates/planner/data/card-tokens.json),
//! not engine card indexes; `obs` maps engine cards to them through the encoder's catalog ids.

pub mod effects;
pub mod model;
pub mod obs;
pub mod parts;
pub mod record;
pub mod tokens;

/// A row of the card token table.
pub type CardIx = u16;
/// No card (an empty move slot, a character at no location, a card the table lacks).
pub const NO_CARD: CardIx = u16::MAX;

/// The numbers describing a permanent in play, in order (docs/CARDNET.md, the checklist). Counts and stats are
/// scaled as the champion's encoder scales them (/10 for stats, /5 for lore and Challenger/Resist, /10 for Singer).
pub const ENTITY_DYN_NAMES: [&str; 40] = [
    "side_me", "type_character", "type_item", "type_location", "ready", "dry", "damage", "strength", "willpower",
    "will_left", "lore", "cost", "kw_evasive", "kw_ward", "kw_bodyguard", "kw_rush", "kw_support", "kw_reckless",
    "kw_alert", "challenger", "resist", "singer", "st_cant_quest", "st_cant_quest_next", "st_cant_challenge",
    "st_cant_be_challenged", "st_cant_ready", "st_cant_move", "st_end_banish", "st_barrier", "st_no_challenge_damage",
    "st_temp_shift", "st_boosted", "st_once_used", "st_may_challenge_ready", "under", "under_facedown", "at_location",
    "threatened", "free_kill",
];
pub const ENTITY_DYN: usize = ENTITY_DYN_NAMES.len();

/// No entity (a character at no location, a move without an actor or a target, a source no longer in play).
pub const NO_ENTITY: u16 = u16::MAX;
/// Not one of the source card's own abilities in the token table (for example an ability another card granted).
pub const NO_ABILITY: u8 = u8::MAX;
/// No known deck position.
pub const NO_POSITION: u8 = u8::MAX;
/// The hidden zones a known card may be in, as the engine's knowledge record names them (docs/KNOWLEDGE.md:
/// `KNOW_DECK`, `KNOW_HAND`, `KNOW_INK`, `KNOW_UNDER`, `KNOW_REST`): a deck, a hand, an inkwell, facedown under one of
/// its owner's permanents, facedown in its owner's Play zone out of play (a pile a Temporary card left, 8.10.8.5).
pub const KZ_DECK: u8 = 1;
pub const KZ_HAND: u8 = 2;
pub const KZ_INK: u8 = 4;
pub const KZ_UNDER: u8 = 8;
pub const KZ_PLAY_REST: u8 = 16;
/// Every `KZ_*` bit.
pub const KZ_ALL: u8 = KZ_DECK | KZ_HAND | KZ_INK | KZ_UNDER | KZ_PLAY_REST;

/// The keywords whose abilities can wait in the bag or resolve (`Pending::keyword`), by the card token table's keyword
/// names (its header tokens `kw=<keyword>`, which the network reads for such an ability).
pub const KEYWORDS: [&str; 14] = ["Shift", "Singer", "Sing Together", "Boost", "Evasive", "Challenger", "Bodyguard", "Ward", "Support",
                                  "Rush", "Resist", "Alert", "Reckless", "Adventurous"];
/// Not a keyword's ability.
pub const NO_KEYWORD: u8 = u8::MAX;
/// The index of keyword `name` in `KEYWORDS`, else `NO_KEYWORD`.
pub fn keyword_index(name: &str) -> u8 {
    KEYWORDS.iter().position(|k| *k == name).map_or(NO_KEYWORD, |i| i as u8)
}

/// A pick's place in the order, as the network reads it: one-hot over the first `PICK_ORDERS - 1` picks, then
/// "later" for every pick after them.
pub const PICK_ORDERS: usize = 5;
/// A pick's role: the decision bucket it answered (`Pick::role`, the move codes' context, `az::CTX` of them).
pub const PICK_ROLES: usize = crate::az::CTX;

/// The card multisets of an observation, in order (docs/CARDNET.md 2). Own hand (exact), both discards (public), and
/// for each player the cards whose place the observer does not know: `unseen_me` = own cards in no public zone, not in
/// hand and not in `Obs::known`; `unseen_opp` = the opponent's decklist (the approved open-decklist assumption) less
/// every card of theirs the observer has seen where it is or remembers (`Obs::known`).
pub const ZONE_NAMES: [&str; 5] = ["hand_me", "discard_me", "discard_opp", "unseen_me", "unseen_opp"];
pub const N_ZONES: usize = ZONE_NAMES.len();

/// The card slots of a move, in order (as `az::MoveCode`: src, dst, pick, about, aux).
pub const MOVE_CARDS: usize = 5;

/// One permanent in play.
#[derive(Clone, Debug, PartialEq)]
pub struct Entity {
    /// Its card.
    pub card: CardIx,
    /// Controlled by the observer.
    pub mine: bool,
    /// For a character at a location: that location's index in `Obs::entities` (the particular copy, with its own
    /// damage and statuses); else `NO_ENTITY`.
    pub at: u16,
    /// The public (faceup) cards under it, such as a Shift's base, one entry per card. Facedown cards are only
    /// counted (`dyn_`'s "under_facedown").
    pub under: Vec<CardIx>,
    /// `ENTITY_DYN_NAMES`, in order.
    pub dyn_: [f32; ENTITY_DYN],
}

/// A hidden card the observer knows or remembers (the engine's knowledge record, docs/KNOWLEDGE.md: a fact is one
/// zone, with its deck position, or the permanent it is facedown under; a float is several possible zones). Built from
/// what the observer saw, never from where the card really is.
#[derive(Clone, Debug, PartialEq)]
pub struct KnownCard {
    pub card: CardIx,
    /// Owned by the observer.
    pub mine: bool,
    /// `KZ_*` bits: the hidden zones it may be in (one for a fact).
    pub zones: u8,
    /// A fact in a deck: its position from the top (0 = the next draw); else `NO_POSITION`.
    pub position: u8,
    /// A fact facedown under a permanent: that permanent's index in `Obs::entities` (the particular copy); else
    /// `NO_ENTITY`.
    pub entity: u16,
}

/// A triggered ability waiting to resolve (the bag), or the one the current decision resolves.
#[derive(Clone, Debug, PartialEq)]
pub struct Pending {
    /// Its source card.
    pub card: CardIx,
    /// Which of the source card's abilities in the token table (`tokens::CardTokens::abilities`), else `NO_ABILITY`.
    pub ability: u8,
    /// The keyword whose ability it is (`KEYWORDS`: Support, printed or granted; Shift for a Temporary Shift's delayed
    /// return, 8.10.8.5), else `NO_KEYWORD`. The network reads the keyword's header token embedding where `ability`
    /// is `NO_ABILITY` (Support has no ability of its own in the token table).
    pub keyword: u8,
    /// Controlled by the observer.
    pub mine: bool,
    /// The source permanent's index in `Obs::entities` while it is in play, else `NO_ENTITY`.
    pub source: u16,
    /// The card the triggering event concerns (the character played, the one banished, the card drawn), else `NO_CARD`.
    pub subject: CardIx,
    /// That card's index in `Obs::entities` while it is in play, else `NO_ENTITY`.
    pub subject_entity: u16,
}

/// One pick of the decision being made: what the ability resolving has chosen so far.
#[derive(Clone, Debug, PartialEq)]
pub struct Pick {
    /// Its place in the order picked (0: the first).
    pub order: u8,
    /// The decision it answered: the choice context code in force when it was picked (`Game::choice_context`, the
    /// move codes' context, below `PICK_ROLES`). "Move damage from this character to that one" is two picks of
    /// different roles; their order and roles tell "from" and "to" apart.
    pub role: u8,
    pub card: CardIx,
    /// Its index in `Obs::entities` while that card is in play, else `NO_ENTITY`.
    pub entity: u16,
}

/// What the mover may know of a position (docs/CARDNET.md 2).
#[derive(Clone, Debug, PartialEq)]
pub struct Obs {
    /// `obs::SCALAR_NAMES`, in order.
    pub scalars: Vec<f32>,
    /// Every permanent in play, both sides, in a fixed order (the network pools them, so order changes nothing).
    pub entities: Vec<Entity>,
    /// `ZONE_NAMES`, in order: the cards of each zone, a card repeated once per copy; sorted, so order tells nothing.
    pub zones: [Vec<CardIx>; N_ZONES],
    /// Hidden cards the observer knows or remembers, with their possible zones and known deck positions; sorted.
    pub known: Vec<KnownCard>,
    /// The bag: triggered abilities waiting to resolve, in the bag's order.
    pub pending: Vec<Pending>,
    /// The ability the current decision resolves, if any.
    pub resolving: Option<Pending>,
    /// What the current decision has already picked, in the order picked, with each pick's role.
    pub picked: Vec<Pick>,
    /// None: legacy record did not capture effects; Some(empty): known no public effects.
    pub effects: Option<Vec<effects::Effect>>,
}

/// One legal move, as the policy reads it.
#[derive(Clone, Debug, PartialEq)]
pub struct MoveObs {
    /// `az::MoveCode::kind` (< `az::KINDS`).
    pub kind: u8,
    /// src, dst, pick, about, aux (`NO_CARD` where the move has none).
    pub cards: [CardIx; MOVE_CARDS],
    /// The permanent the move acts with (questing, challenging, singing, activating, moving) and the permanent it acts
    /// on (the challenged character, the Shift base, the chosen target), as indexes in `Obs::entities`, else
    /// `NO_ENTITY`: "quest with this copy", not "a copy of this card".
    pub actor: u16,
    pub target: u16,
    /// The move's numbers: v1 extras, the choice context one-hot, v2, v3 and v4 extras, then v5's effect preview
    /// when the network reads it (`move_nums`).
    pub nums: Vec<f32>,
}

/// How many numbers a move carries (`MoveObs::nums`).
pub fn move_nums(preview: bool) -> usize {
    use crate::az::{CTX, EXTRAS, EXTRAS2, EXTRAS3, EXTRAS4, EXTRAS5};
    EXTRAS + CTX + EXTRAS2 + EXTRAS3 + EXTRAS4 + if preview { EXTRAS5 } else { 0 }
}


/// Version 6: role-labelled participant links and explicit play-method semantics.
/// The CNR wire layout remains /5: the exact number of numeric entries identifies this
/// contract and a model header must explicitly stamp MOVE_CONTRACT_V6.
pub const MOVES_V6: u8 = 6;
pub const MOVE_CONTRACT_V6: &str = "role-participants/6";
pub const V6_METHOD_NAMES: [&str; 13] = ["how_cast", "how_shift", "how_duo", "how_sing", "how_sing_all", "how_together",
    "entry_exerted", "zone_hand", "zone_discard", "zone_under", "zone_deck", "permission_exerted", "semantic_choice_index"];
pub const V6_METHOD_NUMS: usize = V6_METHOD_NAMES.len();
pub const V6_ROLE_NAMES: [&str; 8] = ["origin", "base_first", "base_second", "singer", "chosen_singer", "cost", "source", "selected"];
pub const V6_ROLES: usize = V6_ROLE_NAMES.len();
pub const V6_ROLE_SLOTS: usize = lorcana_engine::MAX_SLOTS;
/// Serialized width; the last MAX_SLOTS entries are reference bitmasks, NOT numeric inputs.
pub fn move_nums_v6() -> usize { move_nums(false) + V6_METHOD_NUMS + V6_ROLE_SLOTS }
pub fn v6_numeric_nums() -> usize { move_nums(false) + V6_METHOD_NUMS }

/// Validate V6 role references. Masks are exact f16 integers (0..255); entry e
/// names entity e in Obs, never a referee slot. Unused entity entries must be 0.
pub fn check_v6_roles(m: &MoveObs, entities: usize) -> Result<(), String> {
    if m.nums.len() != move_nums_v6() { return Err("V6 move width differs".into()); }
    if entities > V6_ROLE_SLOTS { return Err("V6 entity count exceeds engine capacity".into()); }
    for (e, &x) in m.nums[v6_numeric_nums()..].iter().enumerate() {
        if !x.is_finite() || x < 0.0 || x > 255.0 || x.fract() != 0.0 || (e >= entities && x != 0.0) {
            return Err(format!("invalid V6 participant mask {x} at entity {e}/{entities}"));
        }
    }
    Ok(())
}

/// Every selected role/entity association, including every singer; no truncation.
pub fn v6_participants(m: &MoveObs) -> impl Iterator<Item = (usize, usize)> + '_ {
    m.nums[v6_numeric_nums()..].iter().enumerate().flat_map(|(e, &mask)|
        (0..V6_ROLES).filter_map(move |role| (((mask as u8) & (1u8 << role)) != 0).then_some((role, e))))
}
