//! Executable Core programs from the lab catalog.
//!
//! `data/executable.min.json` is baked into the binary. Each of the 1,227 Core
//! cards gets a real program: triggers, costs, selectors, and operations. The
//! rules engine runs those programs; it does not look up a file at startup.

use std::collections::HashMap;

use serde_json::Value;

use crate::card::Interner;
use crate::effect::*;

#[path = "lab_kind.rs"]
mod kind;
pub use kind::{kind_of, OpKind};

pub const EV_PLAYED: u8 = 0;
pub const EV_QUESTED: u8 = 1;
pub const EV_MOVED: u8 = 2;
pub const EV_UNDER: u8 = 3;
pub const EV_EXERTED: u8 = 4;
pub const EV_READIED: u8 = 5;
pub const EV_BANISHED: u8 = 6;
pub const EV_LEAVES: u8 = 7;
pub const EV_DRAW: u8 = 8;
pub const EV_DISCARDED: u8 = 9;
pub const EV_HEALED: u8 = 10;
pub const EV_SUNG: u8 = 11;
pub const EV_TURN_START: u8 = 12;
pub const EV_TURN_END: u8 = 13;
pub const EV_CHALLENGES: u8 = 14;
pub const EV_CHALLENGED: u8 = 15;
pub const EV_BANISH_IN: u8 = 16;
pub const EV_BANISHED_IN: u8 = 17;
pub const EV_DISCARD_ENTERED: u8 = 18;
pub const EV_DISCARD_LEFT: u8 = 19;
pub const EV_DROP: u8 = 20;
pub const EV_INKWELL: u8 = 21;
pub const EV_DAMAGE: u8 = 22;
pub const EV_BOOST: u8 = 23;
pub const EV_CHOSEN: u8 = 24;
pub const EV_SUPPORT: u8 = 25;
/// Python's "damage" event (events.py): damage counters were placed on a card, by any method
/// (dealt, put or moved); its player is the card's owner. "damage_dealt" (EV_DAMAGE) is the
/// separate event for damage an ability or challenge deals.
pub const EV_DAMAGED: u8 = 27;
/// Python's "cards_discard_entered" (engine.py `_to_discard`): one event per batch of cards put
/// into a discard together, after the "discard_entered" event of each card (Mamá Coco - Visiting
/// the Park: "Whenever you put 1 or more cards into your discard from your deck").
pub const EV_DISCARD_BATCH: u8 = 28;

/// Zones an event's cards came from (Python's `origin_zone` detail; `zone_of` codes): `Listen::origin`
/// and `EvDetail::origin`, set by `discard_batch` (The Torn Corner and Mamá Coco - Visiting the Park:
/// "into your discard from your deck").
pub const ORIGIN_DECK: u8 = 4;
/// Where dealt damage came from (Python's `origin` detail on "damage_dealt", damage_rules.py).
pub const DMG_ABILITY: u8 = 1;
pub const DMG_CHALLENGE: u8 = 2;
pub const DMG_COST: u8 = 3;

pub fn event_id(name: &str) -> u8 {
    event_code(name).unwrap_or_else(|| panic!("unknown lab event {name}"))
}

/// `event_id` for a name that may not be a lab event (the position loader reads the referee's
/// `turn_history`, which also holds events no program listens to).
pub fn event_code(name: &str) -> Option<u8> {
    Some(match name {
        "played" => EV_PLAYED,
        "quested" => EV_QUESTED,
        "moved" => EV_MOVED,
        "under_put" => EV_UNDER,
        "exerted" => EV_EXERTED,
        "readied" => EV_READIED,
        "banished" => EV_BANISHED,
        "leaves" => EV_LEAVES,
        "draw" => EV_DRAW,
        "discarded" => EV_DISCARDED,
        "healed" => EV_HEALED,
        "sung" => EV_SUNG,
        "turn_start" => EV_TURN_START,
        "turn_end" => EV_TURN_END,
        "challenges" => EV_CHALLENGES,
        "challenged" => EV_CHALLENGED,
        "banish_in_challenge" => EV_BANISH_IN,
        "banished_in_challenge" => EV_BANISHED_IN,
        "discard_entered" => EV_DISCARD_ENTERED,
        "cards_discard_entered" => EV_DISCARD_BATCH,
        "discard_left" => EV_DISCARD_LEFT,
        "drop_removed" => EV_DROP,
        "gain_drop" | "gain_drops" => 26,
        "inkwell_entered" => EV_INKWELL,
        "damage_dealt" => EV_DAMAGE,
        "damage" => EV_DAMAGED,
        "boost_used" => EV_BOOST,
        "chosen" => EV_CHOSEN,
        "support_chosen" => EV_SUPPORT,
        _ => return None,
    })
}

pub const TR_PLAYED: u8 = 0;
pub const TR_ACTION: u8 = 1;
pub const TR_ACTIVATE: u8 = 2;
pub const TR_LEAVES: u8 = 3;
pub const TR_PLAYED_OR_LEAVES: u8 = 4;
pub const TR_EVENT: u8 = 5;

const F_OPTIONAL: u32 = 1 << 0;
const F_EXERTED: u32 = 1 << 1;
const F_REVEAL: u32 = 1 << 2;
const F_ALL: u32 = 1 << 3;
const F_OTHER: u32 = 1 << 4;
const F_REQ_PREV: u32 = 1 << 5;
const F_NO_QUEST: u32 = 1 << 6;
const F_NO_CHALLENGE: u32 = 1 << 7;
pub const F_IGNORE_RESIST: u32 = 1 << 8;
const F_BANISH_SRC: u32 = 1 << 9;
const F_SHUFFLE: u32 = 1 << 10;
const F_SELF: u32 = 1 << 11;
/// `refill_hand`: discard down to the limit as well as draw up to it (Goliath - Clan Leader).
pub const F_DISCARD_EXCESS: u32 = 1 << 12;
/// `refill_hand`: the limit is the opponent's hand size (Woody & Buzz Lightyear - Best Buddies).
pub const F_OPPONENT_LIMIT: u32 = 1 << 13;
/// `recover_event` `reference: source`: the ability's own card, not the event's card.
pub const F_REF_SOURCE: u32 = 1 << 14;
/// `linked_same_name_banish` `exclude_target`: the chosen card itself stays (One and Only).
pub const F_EXCLUDE_TARGET: u32 = 1 << 15;
/// `refill_hand` `side: most`: the player or players with the most cards in hand (Search for Clues).
pub const SIDE_MOST: u8 = 5;
/// `side: nonactive`: the player whose turn it isn't (Python `1-s.active`; Baloo - Carefree Bear:
/// "Each player chooses and discards a card" is `discard_player` active, then nonactive).
pub const SIDE_NONACTIVE: u8 = 6;
/// `apply` with `permissions: {challenge_ready}`: the chosen character "can challenge ready
/// characters this turn" (Shere Khan - Khan Industries CEO, Lilo - Best Explorer Ever).
pub const F_MAY_CHALLENGE_READY: u32 = 1 << 27;
/// `ready` with `restriction_conditional` ("ready chosen character. If you do, they can't quest
/// …"): the restrictions apply only when the ready happened, that is the character was exerted
/// and is now ready (rules 5.1.1.1 and 6.1.5.1; engine.py `_apply_effect`, `performed or not
/// restriction_conditional`). Bit 28: bits 24, 29 and 30 are taken on other branches
/// (audit-ready-riders, audit-chosen-records, fix-timed-grants-and-legality).
pub const F_RESTRICT_IF_DONE: u32 = 1 << 28;
/// The op's program names a `selector` (not `target_filter` / `target_selector`): Python
/// `_choices` (engine.py) reads only `selector` for the first instruction's targets.
pub const F_SELECTOR: u32 = 1 << 31;
/// `LabStatic::kind` of a `target_requirement` (target_rules.py: "Opponents must choose this
/// character for actions and abilities if able").
pub const STATIC_TARGET_REQUIREMENT: u8 = 19;
/// `LabStatic::kind` of a `cannot_ready_hand_at_least` static ("If you have 3 or more cards in
/// your hand, this character can't ready": STONE BY DAY).
pub const STATIC_CANT_READY_HAND: u8 = 4;
/// `LabStatic::kind` of a `named_ability_loss` static (Angela - Night Warrior, ETERNAL NIGHT: "Your
/// Gargoyle characters lose the Stone by Day ability"; cost_patterns.py `named_ability_lost`).
pub const STATIC_NAMED_ABILITY_LOSS: u8 = 20;
/// `linked_apply_if` `under`: only a last chosen character with a card under it (Hana's Inkcaster).
/// Bit 29, used by no other flag (28 is `F_RESTRICT_IF_DONE`, 31 `F_SELECTOR`).
pub const F_UNDER_REQ: u32 = 1 << 29;
/// The op's ability is `false` in its card's `effect_chooses`: its text never chooses the cards it
/// picks, so they are selected, not chosen (docs/RULES-DECISIONS.md section 17: the glossary's
/// "requirement" sets "up to 2 chosen characters" against "a character"; 6.1.3.1 Example A; 6.7.3;
/// 8.15.2). Pluto - Rescue Dog's "one of your characters", Recovered Page's "one of your
/// characters or locations with Boost", I'm Never Not by Your Side's "any number of your
/// characters". A move's character and location are chosen all the same (rule 4.7.1):
/// `Game::pick_is_choice` decides. Bit 26, used by no other flag.
pub const F_NO_CHOICE: u32 = 1 << 26;

impl LabOp {
    /// Whether the text of this op's ability chooses the cards it picks (`F_NO_CHOICE` unset). A
    /// move chooses its characters and location whatever the text says (`Game::pick_is_choice`).
    pub fn chooses(&self) -> bool {
        self.flags & F_NO_CHOICE == 0
    }
}

#[derive(Clone, Copy, Debug)]
pub struct LabOp {
    pub kind: OpKind,
    pub amount: i16,
    pub qty: u16,
    pub sel: u16,
    pub dest_sel: u16,
    pub pred: u16,
    pub filt: u16,
    pub side: u8,
    pub stat: u8,
    pub dest: u8,
    pub zone: u8,
    pub dur: u8,
    pub method: u8,
    pub take: u8,
    pub count: u8,
    pub maximum: u8,
    pub flags: u32,
    pub kw: u16,
    pub kw_n: i8,
    /// `apply` `singing_bonus`: the target counts as having this much more cost to sing songs
    /// (Ancestral Guitar: "… counts as having +2 cost to sing songs this turn"; durations.py
    /// `add_timed`, rule 8.11.3).
    pub singing_bonus: i8,
    pub d_str: i16,
    pub d_wp: i16,
    pub d_lore: i16,
    pub child: u16,
    pub nchild: u16,
    pub else_at: u16,
    pub else_n: u16,
    pub b_char: u16,
    pub n_char: u8,
    pub b_item: u16,
    pub n_item: u8,
    pub b_act: u16,
    pub n_act: u8,
    pub b_loc: u16,
    pub n_loc: u8,
    pub restrict: u16,
    /// Index into `LabCatalog::reveals` for the look/reveal family (0 = none).
    pub ext: u16,
    /// Python `ref: last_target`: the op acts on the ability's last chosen character
    /// (`context['target']`), not on its source (Dinner Bell: "then banish them").
    pub ref_last: bool,
    /// `payment_modifier` `shift_only`: the discount is for the next character shifted.
    pub shift_only: bool,
    /// `zone_put_under` `mode: each_other`: a card from the top of the deck under each of your
    /// other characters (Python `zone_put_under_order`); `ward` is kept as Ward in `kw` with
    /// duration `next_start`.
    pub each_other: bool,
    /// Python `ref: event_subject`: the op acts on the card of the event that triggered the
    /// ability (`context['event']['event_uid']`), not on its source (Scrooge McDuck - Cavern
    /// Prospector: "put the top card of your deck facedown under them").
    pub ref_subject: bool,
    /// An `apply` op's `classifications` (one class id; Detective's Badge: "Chosen character gains
    /// Resist +1 and the Detective classification until the start of your next turn"), 0 = none.
    pub grant_class: u16,
    /// damage_rules.py `damage_choose_group` `exclude_event_subject`: the character the
    /// triggering event was about can't be chosen (Wasabi - Called into Battle: "… deals damage to
    /// another character in a challenge, deal damage … to another chosen character"; rules 6.1.2,
    /// 6.1.6).
    pub exclude_subject: bool,
    /// Python `faceup` on `zone_under_departed`: the cards go under faceup rather than facedown.
    pub faceup: bool,
    /// `damage` `damaged_amount`: the damage dealt instead when the chosen character already has
    /// damage (Air Drop: "If that character has damage, deal 5 damage instead"); 0 = none.
    pub damaged_amount: i16,
}

impl Default for LabOp {
    fn default() -> Self {
        Self {
            kind: OpKind::Draw,
            amount: 0,
            qty: 0,
            sel: 0,
            dest_sel: 0,
            pred: 0,
            filt: 0,
            side: 0,
            stat: 0,
            dest: 0,
            zone: 0,
            dur: 0,
            method: 0,
            take: 1,
            count: 1,
            maximum: 1,
            flags: 0,
            kw: 0,
            kw_n: 0,
            singing_bonus: 0,
            d_str: 0,
            d_wp: 0,
            d_lore: 0,
            child: 0,
            nchild: 0,
            else_at: 0,
            else_n: 0,
            b_char: 0,
            n_char: 0,
            b_item: 0,
            n_item: 0,
            b_act: 0,
            n_act: 0,
            b_loc: 0,
            n_loc: 0,
            restrict: 0,
            ext: 0,
            ref_last: false,
            shift_only: false,
            each_other: false,
            ref_subject: false,
            grant_class: 0,
            exclude_subject: false,
            faceup: false,
            damaged_amount: 0,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Listen {
    pub bits: u32,
    pub side: u8,
    pub during: u8,
    pub self_only: u8,
    pub other: u8,
    pub together: u8,
    pub here: u8,
    pub filt: u16,
    pub max_paid: u8,
    pub not_type: u8,
    pub victim_type: u8,
    pub other_type: u8,
    /// `by_owner` (events.py `event_matches`): the event's `by_owner` detail, the player who
    /// removed the damage, is the observer's player ("Whenever you remove damage from one of
    /// your characters"; the event's player is the character's owner).
    pub by_owner: u8,
    /// `defending` (event_patterns.py): the event's card is the defender of the challenge in
    /// progress ("When this character is challenged and banished").
    pub defending: u8,
    pub shifted_self: u8,
    /// "When you shift a character on top of this character" (Python `shifted_onto`,
    /// event_patterns.py): only the covered card itself observes that play (rule 4.3.4.2).
    pub shifted_onto: u8,
    pub in_discard: u8,
    pub cond: u16,
    /// Requirements on the event's card (Python `subject_*`, events.py `matches_extra_event`):
    /// a stat test (Russell - Senior Wilderness Explorer: "one of your characters with 4 ¤ or
    /// more"), a state (1 ready, 2 exerted, 3 damaged), cards under it.
    pub subj_stat: u8,
    pub subj_cmp: u8,
    pub subj_val: i8,
    pub subj_state: u8,
    pub subj_under: u8,
    /// `subject_keyword`: the event's card has this keyword now (Scrooge McDuck - Cavern
    /// Prospector: "Whenever you play a character or location with Boost").
    pub subj_kw: u16,
    /// Requirements on the other character of a challenge (Python `other_requirements`; Boo -
    /// Energetic Child: "challenges another character with 3 ¤ or less").
    pub has_other: u8,
    pub other_filt: u16,
    pub other_stat: u8,
    pub other_cmp: u8,
    pub other_val: i8,
    /// `alternatives` (Python events.py `event_matches`): the listener matches when any of these
    /// listeners does, `alt_n` of them from `LabCatalog::listens[alt]` (Héctor Rivera - Worldwide
    /// Sensation: his quest, or his first song of the turn; Elsa - Ice Artisan: playing her, or
    /// playing a location; rule 6.2.6). The other fields of a listener with alternatives are not
    /// read.
    pub alt: u16,
    pub alt_n: u8,
    /// `ordinal` (event_patterns.py `matches_extra_event`): the event must be the `ord_n`-th this
    /// turn of event `ord_ev` (0 = no ordinal), counting this turn's history rows by the event's
    /// player (or any player with `ord_any`), at the observer (`ord_here`), of the observer itself
    /// (`ord_src`) and whose card matches `ord_filt`. Belle - Exceptional Writer: "whenever you
    /// play a third action".
    pub ord_n: u8,
    pub ord_ev: u8,
    pub ord_any: u8,
    pub ord_here: u8,
    pub ord_src: u8,
    pub ord_filt: u16,
    /// `origin_zone` / `detail_equals: {origin_zone}`: the cards came from this zone (`zone_of`
    /// code; 0 = any; a zone with no code never matches). Mamá Coco - Visiting the Park and The
    /// Torn Corner: "into your discard from your deck".
    pub origin: u8,
    /// `choosing_source_types`: type bits of the card whose action or ability made the choice
    /// (0 = any). Tod - Knows All the Tricks: "chosen for an action or an item's ability".
    pub src_types: u8,
    /// "damage_dealt" details (damage_rules.py rows): `damage_source_owner` (the damage came from
    /// the observer's player), `detail_equals: {damage_source_type}` (type bit of the card that
    /// dealt it), `detail_equals: {origin}` (`DMG_*`), `by_source` (dealt by the observer itself).
    /// Merida - Formidable Archer: "Whenever one of your actions deals damage to an opposing
    /// character".
    pub dmg_src_owner: u8,
    pub dmg_src_type: u8,
    pub dmg_origin: u8,
    pub by_source: u8,
    /// The card's own play counts, besides `self_only` ("When you play this character", rule
    /// 4.3.4.1): Python `this_or_another` (Hera - Created by the Vine: "Whenever you play this or
    /// another Floodborn character"; the card's text names its own play, 1.2.1), or `alternatives`
    /// with a `self` part (Elsa - Ice Artisan: "When you play this character and whenever you play
    /// a location"). Without it a card never sees its own play: it is "played" once its cost is
    /// paid, before it enters play (4.3.3), and its abilities apply only in play (1.6.1).
    pub own_play: u8,
}

impl Default for Listen {
    fn default() -> Self {
        Self {
            bits: 0,
            side: 1,
            during: 0,
            self_only: 0,
            other: 0,
            together: 0,
            here: 0,
            filt: 0,
            max_paid: 255,
            not_type: 0,
            victim_type: 0,
            other_type: 0,
            by_owner: 0,
            defending: 0,
            shifted_self: 0,
            shifted_onto: 0,
            in_discard: 0,
            cond: 0,
            subj_stat: 0,
            subj_cmp: 0,
            subj_val: 0,
            subj_state: 0,
            subj_under: 0,
            subj_kw: 0,
            has_other: 0,
            other_filt: 0,
            other_stat: 0,
            other_cmp: 0,
            other_val: 0,
            alt: 0,
            alt_n: 0,
            ord_n: 0,
            ord_ev: 0,
            ord_any: 0,
            ord_here: 0,
            ord_src: 0,
            ord_filt: 0,
            origin: 0,
            src_types: 0,
            dmg_src_owner: 0,
            dmg_src_type: 0,
            dmg_origin: 0,
            by_source: 0,
            own_play: 0,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub struct LabEffect {
    pub trigger: u8,
    pub listen: Listen,
    pub ops: u16,
    pub nops: u16,
    pub optional: u8,
    pub cost_ink: u8,
    pub cost_exert: u8,
    /// The `extra` cost (at most one; `push_effect` refuses an `exert` atom, D13 item 5): 1 banish
    /// this card, 2 discard, 4 damage, 5 banish a
    /// chosen card of yours ("Banish chosen character of yours", "Banish one of your other
    /// items": Python `extra_cost_choices`, costs.py), which must match `cost_filt` (0 = any)
    /// and, with `cost_other`, not be this card, 6 reveal 2 cards with the same name in your
    /// hand (Merlin's Wand: `reveal_name_pair`, which binds the `revealed_name` fact).
    pub cost_extra: u8,
    pub cost_filt: u16,
    pub cost_other: bool,
    /// The banish cost (`cost_extra` 5) says "chosen" ("Banish chosen character of yours": Lonely
    /// Grave, Retro Evolution Device), so paying it chooses a card (rules 1.7.3, 6.1.3). "Banish
    /// one of your (other) …" (The Claw, Upgraded Chem Purse) compiles with an explicit `count`
    /// and chooses nothing. Python costs.py `cost_atom_chooses`.
    pub cost_chosen: bool,
    /// The damage a `damage` cost (`cost_extra` 4) deals to this card (Shere Khan - Fierce and
    /// Furious: "Deal 1 damage to this character").
    pub cost_amt: u8,
    pub alt_banish: u8,
    pub cond: u16,
    pub limit: u8,
}

#[derive(Clone, Copy, Debug)]
pub struct LabStatic {
    pub kind: u8,
    pub scope: u8,
    pub amount: i16,
    pub qty: u16,
    pub cond: u16,
    pub filt: u16,
    pub kw: u16,
    pub kw_n: i8,
    /// A numbered keyword's amount when it is a quantity, else 0 (`kw_n` holds a fixed amount):
    /// John Silver - Greedy Treasure Seeker "For each location you have in play, … gains Resist +1".
    pub kw_q: u16,
    /// `target_not_challenged`: the rule skips the defender of the current challenge
    /// (Hercules - Mighty Leader: "can't be dealt damage unless he's being challenged").
    pub not_challenged: u8,
    pub d_str: i16,
    pub d_wp: i16,
    pub d_lore: i16,
    pub str_q: u16,
    pub wp_q: u16,
    pub lore_q: u16,
    pub other: u8,
    pub exerted: u8,
    pub optional: u8,
    pub damage: u8,
    pub rule: u8,
    pub zone: u8,
    pub state: u8,
    pub eff: u16,
    pub n_eff: u8,
    pub class_id: u16,
    pub restrict: u16,
    /// Permission bits (LAB_MAY_*) a continuous static grants, as Python's `permitted` reads them.
    pub permit: u16,
    /// A `rule_modifier` restriction's `key` as a LAB_NO_* bit (static_rules.py `rule_restricted`).
    /// Kept apart from `restrict`, which `CardDb::card_rules` reads as the card's own restrictions.
    pub rule_restrict: u16,
    /// Entry statics: the entering card's test, in `CardMatch` form (Lady Tremaine - Scornful Snob).
    pub cm: u16,
    /// Action-tax statics: the turn actions that cost `amount` ink, as `LAB_NO_QUEST` /
    /// `LAB_NO_CHALLENGE` bits (RC - Remote-Controlled Car, choice_rules.py `turn_action_tax`).
    pub tax: u16,
    /// `shift_mode` statics: the bases the Shift takes (shift_rules.py `compile_shift_variant`),
    /// its cost in `amount`, a classification base in `class_id`.
    pub shift: ShiftKind,
    /// `shift_mode` statics: the ink drops removed as the alternate cost (`required_drops`).
    pub drops: u8,
    /// A rule's `during`: 1 its controller's turn, 2 each opponent's turn, 0 any turn
    /// (`first_damage_prevention`, whose `limit` is kept in `amount`).
    pub during: u8,
    /// A `challenge_ready_filter` rule's `target_filter`: the ready characters it may challenge.
    pub tfilt: u16,
    /// A payment modifier's uses per turn (0 = unlimited): engine.py `play_cost` skips it once
    /// `consume_static_payments` has counted that many plays (Grandmother Willow - Ancient
    /// Advisor: "Once during your turn, you pay 1 ⬡ less…").
    pub limit: u8,
    /// A continuous static's `classifications`: the class it gives the cards in its scope (Chief
    /// Bogo - Calling the Shots: "Your other characters gain the Detective classification"), 0 = none.
    pub grant_class: u16,
    /// `ability_name`, as an id in `LabCatalog::ability_names` (0 = none): the printed ability a
    /// `cannot_ready_hand_at_least` static is ("STONE BY DAY"), or the one a `named_ability_loss`
    /// static takes away ("Stone by Day"). Compared as cost_patterns.py `named_ability_lost`
    /// does: whitespace collapsed, case folded.
    pub ability: u16,
}

#[derive(Clone, Copy, Debug)]
pub struct LabCard {
    pub effects: u16,
    pub n_effects: u8,
    pub statics: u16,
    pub n_statics: u8,
    /// Our catalog's printed keywords, one bit per `KW_NAMES` entry.
    pub kw_mask: u32,
    /// Our catalog's printed names (`printed_names` in the export), in `LabCatalog::card_names`.
    pub names_at: u32,
    pub n_names: u8,
}

/// Keyword names as our catalog writes them (the keys of a card's `keywords`).
pub const KW_NAMES: [&str; 16] = [
    "Shift", "Evasive", "Boost", "Singer", "Ward", "Bodyguard", "Support", "Rush", "Challenger", "Sing Together",
    "Resist", "Alert", "Reckless", "Adventurous", "Vanish", "Voiceless",
];

pub fn kw_name_bit(name: &str) -> u32 {
    KW_NAMES.iter().position(|k| *k == name).map(|i| 1u32 << i).unwrap_or(0)
}

/// A test on a card outside play (deck, hand, discard), with the Python engine's
/// `card_matches` semantics (resolution.py): every field present must hold, `any_of` needs one
/// alternative. `not_type` is honoured only where Python uses `_reveal_matches` (revealed hands).
#[derive(Clone, Debug, Default)]
pub struct CardMatch {
    pub any_of: Vec<u16>,
    pub ctype: Option<CType>,
    pub not_type: Option<CType>,
    pub class_id: Option<u16>,
    /// Some(0) when the keyword is unknown: such a test never holds, as in Python.
    pub kw: Option<u32>,
    pub color: Option<u8>,
    pub exact_cost: Option<u8>,
    pub min_cost: Option<u8>,
    pub max_cost: Option<u8>,
    pub names: Vec<u16>,
}

/// The look/reveal family (`look`, `reveal_*`), read field by field as reveal_rules.py and
/// resolution.py read them. See `lab_reveal.rs`.
#[derive(Clone, Copy, Debug, Default)]
pub struct RevealSpec {
    pub count: i16,
    pub count_qty: u16,
    pub take: u8,
    pub filter: u16,
    /// 0 none (Python `None`), 1 hand, 2 play, 3 deck_top, 4 deck_either.
    pub dest: u8,
    pub optional_take: bool,
    /// `look`: may stop taking (default true).
    pub optional: bool,
    /// `look`: taken cards are revealed.
    pub reveal: bool,
    /// 0 bottom (or absent), 1 top, 2 either, 3 choose_top, 4 inkwell, 5 discard, 6 top_or_discard.
    pub rest: u8,
    pub has_rest: bool,
    pub on_miss_bottom: bool,
    pub on_decline_bottom: bool,
    pub shuffle_before: bool,
    pub shuffle: bool,
    pub highest_cost: bool,
    pub draw_colors: bool,
    pub reward_lore: u8,
    pub exerted: bool,
    /// 0 own, 1 opponent, 2 any.
    pub side: u8,
    pub quota_filter: [u16; 2],
    pub quota_count: [u8; 2],
    pub n_quotas: u8,
    pub reveal_take: bool,
    pub private: bool,
    pub discard: bool,
    pub discard_all: bool,
    pub chooser_recipient: bool,
    pub lore: u8,
    /// 0 none, 1 after a successful search, 2 always.
    pub search_shuffle: u8,
    pub optional_look: bool,
    /// `reveal_name_pair`: the characters that may be chosen (another character, either side).
    pub sel: u16,
    /// `zone_card`: from which zone (`zone_of`), to where (1 top, 2 under, 3 inkwell, 4 hand,
    /// 5 discard, 6 deck = bottom), gain the card's lore, repeat for all, faceup under.
    pub zc_zone: u8,
    pub zc_dest: u8,
    pub zc_reward: bool,
    pub zc_all: bool,
    pub zc_faceup: bool,
    /// `playrule_instruction` / `play_free`: zones (bit 1 hand, 2 discard, 4 deck), free, may
    /// play, may shift, may decline, played by the chosen target's owner.
    pub pr_zones: u8,
    pub pr_free: bool,
    pub pr_allow_play: bool,
    pub pr_allow_shift: bool,
    pub pr_optional: bool,
    pub pr_recipient: bool,
    /// `playrule_top`: the player may first decline to reveal the top card, and a card not played
    /// goes to the bottom of the deck instead of the discard (Fairy Godmother - Magical Benefactor).
    pub pr_optional_reveal: bool,
    pub pr_decline_bottom: bool,
    /// `after_play: rush_end_banish` (Mystical Inkcaster): the played character gains Rush and is
    /// banished at the end of its player's turn by the effect in `spawn_eff`.
    pub pr_rush_end_banish: bool,
    /// `after_play: singers_move` (People Gonna Come Here: "Play a location from your hand or
    /// discard for free. If a character sang this song, you may move them to that location for
    /// free"): once the location is in play, each character that sang the song may move to it for
    /// free (play_rules.py `_offer_singer_move`; `lab_play_rule`, `PR_SINGER_MOVE`).
    pub pr_singers_move: bool,
    /// `playrule_permission`: characters played this way lock their names for the turn (Remember Me).
    pub pr_name_lock: bool,
    /// `cleanup_bottom`: an action played this way goes to the bottom of its owner's deck instead
    /// of into the discard once it has resolved (play_rules.py `route_play_cleanup`; Max Goof -
    /// Chart Topper, Lady Tremaine - Sinister Socialite).
    pub pr_cleanup_bottom: bool,
    /// `instance_event_field`: only the exact card of the triggering event may be played ("this
    /// character", "that character": Mother Gothel - Evil as Ever, Rapunzel & Flynn Rider -
    /// Unlikely Pair; play_rules.py `exact_instance`), found by its discard serial
    /// (`Game::pr_exact_ok`).
    pub pr_exact_event: bool,
    /// `instance_context_field` (`recovered_instance`): only the card this ability returned to
    /// the hand (Widow Tweed - Kindly Soul: "If that character is named Tod, you may play him").
    pub pr_exact_ctx: bool,
    /// `instances_context_field` (`discarded_cards`): only the cards this ability discarded (Tiana
    /// - Party Hostess: "If you discarded a location card this way, you may play it").
    pub pr_exact_ctxs: bool,
    /// `cost_card_max_cost`: the card played costs at most this much more than the character
    /// banished to pay the ability's cost (Retro Evolution Device; Python `banished_cost_card`).
    pub pr_cost_card_max: Option<u8>,
    /// Python `instances_event_field: under_instances`: only the cards that were under the
    /// ability's card when it left play may be played (Sulley & Boo - Scare Buddies: "if any of the
    /// cards that were under them are character cards, you may play those characters").
    pub pr_under_instances: bool,
    /// Python `play_all`: after each play, the next of those cards is played, until none is left.
    pub pr_play_all: bool,
    /// `target_names` / `target_max_cost` (play_rules.py `start_play_rule`, `context['target_card']`):
    /// the card played shares a printed name with the card this ability chose earlier (Vine Pod:
    /// "a character with the same name as that character"), or costs at most that card's cost plus
    /// this (Ursula - Voice Stealer: "cost equal to or less than the exerted character's cost");
    /// with no chosen card nothing can be played.
    pub pr_target_names: bool,
    pub pr_target_max: Option<i8>,
    /// `spawn_trigger`: the temporary triggered ability (an index into `effects`), tied to the
    /// chosen character, firing once, lasting this turn.
    pub spawn_eff: u16,
    pub spawn_bind: bool,
    pub spawn_once: bool,
    pub spawn_this_turn: bool,
    /// `apply` with `effects`: the triggered abilities the character gains for the duration
    /// (durations.py `add_timed`; Mulan - Martial Arts Master, Hero Work), the first one's index
    /// into `effects` and how many.
    pub grant_eff: u16,
    pub grant_n: u8,
    /// `move_damage`: exactly the amount (when there is enough), not "up to".
    pub md_exact: bool,
    /// `move_damage` `all`: "move all damage from X" moves every damage counter on X, the chosen
    /// card the damage moves from (rule 1.9.2.4; Isabela Madrigal - Perfectly in Control's FEEL
    /// BETTER), not a number read from this card.
    pub md_all: bool,
    /// `linked_banish_draw`: cards drawn instead when the banished character had a card under it.
    pub lb_under: i16,
    /// `move_free`: the locations allowed (filter), not the current one, only the source
    /// location, and moving the source character itself (its selector is in `sel`).
    pub mv_loc: u16,
    pub mv_diff: bool,
    pub mv_ref_source: bool,
    pub mv_self: bool,
    /// `move_free` or `move_group` with a `location_reference` (the source or the event's
    /// location): the location is named, not chosen. Python `resume_movement` moves to it at once
    /// (`_movement_complete`), asks no location and records no "chosen" for it.
    pub mv_fixed_loc: bool,
    /// `move_from_here`: a character of yours at the source location moves to another location
    /// of yours (Carl's House - Flying High; Python `start_movement`).
    pub mv_here: bool,
    /// `zone_transform`: how many cards, "up to", lore when complete (zone and destination
    /// reuse `zc_zone` / `zc_dest`).
    pub zt_count: u8,
    pub zt_up_to: bool,
    pub zt_reward_lore: u8,
    /// `zone_transform` of "this card" (the source, after it left play).
    pub zt_ref_source: bool,
    /// `zone_transform` of "that card" (the event's card: The Horned King - Wicked Ruler).
    pub zt_ref_event: bool,
    /// `zone_transform` `played_this_turn`: only cards the controller played this turn (Aurora -
    /// Delightful Musician).
    pub zt_played: bool,
    /// `zone_transform` `minimum_stat`: the printed stat (`stat_of`) is at least the value (Chip -
    /// Retrieval Expert); 0 none.
    pub zt_min_stat: u8,
    pub zt_min_val: i8,
    /// `zone_transform` `destination_if`: the condition and the destinations (`zc_dest` codes)
    /// when it holds and when not (Pluto - Clever Cluefinder); `zt_if` 0 none.
    pub zt_if: u16,
    pub zt_then: u8,
    pub zt_else: u8,
    /// `zone_transform` `chooser_side`: 1 the active, 2 the nonactive player chooses from their
    /// own zone (Kida - Crystal Scion); 0 the controller.
    pub zt_chooser: u8,
    /// `damage_payment`: ink paid.
    pub dp_ink: u8,
    /// `recover` of "another" card: not the source's own card (Alien - True Believer).
    pub rc_other: bool,
    /// `move_group`: the other character may be skipped; its bonus needs a complete move; the
    /// bonus (strength, willpower, lore this turn).
    pub mg_optional_other: bool,
    pub mg_requires_complete: bool,
    pub mg_d: [i8; 3],
    /// `move_free` / `move_group` with `location_reference: event`: the only location is the
    /// event's (the location just played, or the one the event's character moved to). Python
    /// `_movement_locations`.
    pub mv_ref_event: bool,
    /// `move_many` (The Game's Afoot!): at most this many characters; the location's Resist bonus
    /// (`location_modifiers`) and whether it lasts until the start of the controller's next turn
    /// (`location_duration: next_start`) rather than this turn.
    pub mm_max: u8,
    pub mm_resist: i8,
    pub mm_next_start: bool,
    /// `count_if_drop`: how many cards instead when the action was played with an ink drop
    /// (Intense Research: "If you removed an ink drop to play this action, look at the top 5
    /// cards of your deck instead"); 0 = none.
    pub count_drop: i16,
    /// `zone_permanent_choice` `reward_if_hero`: the classification a card returned this way must
    /// have for the reward operations (in the op's `child`) to happen (Super Relocation Program:
    /// "If you returned a Hero character this way, draw 2 cards"); 0 none. The pick count, "up
    /// to" and `chooser_side` reuse `zt_count`, `zt_up_to` and `zt_chooser`.
    pub pc_class: u16,
}

#[derive(Clone, Copy, Debug)]
pub struct CardFilt {
    pub types: u8,
    pub side: u8,
    pub state: u8,
    pub other: u8,
    pub self_only: u8,
    pub class_id: u16,
    pub kw: u16,
    pub name_id: u16,
    pub name2: u16,
    /// "not named X" (Python `targets` skips a card whose printed names include a `not_names` entry).
    pub not_name: u16,
    pub max_cost: u8,
    pub min_cost: u8,
    pub exact_cost: u8,
    pub song: u8,
    pub under: u8,
    /// At the source location (Python `at_source`).
    pub at_source: u8,
    /// At any location (Python `at_location`).
    pub at_loc: u8,
    pub color: u8,
    pub not_type: u8,
    pub stat: u8,
    pub cmp: u8,
    pub stat_n: i8,
    /// Alternatives: `filt_alts[alt..alt + alt_n]` (LabCatalog), each a filter id.
    pub alt: u16,
    pub alt_n: u8,
    /// 1 for a filter's `any_of`, which Python `card_matches` / `_pr_definition_matches` AND with
    /// every other key ("a character, item, or location card with cost 6 or less"); 0 for a
    /// selector's `alternatives`, which engine.py `targets` reads as the union of its children alone.
    pub alt_all: u8,
}

impl Default for CardFilt {
    fn default() -> Self {
        Self {
            types: 0,
            side: 0,
            state: 0,
            other: 0,
            self_only: 0,
            class_id: 0,
            kw: 0,
            name_id: 0,
            name2: 0,
            not_name: 0,
            max_cost: 255,
            min_cost: 0,
            exact_cost: 255,
            song: 0,
            under: 0,
            at_source: 0,
            at_loc: 0,
            color: 0,
            not_type: 0,
            stat: 0,
            cmp: 0,
            stat_n: 0,
            alt: 0,
            alt_n: 0,
            alt_all: 0,
        }
    }
}

#[derive(Clone, Copy, Debug)]
pub enum Qty {
    Num(i16),
    Mul(i16, u16),
    Min(u16, u16),
    Add(u16, u16),
    SourceStat(u8),
    SourceDamage,
    Under,
    Ctx(u8),
    Count(u16),
    Board(u16),
    Hist(u16),
    Player(u8, u8),
}

/// Count / board description. `mode` 0 = zone count, 1 = board, 2 = history.
#[derive(Clone, Copy, Debug)]
pub struct CountSpec {
    pub mode: u8,
    pub zone: u8,
    pub side: u8,
    pub filt: u16,
    pub event: u8,
    pub other: u8,
    pub source: u8,
    pub distinct: u8,
    pub state: u8,
    pub at_source: u8,
    /// "with a card under them": predicate_rules.py `_pr_board` skips board cards with no cards under.
    pub under: u8,
    /// History counts: only rows whose `by_owner` detail is the counting player (predicate_rules.py
    /// `pr_history_count`; Julieta's Arepas: "if you removed damage from a character this turn").
    pub by_owner: u8,
}

#[derive(Clone, Copy, Debug)]
pub enum Pred {
    Yes,
    Not(u16),
    And(u16, u16),
    Or(u16, u16),
    Cmp(u16, u16, u8),
    HasUnder,
    Undamaged,
    Damaged,
    AtLoc,
    Shifted,
    Exerted,
    YourTurn,
    OppTurn,
    OppHand,
    HasDrop,
    InkExerted,
    PlayedDrop,
    HighestCost,
    Sung,
    ExertedHere,
    /// predicate_rules.py `pr_unique_event_name`: the card the event is about "has a different
    /// name than each other" card of this type (a `type_bit`) its controller has in play.
    UniqueName(u8),
    /// predicate_rules.py `pr_event_name_in_discard`: the card the event is about "has the same
    /// name as another card in your discard".
    NameInDiscard,
    Challenged,
    History(u16),
    PlayerCmp(u8),
    DiscardSong,
    /// The "if" of "If [those cards are X], you may play them" (Python
    /// `bound_play_condition_holds`): one of the cards a play instruction is bound to (`BOUND_*`)
    /// matches its filter (a `CardMatch` index; `Game::bound_cards_match`). Rule 6.7.2.1 checks it
    /// before the "may" (6.1.4) is offered; while it is false the effect doesn't apply (6.1.16.2).
    Bound(u8, u16),
}

/// What a bound play instruction plays (`Pred::Bound`, `bound_of`): the card the ability returned
/// from the discard (Python `instance_context_field: recovered_instance`; Widow Tweed - Kindly
/// Soul), the cards it discarded (`instances_context_field: discarded_cards`; Tiana - Party
/// Hostess), or the cards that were under its source as it left play (`instances_event_field:
/// under_instances`; Sulley & Boo - Scare Buddies).
pub const BOUND_RECOVERED: u8 = 1;
pub const BOUND_DISCARDED: u8 = 2;
pub const BOUND_UNDER: u8 = 3;

#[derive(Clone, Debug)]
pub struct LabCatalog {
    /// Original executable definitions, aligned with compiled tables. Read-only neural semantics, never rules state.
    pub effect_defs: Vec<Value>,
    pub static_defs: Vec<Value>,
    pub filter_defs: Vec<Value>,
    pub match_defs: Vec<Value>,
    pub cards: Vec<LabCard>,
    pub by_label: HashMap<String, u16>,
    /// Each card's label exactly as our catalog prints it (the Rust card list differs in a few capitals).
    pub labels: Vec<String>,
    pub effects: Vec<LabEffect>,
    pub statics: Vec<LabStatic>,
    pub ops: Vec<LabOp>,
    pub reveals: Vec<RevealSpec>,
    pub cmatch: Vec<CardMatch>,
    pub card_names: Vec<u16>,
    /// Abilities created by `spawn_trigger`, parsed after every card so they never count as a
    /// card's own abilities: (index into `reveals`, the ability).
    pub pending_spawn: Vec<(usize, Value)>,
    /// Abilities an `apply` grants for a time, parsed after every card for the same reason:
    /// (index into `reveals`, the abilities).
    pub pending_grant: Vec<(usize, Vec<Value>)>,
    pub filts: Vec<CardFilt>,
    /// The alternatives of each `CardFilt` with `any_of` / `alternatives` (its `alt`, `alt_n`).
    pub filt_alts: Vec<u16>,
    pub qtys: Vec<Qty>,
    pub counts: Vec<CountSpec>,
    pub preds: Vec<Pred>,
    /// The alternatives of listeners (`Listen::alt`).
    pub listens: Vec<Listen>,
    /// Printed ability names that statics refer to (`LabStatic::ability`), kept apart from card
    /// names so that no "name a card" choice ever sees them.
    pub ability_names: Interner,
}

impl LabCatalog {
    pub fn empty() -> Self {
        Self {
            effect_defs: Vec::new(), static_defs: Vec::new(), filter_defs: vec![Value::Null], match_defs: vec![Value::Null],
            cards: Vec::new(),
            by_label: HashMap::new(),
            labels: Vec::new(),
            effects: Vec::new(),
            statics: Vec::new(),
            ops: Vec::new(),
            reveals: vec![RevealSpec::default()],
            cmatch: vec![CardMatch::default()],
            card_names: Vec::new(),
            pending_spawn: Vec::new(),
            pending_grant: Vec::new(),
            filts: vec![CardFilt::default()],
            filt_alts: Vec::new(),
            qtys: vec![Qty::Num(0)],
            counts: Vec::new(),
            preds: vec![Pred::Yes],
            listens: Vec::new(),
            ability_names: Interner::new(),
        }
    }

    pub fn parse(text: &str, names: &mut Interner, classes: &mut Interner) -> Self {
        let value: Value = serde_json::from_str(text).expect("executable catalog");
        let mut cat = Self::empty();
        let cards = value.get("cards").and_then(|v| v.as_array()).expect("cards");
        for card in cards {
            let label = card.get("label").and_then(|v| v.as_str()).unwrap_or("");
            let ix = cat.cards.len() as u16;
            cat.by_label.insert(label.to_lowercase(), ix);
            cat.labels.push(label.to_string());
            let effect_at = cat.effects.len() as u16;
            // `effect_chooses` (tools/export_cards.py, Python chosen_rules.text_chooses), one flag
            // per effect: false when the ability's text never says "choose" or "chosen" of a card
            // in play, so no card it picks is chosen (docs/RULES-DECISIONS.md section 17), a move's
            // character and location aside (rule 4.7.1; `Game::pick_is_choice`). Every op parsed
            // for that effect, nested ones too, carries `F_NO_CHOICE`.
            let chooses = card.get("effect_chooses").and_then(|v| v.as_array());
            if let Some(list) = card.get("effects").and_then(|v| v.as_array()) {
                for (k, effect) in list.iter().enumerate() {
                    let op_at = cat.ops.len();
                    cat.push_effect(effect, names, classes);
                    if chooses.and_then(|c| c.get(k)).and_then(|c| c.as_bool()) == Some(false) {
                        for op in &mut cat.ops[op_at..] {
                            op.flags |= F_NO_CHOICE;
                        }
                    }
                }
            }
            let n_effects = (cat.effects.len() as u16 - effect_at) as u8;
            let static_at = cat.statics.len() as u16;
            if let Some(list) = card.get("statics").and_then(|v| v.as_array()) {
                for stat in list {
                    cat.push_static(stat, names, classes);
                }
            }
            let n_statics = (cat.statics.len() as u16 - static_at) as u8;
            let kw_mask = card
                .get("keywords")
                .and_then(|k| k.as_object())
                .map(|m| m.keys().fold(0u32, |acc, k| acc | kw_name_bit(k)))
                .unwrap_or(0);
            let names_at = cat.card_names.len() as u32;
            if let Some(list) = card.get("printed_names").and_then(|v| v.as_array()) {
                for n in list.iter().filter_map(|n| n.as_str()) {
                    let id = names.intern(n);
                    cat.card_names.push(id);
                }
            }
            let n_names = (cat.card_names.len() as u32 - names_at) as u8;
            cat.cards.push(LabCard {
                effects: effect_at,
                n_effects,
                statics: static_at,
                n_statics,
                kw_mask,
                names_at,
                n_names,
            });
        }
        // A spawned or granted ability may hold another spawn or grant: parse until none is left.
        loop {
            if let Some((ix, effect)) = cat.pending_spawn.pop() {
                let ei = cat.push_effect(&effect, names, classes);
                cat.reveals[ix].spawn_eff = ei;
                continue;
            }
            if cat.pending_grant.is_empty() {
                break;
            }
            // One grant's abilities are pushed together, so they are `grant_n` in a row (a nested
            // spawn or grant only queues itself here).
            for (ix, list) in std::mem::take(&mut cat.pending_grant) {
                let first = cat.effects.len() as u16;
                for effect in &list {
                    cat.push_effect(effect, names, classes);
                }
                cat.reveals[ix].grant_eff = first;
                cat.reveals[ix].grant_n = (cat.effects.len() as u16 - first) as u8;
            }
        }
        assert_eq!(cat.effect_defs.len(),cat.effects.len(),"public effect definition alignment");
        assert_eq!(cat.static_defs.len(),cat.statics.len(),"public static definition alignment");
        assert_eq!(cat.filter_defs.len(),cat.filts.len(),"public filter definition alignment");
        assert_eq!(cat.match_defs.len(),cat.cmatch.len(),"public match definition alignment");
        cat
    }

    fn push_effect(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        let ix = self.effects.len() as u16;
        let trigger = match v.get("trigger").and_then(|t| t.as_str()).unwrap_or("") {
            "played" => TR_PLAYED,
            "action" => TR_ACTION,
            "activate" => TR_ACTIVATE,
            "leaves" => TR_LEAVES,
            "played_or_leaves" => TR_PLAYED_OR_LEAVES,
            _ => TR_EVENT,
        };
        let (ops, nops) = self.parse_list(v.get("operations"), names, classes);
        let mut cond = self.parse_pred_opt(v.get("condition"), names, classes);
        // An "if" on the cards its play instruction is bound to is checked with its condition, as
        // it resolves and before its "may" is offered (6.2.4, 6.7.2.1; `begin_lab_from`). Sulley &
        // Boo - Scare Buddies: "When this character is banished, if any of the cards that were
        // under them are character cards, you may play those characters from your discard for
        // free."
        let bound = self.bound_play_pred(v.get("operations"), true, names, classes);
        if bound != 0 {
            cond = if cond == 0 {
                bound
            } else {
                let ix = self.preds.len() as u16;
                self.preds.push(Pred::And(cond, bound));
                ix
            };
        }
        let listen = self.parse_listen(v.get("listen"), names, classes);
        let cost = v.get("cost");
        let cost_ink = cost.and_then(|c| c.get("ink")).and_then(|n| n.as_u64()).unwrap_or(0) as u8;
        let cost_exert = cost.and_then(|c| c.get("exert")).and_then(|n| n.as_bool()).unwrap_or(false) as u8;
        let extra = cost.and_then(|c| c.get("extra")).and_then(|e| e.as_array());
        // A cost must be paid in full (1.5.3; 1.5.2, 4.4.3.4). `LabEffect` pays one extra-cost atom
        // of the kinds below, never an `exert` atom ("⟳ one of your characters", which Python's
        // `pay_extra_costs` exerts), and nothing else in `cost` beyond ink and ⟳ of this card. A
        // program with a cost Rust doesn't pay stops the catalog from loading rather than having
        // that cost waived (D13 item 5). No Core effect has one.
        if let Some(keys) = cost.and_then(|c| c.as_object()) {
            for key in keys.keys() {
                assert!(matches!(key.as_str(), "ink" | "exert" | "extra"), "D13: a cost with {key:?}, which Rust doesn't pay (1.5.3): {v}");
            }
        }
        if let Some(atoms) = extra {
            assert!(atoms.len() <= 1, "D13: {} extra-cost atoms; Rust pays only one (1.5.3): {v}", atoms.len());
            for atom in atoms {
                let kind = atom.get("kind").and_then(|k| k.as_str()).unwrap_or("");
                assert!(
                    matches!(kind, "banish" | "discard" | "damage" | "reveal_name_pair"),
                    "D13: an extra-cost atom of kind {kind:?}, which Rust doesn't pay (1.5.3): {v}"
                );
                // A banish or discard atom is paid with one card: the one this card is, or one
                // chosen (`cost_banish_pool`, ACT_DISCARD), any card of the hand for a discard.
                // Python `extra_cost_choices` pays `count` cards matching `filter`. A larger count,
                // or a discard that only some hand cards can pay, would be paid with too few cards
                // or the wrong ones, so it stops the loading instead (1.5.3; D13 item 5's
                // residual). Every Core banish and discard atom has count 1 and no discard filter.
                if matches!(kind, "banish" | "discard") {
                    let count = atom.get("count").map_or(Some(1), |n| n.as_u64());
                    assert!(
                        count == Some(1),
                        "D13: a {kind} extra-cost atom with count {:?}; Rust pays exactly one card (1.5.3): {v}",
                        atom.get("count")
                    );
                }
                if kind == "discard" {
                    let open = atom.get("filter").map_or(true, |f| f.is_null() || f.as_object().is_some_and(|o| o.is_empty()));
                    assert!(open, "D13: a discard extra-cost atom with a filter; Rust lets any hand card pay it (1.5.3): {v}");
                }
            }
        }
        let first = extra.and_then(|a| a.first());
        // Python `extra_cost_choices` (costs.py): a banish atom with `self` banishes this card;
        // without it, a chosen card of yours matching `filter` (not this one when `other`).
        let cost_extra = first
            .and_then(|e| e.get("kind"))
            .and_then(|k| k.as_str())
            .map(|k| match k {
                "banish" if first.is_some_and(|e| flag(e, "self")) => 1,
                "banish" => 5,
                "discard" => 2,
                "damage" => 4,
                "reveal_name_pair" => 6,
                _ => 0,
            })
            .unwrap_or(0);
        let cost_filt = if cost_extra == 5 { self.parse_filt_opt(first.and_then(|e| e.get("filter")), names, classes) } else { 0 };
        let cost_other = cost_extra == 5 && first.is_some_and(|e| flag(e, "other"));
        let cost_chosen = cost_extra == 5
            && first.is_some_and(|e| match e.get("chosen").and_then(|c| c.as_bool()) {
                Some(chosen) => chosen,
                None => e.get("count").is_none(),
            });
        let cost_amt = if cost_extra == 4 { first.and_then(|e| e.get("amount")).and_then(|n| n.as_u64()).unwrap_or(1) as u8 } else { 0 };
        let alt = v.get("alternative").and_then(|a| a.as_str()) == Some("banish_source");
        self.effect_defs.push(v.clone());
        self.effects.push(LabEffect {
            trigger,
            listen,
            ops,
            nops,
            optional: v.get("optional").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
            cost_ink,
            cost_exert,
            cost_extra,
            cost_filt,
            cost_other,
            cost_chosen,
            cost_amt,
            alt_banish: alt as u8,
            cond,
            limit: v.get("limit").and_then(|n| n.as_u64()).unwrap_or(0) as u8,
        });
        ix
    }

    fn push_static(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) {
        let kind = match v.get("static").and_then(|s| s.as_str()).unwrap_or("") {
            "continuous" => 1,
            "payment_modifier" => 2,
            "entry" => 3,
            "cannot_ready_hand_at_least" => STATIC_CANT_READY_HAND,
            "ink_permission" => 5,
            "underdog_discount" => 6,
            "shift_discount" => 7,
            "rule_modifier" => 8,
            "play_rule" => 9,
            "move_payment" => 10,
            "banish_replacement" => 11,
            "ink_entry" => 12,
            "ink_drop_replacement" => 13,
            "shift_mode" => 14,
            "shift_option" => 15,
            "challenge_damage_stat" => 16,
            "first_damage_prevention" => 17,
            "action_tax" => 18,
            "target_requirement" => STATIC_TARGET_REQUIREMENT,
            "named_ability_loss" => STATIC_NAMED_ABILITY_LOSS,
            _ => 0,
        };
        let mut scope = match v.get("scope").and_then(|s| s.as_str()).unwrap_or("self") {
            "friendly" => 1,
            "opposing" => 2,
            "here" => 3,
            "same_location" => 4,
            // static_rules.py `_rule_applies`: "any" checks no controller (Hans - Brazen
            // Manipulator: "King and Queen characters can't quest").
            "any" => 5,
            _ => 0,
        };
        // An `ink_entry` rule names its inkwells by `side` (ink_rules.py `ink_enters_exerted`).
        if kind == 12 && v.get("side").and_then(|s| s.as_str()) == Some("opponent") {
            scope = 2;
        }
        let (d_str, str_q) = self.change(v, "strength", names, classes);
        let (d_wp, wp_q) = self.change(v, "willpower", names, classes);
        let (d_lore, lore_q) = self.change(v, "lore", names, classes);
        let (kw, kw_n) = keywords_of(v.get("keywords"));
        // engine.py `keywords` evaluates a keyword amount given as a quantity (`self.quantity`).
        let kw_value = v
            .get("keywords")
            .and_then(|k| k.as_object())
            .and_then(|obj| obj.iter().find(|(k, val)| matches!(k.as_str(), "Challenger" | "Resist" | "Singer") && val.is_object()))
            .map(|(_, val)| val.clone());
        let kw_q = kw_value.map(|val| self.parse_qty(&val, names, classes)).unwrap_or(0);
        let (amount, qty) = self.amount_of(v.get("amount"), names, classes);
        let eff = self.effects.len() as u16;
        let mut n_eff = 0u8;
        if let Some(list) = v.get("effects").and_then(|e| e.as_array()) {
            for effect in list {
                self.push_effect(effect, names, classes);
                n_eff = n_eff.saturating_add(1);
            }
        }
        // A rule's `except_names` ("your characters not named Mor'du") excludes those cards as a
        // filter's `not_names` does (static_rules.py `_rule_applies`).
        let except = v.get("except_names").filter(|n| n.is_array());
        // engine.py `_continuous`: a friendly, opposing, "here" or same-location continuous rule
        // applies to cards of its `type`, "Character" when it names none (`rule.get('type',
        // 'Character')`). Rules 5.3.1 and 5.6.1: only a character card in play is a character, so
        // Don Karnage - Debonair Pirate's "each opposing damaged character gets -1 ◊" skips
        // damaged locations.
        let rule_type = v
            .get("type")
            .and_then(|t| t.as_str())
            .or(if kind == 1 && (1..=4).contains(&scope) { Some("Character") } else { None });
        let filt = match (rule_type, v.get("filter")) {
            // A rule's own "type" narrows it as its filter does (Python checks both).
            (t, f) if t.is_some() || except.is_some() => {
                let mut merged = match f {
                    Some(Value::Object(m)) => m.clone(),
                    _ => serde_json::Map::new(),
                };
                if let Some(t) = t {
                    merged.entry("type".to_string()).or_insert(Value::String(t.to_string()));
                }
                if let Some(n) = except {
                    merged.insert("not_names".to_string(), n.clone());
                }
                self.parse_filt_value(&Value::Object(merged), names, classes)
            }
            (_, f) => self.parse_filt_opt(f, names, classes),
        };
        // static_rules.py `rule_restricted`: a restriction row forbids its `key` (Hans - Brazen
        // Manipulator "quest", Khan Industries - Greenway Landmark "be_challenged"); "ready_start"
        // forbids readying in the ready step only, the one place `lab_forbids(…, LAB_NO_READY)` is asked.
        let rule_restrict = match (kind, v.get("rule").and_then(|r| r.as_str()), v.get("key").and_then(|k| k.as_str())) {
            (8, Some("restriction"), Some(key)) => restrict_key(key),
            _ => 0,
        };
        // A classification Shift names its class in `base_filter` (Sun Yee - Red Panda Spirit), a
        // `shift_option` in its `filter` (The Madrigal Family - Every Generation).
        let class_id = v
            .get("classification")
            .or_else(|| v.get("base_filter").and_then(|f| f.get("classification")))
            .or_else(|| (kind == 15).then(|| v.get("filter").and_then(|f| f.get("classification"))).flatten())
            .and_then(|c| c.as_str())
            .map(|c| classes.intern(c))
            .unwrap_or(0);
        // shift_rules.py `compile_shift_variant`: which bases a `shift_mode` static takes.
        // "drop" is the same-name Shift paid with ink drops; no Temporary Universal is printed.
        let temporary = v.get("temporary").and_then(|t| t.as_bool()).unwrap_or(false);
        let shift = match (kind, v.get("variant").and_then(|s| s.as_str()).unwrap_or("")) {
            (14, "drop") => ShiftKind::Name,
            (14, "duo") => ShiftKind::Duo,
            (14, "combo") => ShiftKind::Combo,
            (14, "temporary") => ShiftKind::Temporary,
            (14, "potato") => ShiftKind::Potato,
            (14, "universal") => ShiftKind::Universal,
            (14, "classification") if temporary => ShiftKind::TemporaryClass,
            (14, "classification") => ShiftKind::Class,
            _ => ShiftKind::None,
        };
        let mut zone = match v.get("zone").and_then(|z| z.as_str()).unwrap_or("") {
            "discard" => 2,
            "hand" => 1,
            _ => 0,
        };
        if v.get("destination").and_then(|d| d.as_str()) == Some("inkwell") {
            zone = 3;
        }
        let rule = match v.get("rule").and_then(|r| r.as_str()).unwrap_or("") {
            "singing_bonus" => RULE_SINGING_BONUS,
            // play_rules.py `compile_play_rule`: a card's own rule to be played for free, the
            // same paying with a card from the discard, Shift paid that way, and a permission
            // to play from another zone (The Horned King).
            "self_free" => 2,
            "self_free_cost" => 12,
            "self_shift_free_cost" => 13,
            "zone_permission" => 14,
            "play_unless" => RULE_PLAY_UNLESS,
            // "All cards in your hand count as having ◉" (Madam Mim - Hummingbird).
            "hand_inkable" => RULE_HAND_INKABLE,
            // "Each turn, only one character can challenge." (Prince Charming - Protector of the Realm)
            "one_challenger" => RULE_ONE_CHALLENGER,
            // "This character can challenge ready Villain characters." (Darkwing Duck - Cool Under
            // Pressure): the defenders it may challenge are its `target_filter`, kept in `tfilt`.
            "challenge_ready_filter" => RULE_CHALLENGE_READY,
            // "Your locations can't be challenged by characters with cost 2 or less." (Club Door)
            "challenge_cost_limit" => RULE_CHALLENGE_COST_LIMIT,
            // "All characters lose Rush and can't gain Rush." (Flash - Efficient Clerk)
            "lose_and_cannot_gain" => RULE_LOSE_KEYWORD,
            // "This character can't gain Evasive." (Buzz Lightyear - Grounded)
            "cannot_gain" => RULE_CANNOT_GAIN,
            "play_forbidden" => RULE_PLAY_FORBIDDEN,
            "shift_alias" => RULE_SHIFT_ALIAS,
            "shift_any" => RULE_SHIFT_ANY,
            // "Once during your turn, you may pay 1 ⬡ less to move this character to a location."
            // (Raksha - Fearless Mother)
            "optional_move_discount" => RULE_MOVE_DISCOUNT,
            // "Your characters' ¤ can't be reduced below their printed value." (Elisa Maza -
            // Transformed Gargoyle); the stat it floors is kept in `amount` (rule 6.6.4).
            "printed_floor" => RULE_PRINTED_FLOOR,
            // "Each opponent plays with the top card of their deck faceup." (Roz - Always Watching)
            "public_deck_top" => RULE_PUBLIC_DECK_TOP,
            _ => 0,
        };
        let cond = self.parse_pred_opt(v.get("condition"), names, classes);
        let cm = match kind {
            3 => self.parse_cmatch(v.get("filter"), names, classes),
            // play_rule: the card put on the bottom as the cost, else the cards a permission covers.
            9 => self.parse_cmatch(v.get("bottom_filter").or_else(|| v.get("filter")), names, classes),
            // static_rules.py `rule_can_play`: the cards a `play_forbidden` rule keeps opponents
            // from playing, its `minimum_cost` folded in (Gizmoduck - Duckburg Defender).
            8 if rule == RULE_PLAY_FORBIDDEN => {
                let mut merged = match v.get("filter") {
                    Some(Value::Object(m)) => m.clone(),
                    _ => serde_json::Map::new(),
                };
                if let Some(n) = v.get("minimum_cost") {
                    merged.insert("minimum_cost".to_string(), n.clone());
                }
                self.parse_cmatch(Some(&Value::Object(merged)), names, classes)
            }
            // `shift_base_matches`: the names a `shift_alias` base also counts as for Shift.
            8 if rule == RULE_SHIFT_ALIAS => {
                let alias = serde_json::json!({ "names": v.get("names").cloned().unwrap_or(Value::Null) });
                self.parse_cmatch(Some(&alias), names, classes)
            }
            // engine.py `shift_rule`: a `shift_option` names the characters it shifts onto (Anna -
            // Soothing Sister's gained Shift 0 ⬡: onto a character with the same name, 8.10.1).
            15 if v.get("names").and_then(|n| n.as_array()).is_some_and(|n| !n.is_empty()) => {
                let onto = serde_json::json!({ "names": v.get("names").cloned().unwrap_or(Value::Null) });
                self.parse_cmatch(Some(&onto), names, classes)
            }
            _ => 0,
        };
        let amount = match kind {
            9 => v.get("count").and_then(|n| n.as_i64()).unwrap_or(0) as i16,
            // damage_rules.py: how many times a turn the damage is prevented.
            17 => v.get("limit").and_then(|n| n.as_i64()).unwrap_or(1) as i16,
            // damage_rules.py `challenge_base_damage`: the stat a `challenge_damage_stat` rule's
            // characters deal challenge damage with, STAT_* (Dale - Ready for His Shot: willpower).
            16 => match v.get("stat").and_then(|s| s.as_str()) {
                Some("willpower") => STAT_WILLPOWER,
                Some("lore") => STAT_LORE,
                _ => STAT_STRENGTH,
            },
            8 if rule == RULE_CHALLENGE_COST_LIMIT => v.get("maximum_cost").and_then(|n| n.as_i64()).unwrap_or(0) as i16,
            // static_rules.py `rule_stat`: the floored stat, STAT_* (Elisa Maza: strength).
            8 if rule == RULE_PRINTED_FLOOR => match v.get("stat").and_then(|s| s.as_str()) {
                Some("strength") => STAT_STRENGTH,
                Some("willpower") => STAT_WILLPOWER,
                Some("lore") => STAT_LORE,
                _ => 0,
            },
            _ => amount,
        };
        // A rule naming one keyword ("keyword": "Rush") keeps it in `kw`, as `keywords` does.
        let kw = match v.get("keyword").and_then(|k| k.as_str()) {
            Some(name) if kind == 8 => kw_flag(name),
            _ => kw,
        };
        let tfilt = if rule == RULE_CHALLENGE_READY { self.parse_filt_opt(v.get("target_filter"), names, classes) } else { 0 };
        // engine.py `move_cost`: a "free" move payment takes the whole cost, and a `global` one
        // covers moves to any of your locations rather than to its own.
        let free = kind == 10 && v.get("free").and_then(|f| f.as_bool()).unwrap_or(false);
        let amount = if free { MOVE_FREE } else { amount };
        let scope = if kind == 10 && v.get("global").and_then(|g| g.as_bool()).unwrap_or(false) { 1 } else { scope };
        let tax = v
            .get("actions")
            .and_then(|a| a.as_array())
            .map(|list| {
                list.iter().fold(0u16, |bits, a| match a.as_str() {
                    Some("quest") => bits | LAB_NO_QUEST,
                    Some("challenge") => bits | LAB_NO_CHALLENGE,
                    _ => bits,
                })
            })
            .unwrap_or(0);
        self.static_defs.push(v.clone());
        self.statics.push(LabStatic {
            kind,
            scope,
            amount,
            qty,
            cond,
            filt,
            kw,
            kw_n,
            kw_q,
            not_challenged: flag(v, "target_not_challenged") as u8,
            d_str,
            d_wp,
            d_lore,
            str_q,
            wp_q,
            lore_q,
            other: v.get("other").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
            exerted: (v.get("exerted").and_then(|o| o.as_bool()).unwrap_or(false)
                || kind == 9 && v.get("forced_exerted").and_then(|o| o.as_bool()).unwrap_or(false)) as u8,
            optional: v.get("optional").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
            damage: v.get("damage").and_then(|n| n.as_u64()).unwrap_or(0) as u8,
            rule,
            zone,
            state: match v.get("state").and_then(|s| s.as_str()).unwrap_or("") {
                "exerted" => 2,
                "damaged" => 3,
                "ready" => 1,
                _ => 0,
            },
            eff,
            n_eff,
            class_id,
            restrict: restrict_bits(v),
            permit: permit_bits(v),
            rule_restrict,
            cm,
            tax,
            shift,
            drops: v.get("required_drops").and_then(|n| n.as_u64()).unwrap_or(0) as u8,
            during: match v.get("during").and_then(|d| d.as_str()).unwrap_or("") {
                "own" => 1,
                "opponent" => 2,
                _ => 0,
            },
            tfilt,
            limit: v.get("limit").and_then(|n| n.as_u64()).unwrap_or(0).min(255) as u8,
            grant_class: first_class(v, classes),
            ability: v.get("ability_name").and_then(|n| n.as_str()).map(|n| self.ability_names.intern(n)).unwrap_or(0),
        });
    }

    fn change(&mut self, v: &Value, stat: &str, names: &mut Interner, classes: &mut Interner) -> (i16, u16) {
        let Some(changes) = v.get("changes") else {
            return (0, 0);
        };
        self.amount_of(changes.get(stat), names, classes)
    }

    fn amount_of(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> (i16, u16) {
        let Some(v) = v else {
            return (0, 0);
        };
        if let Some(n) = v.as_i64() {
            return (n as i16, 0);
        }
        if v.is_object() {
            let q = self.parse_qty(v, names, classes);
            return (0, q);
        }
        (0, 0)
    }

    fn parse_list(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> (u16, u16) {
        let Some(list) = v.and_then(|v| v.as_array()) else {
            return (0, 0);
        };
        if list.is_empty() {
            return (0, 0);
        }
        let mut built = Vec::with_capacity(list.len());
        for item in list {
            built.push(self.parse_op(item, names, classes));
        }
        let start = self.ops.len() as u16;
        let n = built.len() as u16;
        self.ops.extend(built);
        (start, n)
    }

    fn parse_op(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> LabOp {
        let mut op = LabOp::default();
        let name = v.get("op").and_then(|o| o.as_str()).unwrap_or("draw");
        op.kind = kind_of(name);
        let (amt, qty) = self.amount_of(v.get("amount"), names, classes);
        op.amount = amt;
        op.qty = qty;
        op.count = v.get("count").and_then(|n| n.as_u64()).unwrap_or(op.count as u64) as u8;
        if v.get("count").is_none() && v.get("amount").and_then(|n| n.as_u64()).is_some() && matches!(op.kind, OpKind::ZoneMill | OpKind::Look) {
            op.count = op.amount.max(0) as u8;
        }
        op.take = v.get("take").and_then(|n| n.as_u64()).unwrap_or(op.take as u64) as u8;
        op.maximum = v.get("maximum").and_then(|n| n.as_u64()).unwrap_or(op.maximum as u64) as u8;
        op.damaged_amount = v.get("damaged_amount").and_then(|n| n.as_i64()).unwrap_or(0) as i16;
        op.grant_class = first_class(v, classes);
        op.side = side_of(v.get("side").and_then(|s| s.as_str()).unwrap_or("own"));
        op.stat = stat_of(v.get("stat").and_then(|s| s.as_str()).unwrap_or(""));
        op.method = match v.get("method").and_then(|s| s.as_str()).unwrap_or("deal") {
            "put" => 1,
            _ => 0,
        };
        op.dur = dur_of(v.get("duration").and_then(|s| s.as_str()).unwrap_or("this_turn"));
        if op.grant_class != 0 {
            // `lab_apply` maps a class grant's expiry explicitly. classification_rules.py
            // `compile_classification` also emits "next_end" ("until the end of your next turn"),
            // which `dur_of` doesn't map for the rest of the op either; such a program stops the
            // catalog from loading rather than expiring at the wrong time. None exists today.
            let d = v.get("duration").and_then(|s| s.as_str()).unwrap_or("this_turn");
            assert!(matches!(d, "this_turn" | "next_start"), "a classification granted with duration {d:?} has no mapping: {v}");
        }
        // applied_rules.py `next_entry_modifier`: the row itself lasts this turn; `grant_duration`
        // is how long the entering character keeps the keywords (Powhatan's Staff: "gains
        // Bodyguard until the start of your next turn").
        if name == "next_entry_modifier" {
            op.dur = dur_of(v.get("grant_duration").and_then(|s| s.as_str()).unwrap_or("this_turn"));
        }
        // linked_rules.py `linked_apply_if`: the last chosen character must have a card under it
        // (Hana's Inkcaster), and the game must have `minimum_opponents` opponents (Flippant
        // Taunt: 2, never in a two-player game), kept in `maximum`.
        if name == "linked_apply_if" {
            if flag(v, "under") {
                op.flags |= F_UNDER_REQ;
            }
            op.maximum = v.get("minimum_opponents").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
        }
        op.zone = zone_of(v.get("zone").and_then(|s| s.as_str()).unwrap_or(""));
        if let Some(dest) = v.get("destination") {
            if let Some(s) = dest.as_str() {
                op.dest = dest_of(s);
            } else if dest.is_object() {
                op.dest_sel = self.parse_sel(dest, names, classes);
                op.dest = 8;
            }
        }
        if let Some(rest) = v.get("rest").and_then(|s| s.as_str()) {
            op.dest = match rest {
                "top" => 3,
                "either" | "choose_top" | "top_or_discard" | "deck_either" => 7,
                "inkwell" => 2,
                "discard" => 4,
                _ => 1,
            };
        }
        if let Some(sel) = v.get("selector") {
            op.sel = self.parse_sel(sel, names, classes);
            op.flags |= F_SELECTOR;
        }
        if flag(v, "restriction_conditional") {
            op.flags |= F_RESTRICT_IF_DONE;
        }
        op.ref_last = v.get("ref").and_then(|r| r.as_str()) == Some("last_target");
        // zone_rules.py `zone_move_all_damage` `destination: last_target`: the damage goes to the
        // character chosen earlier in the ability (`context['target']`).
        if name == "zone_move_all_damage" && v.get("destination").and_then(|d| d.as_str()) == Some("last_target") {
            op.ref_last = true;
        }
        op.ref_subject = v.get("ref").and_then(|r| r.as_str()) == Some("event_subject");
        op.shift_only = flag(v, "shift_only");
        // `linked_player` `task: ramp` puts the top card into the inkwell (`dest` 2), not a draw.
        if name == "linked_player" && v.get("task").and_then(|t| t.as_str()) == Some("ramp") {
            op.dest = 2;
            // linked_rules.py: `_put_inkwell(..., exerted=op.get('exerted', True))`.
            if v.get("exerted").is_none() {
                op.flags |= F_EXERTED;
            }
        }
        // choice_rules.py `_choice_payer`: who may pay a `choice_unless_pay`, kept in `side`:
        // 1 its controller (`own`), 2 the opponent, 0 `linked` ("their player": the player of the
        // last chosen target, or else the event's player), 3 none this engine knows (Python
        // raises; so does `lab_unless_pay`).
        if name == "choice_unless_pay" {
            op.side = match v.get("payer").and_then(|p| p.as_str()) {
                Some("own") => 1,
                Some("opponent") => 2,
                Some("linked") => 0,
                _ => 3,
            };
        }
        if name == "recover_event" && v.get("reference").and_then(|r| r.as_str()) == Some("source") {
            op.flags |= F_REF_SOURCE;
        }
        // `zone_hand_bottom`: the draw is the number of cards put on the bottom plus `draw_plus`.
        if name == "zone_hand_bottom" {
            op.amount = v.get("draw_plus").and_then(|n| n.as_i64()).unwrap_or(0) as i16;
        }
        if op.sel == 0 {
            if let Some(sel) = v.get("target_filter").or_else(|| v.get("target_selector")) {
                op.sel = self.parse_sel(sel, names, classes);
            }
        }
        op.filt = self.parse_filt_opt(v.get("filter"), names, classes);
        op.pred = self.parse_pred_opt(v.get("predicate").or_else(|| v.get("condition")), names, classes);
        if name == "optional" && op.pred == 0 {
            // Its "if", checked before the "may" is offered (6.7.2.1): `lab_step`. Widow Tweed -
            // Kindly Soul: "If that character is named Tod, you may play him for free"; Tiana -
            // Party Hostess: "If you discarded a location card this way, you may play it from your
            // discard for free". Rule 6.2.5 makes that sentence an effect of its own, so its "if"
            // is checked after the return or discard before it.
            op.pred = self.bound_play_pred(v.get("operations"), false, names, classes);
        }
        op.restrict = restrict_bits(v);
        if permit_bits(v) & LAB_MAY_CHALLENGE_READY != 0 {
            op.flags |= F_MAY_CHALLENGE_READY;
        }
        if flag(v, "optional") {
            op.flags |= F_OPTIONAL;
        }
        // resolution.py `pay`: a payment is a "may" unless it says otherwise (`op.get('optional',
        // True)`); only a mandatory one leaves out not paying while it can be paid (`lab_pay`).
        if name == "pay" && v.get("optional").is_none() {
            op.flags |= F_OPTIONAL;
        }
        if flag(v, "exerted") {
            op.flags |= F_EXERTED;
        }
        if flag(v, "reveal") {
            op.flags |= F_REVEAL;
        }
        if flag(v, "all") {
            op.flags |= F_ALL;
        }
        if flag(v, "other") {
            op.flags |= F_OTHER;
        }
        if flag(v, "requires_previous") {
            op.flags |= F_REQ_PREV;
        }
        if flag(v, "no_quest") {
            op.flags |= F_NO_QUEST;
        }
        if flag(v, "no_challenge") {
            op.flags |= F_NO_CHALLENGE;
        }
        if flag(v, "ignore_resist") {
            op.flags |= F_IGNORE_RESIST;
        }
        if flag(v, "banish_source") {
            op.flags |= F_BANISH_SRC;
        }
        if flag(v, "shuffle") || flag(v, "shuffle_before") {
            op.flags |= F_SHUFFLE;
        }
        if flag(v, "self") {
            op.flags |= F_SELF;
        }
        match name {
            // linked_rules.py `linked_singers_ready`: how many singers it takes.
            "linked_singers_ready" => op.count = v.get("minimum").and_then(|n| n.as_u64()).unwrap_or(1) as u8,
            // damage_rules.py `damage_choose_group`: the fewest targets (`take`, default none).
            "damage_choose_group" => {
                op.take = v.get("minimum").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
                op.exclude_subject = flag(v, "exclude_event_subject");
            }
            // linked_rules.py `linked_heal_spread`: the lore gained for each 1 damage removed.
            "linked_heal_spread" => op.amount = v.get("lore_per_damage").and_then(|n| n.as_i64()).unwrap_or(0) as i16,
            // zone_rules.py `zone_conditional_return`: the cost one of the chosen must not exceed.
            "zone_conditional_return" => op.maximum = v.get("max_any_cost").and_then(|n| n.as_u64()).unwrap_or(0) as u8,
            // damage_rules.py `damage_banish_group`: the most total ¤ the chosen characters may
            // have (The Leviathan - Guardian of Atlantis: "total ¤ 10 or less"), kept in `amount`
            // (`lab_budget_banish`). Python reads `op['budget']`; a program without one is refused.
            "damage_banish_group" => {
                let budget = v.get("budget").and_then(|n| n.as_i64());
                op.amount = budget.unwrap_or_else(|| panic!("a damage_banish_group needs a budget: {v}")).clamp(0, i16::MAX as i64) as i16;
            }
            _ => {}
        }
        // resolution.py `healing_maximum`: a heal's `name_amount` is the amount removed instead
        // from a chosen character with one of its names (Darkwing's Chair Set, SUDDEN SPIN: "Remove
        // up to 2 damage from chosen character. If a character named Darkwing Duck is chosen,
        // remove up to 4 damage instead"; rules 6.5.1.1, 5.2.6.1). A heal reads no `filter`, so
        // `filt` holds those names (0 = none) and `maximum` that amount; `lab_heal` applies them.
        if name == "heal" {
            op.filt = 0;
            if let Some(special) = v.get("name_amount") {
                let list = special.get("names").cloned().unwrap_or(Value::Null);
                // A name filter keeps two names (`CardFilt::name_id`, `name2`).
                let n = list.as_array().map_or(0, |a| a.len());
                assert!((1..=2).contains(&n), "a heal's name_amount with {n} names has no mapping: {v}");
                op.filt = self.parse_filt_value(&serde_json::json!({ "names": list }), names, classes);
                let amount = special.get("amount").and_then(|a| a.as_u64());
                op.maximum = amount.unwrap_or_else(|| panic!("a heal's name_amount needs a number: {v}")).min(u8::MAX as u64) as u8;
            }
        }
        if name == "damage_banish_stat_group" {
            // damage_rules.py: the limit is a quantity (`source_stat`), not a number.
            let (amt, qty) = self.amount_of(v.get("maximum"), names, classes);
            op.amount = amt;
            op.qty = qty;
        }
        if name == "linked_same_name_banish" {
            // linked_rules.py `linked_same_name_banish`: the card types that leave, as a filter,
            // and whether the chosen card is spared.
            let types = serde_json::json!({"types": v.get("types").cloned().unwrap_or(Value::Null)});
            op.filt = self.parse_filt_value(&types, names, classes);
            if flag(v, "exclude_target") {
                op.flags |= F_EXCLUDE_TARGET;
            }
        }
        if name == "refill_hand" {
            // Python `freeze_refill` (control_rules.py): the hand size to draw up to (and with
            // `discard_excess` to discard down to), or how many cards the largest hands discard.
            op.count = v.get("limit").or_else(|| v.get("discard_only")).and_then(|n| n.as_u64()).unwrap_or(0) as u8;
            if v.get("side").and_then(|s| s.as_str()) == Some("most") {
                op.side = SIDE_MOST;
            }
            if flag(v, "discard_excess") {
                op.flags |= F_DISCARD_EXCESS;
            }
            if flag(v, "opponent_limit") {
                op.flags |= F_OPPONENT_LIMIT;
            }
        }
        let (kw, kw_n) = keywords_of(v.get("keywords"));
        op.kw = kw;
        op.kw_n = kw_n;
        op.singing_bonus = v.get("singing_bonus").and_then(|n| n.as_i64()).unwrap_or(0).clamp(-127, 127) as i8;
        if name == "zone_put_under" {
            // Python `zone_put_under` (zone_rules.py): `each_other` puts a card under each of your
            // other characters; with `ward`, a complete placement gives them Ward until the start
            // of your next turn (`add_timed` duration `next_start`).
            op.each_other = v.get("mode").and_then(|m| m.as_str()) == Some("each_other");
            if flag(v, "ward") {
                op.kw |= KW_WARD;
                op.dur = 1;
            }
        }
        // D13 item 3. Rust keeps a Singer number only "this turn" (`singer_turn`) or on an aura
        // row ("during their next turn", "this challenge": `push_aura`), and a singing bonus
        // (8.11.3) only "this turn" (`sing_bonus_turn`). A program granting either for another
        // duration stops the catalog from loading rather than being played without it; `grant_kw`,
        // `lab_apply` and `push_aura` still stop on it at run time, as a backstop. In Core only
        // Ancestral Guitar's FROM THE HEART grants Singer or a singing bonus: Singer without a
        // number and +2, this turn.
        assert!(
            !(op.kw & KW_SINGER_BIT != 0 && op.kw_n > 0 && matches!(op.dur, 1 | 3)),
            "D13 item 3, refused when the catalog loads: a numbered Singer lasting past this turn (8.11.1, 8.1.2) has no store for its number: {v}"
        );
        assert!(
            op.singing_bonus == 0 || op.dur == 0,
            "D13 item 3, refused when the catalog loads: a singing bonus lasting past this turn (8.11.3) has no store: {v}"
        );
        if name == "zone_under_departed" {
            // Python asks for the recipient only when cards are left to move, so
            // `lab_under_departed` chooses it (from `dest_sel`), not `ensure_target`.
            op.dest_sel = op.sel;
            op.sel = 0;
            op.faceup = flag(v, "faceup");
        }
        if let Some(ch) = v.get("changes") {
            let (a, q) = self.amount_of(ch.get("strength"), names, classes);
            op.d_str = if q != 0 { 0 } else { a };
            if q != 0 {
                op.d_str = q as i16;
                op.flags |= 1 << 20;
            }
            let (a, q) = self.amount_of(ch.get("willpower"), names, classes);
            op.d_wp = if q != 0 { q as i16 } else { a };
            if q != 0 {
                op.flags |= 1 << 21;
            }
            let (a, q) = self.amount_of(ch.get("lore"), names, classes);
            op.d_lore = if q != 0 { q as i16 } else { a };
            if q != 0 {
                op.flags |= 1 << 22;
            }
        }
        let (c0, n0) = if v.get("then").is_some() {
            self.parse_list(v.get("then"), names, classes)
        } else if v.get("operation").is_some() {
            self.parse_list_one(v.get("operation"), names, classes)
        } else if let Some(branches) = v.get("branches").and_then(|b| b.as_array()) {
            self.parse_list(branches.first().map(|x| x), names, classes)
        } else {
            self.parse_list(v.get("operations"), names, classes)
        };
        op.child = c0;
        op.nchild = n0;
        let (c1, n1) = if v.get("else").is_some() {
            self.parse_list(v.get("else"), names, classes)
        } else if let Some(branches) = v.get("branches").and_then(|b| b.as_array()) {
            self.parse_list(branches.get(1), names, classes)
        } else {
            self.parse_list(v.get("otherwise_operations").or_else(|| v.get("on_decline")), names, classes)
        };
        op.else_at = c1;
        op.else_n = n1;
        if matches!(
            name,
            "look" | "reveal_top" | "reveal_look" | "reveal_many" | "reveal_both" | "reveal_hand" | "reveal_search"
                | "reveal_name" | "reveal_name_pair" | "reveal_partition" | "reveal_inkwell" | "player_draw"
                | "zone_card" | "choice_optional_player" | "playrule_instruction" | "play_free" | "playrule_permission" | "playrule_top" | "recover"
                | "spawn_trigger" | "move_damage" | "linked_banish_draw" | "move_free" | "move_group" | "move_many"
                | "move_from_here" | "zone_source_under"
                // Its `filter` as a `CardMatch` (Keep the Ancient Ways: actions or items).
                | "rule_play_forbidden"
        ) || (name == "zone_transform" && Self::plain_transform(v))
            || name == "choice_refusal_draw"
            || name == "damage_payment"
            || name == "zone_permanent_choice"
            || (name == "apply" && v.get("effects").and_then(|e| e.as_array()).is_some_and(|a| !a.is_empty()))
        {
            op.ext = self.parse_reveal(name, v, names, classes);
            // "If you do, …" of a move from here (movement_rules.py `_movement_complete`: the
            // `reward_operations` run only when the move happened).
            if name == "zone_transform" || name == "move_from_here" {
                let (at, n) = self.parse_list(v.get("reward_operations"), names, classes);
                op.child = at;
                op.nchild = n;
            }
            // zone_rules.py `zone_permanent_pick`: `reward_if_hero` runs after the move when a
            // returned card was a Hero (see `RevealSpec::pc_class`).
            if name == "zone_permanent_choice" {
                let (at, n) = self.parse_list(v.get("reward_if_hero"), names, classes);
                op.child = at;
                op.nchild = n;
            }
        }
        if name == "zone_put_under" && !op.each_other {
            // zone_rules.py `zone_put_under` (mode `choose`): "If you do, draw a card" runs its
            // `reward_operations` once the card is under the chosen card (Minnie Mouse - Mrs.
            // Cratchit).
            let (at, n) = self.parse_list(v.get("reward_operations"), names, classes);
            op.child = at;
            op.nchild = n;
        }
        if let Some(map) = v.get("branches_by_type").and_then(|b| b.as_object()) {
            let (a, n) = self.parse_list(map.get("Character"), names, classes);
            op.b_char = a;
            op.n_char = n as u8;
            let (a, n) = self.parse_list(map.get("Item"), names, classes);
            op.b_item = a;
            op.n_item = n as u8;
            let (a, n) = self.parse_list(map.get("Action"), names, classes);
            op.b_act = a;
            op.n_act = n as u8;
            let (a, n) = self.parse_list(map.get("Location"), names, classes);
            op.b_loc = a;
            op.n_loc = n as u8;
        }
        op
    }

    fn parse_reveal(&mut self, name: &str, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        let s = |k: &str| v.get(k).and_then(|x| x.as_str());
        let b = |k: &str| v.get(k).map(|x| x.as_bool().unwrap_or(!x.is_null())).unwrap_or(false);
        let mut r = RevealSpec::default();
        let (count, count_qty) = match v.get("count") {
            Some(c) => self.amount_of(Some(c), names, classes),
            None => (1, 0),
        };
        r.count = count;
        r.count_qty = count_qty;
        r.count_drop = v.get("count_if_drop").and_then(|n| n.as_i64()).unwrap_or(0) as i16;
        r.take = v.get("take").and_then(|n| n.as_u64()).unwrap_or(1) as u8;
        r.filter = self.parse_cmatch(v.get("filter"), names, classes);
        r.dest = match s("destination") {
            Some("hand") => 1,
            Some("play") => 2,
            Some("deck_top") => 3,
            Some("deck_either") => 4,
            _ => 0,
        };
        r.optional_take = b("optional_take");
        r.optional = v.get("optional").and_then(|x| x.as_bool()).unwrap_or(true);
        r.reveal = b("reveal");
        r.has_rest = v.get("rest").map_or(false, |x| !x.is_null());
        r.rest = match s("rest") {
            Some("top") => 1,
            Some("either") => 2,
            Some("choose_top") => 3,
            Some("inkwell") => 4,
            Some("discard") => 5,
            Some("top_or_discard") => 6,
            _ => 0,
        };
        r.on_miss_bottom = s("on_miss") == Some("bottom");
        r.on_decline_bottom = s("on_decline") == Some("bottom");
        r.shuffle_before = b("shuffle_before");
        r.shuffle = name == "reveal_both" && b("shuffle");
        r.search_shuffle = match s("shuffle") {
            Some("success") => 1,
            Some("always") => 2,
            _ => 0,
        };
        r.highest_cost = b("highest_cost");
        r.draw_colors = b("draw_colors");
        r.reward_lore = v.get("reward_lore").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
        r.exerted = b("exerted");
        r.side = match s("side") {
            Some("opponent") => 1,
            Some("any") => 2,
            Some("active") => 3,
            Some("nonactive") => 4,
            _ => 0,
        };
        if name == "player_draw" {
            r.optional = b("optional");
        }
        if name == "playrule_instruction" || name == "play_free" {
            let zone_bit = |z: &str| match z {
                "hand" => 1u8 << 1,
                "discard" => 1 << 2,
                "deck" => 1 << 4,
                _ => 0,
            };
            r.pr_zones = s("zone").map(zone_bit).unwrap_or(0);
            if let Some(list) = v.get("zones").and_then(|z| z.as_array()) {
                for z in list.iter().filter_map(|z| z.as_str()) {
                    r.pr_zones |= zone_bit(z);
                }
            }
            if name == "play_free" {
                r.pr_free = true;
                r.pr_allow_play = true;
            } else {
                r.pr_free = b("free");
                r.pr_allow_play = b("allow_play");
                r.pr_allow_shift = b("allow_shift");
                r.pr_optional = b("optional_play");
                r.pr_recipient = s("recipient") == Some("target_owner");
                r.pr_cost_card_max = v.get("cost_card_max_cost").and_then(|n| n.as_u64()).map(|n| n as u8);
                r.pr_cleanup_bottom = b("cleanup_bottom");
                r.pr_exact_event = s("instance_event_field").is_some();
                r.pr_exact_ctx = s("instance_context_field").is_some();
                r.pr_exact_ctxs = s("instances_context_field").is_some();
                r.pr_under_instances = s("instances_event_field") == Some("under_instances");
                r.pr_play_all = b("play_all");
                r.pr_target_names = b("target_names");
                r.pr_target_max = v.get("target_max_cost").and_then(|n| n.as_i64()).map(|n| n.clamp(-100, 100) as i8);
                // play_rules.py builds the delayed trigger "At the end of your turn, banish them"
                // when the card is played (`compile_floating`); here it is a catalog effect.
                if s("after_play") == Some("rush_end_banish") {
                    r.pr_rush_end_banish = true;
                    let banish = serde_json::json!({"trigger": "event", "operations": [{"op": "banish"}],
                        "optional": false, "listen": {"events": ["turn_end"], "side": "own"}});
                    self.pending_spawn.push((self.reveals.len(), banish));
                }
                r.pr_singers_move = s("after_play") == Some("singers_move");
            }
        }
        if name == "playrule_top" {
            // play_rules.py `play_rule_choices`: the top card only, played (paying, shifting when
            // paying) or declined.
            r.pr_zones = 1 << 4;
            r.pr_free = b("free");
            r.pr_allow_play = true;
            r.pr_allow_shift = !r.pr_free;
            r.pr_optional = true;
            r.pr_recipient = s("recipient") == Some("target_owner");
            r.pr_optional_reveal = b("optional_reveal");
            r.pr_decline_bottom = s("decline_destination") == Some("bottom");
        }
        if name == "playrule_permission" {
            r.pr_zones = match s("zone") {
                Some("discard") => 1 << 2,
                Some("under") => 1 << 3,
                _ => 0,
            };
            r.exerted = b("forced_exerted");
            r.pr_name_lock = b("name_lock");
        }
        if name == "zone_transform" {
            let dest = |d: Option<&str>| match d {
                Some("top") => 1,
                Some("bottom") => 6,
                Some("inkwell") => 3,
                Some("hand") => 4,
                Some("discard") => 5,
                _ => 6,
            };
            r.zc_zone = zone_of(s("zone").unwrap_or(""));
            r.zc_dest = dest(s("destination"));
            r.zt_count = v.get("count").and_then(|n| n.as_u64()).unwrap_or(1) as u8;
            r.zt_up_to = b("up_to");
            r.zt_reward_lore = v.get("reward_lore").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
            r.zt_ref_source = s("reference") == Some("source");
            r.zt_ref_event = s("reference") == Some("event");
            r.zt_played = b("played_this_turn");
            if let Some(m) = v.get("minimum_stat").filter(|m| m.is_object()) {
                r.zt_min_stat = stat_of(m.get("stat").and_then(|x| x.as_str()).unwrap_or(""));
                r.zt_min_val = m.get("value").and_then(|x| x.as_i64()).unwrap_or(0) as i8;
            }
            if let Some(d) = v.get("destination_if").filter(|d| d.is_object()) {
                r.zt_if = self.parse_pred_opt(d.get("predicate"), names, classes);
                r.zt_then = dest(d.get("then").and_then(|x| x.as_str()));
                r.zt_else = dest(d.get("else").and_then(|x| x.as_str()));
            }
            r.zt_chooser = match s("chooser_side") {
                Some("active") => 1,
                Some("nonactive") => 2,
                _ => 0,
            };
            // `fallback_banish_source` (Mamá Imelda - No-Nonsense Ancestor) is not read: her "or
            // banish her" is the effect's own mode (`alt_banish`, rule 6.1.5.2), and with too few
            // cards [A] is done as far as possible (1.2.3; decision 4), not replaced by [B].
        }
        if name == "zone_permanent_choice" {
            // zone_rules.py `start_zone`: `count` cards in play, `up_to`, `chooser_side`;
            // `reward_lore` and `exerted` are read above.
            r.zt_count = v.get("count").and_then(|n| n.as_u64()).unwrap_or(1) as u8;
            r.zt_up_to = b("up_to");
            r.zt_chooser = match s("chooser_side") {
                Some("active") => 1,
                Some("nonactive") => 2,
                _ => 0,
            };
            if v.get("reward_if_hero").is_some_and(|x| !x.is_null()) {
                r.pc_class = classes.intern("Hero");
            }
        }
        if name == "recover" {
            r.rc_other = b("other");
        }
        if name == "damage_payment" {
            r.dp_ink = v.get("ink").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
        }
        if name == "move_group" {
            r.mg_optional_other = b("optional_other");
            r.mg_requires_complete = b("other_requires_complete");
            let ch = v.get("other_modifiers").and_then(|m| m.get("changes"));
            let n = |k: &str| ch.and_then(|c| c.get(k)).and_then(|x| x.as_i64()).unwrap_or(0) as i8;
            r.mg_d = [n("strength"), n("willpower"), n("lore")];
            r.mv_loc = self.parse_filt_opt(v.get("location_filter"), names, classes);
            r.mv_ref_source = s("location_reference") == Some("source");
            r.mv_ref_event = s("location_reference") == Some("event");
            r.mv_fixed_loc = s("location_reference").is_some();
        }
        if name == "move_many" {
            r.mm_max = v.get("maximum").and_then(|n| n.as_u64()).unwrap_or(0).min(8) as u8;
            r.mm_resist = v
                .get("location_modifiers")
                .and_then(|m| m.get("keywords"))
                .and_then(|k| k.get("Resist"))
                .and_then(|n| n.as_i64())
                .unwrap_or(0) as i8;
            r.mm_next_start = s("location_duration") == Some("next_start");
            r.mv_loc = self.parse_filt_opt(v.get("location_filter"), names, classes);
        }
        if name == "move_free" {
            if let Some(sel) = v.get("character_selector") {
                r.sel = self.parse_sel(sel, names, classes);
            }
            r.mv_loc = self.parse_filt_opt(v.get("location_filter"), names, classes);
            r.mv_diff = b("different_location");
            r.mv_ref_source = s("location_reference") == Some("source");
            r.mv_ref_event = s("location_reference") == Some("event");
            r.mv_fixed_loc = s("location_reference").is_some();
            r.mv_self = v.get("character_selector").and_then(|c| c.get("self")).and_then(|x| x.as_bool()).unwrap_or(false);
        }
        if name == "move_from_here" {
            r.mv_here = true;
        }
        if name == "linked_banish_draw" {
            r.lb_under = v.get("under_amount").and_then(|n| n.as_i64()).unwrap_or(0) as i16;
        }
        if name == "move_damage" {
            r.md_exact = b("exact");
            r.md_all = b("all");
        }
        if name == "apply" {
            // durations.py `add_timed`: the timed row carries the granted `effects`.
            if let Some(list) = v.get("effects").and_then(|e| e.as_array()) {
                self.pending_grant.push((self.reveals.len(), list.clone()));
            }
        }
        if name == "spawn_trigger" {
            r.spawn_bind = b("bind_target");
            r.spawn_once = b("once");
            r.spawn_this_turn = s("duration") == Some("this_turn");
            if let Some(effect) = v.get("effect") {
                self.pending_spawn.push((self.reveals.len(), effect.clone()));
            }
        }
        if name == "choice_optional_player" {
            r.side = if s("payer") == Some("opponent") { 1 } else { 0 };
        }
        if name == "zone_card" {
            r.zc_zone = zone_of(s("zone").unwrap_or(""));
            r.zc_dest = match s("destination") {
                Some("top") => 1,
                Some("under") => 2,
                Some("inkwell") => 3,
                Some("hand") => 4,
                Some("discard") => 5,
                _ => 6, // "deck": appended, the bottom
            };
            r.zc_reward = b("reward_lore");
            r.zc_all = b("all");
            r.zc_faceup = b("faceup");
            r.search_shuffle = b("shuffle") as u8;
        }
        if let Some(quotas) = v.get("take_quotas").and_then(|q| q.as_array()) {
            for (i, q) in quotas.iter().take(2).enumerate() {
                r.quota_filter[i] = self.parse_cmatch(q.get("filter"), names, classes);
                r.quota_count[i] = q.get("count").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
                r.n_quotas = i as u8 + 1;
            }
        }
        r.reveal_take = b("reveal_take");
        r.private = b("private");
        r.discard = b("discard");
        r.discard_all = b("discard_all");
        r.chooser_recipient = s("chooser") == Some("recipient");
        r.lore = v.get("lore").and_then(|n| n.as_u64()).unwrap_or(0) as u8;
        r.optional_look = b("optional_look");
        if name == "reveal_name_pair" {
            let pool = serde_json::json!({"type": "Character", "side": "any", "other": true});
            r.sel = self.parse_sel(&pool, names, classes);
        }
        self.reveals.push(r);
        (self.reveals.len() - 1) as u16
    }

    /// A `CardMatch` from a Python card predicate; 0 (matches every card) for none or `{}`.
    /// The `zone_transform` forms ported in lab_reveal.rs (every form zone_rules.py `start_zone`
    /// reads, from the discard or the hand); the rest keep the old code.
    fn plain_transform(v: &Value) -> bool {
        let reference = v.get("reference").and_then(|r| r.as_str());
        matches!(reference, None | Some("source") | Some("event"))
            && matches!(v.get("zone").and_then(|z| z.as_str()), Some("discard") | Some("hand"))
    }

    fn parse_cmatch(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> u16 {
        let Some(obj) = v.and_then(|v| v.as_object()) else {
            return 0;
        };
        if obj.is_empty() {
            return 0;
        }
        let ctype = |t: &str| match t {
            "Character" => Some(CType::Character),
            "Action" => Some(CType::Action),
            "Item" => Some(CType::Item),
            "Location" => Some(CType::Location),
            _ => None,
        };
        let mut m = CardMatch::default();
        if let Some(alts) = obj.get("any_of").and_then(|a| a.as_array()) {
            for alt in alts {
                let id = self.parse_cmatch(Some(alt), names, classes);
                m.any_of.push(id);
            }
        }
        if let Some(t) = obj.get("type").and_then(|t| t.as_str()) {
            // An unknown type never matches, like a failed string comparison in Python.
            m.ctype = Some(ctype(t).unwrap_or(CType::Action));
            if ctype(t).is_none() {
                m.exact_cost = Some(255);
            }
        }
        if let Some(t) = obj.get("not_type").and_then(|t| t.as_str()) {
            m.not_type = ctype(t);
        }
        if let Some(c) = obj.get("classification").and_then(|c| c.as_str()) {
            m.class_id = Some(classes.intern(c));
        }
        if let Some(k) = obj.get("keyword").and_then(|k| k.as_str()) {
            m.kw = Some(kw_name_bit(k));
        }
        if let Some(c) = obj.get("color").and_then(|c| c.as_str()) {
            m.color = Some(color_bit(c));
        }
        let num = |k: &str| obj.get(k).and_then(|n| n.as_u64()).map(|n| n.min(255) as u8);
        m.exact_cost = m.exact_cost.or(num("exact_cost"));
        m.min_cost = num("minimum_cost");
        m.max_cost = num("max_cost");
        if let Some(list) = obj.get("names").and_then(|n| n.as_array()) {
            for n in list.iter().filter_map(|n| n.as_str()) {
                m.names.push(names.intern(n));
            }
        }
        self.match_defs.push(v.unwrap().clone());
        self.cmatch.push(m);
        (self.cmatch.len() - 1) as u16
    }

    fn parse_list_one(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> (u16, u16) {
        let Some(v) = v else {
            return (0, 0);
        };
        if v.is_null() {
            return (0, 0);
        }
        let op = self.parse_op(v, names, classes);
        let start = self.ops.len() as u16;
        self.ops.push(op);
        (start, 1)
    }

    fn parse_sel(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        if let Some(s) = v.as_str() {
            let mut f = CardFilt::default();
            f.types = TYPE_CHAR;
            match s {
                "friendly" | "another_friendly" => {
                    f.side = 1;
                    f.other = (s == "another_friendly") as u8;
                }
                "another_character" => f.other = 1,
                "opposing" => f.side = 2,
                _ => {}
            }
            let ix = self.push_filt(f);
            self.filter_defs[ix as usize] = v.clone();
            return ix;
        }
        self.parse_filt_value(v, names, classes)
    }

    fn parse_filt_opt(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> u16 {
        match v {
            Some(v) if v.is_object() => self.parse_filt_value(v, names, classes),
            _ => 0,
        }
    }

    /// The filter of a count, with the count's own `stat_test` folded in. The catalog writes "a
    /// character with 5 ¤ or more" as `{"filter": {"type": "Character"}, "stat_test": {...}}`, a
    /// sibling of the filter that the count used to ignore (Next Stop, Olympus, found by
    /// planner/engine_check.py). Like the Python engine, the test reads current stats.
    fn parse_count_filt(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        let Some(test) = v.get("stat_test").filter(|t| t.is_object()) else {
            return self.parse_filt_opt(v.get("filter"), names, classes);
        };
        let mut merged = match v.get("filter") {
            Some(Value::Object(m)) => m.clone(),
            _ => serde_json::Map::new(),
        };
        merged.insert("stat_test".to_string(), test.clone());
        self.parse_filt_value(&Value::Object(merged), names, classes)
    }

    fn parse_filt_value(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        let mut f = CardFilt::default();
        if let Some(t) = v.get("type").and_then(|t| t.as_str()) {
            f.types = type_bit(t);
        }
        if let Some(types) = v.get("types").and_then(|t| t.as_array()) {
            f.types = 0;
            for t in types {
                if let Some(s) = t.as_str() {
                    f.types |= type_bit(s);
                }
            }
        }
        f.side = side_of(v.get("side").and_then(|s| s.as_str()).unwrap_or("any"));
        f.state = match v.get("state").and_then(|s| s.as_str()).unwrap_or("") {
            "ready" => 1,
            "exerted" => 2,
            "damaged" => 3,
            _ => 0,
        };
        f.other = v.get("other").and_then(|o| o.as_bool()).unwrap_or(false) as u8;
        f.self_only = v.get("self").and_then(|o| o.as_bool()).unwrap_or(false) as u8;
        f.under = v.get("under").and_then(|o| o.as_bool()).unwrap_or(false) as u8;
        f.at_source = v.get("at_source").and_then(|o| o.as_bool()).unwrap_or(false) as u8;
        f.at_loc = v.get("at_location").and_then(|o| o.as_bool()).unwrap_or(false) as u8;
        if let Some(c) = v.get("classification").and_then(|c| c.as_str()) {
            f.class_id = classes.intern(c);
        }
        if let Some(k) = v.get("keyword").and_then(|k| k.as_str()) {
            f.kw = kw_flag(k);
        }
        if let Some(names_v) = v.get("names").and_then(|n| n.as_array()) {
            if let Some(s) = names_v.first().and_then(|n| n.as_str()) {
                f.name_id = names.intern(s);
            }
            if let Some(s) = names_v.get(1).and_then(|n| n.as_str()) {
                f.name2 = names.intern(s);
            }
        }
        // "your characters not named Mor'du": rules_catalog.selector writes the one name it read.
        if let Some(s) = v.get("not_names").and_then(|n| n.as_array()).and_then(|n| n.first()).and_then(|n| n.as_str()) {
            f.not_name = names.intern(s);
        }
        if let Some(n) = v.get("max_cost").and_then(|n| n.as_u64()) {
            f.max_cost = n as u8;
        }
        if let Some(n) = v.get("minimum_cost").and_then(|n| n.as_u64()) {
            f.min_cost = n as u8;
        }
        if let Some(n) = v.get("exact_cost").and_then(|n| n.as_u64()) {
            f.exact_cost = n as u8;
        }
        if let Some(c) = v.get("color").and_then(|c| c.as_str()) {
            f.color = color_bit(c);
        }
        if let Some(t) = v.get("not_type").and_then(|t| t.as_str()) {
            f.not_type = type_bit(t);
        }
        if v.get("song").and_then(|s| s.as_bool()).unwrap_or(false) {
            f.song = 1;
        }
        if let Some(stat) = v.get("stat").and_then(|s| s.as_str()) {
            f.stat = stat_of(stat);
            f.cmp = cmp_of(v.get("comparison").and_then(|c| c.as_str()).unwrap_or("ge"));
            f.stat_n = v.get("value").and_then(|n| n.as_i64()).unwrap_or(0) as i8;
        }
        if let Some(test) = v.get("stat_test") {
            if let Some(stat) = test.get("stat").and_then(|s| s.as_str()) {
                f.stat = stat_of(stat);
                f.cmp = cmp_of(test.get("comparison").and_then(|c| c.as_str()).unwrap_or("ge"));
                f.stat_n = test.get("value").and_then(|n| n.as_i64()).unwrap_or(0) as i8;
            }
        }
        if let Some(inner) = v.get("filter") {
            if f.types == 0 {
                let inner_id = self.parse_filt_value(inner, names, classes);
                let inner_f = self.filts[inner_id as usize];
                f.types = inner_f.types;
                f.class_id = inner_f.class_id;
                f.kw = inner_f.kw;
                f.name_id = inner_f.name_id;
                f.max_cost = inner_f.max_cost;
                f.song = inner_f.song;
                f.color = inner_f.color;
            }
        }
        if let Some(inner) = v.get("filter").filter(|x| x.is_object()) {
            if f.stat == 0 {
                if let Some(stat) = inner.get("stat").and_then(|s| s.as_str()) {
                    f.stat = stat_of(stat);
                    f.cmp = cmp_of(inner.get("comparison").and_then(|c| c.as_str()).unwrap_or("ge"));
                    f.stat_n = inner.get("value").and_then(|n| n.as_i64()).unwrap_or(0) as i8;
                }
            }
        }
        // Python `_pr_definition_matches`: "minimum_stat" is a floor on the live stat ("your other
        // Ruby characters with 7 ¤ or more", Donald Duck - Ruby Champion).
        for min in [v.get("minimum_stat"), v.get("filter").and_then(|i| i.get("minimum_stat"))].into_iter().flatten() {
            if let (0, Some(stat)) = (f.stat, min.get("stat").and_then(|s| s.as_str())) {
                f.stat = stat_of(stat);
                f.cmp = cmp_of("ge");
                f.stat_n = min.get("value").and_then(|n| n.as_i64()).unwrap_or(0) as i8;
            }
        }
        // A filter's `any_of` is one more test, ANDed with the rest (Python `card_matches`); a
        // selector's `alternatives` is the union of its children (engine.py `targets`). Every
        // alternative is kept (`name2` used to hold the second one, and a third was dropped).
        let any_of = v.get("any_of").and_then(|a| a.as_array());
        if let Some(alts) = any_of.or_else(|| v.get("alternatives").and_then(|a| a.as_array())) {
            let ids: Vec<u16> = alts.iter().map(|alt| self.parse_filt_value(alt, names, classes)).collect();
            if !ids.is_empty() {
                f.alt = self.filt_alts.len() as u16;
                f.alt_n = ids.len().min(u8::MAX as usize) as u8;
                f.alt_all = any_of.is_some() as u8;
                self.filt_alts.extend(ids);
            }
        }
        let ix = self.push_filt(f);
        self.filter_defs[ix as usize] = v.clone();
        ix
    }

    fn push_filt(&mut self, f: CardFilt) -> u16 {
        let ix = self.filts.len() as u16;
        self.filts.push(f);
        self.filter_defs.push(Value::Null);
        ix
    }

    /// The "if" of "If [those cards are X], you may play them" (rule 6.7.2.1; Python
    /// `bound_play_condition_holds`): when the first instruction of `ops` plays the cards it is
    /// bound to (`bound_of`), a `Pred::Bound` that one of them matches its filter, the filter
    /// `RevealSpec::filter` reads (`parse_cmatch`); otherwise 0. `event_only`: for an ability's
    /// own condition, checked before anything of it has run, only the cards of the triggering
    /// event can be bound.
    fn bound_play_pred(&mut self, ops: Option<&Value>, event_only: bool, names: &mut Interner, classes: &mut Interner) -> u16 {
        let mut first = ops.and_then(|o| o.as_array()).and_then(|a| a.first());
        while let Some(block) = first.filter(|f| f.get("op").and_then(|o| o.as_str()) == Some("effect_block")) {
            first = block.get("operations").and_then(|o| o.as_array()).and_then(|a| a.first());
        }
        let Some(first) = first.filter(|f| f.get("op").and_then(|o| o.as_str()) == Some("playrule_instruction")) else {
            return 0;
        };
        let bound = bound_of(first);
        if bound == 0 || (event_only && bound != BOUND_UNDER) {
            return 0;
        }
        let filter = self.parse_cmatch(first.get("filter"), names, classes);
        let ix = self.preds.len() as u16;
        self.preds.push(Pred::Bound(bound, filter));
        ix
    }

    fn parse_pred_opt(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> u16 {
        match v {
            Some(v) if v.is_object() => self.parse_pred(v, names, classes),
            _ => 0,
        }
    }

    fn parse_pred(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        let kind = v.get("kind").and_then(|k| k.as_str()).unwrap_or("");
        let pred = match kind {
            "not" => {
                let inner = self.parse_pred_opt(v.get("value"), names, classes);
                Pred::Not(inner)
            }
            "and" | "or" => {
                let values = v.get("values").and_then(|x| x.as_array());
                let a = values
                    .and_then(|a| a.first())
                    .map(|p| self.parse_pred(p, names, classes))
                    .unwrap_or(0);
                let b = values
                    .and_then(|a| a.get(1))
                    .map(|p| self.parse_pred(p, names, classes))
                    .unwrap_or(0);
                if kind == "and" {
                    Pred::And(a, b)
                } else {
                    Pred::Or(a, b)
                }
            }
            "compare" => {
                let l = v.get("left").map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                let r = v.get("right").map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                Pred::Cmp(l, r, cmp_of(v.get("comparison").and_then(|c| c.as_str()).unwrap_or("ge")))
            }
            "source_has_under" => Pred::HasUnder,
            "source_undamaged" => Pred::Undamaged,
            "source_damaged" => Pred::Damaged,
            "source_at_location" => Pred::AtLoc,
            "source_shifted" => Pred::Shifted,
            "source_exerted" => Pred::Exerted,
            "your_turn" => Pred::YourTurn,
            "opponent_turn" => Pred::OppTurn,
            "opponent_hand_larger" => Pred::OppHand,
            "has_drop" => Pred::HasDrop,
            "ink_exerted" => Pred::InkExerted,
            "source_played_with_drop" => Pred::PlayedDrop,
            "pr_highest_cost" => Pred::HighestCost,
            "pr_source_sung" => Pred::Sung,
            "pr_had_exerted_here" => Pred::ExertedHere,
            "pr_unique_event_name" => Pred::UniqueName(type_bit(v.get("type").and_then(|t| t.as_str()).unwrap_or(""))),
            "pr_event_name_in_discard" => Pred::NameInDiscard,
            "source_challenged" => Pred::Challenged,
            "history" => Pred::History(self.parse_count_pred(v, names, classes)),
            "player_compare" => Pred::PlayerCmp(stat_field(v.get("field").and_then(|f| f.as_str()).unwrap_or("lore"))),
            "discard_song" => Pred::DiscardSong,
            "pr_board_count" | "pr_history_count" | "count" | "pr_player_value" => {
                let q = self.parse_qty(v, names, classes);
                Pred::Cmp(q, self.push_qty(Qty::Num(1)), cmp_of("ge"))
            }
            _ => Pred::Yes,
        };
        let ix = self.preds.len() as u16;
        self.preds.push(pred);
        ix
    }

    fn parse_count_pred(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        let spec = CountSpec {
            mode: 2,
            zone: 0,
            side: side_of(v.get("side").and_then(|s| s.as_str()).unwrap_or("own")),
            filt: self.parse_count_filt(v, names, classes),
            event: v.get("event").and_then(|e| e.as_str()).map(event_id).unwrap_or(255),
            other: v.get("other").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
            source: v.get("source").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
            distinct: 0,
            state: 0,
            at_source: 0,
            under: 0,
            by_owner: flag(v, "by_owner") as u8,
        };
        let ix = self.counts.len() as u16;
        self.counts.push(spec);
        ix
    }

    fn parse_qty(&mut self, v: &Value, names: &mut Interner, classes: &mut Interner) -> u16 {
        if let Some(n) = v.as_i64() {
            return self.push_qty(Qty::Num(n as i16));
        }
        let kind = v.get("kind").and_then(|k| k.as_str()).unwrap_or("");
        let qty = match kind {
            "multiply" => {
                let factor = v.get("factor").and_then(|n| n.as_i64()).unwrap_or(1) as i16;
                let inner = v.get("value").map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                Qty::Mul(factor, inner)
            }
            "min" => {
                let values = v.get("values").and_then(|a| a.as_array());
                let a = values.and_then(|a| a.first()).map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                let b = values.and_then(|a| a.get(1)).map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                Qty::Min(a, b)
            }
            "add" => {
                let values = v.get("values").and_then(|a| a.as_array());
                let a = values.and_then(|a| a.first()).map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                let b = values.and_then(|a| a.get(1)).map(|p| self.parse_qty(p, names, classes)).unwrap_or(0);
                Qty::Add(a, b)
            }
            "source_stat" => Qty::SourceStat(stat_of(v.get("stat").and_then(|s| s.as_str()).unwrap_or("strength"))),
            "source_damage" => Qty::SourceDamage,
            "under_count" => Qty::Under,
            "context" => Qty::Ctx(ctx_key(v.get("key").and_then(|k| k.as_str()).unwrap_or(""))),
            "count" | "pr_board_count" | "pr_history_count" | "pr_board_sum" | "pr_player_value" => {
                let mode = if kind == "pr_history_count" {
                    2
                } else if kind == "pr_player_value" {
                    3
                } else if kind == "pr_board_count" || v.get("zone").and_then(|z| z.as_str()) == Some("board") {
                    1
                } else {
                    0
                };
                let spec = CountSpec {
                    mode,
                    zone: zone_of(v.get("zone").and_then(|z| z.as_str()).unwrap_or("board")),
                    side: side_of(v.get("side").and_then(|s| s.as_str()).unwrap_or("own")),
                    filt: self.parse_count_filt(v, names, classes),
                    event: v.get("event").and_then(|e| e.as_str()).map(event_id).unwrap_or(255),
                    other: v.get("other").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
                    source: v.get("source").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
                    distinct: match v.get("distinct").and_then(|d| d.as_str()).unwrap_or("") {
                        "color" => 1,
                        "name" => 2,
                        _ => 0,
                    },
                    state: match v.get("state").and_then(|s| s.as_str()).unwrap_or("") {
                        "ready" => 1,
                        "exerted" => 2,
                        "damaged" => 3,
                        _ => 0,
                    },
                    at_source: v.get("at_source").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
                    under: v.get("under").and_then(|o| o.as_bool()).unwrap_or(false) as u8,
                    by_owner: flag(v, "by_owner") as u8,
                };
                let ix = self.counts.len() as u16;
                self.counts.push(spec);
                match mode {
                    1 => Qty::Board(ix),
                    2 => Qty::Hist(ix),
                    3 => Qty::Player(side_of(v.get("side").and_then(|s| s.as_str()).unwrap_or("own")), stat_field(v.get("field").and_then(|f| f.as_str()).unwrap_or("lore"))),
                    _ => Qty::Count(ix),
                }
            }
            _ => Qty::Num(0),
        };
        self.push_qty(qty)
    }

    fn push_qty(&mut self, q: Qty) -> u16 {
        let ix = self.qtys.len() as u16;
        self.qtys.push(q);
        ix
    }

    fn parse_listen(&mut self, v: Option<&Value>, names: &mut Interner, classes: &mut Interner) -> Listen {
        let Some(v) = v else {
            return Listen::default();
        };
        let mut bits = 0u32;
        if let Some(events) = v.get("events").and_then(|e| e.as_array()) {
            for ev in events {
                if let Some(name) = ev.as_str() {
                    let id = event_id(name);
                    if id < 32 {
                        bits |= 1 << id;
                    }
                }
            }
        }
        // events.py `event_matches`: with `alternatives`, the listener matches when one of them
        // does (each a whole listener, with its own events, side, self and ordinal).
        let (alt, alt_n) = match v.get("alternatives").and_then(|a| a.as_array()) {
            Some(list) if !list.is_empty() => {
                let parsed: Vec<Listen> = list.iter().map(|a| self.parse_listen(Some(a), names, classes)).collect();
                let at = self.listens.len() as u16;
                for l in &parsed {
                    bits |= l.bits;
                }
                self.listens.extend(parsed);
                (at, list.len() as u8)
            }
            _ => (0, 0),
        };
        let ordinal = v.get("ordinal");
        let detail = v.get("detail_equals").and_then(|d| d.as_object());
        // A zone this engine has no code for is never an event's origin, so it never matches.
        let origin_code = |z: &str| match zone_of(z) {
            0 => u8::MAX,
            code => code,
        };
        let mut origin = v.get("origin_zone").and_then(|z| z.as_str()).map(origin_code).unwrap_or(0);
        let mut dmg_src_type = 0;
        let mut dmg_origin = 0;
        for (key, value) in detail.into_iter().flatten() {
            let text = value.as_str().unwrap_or("");
            match key.as_str() {
                "origin_zone" => origin = origin_code(text),
                "damage_source_type" => dmg_src_type = type_bit(text),
                "origin" => {
                    dmg_origin = match text {
                        "ability" => DMG_ABILITY,
                        "challenge" => DMG_CHALLENGE,
                        "cost" => DMG_COST,
                        other => panic!("unknown damage origin {other}"),
                    }
                }
                other => panic!("unknown listen detail_equals key {other}"),
            }
        }
        Listen {
            alt,
            alt_n,
            ord_n: ordinal.and_then(|o| o.get("number")).and_then(|n| n.as_u64()).unwrap_or(0) as u8,
            ord_ev: ordinal.and_then(|o| o.get("event")).and_then(|e| e.as_str()).map(event_id).unwrap_or(0),
            ord_any: (ordinal.and_then(|o| o.get("side")).and_then(|s| s.as_str()) == Some("any")) as u8,
            ord_here: ordinal.map_or(false, |o| flag(o, "here")) as u8,
            ord_src: ordinal.map_or(false, |o| flag(o, "source")) as u8,
            ord_filt: self.parse_filt_opt(ordinal.and_then(|o| o.get("filter")), names, classes),
            origin,
            src_types: v
                .get("choosing_source_types")
                .and_then(|t| t.as_array())
                .map(|types| types.iter().filter_map(|t| t.as_str()).fold(0u8, |m, t| m | type_bit(t)))
                .unwrap_or(0),
            dmg_src_owner: flag(v, "damage_source_owner") as u8,
            dmg_src_type,
            dmg_origin,
            by_source: flag(v, "by_source") as u8,
            own_play: (flag(v, "this_or_another")
                || v.get("alternatives").and_then(|a| a.as_array()).is_some_and(|alts| alts.iter().any(|x| flag(x, "self"))))
                as u8,
            bits,
            side: side_of(v.get("side").and_then(|s| s.as_str()).unwrap_or("own")),
            during: match v.get("during").and_then(|d| d.as_str()).unwrap_or("") {
                "own" => 1,
                "opponent" => 2,
                _ => 0,
            },
            self_only: v.get("self").and_then(|s| s.as_bool()).unwrap_or(false) as u8,
            other: v.get("other").and_then(|s| s.as_bool()).unwrap_or(false) as u8,
            together: v.get("together").and_then(|s| s.as_bool()).unwrap_or(false) as u8,
            here: v.get("here").and_then(|s| s.as_bool()).unwrap_or(false) as u8,
            filt: self.parse_filt_opt(v.get("filter"), names, classes),
            max_paid: v.get("max_paid").and_then(|n| n.as_u64()).unwrap_or(255) as u8,
            not_type: v.get("not_type").and_then(|t| t.as_str()).map(type_bit).unwrap_or(0),
            victim_type: v.get("victim_type").and_then(|t| t.as_str()).map(type_bit).unwrap_or(0),
            other_type: v.get("other_type").and_then(|t| t.as_str()).map(type_bit).unwrap_or(0),
            by_owner: v.get("by_owner").and_then(|b| b.as_bool()).unwrap_or(false) as u8,
            defending: v.get("defending").and_then(|b| b.as_bool()).unwrap_or(false) as u8,
            shifted_self: v.get("shifted_self").and_then(|b| b.as_bool()).unwrap_or(false) as u8,
            shifted_onto: v.get("shifted_onto").and_then(|b| b.as_bool()).unwrap_or(false) as u8,
            in_discard: v.get("in_discard").and_then(|b| b.as_bool()).unwrap_or(false) as u8,
            cond: self.parse_pred_opt(v.get("source_condition"), names, classes),
            subj_stat: v.get("subject_stat").and_then(|t| t.get("stat")).and_then(|s| s.as_str()).map(stat_of).unwrap_or(0),
            subj_cmp: cmp_of(v.get("subject_stat").and_then(|t| t.get("comparison")).and_then(|c| c.as_str()).unwrap_or("ge")),
            subj_val: v.get("subject_stat").and_then(|t| t.get("value")).and_then(|n| n.as_i64()).unwrap_or(0) as i8,
            subj_state: match v.get("subject_state").and_then(|s| s.as_str()) {
                Some("ready") => 1,
                Some("exerted") => 2,
                Some("damaged") => 3,
                _ => 0,
            },
            subj_under: v.get("subject_requires_under").and_then(|b| b.as_bool()).unwrap_or(false) as u8,
            subj_kw: v.get("subject_keyword").and_then(|k| k.as_str()).map(kw_flag).unwrap_or(0),
            has_other: v.get("other_requirements").is_some() as u8,
            other_filt: self.parse_filt_opt(v.get("other_requirements").and_then(|o| o.get("filter")), names, classes),
            other_stat: v
                .get("other_requirements")
                .and_then(|o| o.get("subject_stat"))
                .and_then(|t| t.get("stat"))
                .and_then(|s| s.as_str())
                .map(stat_of)
                .unwrap_or(0),
            other_cmp: cmp_of(
                v.get("other_requirements")
                    .and_then(|o| o.get("subject_stat"))
                    .and_then(|t| t.get("comparison"))
                    .and_then(|c| c.as_str())
                    .unwrap_or("ge"),
            ),
            other_val: v
                .get("other_requirements")
                .and_then(|o| o.get("subject_stat"))
                .and_then(|t| t.get("value"))
                .and_then(|n| n.as_i64())
                .unwrap_or(0) as i8,
        }
    }
}

fn flag(v: &Value, key: &str) -> bool {
    v.get(key).and_then(|x| x.as_bool()).unwrap_or(false)
}

/// The cards a `playrule_instruction` is bound to (`BOUND_*`), 0 when none. play_rules.py
/// compiles exactly the sentences "If that character is named Tod, you may play him for free"
/// (Widow Tweed - Kindly Soul), "If you discarded a location card this way, you may play it from
/// your discard for free" (Tiana - Party Hostess) and "if any of the cards that were under them
/// are character cards, you may play those characters from your discard for free" (Sulley & Boo
/// - Scare Buddies) this way; the instruction's filter is the "if". An instruction bound to the
/// triggering card (`instance_event_field`: "you may play this character from your discard")
/// only names its card and has no "if".
fn bound_of(v: &Value) -> u8 {
    let field = |k: &str| v.get(k).and_then(|x| x.as_str());
    match (field("instance_context_field"), field("instances_context_field"), field("instances_event_field")) {
        (Some("recovered_instance"), _, _) => BOUND_RECOVERED,
        (_, Some("discarded_cards"), _) => BOUND_DISCARDED,
        (_, _, Some("under_instances")) => BOUND_UNDER,
        _ => 0,
    }
}

fn side_of(s: &str) -> u8 {
    match s {
        "own" => 1,
        "opponent" => 2,
        "both" => 3,
        "active" => 4,
        "most" => SIDE_MOST,
        "nonactive" => SIDE_NONACTIVE,
        "any" => 0,
        _ => 1,
    }
}

/// The classification a rule or an `apply` op gives (`classifications`), interned like printed
/// classifications; 0 = none. `LabOp` and `LabStatic` hold one: every catalog entry names one, and
/// an entry naming more stops the catalog from loading rather than losing the others.
fn first_class(v: &Value, classes: &mut Interner) -> u16 {
    let Some(list) = v.get("classifications").and_then(|c| c.as_array()) else { return 0 };
    assert!(list.len() <= 1, "a program grants {} classifications; the engine keeps one: {v}", list.len());
    list.first().and_then(|c| c.as_str()).map(|c| classes.intern(c)).unwrap_or(0)
}

fn stat_of(s: &str) -> u8 {
    match s {
        "strength" => 1,
        "willpower" => 2,
        "lore" => 3,
        "cost" => 4,
        _ => 0,
    }
}

fn stat_field(s: &str) -> u8 {
    match s {
        "inkwell" => 2,
        "hand" => 3,
        "lore" => 1,
        _ => 1,
    }
}

/// An instruction's `duration` (durations.py `add_timed`). Python's "next_end" ("until the end of
/// your next turn") and "while_source" have no expiry here, so they, like any other unknown
/// duration, stop the catalog from loading instead of lasting "this turn" (D13 item 6). No Core
/// program uses them.
fn dur_of(s: &str) -> u8 {
    match s {
        "this_turn" => 0,
        "next_start" => 1,
        "target_next_turn" => 2,
        "target_next_ready" => 3,
        "this_challenge" => 4,
        _ => panic!("D13: an instruction with duration {s:?}, which Rust has no expiry for"),
    }
}

fn zone_of(s: &str) -> u8 {
    match s {
        "hand" => 1,
        "discard" => 2,
        "inkwell" => 3,
        "deck" => 4,
        "under" => 5,
        "play" | "board" => 6,
        _ => 0,
    }
}

fn dest_of(s: &str) -> u8 {
    match s {
        "bottom" => 1,
        "inkwell" => 2,
        "top" | "deck_top" => 3,
        "discard" => 4,
        "play" => 5,
        "deck" => 6,
        "under" => 9,
        "hand" => 0,
        _ => 0,
    }
}

fn cmp_of(s: &str) -> u8 {
    match s {
        // "more"/"less" are inclusive in the Python engine ("5 ¤ or more").
        "le" | "less" => 1,
        "more" => 0,
        "gt" => 2,
        "lt" => 3,
        "eq" | "equal" => 4,
        _ => 0,
    }
}

/// The type bit of an action card (next to `TYPE_CHAR`, `TYPE_ITEM` and `TYPE_LOC`).
pub const TYPE_ACTION: u8 = 8;

fn type_bit(s: &str) -> u8 {
    match s {
        "Character" => TYPE_CHAR,
        "Item" => TYPE_ITEM,
        "Location" => TYPE_LOC,
        "Action" => TYPE_ACTION,
        _ => 0,
    }
}

fn color_bit(s: &str) -> u8 {
    match s.to_ascii_lowercase().as_str() {
        "amber" => INK_AMBER,
        "amethyst" => INK_AMETHYST,
        "emerald" => INK_EMERALD,
        "ruby" => INK_RUBY,
        "sapphire" => INK_SAPPHIRE,
        "steel" => INK_STEEL,
        _ => 0,
    }
}

fn ctx_key(s: &str) -> u8 {
    match s {
        "removed_damage" => 1,
        "event_under_count" => 2,
        "lore_lost" => 3,
        // The chosen character, as Python records it when the target is chosen (resolution.py).
        "target_strength" => 4,
        "target_willpower" => 5,
        "target_lore" => 6,
        "target_damage" => 7,
        "target_under_count" => 8,
        "discarded_action_count" => 9,
        // zone_rules.py `zone_mill`: the item cards among those just milled (Quackerjack).
        "milled_item_count" => 10,
        // The triggering event's `amount` (Python `{**context, **context['event']}`): for a
        // "damage_dealt" event, the damage dealt (Mulan - Elite Archer: "deal the same amount of
        // damage").
        "amount" => 33,
        _ => 0,
    }
}

pub const LAB_NO_CHALLENGE: u16 = 1;
pub const LAB_NO_QUEST: u16 = 2;
pub const LAB_NO_BE_CHALLENGED: u16 = 4;
pub const LAB_NO_SING: u16 = 8;
pub const LAB_NO_READY: u16 = 16;
/// "Can't be dealt damage" (`damage_dealt`, durations.py `restricted`): Chief Bogo - Calling the
/// Shots, Hercules - Mighty Leader.
pub const LAB_NO_DAMAGE: u16 = 32;
/// "This character can't sing songs without Sing Together" (Python restriction `sing_alone`).
pub const LAB_NO_SING_ALONE: u16 = 64;
/// "This character can't move to locations" (Max Goof - Rockin' Teen).
pub const LAB_NO_MOVE: u16 = 128;
/// "This character takes no damage from challenges" (`challenge_damage`, damage_rules.py: Mulan -
/// Standing Her Ground, Beast - Snowfield Troublemaker, Rafiki - Mystical Fighter).
pub const LAB_NO_CHALLENGE_DAMAGE: u16 = 1 << 12;
/// "… takes no damage while challenging" (`damage_while_challenging`, damage_rules.py
/// `_damage_immunity`: Pushing Boundaries): no damage of any kind while it is the challenger.
pub const LAB_NO_DAMAGE_CHALLENGING: u16 = 1 << 13;

/// `LabStatic::amount` of a `challenge_damage_stat` rule: the stat its characters deal challenge
/// damage with (damage_rules.py `challenge_base_damage`).
pub const STAT_STRENGTH: i16 = 1;
pub const STAT_WILLPOWER: i16 = 2;
pub const STAT_LORE: i16 = 3;

/// `LabStatic::amount` of a `move_payment` static that makes the move free (engine.py
/// `move_cost` returns 0 for it).
pub const MOVE_FREE: i16 = i16::MAX;

/// `LabStatic::rule` of a `rule_modifier` static "singing_bonus": the characters in scope count
/// as having `amount` more cost to sing songs (Atlantica - Concert Hall: "Characters count as
/// having +2 cost to sing songs while here"; static_rules.py `rule_singing_value`, rule 8.11.3).
pub const RULE_SINGING_BONUS: u8 = 1;

/// `LabStatic::rule` of a `rule_modifier` static "play_unless": "You can't play this character
/// (action) unless …" (Python `rule_can_play`, static_rules.py).
pub const RULE_PLAY_UNLESS: u8 = 3;

/// `LabStatic::rule` of a `rule_modifier` static "hand_inkable": any card in hand may be inked.
pub const RULE_HAND_INKABLE: u8 = 15;

/// `LabStatic::rule` of a `rule_modifier` static "one_challenger": once a character challenged
/// this turn, no other character can (Python `rule_action_filter`, static_rules.py).
pub const RULE_ONE_CHALLENGER: u8 = 41;

/// `LabStatic::rule` "challenge_ready_filter": the character may challenge ready characters that
/// match `tfilt` (Python `rule_challenge_ready`).
pub const RULE_CHALLENGE_READY: u8 = 42;

/// `LabStatic::rule` "challenge_cost_limit": the cards in scope can't be challenged by characters
/// whose printed cost is `amount` or less (Python `rule_action_filter`).
pub const RULE_CHALLENGE_COST_LIMIT: u8 = 43;

/// `LabStatic::rule` "lose_and_cannot_gain": the cards in scope lose the keyword `kw` (Python
/// `rule_keywords`).
pub const RULE_LOSE_KEYWORD: u8 = 44;

/// `LabStatic::rule` "cannot_gain": the cards in scope can't gain the keyword `kw` (Buzz Lightyear -
/// Grounded: "This character can't gain Evasive."). A grant made while the rule applies gives
/// nothing (durations.py `add_timed`, the `grant` op: `rule_restricted(…,'gain_'+k)`); continuous
/// grants are kept off while it applies; printed keywords and grants gained earlier stay
/// (static_rules.py `rule_keywords`).
pub const RULE_CANNOT_GAIN: u8 = 74;

/// `LabStatic::rule` "optional_move_discount": the character may move to a location for `amount`
/// less, `limit` times a turn (static_rules.py `optional_move_discounts`).
pub const RULE_MOVE_DISCOUNT: u8 = 45;
/// `LabStatic::rule` "printed_floor": the stat in `amount` (STAT_*) of the cards in scope can't be
/// less than their printed value once every modifier is applied (rule 6.6.4; Python `rule_stat`,
/// static_rules.py).
pub const RULE_PRINTED_FLOOR: u8 = 106;
/// `LabStatic::rule` "public_deck_top": each opponent of the card's controller plays with the top
/// card of their deck faceup (Roz - Always Watching). The card's text supersedes the rule that a
/// deck stays facedown (1.2.1, 7.2.2); a faceup card is publicly known to all players, its owner
/// included (5.1.1.9), and only that revealed part of the deck stops being private (7.1.3). Python
/// `public_deck_top` (static_rules.py). Read by `Game::public_deck_top`.
pub const RULE_PUBLIC_DECK_TOP: u8 = 146;
/// `LabStatic::rule` of a `rule_modifier` static "play_forbidden": opponents can't play the cards
/// its `cm` matches (static_rules.py `rule_can_play`).
pub const RULE_PLAY_FORBIDDEN: u8 = 30;

/// `LabStatic::rule` of `rule_modifier` statics "shift_alias" (the base also counts as named as
/// its `cm` names for Shift) and "shift_any" (any Shift may go on it): static_rules.py
/// `shift_base_matches`.
pub const RULE_SHIFT_ALIAS: u8 = 31;
pub const RULE_SHIFT_ANY: u8 = 32;

fn restrict_bits(v: &Value) -> u16 {
    let Some(obj) = v.get("restrictions").and_then(|r| r.as_object()) else {
        return 0;
    };
    let mut bits = 0u16;
    for (key, val) in obj {
        if val.as_bool() != Some(true) {
            continue;
        }
        bits |= restrict_key(key);
    }
    bits
}

/// A restriction key (durations.py `restricted`, static_rules.py `rule_restricted`) as a LAB_NO_* bit.
fn restrict_key(key: &str) -> u16 {
    match key {
        "challenge" | "challenge_owner" => LAB_NO_CHALLENGE,
        "quest" => LAB_NO_QUEST,
        "be_challenged" => LAB_NO_BE_CHALLENGED,
        "sing" => LAB_NO_SING,
        // Only Sing Together is still open (Python `_singers` excludes "sing", not "sing_alone").
        "sing_alone" => LAB_NO_SING_ALONE,
        "ready" | "ready_start" => LAB_NO_READY,
        "damage_dealt" => LAB_NO_DAMAGE,
        "move" => LAB_NO_MOVE,
        "challenge_damage" => LAB_NO_CHALLENGE_DAMAGE,
        "damage_while_challenging" => LAB_NO_DAMAGE_CHALLENGING,
        _ => 0,
    }
}

/// "This character can quest the turn he's played" (Dash Parr - Lava Runner).
pub const LAB_MAY_QUEST_DRYING: u16 = 1;
/// "Can challenge ready characters" (Maximus - Relentless Stallion).
pub const LAB_MAY_CHALLENGE_READY: u16 = 2;

/// A continuous static's `permissions`, the keys Python's `permitted` (durations.py) looks up.
fn permit_bits(v: &Value) -> u16 {
    let Some(obj) = v.get("permissions").and_then(|r| r.as_object()) else {
        return 0;
    };
    let mut bits = 0u16;
    for (key, val) in obj {
        if val.as_bool() != Some(true) {
            continue;
        }
        bits |= match key.as_str() {
            "quest_drying" => LAB_MAY_QUEST_DRYING,
            "challenge_ready" => LAB_MAY_CHALLENGE_READY,
            _ => 0,
        };
    }
    bits
}

pub fn kw_flag(name: &str) -> u16 {
    match name {
        "Bodyguard" => KW_BODYGUARD,
        "Evasive" => KW_EVASIVE,
        "Reckless" => KW_RECKLESS,
        "Rush" => KW_RUSH,
        "Ward" => KW_WARD,
        "Support" => KW_SUPPORT,
        "Vanish" => KW_VANISH,
        "Alert" => KW_ALERT,
        "Adventurous" => KW_ADVENTUROUS,
        "Voiceless" => KW_VOICELESS,
        "Challenger" => 1 << 10,
        "Resist" => 1 << 11,
        "Singer" => KW_SINGER_BIT,
        // Boost is a number in this engine; this bit is for keyword tests only.
        "Boost" => 1 << 13,
        _ => 0,
    }
}

fn keywords_of(v: Option<&Value>) -> (u16, i8) {
    let Some(obj) = v.and_then(|v| v.as_object()) else {
        return (0, 0);
    };
    let mut flags = 0u16;
    let mut n = 0i8;
    for (k, val) in obj {
        flags |= kw_flag(k);
        if matches!(k.as_str(), "Challenger" | "Resist" | "Singer") {
            n = val.as_i64().unwrap_or(1) as i8;
        }
    }
    (flags, n)
}

/// Operations whose full Python suspension machine is narrowed to the effect
/// the card actually performs. The verb still runs.
pub fn narrowed_ops() -> &'static [&'static str] {
    &[
        "ink drop replacement is taken as the drops themselves",
        "linked multi-step choices run the child operations in order",
        "ordinal 'the Nth time' listeners use the turn history count",
        "while-source durations last until the source's controller next readies",
    ]
}
