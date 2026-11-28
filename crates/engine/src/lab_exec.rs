// Runs lab programs against the fixed-size game state.

use std::cell::Cell;

use crate::lab::*;

thread_local! {
    static RECURSE: Cell<u8> = const { Cell::new(0) };
    /// Reads made for the cards in play as they are, not for the resolving ability: statics
    /// (`aura_stat`, `aura_flags`) and listener conditions (`queue_listeners`). In them a source is
    /// the card in its slot (no `Frame::src_seq` check: a card played into the place the resolving
    /// ability's card left is asked about itself).
    static IN_STATIC: Cell<u8> = const { Cell::new(0) };
}

pub(crate) fn static_enter() {
    IN_STATIC.with(|depth| depth.set(depth.get().saturating_add(1)));
}

pub(crate) fn static_leave() {
    IN_STATIC.with(|depth| depth.set(depth.get().saturating_sub(1)));
}

fn in_static() -> bool {
    IN_STATIC.with(|depth| depth.get() > 0)
}

/// The interim reading of "this character" for an ability whose card was covered by a card shifted
/// onto it while the ability waited in the bag (D05 part (3), site 5). An open question, not a
/// ruling: the text doesn't decide between (a) the stack (8.10.5: the shifted card performs the
/// turn actions of the card it was put on and keeps its effects; B26's reading for "them") and (b)
/// the covered card, which isn't in play (5.1.1.8) but changed no zone (7.1.6). The main session,
/// for Alex, chose (a) on 2026-11-20. True reads (a): the stack is the ability's card, live while it
/// stays in play, every card of it "this character", and "another" leaves all of their rows out;
/// false reads (b): the covered card isn't in play, and only it and the cards under it are "this
/// character". Its readers, the one place a ruling flips: `live_src` (`live_src_with`: every
/// "this card / this character" read of a resolving ability), `hist_count` (history counts) and
/// `one_challenger_blocks_with` (Prince Charming - Protector of the Realm's PROTECTIVE PRESENCE: is a
/// stack shifted onto the character that challenged still that character, A52). Python's
/// `history_source_rows`, `own_card` and static_rules.py `challenged_this_turn` have the same switch.
const fn stack_read() -> bool {
    true
}

/// How deep keyword, stat and aura lookups, event announcements (`note`) and effects (`run_lab`)
/// may nest. Statics are continuously active (6.4.1) and a keyword is had when an ability gives it
/// (8.1.1), so a lookup must be answered in full; the rules set no depth at which a static stops
/// applying. Core nests far less: an effect (1) announces an event (2) whose listeners read
/// keywords and stats (3), through statics whose conditions read other cards' keywords or stats
/// (one level each). The only Core static whose condition reads the keyword it grants is Game
/// Preserve - Protected Land's EASY TO MISS ("While there's a character with Evasive here, this
/// location gains Evasive"), and its chain ends after two lookups: the location's Evasive reads
/// its characters' Evasive, which no static that reads Evasive gives (`scope_ok` is tested before
/// a condition). Reaching the cap means statics that read each other in a cycle or a nesting no
/// Core card makes: the engine stops there instead of answering "no aura" (D08).
const RECURSE_MAX: u8 = 32;

/// Enter one level of nesting (`RECURSE_MAX`). It never returns false: past the cap the engine
/// panics (a silent "no aura" or "no event" would change a legal game), after clearing the
/// counters as every new game does (`reset_lookup_depth`).
fn recurse_enter() -> bool {
    RECURSE.with(|depth| {
        if depth.get() >= RECURSE_MAX {
            reset_lookup_depth();
            panic!(
                "recurse_enter: keyword, aura or effect lookups nested deeper than {RECURSE_MAX} levels \
                 (statics that read each other in a cycle?); the rules set no such limit (6.4.1, 8.1.1)"
            );
        }
        depth.set(depth.get() + 1);
        true
    })
}

fn recurse_leave() {
    RECURSE.with(|depth| depth.set(depth.get().saturating_sub(1)));
}

/// Start a game with both nesting counters (`RECURSE`, `IN_STATIC`) at 0. A panic unwinds past
/// the `recurse_leave` and `static_leave` calls that would have lowered them, and a caller that
/// catches it goes on on the same thread (the lockstep runner plays its next game there), so every
/// game starts by clearing them (`Game::begin`, `Game::from_visible`): no game is built while
/// another game's lookup is under way on its thread, so they are 0 there except after such a
/// panic.
pub(crate) fn reset_lookup_depth() {
    RECURSE.with(|depth| depth.set(0));
    IN_STATIC.with(|depth| depth.set(0));
}

/// The most steps `run_lab`, or `run_frame` on the legacy program path, takes between two choices
/// (see the checks there).
const LAB_STEPS_MAX: u32 = 10_000;

/// Room for "once" records of activated abilities (`once_fx`, `once_slot`; rule 6.1.13.2): one per
/// card in play and limited activated ability it has, cleared for a slot when another card takes it
/// (`forget_slot_limits`) and for a player's cards as their turn starts (`clear_once`). Every Core
/// card with a "once" activated ability has one, and no static gives one (the abilities statics
/// give: Aladdin - Barreling Through's, Bobby Zimuruski - Soundboard Whiz's, Dumbo - Ninth Wonder
/// of the Universe's, The Great Illuminary - Abandoned Laboratory's, have no "once"), so a legal
/// game needs at most one record per place in play (`MAX_SLOTS`); twice that leaves room for a card
/// with two. A table of 32 stopped recording the 33rd and let that ability be used again (D07);
/// `mark_once` now fails loudly if this is ever full. A record is keyed by place and effect, so two
/// instances of one such ability on one card (two copies of a static giving it) would share one,
/// though each checks independently (6.1.13.2): `act_effects` stops the engine if a card has them.
pub(crate) const ONCE_N: usize = 2 * MAX_SLOTS;
// `once_n` counts the records in a `u8`: a larger table would wrap it and `mark_once`'s check with it.
const _: () = assert!(ONCE_N <= u8::MAX as usize);

/// `Move::Activate` names a card's lab ability as `LAB_ACT_BASE + i`, `i` its index in
/// `act_effects` (`lab_acts` lists them, `do_activate` uses them). Code 250 is the "exert to gain 1
/// lore" move a static gives Reckless characters (`legal_activations`), so the lab codes are 160 to
/// 249: `ACT_MAX` = 90 abilities on one card. Past it `lab_acts` stops the engine.
pub(crate) const LAB_ACT_BASE: u8 = 160;
pub(crate) const ACT_MAX: usize = 250 - LAB_ACT_BASE as usize;

/// The events of a card leaving play ("When this character is banished", "… banished in a
/// challenge", "… leaves play").
const DEPART_BITS: u32 = (1 << EV_BANISHED) | (1 << EV_BANISHED_IN) | (1 << EV_LEAVES);
/// A `Pending::MoveDiscount` answer that uses the optional move discount (`move_payments`); the
/// low byte is the ink drops spent.
const MOVE_DISC: u16 = 1 << 8;

/// One row of this turn's history (Python `s.history`, events.py `_emit`). `Game::hist` keeps
/// every row of the turn: ordinals ("whenever you play a third action", "the first time … each
/// turn") and history counts must see all of them.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct Hist {
    ev: u8,
    player: u8,
    slot: u8,
    card: u16,
    turn: u16,
    /// The location the event's card was at (Python's `location` detail; EMPTY = none), for
    /// "the first time a Floodborn character moves here each turn" (Vine Entrance).
    at: u8,
    /// The event's `by_owner` detail (`EvDetail::by`).
    by: u8,
    /// `Perm::seq` of the card in `slot` and of the location `at` when the event happened
    /// (Python's row `uid` and `location`): a card that later takes the same slot is another
    /// card (u16::MAX = none).
    seq: u16,
    at_seq: u16,
    /// Which card of the stack in `slot` the row is about (Python's row `card_instance`), as a
    /// mark (`push_hist`): a card shifted onto the stack this turn gets one more than every row
    /// of the stack so far, and each card's other rows keep its mark (0 for a card not shifted
    /// onto it this turn, and for a card that isn't in play). A Shift card is put "on top of
    /// another character" (rule 8.10.1) and keeps the slot and entry (`seq`), so two copies of one
    /// card in a stack have the same `slot`, `seq` and `card`, and only this tells the copy on top
    /// from the copy under it, which is another card (6.1.6).
    top: u8,
    /// The physical card the row is about, by its name for limited uses (`Trail::lim_top` of the
    /// row's slot as the row is written: the card on top of the stack, the card the event
    /// happened to). A Shift card gets a new name and the card it covers keeps its own (8.10.1,
    /// 5.1.1.6; `cover_slot_limits`), and a card a Temporary return uncovers takes its name back
    /// (8.10.8.5; `uncover_slot_limits`), so the rows of two copies of one card in one stack, and
    /// the rows written before and after a return, are told apart (`top` is kept per name, and
    /// `hist_count` reads it). 0 when unknown: a row the position loader recorded about a card a
    /// Shift covered later (told apart by `top` and `card` instead), or no card in play.
    name: u16,
    /// A "discard_entered" or "discarded" row: the discard serial its card got (`Game::disc_ser`),
    /// 0 for none. `prev` (on the "discard_entered" row): the serial of the same physical card's
    /// trip to the discard before this one, when the card came back from that pile to the hand or
    /// the Play zone and went in again (`link_trip`), else 0. Together they name the card's own
    /// trips, which "other" leaves out (rule 6.1.6).
    ser: u16,
    prev: u16,
}

/// The details of the event being noted that listeners test (Python `_emit` keyword details).
/// Set around one `note` by `note_with`; the default is "none".
#[derive(Clone, Copy, Debug, Hash)]
struct EvDetail {
    /// `by_owner`: the player who did it ("healed": who removed the damage); 255 = none.
    by: u8,
    /// `origin_zone`: the zone the cards came from (`zone_of` codes; 0 = not recorded).
    origin: u8,
    /// The type bit of the card whose action or ability chose the card ("chosen":
    /// `choosing_source_type`) or dealt the damage ("damage_dealt": `damage_source_type`).
    src_type: u8,
    /// "damage_dealt": the player whose card dealt it (`damage_source_owner`); 255 = none.
    src_owner: u8,
    /// "damage_dealt": `DMG_*` (`origin`); 0 = none.
    dmg_origin: u8,
    /// "damage_dealt": the card that dealt it in a challenge (`by_uid`); EMPTY = none.
    by_slot: u8,
    /// "damage_dealt": the event's `amount`, the damage dealt: the total after damage modifiers
    /// such as Resist (rules 1.9.4.2-1.9.4.3, 4.6.6.1-4.6.6.2, 8.8.1), before replacements. It may
    /// be 0: damage that Resist reduces to 0 is still dealt (1.9.5). A triggered ability reads it
    /// as the `context` quantity `amount` (Mulan - Elite Archer: "the same amount of damage").
    /// "healed": the damage removed (rule 1.9.2.3; `note_removed`).
    amount: u8,
}

const NO_DETAIL: EvDetail = EvDetail { by: 255, origin: 0, src_type: 0, src_owner: 255, dmg_origin: 0, by_slot: EMPTY, amount: 0 };

/// A timed effect on one card (durations "this challenge" and "during their next turn"): a stat
/// change, keywords (`kw`, with a numbered keyword's amount in `kw_n`), when it ends (`phase`;
/// "during their next turn" with the end of `who`'s turn).
///
/// "During their next turn" applies only within that turn (rule 6.1.13.1: "If the current moment
/// or specific period doesn't match the one listed after 'during' … that ability or effect doesn't
/// apply"), unlike an "until" effect, which "applies as soon as it's generated" (6.1.13.3). Its row
/// waits with `start` = that turn's clock (durations.py `add_timed`: `active_turn`) and starts once
/// that turn's Ready step has readied the cards (`finish_ready_step`; Python `timed_for` with
/// `turn_effects_active`); `start` is 0 for a row in force ("this challenge" from the start).
#[derive(Clone, Copy, Debug, Hash)]
struct Aura {
    slot: u8,
    stat: u8,
    amt: i8,
    kw: u16,
    kw_n: i8,
    phase: u8,
    who: u8,
    start: u16,
}

impl Aura {
    /// The row applies now: it isn't waiting for its turn (rule 6.1.13.1).
    fn in_force(&self) -> bool {
        self.start == 0
    }
}

/// A floating triggered ability (rule 6.2.7.1; Python `s.floating`, created by `spawn_trigger`).
/// `Trail::floats` keeps each one until it ends: its duration expires (`clear_this_turn`), "the
/// next time" has happened (`once`), or the character it is tied to leaves play (`float_live`).
#[derive(Clone, Copy, Debug, Hash)]
struct Float {
    effect: u16,
    owner: u8,
    source: u8,
    /// The `Perm::seq` of the card in `source` that made it (u16::MAX for none: an action's). The
    /// ability exists for its duration whatever happens to that card (6.2.7.1), but a card put
    /// into the slot after it left play is a new card (7.1.6): never "this card" for the ability
    /// (`queue_floats`), and never the source its instances are put in the bag for (`push_bag`
    /// would otherwise take that new card's `Perm::seq`).
    source_seq: u16,
    /// The character it is tied to (the trigger's "they", "that character"), or EMPTY.
    bound: u8,
    /// That character's `Perm::seq` as the ability was created (u16::MAX when not tied). The
    /// ability is about that card only (Python's `fixed_uid`): a card that leaves play becomes a
    /// new card (rule 7.1.6), so a card later put into the same slot isn't "they".
    bound_seq: u16,
    once: u8,
    this_turn: u8,
}

/// A triggered ability a character gained for a time (durations.py `add_timed` with `effects`):
/// the character's own ability while it lasts (engine.py `abilities`), "this turn" in every
/// catalog card (Mulan - Martial Arts Master, Hero Work).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct Grant {
    /// How many times the character gained these abilities (0 = a free entry). Each instance
    /// triggers on its own: two Mulans choosing one character make it draw twice (engine.py
    /// `abilities` lists one row per timed effect).
    copies: u8,
    slot: u8,
    /// The character's `Perm::seq`: the grant is gone with it (Python's timed row names its uid).
    seq: u16,
    /// The first granted ability (an index into `effects`) and how many.
    eff: u16,
    n: u8,
}

/// One entry per character and granted ability (instances are counted in `copies`), and an entry
/// whose character has left play is reused (`add_grant`), so this holds every live grant while the
/// catalog has at most two granted abilities (Mulan - Martial Arts Master's and Hero Work's; the
/// test `r5_every_granted_ability_lasts_this_turn` counts them). Rule 6.4.2.2: the effect reaches
/// every character in play as it resolves, however many there are.
const GRANT_N: usize = 2 * MAX_SLOTS;

/// The card that last left a slot, as it was in play (Python's departure snapshot: expressions.py
/// `source_snapshot`, engine.py `_remember_departure`).
///
/// - Its characteristics (¤, ⛉, ◊, cost) are last-known information (rule 6.7.7), read by any
///   ability that needs them once the card is gone (`departed_snap`).
/// - How it was played (Shift, ink drops) stays true of it.
/// - Its state (damage, exerted, at a location, the cards under it) is not a characteristic:
///   6.7.7 keeps none of it, and a present-tense "if" is checked as the effect resolves (6.2.4),
///   when the card is no character (5.3.1), has no damage (1.9.6) and no stack (5.1.1.7). Only an
///   ability triggered by the card's own leaving reads it, as its past-tense text asks: "for each
///   card that was under him" (Goofy - Ghost of Jacob Marley), "if he had a card under him" (Merlin
///   - Completing His Research), "the cards that were under them" (`departed_state`).
#[derive(Clone, Copy, Debug, Hash)]
pub(crate) struct Snap {
    pub(crate) strength: i8,
    pub(crate) willpower: i8,
    pub(crate) lore: i8,
    pub(crate) damage: u8,
    /// How many cards were under it (`under_count`), facedown ones included.
    pub(crate) under: u8,
    /// SNAP_* bits: exerted (`source_ready` False), at a location (`source_location`), played
    /// with ink drops (`played_with_drop`), a faceup card under it (a Shift base), and for a
    /// location an exerted character at it (`source_exerted_here`).
    pub(crate) flags: u8,
    /// Its `Perm::seq`: which card of that slot it was, so a later card there is not taken for it.
    pub(crate) seq: u16,
    /// The pile that was under it, in order (Python's `under_instances`, read by
    /// `zone_under_departed` and Sulley & Boo's `instances_event_field`).
    pub(crate) cards: [u16; MAX_UNDER],
    /// The discard serial (`Game::disc_ser`) this card got as its leaving play put it into its
    /// player's discard, 0 when it went elsewhere: "this card" in the discard is that one card,
    /// not another copy and not this card once it has left the discard, even if it came back
    /// (rules 6.1.11.1, 7.1.6; `source_ser`).
    pub(crate) ser: u16,
    /// The discard serials the cards of `cards` got as they entered the discard with it (same
    /// order; 0 for one that didn't): "the cards that were under them" are those cards.
    pub(crate) under_ser: [u16; MAX_UNDER],
}

impl Snap {
    /// The snapshot without its discard serials, which number cards and differ between two ways
    /// to reach the same position (`trail_key`; the position's discard serials aren't part of
    /// `fingerprint` either).
    fn sans_ser(self) -> Snap {
        Snap { ser: 0, under_ser: [0; MAX_UNDER], ..self }
    }
}

// Written out: `[u16; MAX_UNDER]` (`cards`, `under_ser`) is longer than the arrays `Default` is
// derived for (MAX_UNDER is a whole deck since D07).
impl Default for Snap {
    fn default() -> Self {
        Self {
            strength: 0,
            willpower: 0,
            lore: 0,
            damage: 0,
            under: 0,
            flags: 0,
            seq: 0,
            cards: [0; MAX_UNDER],
            ser: 0,
            under_ser: [0; MAX_UNDER],
        }
    }
}

/// An earlier departure from a place (`Trail::older`): the card that left `slot` and its
/// last-known information (`snap`, whose `seq` says which card of that place it was), kept after
/// another card has entered that place and left play too, while an ability of the earlier card
/// still waits to read it. A card that leaves play becomes a new card (7.1.6): the later card's
/// facts are its own, and "that card", "him", "the cards that were under them" still name the
/// earlier one (6.1.11), with its last-known characteristics (6.7.7).
#[derive(Clone, Copy, Debug, Hash)]
struct Departed {
    slot: u8,
    card: u16,
    snap: Snap,
}

pub(crate) const SNAP_EXERTED: u8 = 1 << 0;
pub(crate) const SNAP_AT: u8 = 1 << 1;
pub(crate) const SNAP_DROP: u8 = 1 << 2;
pub(crate) const SNAP_SHIFTED: u8 = 1 << 3;
/// expressions.py `source_exerted_here`: an exerted character was at this location (The Frozen
/// Vine - Monstrous Plant: "When this location is banished, if there was an exerted character
/// here, …").
pub(crate) const SNAP_EXERTED_HERE: u8 = 1 << 4;
/// A timed `play_forbidden` row (applied_rules.py `start_applied` for `rule_play_forbidden`):
/// players other than `owner` can't play cards `cm` matches until clock `until` starts.
#[derive(Clone, Copy, Debug, Hash)]
struct Forbid {
    owner: u8,
    cm: u16,
    until: u16,
}

/// A "the next character you play this turn enters play …" row (applied_rules.py `start_applied`
/// for `next_entry_modifier`; Powhatan's Staff). The next card of `owner`'s that `filt` matches,
/// played during clock `turn`, uses it up as it enters play (engine.py `apply_entry`, rule
/// 6.7.9): it enters exerted (`exerted`) and gains `kw` (`kw_n` for a numbered keyword) for the
/// op duration `dur`. `on` 0 is a free row.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct EntryMod {
    on: u8,
    owner: u8,
    filt: u16,
    exerted: u8,
    kw: u16,
    kw_n: i8,
    dur: u8,
    turn: u16,
}

/// One card's full resolutions this turn of one of its limited abilities (`Trail::lims`; rules
/// 6.1.1, 6.1.13.2): the card named `card` (`Trail::lim_top`) has fully resolved `effect` `uses`
/// times. `effect` is a triggered ability's lab effect index, or `0x8000 |` the static index of a
/// `first_damage_prevention` (`first_damage_rule`).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct LimUse {
    card: u16,
    effect: u16,
    uses: u8,
}

/// A card a Shift covered in the pile under `slot`, by its name for `Trail::lims` (`Trail::lim_cov`).
#[derive(Clone, Copy, Debug, Hash)]
struct LimCov {
    slot: u8,
    card: u16,
}

/// A card a Duo or Combo Shift's second base brought into the pile under `slot` (`absorb_stack`),
/// by its name for `Trail::lims` and its place `at` in that pile (0 the pile's first card)
/// (`Trail::lim_abs`).
#[derive(Clone, Copy, Debug, Hash)]
struct LimAbs {
    slot: u8,
    at: u8,
    card: u16,
}

#[derive(Clone, Debug, Hash)]
struct Trail {
    /// The timed effects kept as auras, while they apply or wait for their turn (`Aura`); a row is
    /// removed when its duration ends (`expire_timed`) or a new card takes its slot (`place`). The
    /// rules set no limit on how many there are, so neither does this list: a fixed table of 16
    /// dropped the seventeenth live one (D07).
    timed: Vec<Aura>,
    /// This turn's uses of limited abilities ("Once during your turn", "Twice during your turn",
    /// Lilo - Bundled Up's "the first time this character would take damage"), one row per card
    /// and ability (`lim_n` rows), emptied as each turn starts. Each card's uses are its own
    /// (6.1.13.2: "each ability checks independently"; Python keys `resolved_counts` by the card's
    /// uid and instance): a row names its card by the name it got when it was put into its place
    /// or shifted on top (`lim_top`), which no other card has. The rules set no limit on how many
    /// there are, so neither does this table: it is kept inline up to 16 rows, so cloning a `Game`
    /// stays a copy of its bytes, and moves to the heap past them (`Spill`). A fixed table of 16
    /// stopped recording the seventeenth use of a turn and let that ability resolve again (D07).
    lims: Spill<LimUse, 16>,
    lim_n: u16,
    /// Per place in play, the name of its top card for `lims`: a new one each time a card is put
    /// there (`place`) or shifted on top (8.10.1; `cover_slot_limits`). A card shifted on top is a
    /// new card whose abilities have never resolved: it doesn't gain the text of the card under it
    /// (8.10.5, 5.1.1.6). An ability keeps the name its card had when it was put in the bag
    /// (`BagItem::src_lim`) or started resolving (`Frame::src_lim`), and checks and counts that
    /// card's uses (6.1.13.2), whichever card is on top of the place by the time it resolves.
    lim_top: [u16; MAX_SLOTS],
    /// The names of the cards a Shift covered (`lim_cov_n` rows), each place's in the order of its
    /// pile: they are the pile's first cards, the latest first (`Game::shift_onto` and
    /// `absorb_stack` put the covered card first). A covered card keeps its name, and so its uses,
    /// while it stays in the pile, and counts them again if it is the top card again (Temporary
    /// Shift's return, 8.10.8.5). Inline up to 8 rows (`Spill`); the rules set no limit.
    lim_cov: Spill<LimCov, 8>,
    lim_cov_n: u16,
    /// The cards of a Duo or Combo Shift's second base (8.10.8.3, 8.10.8.4; `absorb_stack`) that an
    /// ability waiting when the Shift was made names as its event's card ("them"), `lim_abs_n`
    /// rows: each by its name and its place in the pile under the first base, kept while it stays
    /// in that pile and the stack in play. A card no waiting ability names gets no row: an ability
    /// added to the bag later names a stack's top card (`ev_facts`), never one of these. They come
    /// after the first base's whole pile, so they aren't `lim_cov` rows (those are the pile's first
    /// cards): `lim_where` (`trail_key`, `fingerprint`), `pile_lim` and the Temporary returns'
    /// names don't read them. Only `lim_in_stack` does, for `event_subject`: "them" stays the
    /// merged stack while the event's card is in it, as when it is the first base (D23 (a)). Kept
    /// in step with the pile by the helpers that keep `lim_cov` (`cover_slot_limits`,
    /// `uncover_slot_limits`, `pile_card_limits_leave`, `cov_leave_all`) and dropped when the stack
    /// leaves play (`vacate`). Inline up to 4 rows (`Spill`), so cloning a `Game` stays a copy of
    /// its bytes; the rules set no limit.
    lim_abs: Spill<LimAbs, 4>,
    lim_abs_n: u8,
    /// The next name for `lim_top` (never 0, which names no card: an action's abilities).
    lim_next: u16,
    /// The names of the cards a Shift is covering (`covered`, `covered2`) while its "played" event
    /// is noted, 0 for none; and the name a covered card's listener is put in the bag with
    /// (`push_lim`, 0 = the name of the card on top of the listener's place).
    covered_lim: [u16; 2],
    push_lim: u16,
    together: u8,
    shifted: u8,
    /// The card a Shift is putting the played card on top of, while that "played" event is noted
    /// (u16::MAX = none). Python `cover_shift_bases` hands its play listeners to `_emit` as extra
    /// observers.
    covered: u16,
    /// The second card a Duo or Combo Shift covers (u16::MAX when none).
    covered2: u16,
    /// Ink paid for the card whose "played" event is being noted (255 = not a play). Python's
    /// listener test `max_paid` (events.py) reads it.
    paid: u8,
    /// The entering card was played exerted by choice: only then does an entry reward apply.
    entry_choice: u8,
    /// Ink drops removed by the last payment.
    drops_spent: u8,
    /// The card of an event without a slot (an action being played), for listener filters.
    ev_card: u16,
    /// The discard serial of `ev_card` while a card entering a discard pile, or discarded, is
    /// announced (`push_discard_ser`, `note_discarded`), or while an action's play is announced,
    /// the serial that card keeps if it goes to the discard (`begin_action`, `play_ser`); 0
    /// otherwise.
    ev_ser: u16,
    /// The floating triggered abilities that exist, oldest first. The rules set no limit on how
    /// many there are (6.2.7.1), so neither does this list: a fixed table of 8 dropped the ninth
    /// one made (D07).
    floats: Vec<Float>,
    /// Triggered abilities characters gained this turn (`lab_grant`).
    grants: [Grant; GRANT_N],
    /// The card that last left each slot, so "this card" can be found after it left play.
    gone: [u16; MAX_SLOTS],
    /// The card that last left each slot as it was in play (`note_departed`): its ¤, ⛉ and ◊ as it
    /// left (Python's departure snapshot `source_strength`, `source_willpower`, `source_lore`; rule
    /// 6.7.7's characteristic values, for "the ¤ he had in play"), its state and the pile under it.
    /// One per slot, so a board wipe loses none of them before their triggers resolve.
    snap: [Snap; MAX_SLOTS],
    /// The departures `gone` and `snap` no longer hold because a later card entered the same place
    /// and left play too, kept while an ability of the earlier card still waits to read them (in
    /// the bag or resolving: `departure_read`). The facts are that card's, not its place's (rules
    /// 6.1.11, 6.7.7, 7.1.6); `departed_of` finds them by the card's `Perm::seq`. Each one is
    /// read by a waiting ability of its own, so there are never more than the abilities in the bag
    /// plus the resolving one (`note_departed` asserts it); none is ever dropped while it is read.
    older: Vec<Departed>,
    /// Python `next_ready_cap` rows (applied_rules.py), per player: at most this many characters
    /// ready in the ready step at clock `ready_cap_at` (0 = no row).
    ready_cap: [u8; 2],
    ready_cap_at: [u16; 2],
    /// A capped ready step waiting for its choices: the characters that may ready, those chosen
    /// so far, and how many are still to be chosen.
    cap_pool: u64,
    cap_chosen: u64,
    cap_left: u8,
    /// The other cards that readying has readied (exerted ones that became ready, a slot mask):
    /// their "readied" events wait for the chosen ones (`pick_ready_cap`, `note_readied`).
    cap_readied: u64,
    /// Sing Together in progress (Python `s.singing`, engine.py): the song's index in its zone
    /// (`sing_zone`; the hand for a free move) and the total cost the singers must reach.
    sing_hand: u8,
    sing_need: u8,
    /// The last action played: whether it was sung and by which characters (a slot mask). Python
    /// keeps them in the action's context as `sang_this_song` / `song_singers`.
    sang: u8,
    singers: u64,
    /// The next `Perm::seq` (entry order of permanents).
    next_seq: u16,
    /// Timed play restrictions (Toulouse - Rough and Tumble, Keep the Ancient Ways); a row whose
    /// `until` has come is over and is dropped at the next insert. The rules set no limit on how
    /// many restrictions apply at once (each resolved effect lasts its whole duration, 6.1.13.3,
    /// 6.4.2.1), and a legal game makes more than 8: four Toulouses and four Keep the Ancient
    /// Ways in one turn, with the opponent's rows from their turn still running. So neither does
    /// this list: a fixed table of 8 dropped the ninth (D07).
    forbid: Vec<Forbid>,
    /// The details of the event being noted (`note_with`).
    detail: EvDetail,
    /// Cards (one bit per slot) whose damage event both Lilo - Bundled Up's prevention and a
    /// damage barrier could replace: their player chooses which applies (rule 6.5.7,
    /// `Pending::Replacement`) before anything else happens, so a later damage event finds both
    /// used up (`ask_replacement`, `resolve_replacement`).
    repl_owed: u64,
    /// Pending "next character you play this turn" entry rows (Powhatan's Staff). A row used up
    /// or of an earlier turn is over and is dropped. The rules set no limit on how many such
    /// effects wait for the next character (6.7.9 applies them all as it is played), and a legal
    /// turn makes more than 4: four Staffs and an item readied (Edna Mode - Super Suit Designer)
    /// to use one again. So neither does this list: a fixed table of 4 dropped the fifth (D07).
    entry: Vec<EntryMod>,
    /// Per player, more cards they may put into their inkwell this turn (rule 4.2.3.1; Python's
    /// `ink_allowance` rows, ink_rules.py `ink_limit`). Only the position loader sets it
    /// (`load_ink_allowance`): no Core card makes one.
    ink_extra: [u8; 2],
    /// Sing Together in progress: the singers chosen so far, one at a time (a slot mask; Python
    /// `s.singing['selected']`, `Pending::Singers`).
    sing_chosen: u64,
    /// Where the song being sung together waits while its singers are chosen (`begin_singing`):
    /// 0 the hand, sung as a free move; otherwise a play instruction's `PlayOpt` zone (1 the hand,
    /// 2 the discard, 4 the top of the deck), played from there by `pr_execute`.
    sing_zone: u8,
}

impl Default for Trail {
    fn default() -> Self {
        Self {
            timed: Vec::new(),
            lims: Spill::new(LimUse { card: 0, effect: 0, uses: 0 }),
            lim_n: 0,
            lim_top: [0; MAX_SLOTS],
            lim_cov: Spill::new(LimCov { slot: EMPTY, card: 0 }),
            lim_cov_n: 0,
            lim_abs: Spill::new(LimAbs { slot: EMPTY, at: 0, card: 0 }),
            lim_abs_n: 0,
            lim_next: 1,
            covered_lim: [0; 2],
            push_lim: 0,
            together: 0,
            shifted: 0,
            covered: u16::MAX,
            covered2: u16::MAX,
            paid: 255,
            drops_spent: 0,
            entry_choice: 0,
            ev_card: u16::MAX,
            ev_ser: 0,
            floats: Vec::new(),
            grants: [Grant { copies: 0, slot: EMPTY, seq: 0, eff: 0, n: 0 }; GRANT_N],
            gone: [u16::MAX; MAX_SLOTS],
            snap: [Snap::default(); MAX_SLOTS],
            older: Vec::new(),
            ready_cap: [0; 2],
            ready_cap_at: [0; 2],
            cap_pool: 0,
            cap_chosen: 0,
            cap_left: 0,
            cap_readied: 0,
            sing_hand: 0,
            sing_need: 0,
            sang: 0,
            singers: 0,
            next_seq: 0,
            forbid: Vec::new(),
            detail: NO_DETAIL,
            repl_owed: 0,
            entry: Vec::new(),
            ink_extra: [0; 2],
            sing_chosen: 0,
            sing_zone: 0,
        }
    }
}

impl Game {
    /// Test helper: drop every pending "next character you play this turn" row (Powhatan's
    /// Staff), leaving the rest of the position as it is.
    pub fn test_clear_entry_rows(&mut self) {
        for e in self.trail.entry.iter_mut() {
            e.on = 0;
        }
    }

    /// Test helper: forget this turn's uses of limited abilities, leaving the rest as it is.
    pub fn test_clear_limits(&mut self) {
        self.trail.lim_n = 0;
    }

    /// Test helper for a path no Core sequence reaches (D17): mark a replacement choice owed for
    /// the card in `slot`, as `replace_damage` does when one damage event meets Lilo - Bundled Up's
    /// EXTRA LAYERS and a damage barrier, then ask it as the engine does once the operation that
    /// dealt the damage is done (`ask_replacement`). Returns whether `Pending::Replacement` is now
    /// asked. A test makes one of the two replacements unavailable first to drive the case where
    /// one is gone before the choice is asked.
    pub fn test_owe_replacement(&mut self, slot: u8) -> bool {
        self.owe_replacement(slot);
        self.ask_replacement()
    }

    /// Test helper: how many cards of a Duo or Combo Shift's second base are kept by name for a
    /// waiting ability (`Trail::lim_abs` rows), and whether that table has moved to the heap
    /// (`Spill`). Inline, cloning a `Game` copies it as bytes and allocates nothing for it.
    pub fn test_lim_abs(&self) -> (usize, bool) {
        (self.trail.lim_abs_n as usize, self.trail.lim_abs.spilled())
    }

    /// Test helper: forget the turn history (with this turn's free moves, `free_moves`), leaving the
    /// rest as it is.
    pub fn test_clear_history(&mut self) {
        self.hist.clear();
        self.free_moves.clear();
    }

    /// Test helper: the on/off keywords the card in `slot` has now (`flags`: printed, from
    /// statics and from the effects in force), as `KW_*` bits.
    pub fn test_keywords(&self, slot: u8) -> u16 {
        self.flags(slot)
    }

    /// Test helper: the ⬡ `owner` pays to move the character in `character` to the location in
    /// `location` now, from the `move_payment` statics in play (`lab_move_cost`).
    pub fn test_move_cost(&self, owner: u8, character: u8, location: u8) -> u8 {
        self.lab_move_cost(owner, character, location)
    }

    /// Test helper: whether the card in `slot` is the resolving ability's own card, live, under
    /// the reading `stack` of a Shift onto it (`live_src_with`; true is `stack_read`'s reading (a),
    /// false reading (b)).
    pub fn test_live_src_with(&self, slot: u8, stack: bool) -> bool {
        self.live_src_with(slot, stack)
    }

    /// Test helper: this turn's history count of `event` rows by the player of the card in `slot`
    /// (`hist_count`, read for that card as a static of it would read it): "another" leaves out
    /// that card's own rows; "this character" counts its stack's rows, less those of a card that
    /// has left the stack since.
    pub fn test_history_count(&self, slot: u8, event: &str, other: bool, this_character: bool) -> i16 {
        let Some(code) = event_code(event) else { return -1 };
        let spec = CountSpec {
            mode: 0,
            zone: 0,
            side: 1,
            filt: 0,
            event: code,
            other: other as u8,
            source: this_character as u8,
            distinct: 0,
            state: 0,
            at_source: 0,
            under: 0,
            by_owner: 0,
        };
        self.hist_count(spec, self.slots[slot as usize].owner, slot)
    }

    /// The lasting effects kept here that `summary` doesn't show, for `fingerprint`: timed auras
    /// (Cobra Bubbles - Dedicated Official: "chosen opposing character can't challenge … during
    /// their next turn"), temporary triggered abilities, triggered abilities gained this turn
    /// (`grants`), ready caps, pending Powhatan's Staff rows and this turn's uses of limited
    /// abilities. Two positions that differ only in them play differently later. With `all` false,
    /// this turn's "moved" and "chosen" history rows are left out (`loop_parts`, rule 6.1.10).
    fn trail_key(&self, all: bool) -> String {
        // Every row, those waiting for their turn with the turn they start in (`start`): a grant
        // "during their next turn" applies then (rule 6.1.13.1), so it is part of the position.
        let mut auras: Vec<_> =
            self.trail.timed.iter().map(|a| (a.slot, a.stat, a.amt, a.kw, a.kw_n, a.phase, a.who, a.start)).collect();
        // In any order: the same effects applied in another order are the same position.
        auras.sort_unstable();
        // Floating abilities that can still trigger, with the card each is tied to (`bound`,
        // `bound_seq`), oldest first (the order they are queued in). One whose character has left
        // play has ended (`float_live`), even before the next event removes it.
        let floats: Vec<_> = self.trail.floats.iter().filter(|f| self.float_live(f)).collect();
        // This turn's history: ordinals ("whenever you play a third action") and history counts
        // read it, so two positions that differ only in it play differently later in the turn.
        // Its order is never read, so it is a set of rows here.
        // Discard serials only name cards (`trip_key` keeps what they tell). So do the names for
        // limited uses (`Hist::name`, given in play order): which card of a stack a row is about is
        // its mark (`Hist::top`), kept per physical card.
        let mut hist: Vec<Hist> = self
            .turn_hist()
            .filter(|h| all || h.ev != EV_MOVED && h.ev != EV_CHOSEN)
            .map(|h| Hist { ser: 0, prev: 0, name: 0, ..h })
            .collect();
        hist.sort_unstable();
        // A temporary ability whose card has left play reads that card's last-known information
        // when it triggers later (6.7.7), so it is part of the position.
        // A float's own card counts once it is no longer the card in its slot (`source_seq`: the
        // slot may hold a new card by then, 7.1.6), its bound character once its slot is empty.
        let mut gone: Vec<(u8, u16, Snap)> = floats
            .iter()
            .flat_map(|f| {
                let source_gone = f.source != EMPTY
                    && (f.source as usize) < MAX_SLOTS
                    && (!self.occupied[f.source as usize] || f.source_seq != u16::MAX && self.slots[f.source as usize].seq != f.source_seq);
                let bound_gone = f.bound != EMPTY && (f.bound as usize) < MAX_SLOTS && !self.occupied[f.bound as usize];
                [source_gone.then_some(f.source), bound_gone.then_some(f.bound)]
            })
            .flatten()
            .map(|s| (s, self.trail.gone[s as usize], self.trail.snap[s as usize].sans_ser()))
            .collect();
        gone.sort_unstable_by_key(|g| g.0);
        gone.dedup_by_key(|g| g.0);
        // Only grants on a character still in play: one that left with its character changes
        // nothing later, so it must not tell two positions apart.
        let mut grants: Vec<_> =
            self.trail.grants.iter().filter(|g| self.grant_live(g)).map(|g| (g.slot, g.seq, g.eff, g.copies)).collect();
        grants.sort_unstable();
        // Pending "next character you play this turn" rows (Powhatan's Staff), in any order.
        let mut entry: Vec<_> = self.trail.entry.iter().filter(|e| e.on != 0 && e.turn == self.clock).copied().collect();
        entry.sort_unstable();
        // This turn's uses of limited abilities ("once during your turn"; reset when the turn
        // passes), in any order, as their readers count them: each with where its card is, never
        // with the card's name (`lim_key_rows`).
        let lim = self.lim_key_rows();
        // This turn's extra ink (only the position loader sets it), named only when there is some,
        // so every other position keeps its key.
        let ink_extra =
            if self.trail.ink_extra == [0, 0] { String::new() } else { format!("ink{:?}", self.trail.ink_extra) };
        let mut key = format!(
            "{auras:?}{floats:?}{:?}{:?}{hist:?}{gone:?}{grants:?}{entry:?}{lim:?}{ink_extra}",
            self.trail.ready_cap, self.trail.ready_cap_at
        );
        // While a capped readying waits for its choice, the cards it has already readied: their
        // "readied" events come with the chosen ones (`pick_ready_cap`). Only when there are any,
        // so every other position keeps its key.
        if self.trail.cap_readied != 0 {
            key.push_str(&format!("cr{:x}", self.trail.cap_readied));
        }
        // An earlier card's departure facts that a waiting ability of that card still reads
        // (`Trail::older`; 6.7.7, 7.1.6): what it does when it resolves depends on them. Only
        // when there are any, so every other position keeps its key.
        let mut older: Vec<(u8, u16, Snap)> = self
            .trail
            .older
            .iter()
            .filter(|d| self.departure_read(d.slot, d.snap.seq))
            .map(|d| (d.slot, d.card, d.snap.sans_ser()))
            .collect();
        if !older.is_empty() {
            older.sort_unstable_by_key(|d| (d.0, d.2.seq));
            key.push_str(&format!("{older:?}"));
        }
        key
    }

    /// The grant is in use and its character is still in play (the same card: `Perm::seq`).
    fn grant_live(&self, g: &Grant) -> bool {
        g.copies != 0
            && (g.slot as usize) < MAX_SLOTS
            && self.occupied[g.slot as usize]
            && self.slots[g.slot as usize].seq == g.seq
    }

    /// This turn's history rows, oldest first (Python `s.history`, emptied at each turn start).
    fn turn_hist(&self) -> impl Iterator<Item = Hist> + '_ {
        let clock = self.clock;
        self.hist.iter().copied().filter(move |h| h.turn == clock)
    }

    /// Adds a row to this turn's history; a row of an earlier turn is dropped first (Python
    /// engine.py: `s.history=[]` as each turn starts).
    fn push_hist(&mut self, mut h: Hist) {
        if self.hist.first().is_some_and(|f| f.turn != self.clock) {
            self.hist.retain(|r| r.turn == h.turn);
        }
        let live = |g: &Game, s: u8| s != EMPTY && g.occupied.get(s as usize).copied().unwrap_or(false);
        h.seq = if live(self, h.slot) { self.slots[h.slot as usize].seq } else { u16::MAX };
        h.at_seq = if live(self, h.at) { self.slots[h.at as usize].seq } else { u16::MAX };
        // Which card of the stack the row is about (`Hist::top`). A Shift play puts a new card on
        // top (8.10.1): one more than every row of the stack so far. Any other row is about the
        // card on top and keeps that card's mark, the highest of its earlier rows (0 for none): a
        // card that is on top again after a Temporary Shift card on it returned to the hand
        // (8.10.8.5) keeps its own. A card is played into a stack already played into this turn
        // only by Shift (a card played otherwise enters play anew, 4.3.3.1), which also marks the
        // Shift plays a position loader records (`loaded_history`, without `Trail::shifted`).
        //
        // A card's earlier rows are found by its name (`Hist::name`), so each physical card keeps its
        // own mark: a copy shifted onto another copy of the same card, then returned by its
        // Temporary Shift, leaves the copy under it with that copy's mark (D05 part (3)). A row
        // whose card has no named rows yet takes the mark of the loader's rows of its card (name 0,
        // marked as before); a row of unknown name (the loader's) reads every row of its card, as
        // before.
        h.top = 0;
        if h.seq != u16::MAX {
            let (mut stack, mut named, mut card, mut unnamed, mut played) = (0u8, None::<u8>, 0u8, 0u8, false);
            for r in self.hist.iter().filter(|r| r.turn == h.turn && r.slot == h.slot && r.seq == h.seq) {
                stack = stack.max(r.top);
                if h.name != 0 && r.name == h.name {
                    named = Some(named.map_or(r.top, |m| m.max(r.top)));
                }
                if r.card == h.card {
                    card = card.max(r.top);
                    if r.name == 0 {
                        unnamed = unnamed.max(r.top);
                    }
                }
                played |= r.ev == EV_PLAYED;
            }
            let own = if h.name != 0 { named.unwrap_or(unnamed) } else { card };
            h.top = if h.ev == EV_PLAYED && (self.trail.shifted != 0 || played) { stack.saturating_add(1) } else { own };
        }
        // The card that entered a discard, or was discarded, by its discard serial
        // (`push_discard_ser`, `note_discarded`).
        h.ser = if h.ev == EV_DISCARD_ENTERED || h.ev == EV_DISCARDED { self.trail.ev_ser } else { 0 };
        h.prev = 0;
        self.hist.push(h);
    }

    /// The card that just entered a discard with serial `ser` is the same physical card that went
    /// there earlier with serial `prev` (it came back to the hand or the Play zone): its new trip
    /// continues the earlier ones (rule 6.1.6, `own_trips`). Nothing when either is 0.
    fn link_trip(&mut self, ser: u16, prev: u16) {
        if ser == 0 || prev == 0 {
            return;
        }
        let clock = self.clock;
        if let Some(h) = self.hist.iter_mut().rev().find(|h| h.turn == clock && h.ev == EV_DISCARD_ENTERED && h.ser == ser) {
            h.prev = prev;
        }
    }

    /// The discard serials of one physical card's trips to the discard this turn, from its latest,
    /// `ser`, back through the earlier ones (`Hist::prev`); empty for 0.
    fn own_trips(&self, ser: u16) -> Vec<u16> {
        let mut trips = Vec::new();
        let mut cur = ser;
        while cur != 0 && !trips.contains(&cur) && trips.len() < 64 {
            trips.push(cur);
            cur = self.turn_hist().find(|h| h.ev == EV_DISCARD_ENTERED && h.ser == cur).map_or(0, |h| h.prev);
        }
        trips
    }

    /// For `fingerprint`: which of this turn's discard rows are the own trips of each card in a
    /// hand, a discard pile or the Play zone (rule 6.1.6), with the rows' serials left out (they
    /// are only names). Positions that differ only in it play differently later in the turn
    /// (Firefly Swarm returned to the hand, or another copy, cast again).
    fn trip_key(&self) -> String {
        let rows = |ser: u16| -> Vec<Hist> {
            if ser == 0 {
                return Vec::new();
            }
            let trips = self.own_trips(ser);
            let mut v: Vec<Hist> = self.turn_hist().filter(|h| h.ser != 0 && trips.contains(&h.ser)).map(|h| Hist { ser: 0, prev: 0, name: 0, ..h }).collect();
            v.sort_unstable();
            v
        };
        let mut key = Vec::new();
        for p in 0..2usize {
            let pl = &self.players[p];
            for i in 0..pl.hand_len as usize {
                let r = rows(pl.hand_ser[i]);
                if !r.is_empty() {
                    key.push((p, 0u8, i, r));
                }
            }
            for i in 0..pl.discard_len as usize {
                let r = rows(self.disc_ser[p][i]);
                if !r.is_empty() {
                    key.push((p, 1u8, i, r));
                }
            }
        }
        for (j, l) in self.limbo[..self.limbo_n as usize].iter().enumerate() {
            let r = rows(l.ser);
            if !r.is_empty() {
                key.push((2, 2u8, j, r));
            }
        }
        format!("{key:?}")
    }

    /// Whether a history row is about the card now in `slot` (Python compares the row's `uid`):
    /// the same slot and the same entry into play.
    fn hist_is(&self, slot: u8, row_slot: u8, row_seq: u16) -> bool {
        slot != EMPTY && row_slot == slot && self.occupied[slot as usize] && self.slots[slot as usize].seq == row_seq
    }

    fn lab_ix(&self, card: u16) -> Option<usize> {
        let ix = self.db.cards.get(card as usize)?.lab_ix;
        if ix == u16::MAX {
            None
        } else {
            Some(ix as usize)
        }
    }

    fn note(&mut self, ev: u8, actor: u8, slot: u8) {
        if !recurse_enter() {
            return;
        }
        let card = if slot != EMPTY && self.occupied.get(slot as usize).copied().unwrap_or(false) {
            self.slots[slot as usize].card
        } else if self.trail.ev_card != u16::MAX {
            self.trail.ev_card
        } else {
            0
        };
        // Python `_emit`: an event's `location` detail is where its card is.
        let at = if slot != EMPTY && self.occupied.get(slot as usize).copied().unwrap_or(false) {
            self.slots[slot as usize].at
        } else {
            EMPTY
        };
        // The physical card the row is about: the card on top of the slot (`Hist::name`).
        let name = if slot != EMPTY && self.occupied.get(slot as usize).copied().unwrap_or(false) { self.lim_id(slot) } else { 0 };
        // The player-turn number: Python's history holds only the current turn's events.
        self.push_hist(Hist { ev, player: actor, slot, card, turn: self.clock, at, by: self.trail.detail.by, seq: 0, at_seq: 0, top: 0, name, ser: 0, prev: 0 });
        self.queue_listeners(ev, actor, slot);
        recurse_leave();
    }

    /// `note` with the event's details (Python `_emit(..., **details)`), which listeners and this
    /// turn's history read while it is noted.
    fn note_with(&mut self, ev: u8, actor: u8, slot: u8, detail: EvDetail) {
        let saved = std::mem::replace(&mut self.trail.detail, detail);
        self.note(ev, actor, slot);
        self.trail.detail = saved;
    }

    /// The type bit of the card whose ability is resolving (Python's `source_type` fact): the
    /// source's card, in play or the card that last left its slot (6.7.7), and otherwise the
    /// action being played (an action's effect has no source permanent: engine.py gives it
    /// `source_type` "Action").
    fn frame_source_type(&self) -> u8 {
        match self.source_card() {
            u16::MAX => TYPE_ACTION,
            card => self.card_type_bit(card),
        }
    }

    /// Python `record_chosen` (resolution.py): `chooser` chose the card in `slot` for the
    /// resolving ability or action ("chosen", with `choosing_source_type`). Flynn Rider -
    /// High-Climbing Rogue: "Whenever an opponent chooses this character for an action or
    /// ability"; rules 1.7.3, 6.1.3.
    fn note_chosen(&mut self, chooser: u8, slot: u8) {
        // `record_chosen` also adds the card to the resolution's `selected_targets`: "another" or
        // "other" can't select it again in this ability (rule 6.1.6, `lab_targets`).
        if self.frame.active && (slot as usize) < MAX_SLOTS {
            self.frame.chosen |= 1u64 << slot;
            // CardNet's bookkeeping: the order of the picks (game/planner_cardnet.rs); no rule reads it.
            self.cardnet_note_pick(slot);
        }
        let detail = EvDetail { src_type: self.frame_source_type(), ..NO_DETAIL };
        self.note_with(EV_CHOSEN, chooser, slot, detail);
    }

    /// Whether a card picked while `op` resolves is chosen: the "chosen" event (EV_CHOSEN) that
    /// Tod - Knows All the Tricks and Flynn Rider - High-Climbing Rogue listen to (Python
    /// `record_chosen`, resolution.py). Every "chosen" note of a pick goes through `note_pick`; a
    /// cost that chooses is `LabEffect::cost_chosen`.
    ///
    /// - A move chooses the characters that move and the location they move to, whatever the
    ///   effect's words (rule 4.7.1: "A player can choose only their characters to move. A player
    ///   can choose only their locations to move characters to"; 4.7.3.1: "the player chooses one
    ///   of their characters and one of their locations"; 4.7.4: "the chosen character moves to the
    ///   chosen location"; Python `record_move_choice`). So every pick of a move op is a choice,
    ///   flag or no flag: Hyperia City Express's "Move a character of yours to a location" chooses
    ///   the character and the location, "move him" chooses him, and a location the effect names
    ///   ("that location") is chosen too.
    /// - Any other pick is a choice only when the ability's text makes it one, "choose" or "chosen"
    ///   (docs/RULES-DECISIONS.md section 17: the glossary's "requirement" sets "up to 2 chosen
    ///   characters" against "a character"; 6.1.3.1 Example A: "'Banish chosen character' is an
    ///   effect with a choice requirement"; 6.7.3; 8.15.2: "Effects that don't require the player
    ///   to choose"). So not when the text never chooses a card (`F_NO_CHOICE`: Pluto - Rescue
    ///   Dog's "one of your characters", I'm Never Not by Your Side's "any number of your
    ///   characters"), and not when `sel`, the selector the card was picked by, is "this character"
    ///   (Luisa Madrigal - No Pressure moves damage "to this character").
    pub(crate) fn pick_is_choice(&self, op: LabOp, sel: u16) -> bool {
        Self::op_moves_characters(op)
            || (op.chooses() && !self.db.lab.filts.get(sel as usize).is_some_and(|f| f.self_only != 0))
    }

    /// The ops that move characters to a location (rule 4.7): their character and location picks
    /// are choices (`pick_is_choice`). Moving damage (`move_damage`) is no such move.
    pub(crate) fn op_moves_characters(op: LabOp) -> bool {
        matches!(op.kind, OpKind::MoveFree | OpKind::MoveGroup | OpKind::MoveMany | OpKind::MoveFromHere)
    }

    /// `chooser` picked the card in `slot` while `op` resolved, by the selector `sel` (0 = none).
    /// Python `record_chosen` (resolution.py): every picked card joins the ability's
    /// `selected_targets`, so "another" or "other" can't pick it again in this ability (rule 6.1.6,
    /// `Frame::chosen`); it is noted as chosen only when the pick is a choice (`pick_is_choice`),
    /// through `note_chosen`, which carries the source type ("chosen for an action or an item's
    /// ability"). A card no longer in play is neither (`record_chosen` finds nothing).
    pub(crate) fn note_pick(&mut self, op: LabOp, sel: u16, chooser: u8, slot: u8) {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return;
        }
        if self.pick_is_choice(op, sel) {
            self.note_chosen(chooser, slot);
        } else if self.frame.active {
            self.frame.chosen |= 1u64 << slot;
            self.cardnet_note_pick(slot);
        }
    }

    /// Python `_emit(s, 'healed', seat, target, amount=n, by_owner=remover)`: `remover`'s effect
    /// just removed `n` damage from the card in `slot` (rule 1.9.2.3; moving damage removes it
    /// too, 1.9.2.4). The event's player is the card's owner, and `by_owner` the player whose
    /// effect removed the damage ("Whenever you remove damage from one of your characters":
    /// Grand Pabbie - Oldest and Wisest). Its `amount` is `n`, which the abilities it triggers
    /// keep (`BagItem::amount`): Isabela Madrigal - Caring Cultivator's "gain 1 lore for each 1
    /// damage removed" counts that removal (6.1.8). The remover is passed in, never read from
    /// `self.frame`: a removal made outside an ability's frame (Temporary Shift's end-of-turn
    /// removal, 8.10.8.5) has a stale `frame.controller`.
    fn note_removed(&mut self, remover: u8, slot: u8, n: u8) {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return;
        }
        let detail = EvDetail { by: remover, amount: n, ..NO_DETAIL };
        self.note_with(EV_HEALED, self.slots[slot as usize].owner, slot, detail);
    }

    fn queue_listeners(&mut self, ev: u8, actor: u8, slot: u8) {
        if ev >= 32 {
            return;
        }
        // Listener conditions read the cards in play as they are (`IN_STATIC`).
        static_enter();
        self.queue_listeners_in(ev, actor, slot);
        static_leave();
    }

    fn queue_listeners_in(&mut self, ev: u8, actor: u8, slot: u8) {
        let bit = 1u32 << ev;
        let observers: Vec<u8> = (0..MAX_SLOTS).filter(|s| self.occupied[*s]).map(|s| s as u8).collect();
        for obs in &observers {
            let card = self.slots[*obs as usize].card;
            let Some(lix) = self.lab_ix(card) else { continue };
            let lab_card = self.db.lab.cards[lix];
            let owner = self.slots[*obs as usize].owner;
            for i in 0..lab_card.n_effects {
                let ei = lab_card.effects as usize + i as usize;
                let effect = self.db.lab.effects[ei];
                if effect.trigger == TR_EVENT {
                    self.maybe_queue(effect, ei as u16, *obs, owner, bit, actor, slot, false);
                }
            }
        }
        let sources: Vec<u8> = observers.clone();
        for src in sources {
            let card = self.slots[src as usize].card;
            let Some(lix) = self.lab_ix(card) else { continue };
            let lab_card = self.db.lab.cards[lix];
            for s in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + s as usize];
                if st.n_eff == 0 {
                    continue;
                }
                for obs in &observers {
                    if !self.scope_ok(st, src, *obs) && !(st.kind != 1 && src == *obs) {
                        continue;
                    }
                    if st.cond != 0 && !self.lab_pred(st.cond, self.slots[src as usize].owner, src) {
                        continue;
                    }
                    let owner = self.slots[*obs as usize].owner;
                    for k in 0..st.n_eff {
                        let ei = st.eff as usize + k as usize;
                        let effect = self.db.lab.effects[ei];
                        if effect.trigger == TR_EVENT {
                            self.maybe_queue(effect, ei as u16, *obs, owner, bit, actor, slot, false);
                        }
                    }
                }
            }
        }
        // engine.py `abilities`: a triggered ability gained for a time (durations.py `add_timed`
        // `effects`) listens as the character's own (rules 6.2.1-6.2.3).
        for g in self.trail.grants {
            if !self.grant_live(&g) {
                continue;
            }
            let owner = self.slots[g.slot as usize].owner;
            for _ in 0..g.copies {
                for k in 0..g.n as u16 {
                    let ei = g.eff + k;
                    let effect = self.db.lab.effects[ei as usize];
                    if effect.trigger == TR_EVENT {
                        self.maybe_queue(effect, ei, g.slot, owner, bit, actor, slot, false);
                    }
                }
            }
        }
        // events.py `_emit`: a card entering the discard, or discarded, observes its own event from
        // there when it has abilities that work in the discard ("During your turn, when you discard
        // this card, you may play this character from your discard": Mother Gothel - Evil as Ever;
        // rule 6.1.12). Only the card of this event, controlled by the event's player.
        if (ev == EV_DISCARDED || ev == EV_DISCARD_ENTERED) && slot == EMPTY && self.trail.ev_card != u16::MAX {
            if let Some(lix) = self.lab_ix(self.trail.ev_card) {
                let lab_card = self.db.lab.cards[lix];
                for i in 0..lab_card.n_effects {
                    let ei = lab_card.effects as usize + i as usize;
                    let effect = self.db.lab.effects[ei];
                    if effect.trigger == TR_EVENT && effect.listen.in_discard != 0 {
                        self.maybe_queue(effect, ei as u16, EMPTY, actor, bit, actor, slot, false);
                    }
                }
            }
        }
        // Python `cover_shift_bases` + `_emit(extra_observers=…)`: the covered card's "played"
        // listeners other than "this character" still observe the Shift that covers it (rule
        // 4.3.4.2), as an observer that is not the played card.
        // A Duo or Combo Shift covers two cards, and both observe.
        for (k, covered) in [self.trail.covered, self.trail.covered2].into_iter().enumerate() {
            if ev != EV_PLAYED || covered == u16::MAX || slot == EMPTY || !self.occupied[slot as usize] {
                continue;
            }
            if let Some(lix) = self.lab_ix(covered) {
                let lab_card = self.db.lab.cards[lix];
                let owner = self.slots[slot as usize].owner;
                for i in 0..lab_card.n_effects {
                    let ei = lab_card.effects as usize + i as usize;
                    let effect = self.db.lab.effects[ei];
                    if effect.trigger == TR_EVENT && effect.listen.self_only == 0 {
                        // The covered card's own ability, with its own uses (`BagItem::src_lim`),
                        // not the card on top of it (6.1.13.2, 8.10.5).
                        self.trail.push_lim = self.trail.covered_lim[k];
                        self.maybe_queue(effect, ei as u16, slot, owner, bit, actor, slot, true);
                        self.trail.push_lim = 0;
                    }
                }
            }
        }
        self.queue_floats(bit, actor, slot);
    }

    /// Python `emit_floating`: temporary triggered abilities that match the event are queued; one
    /// that fires once is then removed. They match as `event_matches` matches any listener, with
    /// the ability's source as observer; one bound to a target (`bind_target`) listens to that
    /// card instead of "this character" (`fixed_uid`).
    fn queue_floats(&mut self, bit: u32, actor: u8, slot: u8) {
        let mut i = 0;
        while i < self.trail.floats.len() {
            let f = self.trail.floats[i];
            // One tied to a character that has left play can never trigger again: it ends.
            if !self.float_live(&f) {
                self.trail.floats.remove(i);
                continue;
            }
            let effect = self.db.lab.effects[f.effect as usize];
            // Its card is "this card" only while it is the card in its slot (`source_seq`): once it
            // has left play, a card put into that slot is a new card (7.1.6), so no card in play is
            // the observer of a "this character" or "other" listener, nor "here" for a location
            // that left play (6.2.7.1: the ability itself still exists for its duration).
            let src_live = f.source != EMPTY
                && (f.source as usize) < MAX_SLOTS
                && self.occupied[f.source as usize]
                && (f.source_seq == u16::MAX || self.slots[f.source as usize].seq == f.source_seq);
            let obs = if src_live { f.source } else { EMPTY };
            // With its card gone, a cardless event (no slot) isn't that card's either: `listen_ok`
            // reads EMPTY = EMPTY as the same card, as a card's own "this card" listener in the
            // discard needs (`maybe_queue`), so its "this character" listeners are left out here.
            let matched = if !src_live && slot == EMPTY && f.bound == EMPTY {
                self.listen_ok_not_self(&effect.listen, f.owner, bit, actor)
            } else {
                self.listen_ok(&effect.listen, obs, f.owner, bit, actor, slot, false, f.bound)
            };
            if !matched {
                i += 1;
                continue;
            }
            // Its "if" (`effect.cond`) is a secondary condition, checked only as the ability
            // resolves (6.2.4; `begin_lab_from`), not here: it triggers whenever its trigger
            // condition is met (6.2.7.1), and with a false "if" it resolves with no effect. It used
            // to be checked here, so it didn't trigger (D13 item 7). No Core float has an "if".
            // Its own card's leaving play (Python `event_instance` == `source_instance`): its
            // past-tense text reads the state that card had (`departed_state`).
            let own_exit = slot != EMPTY && slot == f.source && src_live && bit & DEPART_BITS != 0;
            self.push_lab_ev(f.owner, f.source, f.effect, self.event_card(slot), self.event_ser(slot), slot, actor, own_exit);
            // The instance is about the float's own card (`Frame::src_seq`, `live_src`): `push_bag`
            // takes the `Perm::seq` and limited-use name of whatever card is in the slot, a new
            // card once the float's card has left play (7.1.6). That card's name for limited uses
            // is gone with it (0: no card in play).
            if f.source_seq != u16::MAX && f.source != EMPTY && (f.source as usize) < MAX_SLOTS {
                let at = self.bag_len as usize - 1;
                let mut item = self.bag[at];
                item.src_seq = f.source_seq;
                if !src_live {
                    item.src_lim = 0;
                }
                self.bag[at] = item;
            }
            if f.once != 0 {
                self.trail.floats.remove(i);
            } else {
                i += 1;
            }
        }
    }

    /// `listen_ok` for a cardless event (no slot) and a floating ability whose card has left play
    /// (`queue_floats`): only its listeners (or alternatives) that aren't "this character" can match.
    fn listen_ok_not_self(&self, listen: &Listen, owner: u8, bit: u32, actor: u8) -> bool {
        if listen.alt_n > 0 {
            return (0..listen.alt_n as u16).any(|k| {
                let alt = self.db.lab.listens[(listen.alt + k) as usize];
                alt.self_only == 0 && self.listen_ok(&alt, EMPTY, owner, bit, actor, EMPTY, false, EMPTY)
            });
        }
        listen.self_only == 0 && self.listen_ok(listen, EMPTY, owner, bit, actor, EMPTY, false, EMPTY)
    }

    /// Whether a floating ability can still trigger. One tied to a character ("Whenever they
    /// challenge another character this turn": Medallion Weights; "The next time they challenge a
    /// character this turn": Next Stop, Olympus) is about that card only while it is in play: a
    /// card that leaves play becomes a new card (rule 7.1.6), so neither it, if it comes back, nor a
    /// card later put into the same slot is "they" (6.2.7.1). A Shift keeps the card's place and
    /// entry (`Perm::seq`), so the shifted character keeps it (8.10.5). The events of the card's own
    /// leaving are noted while it is still in play, so they still match.
    fn float_live(&self, f: &Float) -> bool {
        f.bound == EMPTY
            || ((f.bound as usize) < MAX_SLOTS && self.occupied[f.bound as usize] && self.slots[f.bound as usize].seq == f.bound_seq)
    }

    /// Python `spawn_trigger` (floating.py). Every floating ability made is kept: the rules set no
    /// limit on how many exist (6.2.7.1).
    fn lab_spawn(&mut self, op: LabOp) {
        let Some(spec) = self.db.lab.reveals.get(op.ext as usize).copied() else { return };
        let (bound, bound_seq) = if spec.spawn_bind {
            let t = self.frame.last_target;
            if t == EMPTY || !self.occupied[t as usize] {
                return;
            }
            (t, self.slots[t as usize].seq)
        } else {
            (EMPTY, u16::MAX)
        };
        // Its card: the resolving ability's own card (`Frame::src_seq`), even once that card has
        // left play, else the card in the source slot.
        // With no card known (it left play as its ability's cost was paid), no card is its source,
        // as `load_float` drops a source that isn't in play: a later card in that slot never is.
        let source_seq = if self.frame.source == EMPTY || self.frame.source as usize >= MAX_SLOTS {
            u16::MAX
        } else if self.frame.src_seq != u16::MAX {
            self.frame.src_seq
        } else if self.occupied[self.frame.source as usize] {
            self.slots[self.frame.source as usize].seq
        } else {
            u16::MAX
        };
        let source = if source_seq == u16::MAX { EMPTY } else { self.frame.source };
        self.trail.floats.push(Float {
            effect: spec.spawn_eff,
            owner: self.frame.controller,
            source,
            source_seq,
            bound,
            bound_seq,
            once: spec.spawn_once as u8,
            this_turn: spec.spawn_this_turn as u8,
        });
    }

    #[allow(dead_code)]
    fn static_applies(&self, obs: u8, card: u16, st: LabStatic) -> bool {
        if st.cond != 0 && !self.lab_pred(st.cond, self.slots[obs as usize].owner, obs) {
            return false;
        }
        match st.kind {
            1 => self.scope_ok(st, obs, obs),
            _ => card == self.slots[obs as usize].card,
        }
    }

    /// classification_rules.py `classifications`: a card in play has its printed classifications,
    /// those a timed effect gave it (`_base_classifications`: Detective's Badge, Magical Hunny
    /// Staff; or a timed row the position loader installed) and those a continuous static in play
    /// grants it (Chief Bogo - Calling the Shots: "Your other characters gain the Detective
    /// classification"; The Thunderquack: "All opposing characters gain the Villain
    /// classification"). A granted classification is one the card has: rule 6.4.2.3 (a static
    /// ability of a card in play affects every card it can, as long as that card is in play) and
    /// 6.4.2.2 (an applied one, from a resolved effect, for its duration). Every in-play
    /// classification test reads this (rules 6.4.1, 6.6.1.1, 6.7.7: a classification is a
    /// characteristic, and what alters it alters it at once). No grant in the catalog depends on a
    /// classification, so one pass is the fixed point Python iterates to.
    fn slot_has_class(&self, slot: u8, class: u16) -> bool {
        if class == 0 {
            return true;
        }
        if slot == EMPTY || !self.occupied[slot as usize] {
            return false;
        }
        let p = &self.slots[slot as usize];
        if self.db.cards[p.card as usize].has_class(class)
            || p.class_turn.contains(&class)
            || p.class_long.iter().flatten().any(|&c| c == class)
            || self.ref_has_class(slot, class)
        {
            return true;
        }
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 1
                    && st.grant_class == class
                    && st.class_id != class
                    && self.scope_ok(st, s as u8, slot)
                    && (st.cond == 0 || self.lab_pred(st.cond, self.slots[s].owner, s as u8))
                {
                    return true;
                }
            }
        }
        false
    }

    /// Whether static `st` of the card in `source` reaches `target` (its scope, "other", filter,
    /// classification and state), read for the cards in play as they are (`static_read`).
    fn scope_ok(&self, st: LabStatic, source: u8, target: u8) -> bool {
        self.static_read(|| self.scope_ok_in(st, source, target))
    }

    fn scope_ok_in(&self, st: LabStatic, source: u8, target: u8) -> bool {
        if !self.occupied[source as usize] || !self.occupied[target as usize] {
            return false;
        }
        let so = self.slots[source as usize].owner;
        let to = self.slots[target as usize].owner;
        match st.scope {
            0 if source != target => return false,
            1 if so != to => return false,
            2 if so == to => return false,
            3 if self.slots[target as usize].at != source => return false,
            4 => {
                let loc = self.slots[source as usize].at;
                if loc == EMPTY || self.slots[target as usize].at != loc {
                    return false;
                }
            }
            _ => {}
        }
        if st.other != 0 && source == target {
            return false;
        }
        // engine.py `_continuous`: a `target_not_challenged` rule skips the defender of the
        // current challenge (Hercules - Mighty Leader: "… unless he's being challenged").
        if st.not_challenged != 0 && self.is_challenged(target) {
            return false;
        }
        if st.filt != 0 && !self.lab_slot_ok(st.filt, target, source, so) {
            return false;
        }
        // engine.py `_continuous` reads live classifications (`self.classifications(s,b)`).
        if st.kind == 1 && st.class_id != 0 && !self.slot_has_class(target, st.class_id) {
            return false;
        }
        // engine.py `_continuous`: a rule's "state" limits it to exerted (The Vine - Towering Stalk:
        // "your other exerted Floodborn characters") or damaged characters (Don Karnage - Debonair
        // Pirate: "each opposing damaged character gets -1 ◊").
        let t = &self.slots[target as usize];
        if st.kind == 1 && (st.state == 2 && t.exerted == 0 || st.state == 3 && t.damage == 0) {
            return false;
        }
        true
    }

    /// `covered`: the observer is the card a Shift just covered (Python's extra observer, whose old
    /// generation is never the played card's), not the card in `obs` now.
    fn maybe_queue(&mut self, effect: LabEffect, ei: u16, obs: u8, owner: u8, bit: u32, actor: u8, slot: u8, covered: bool) {
        // A card is "played" once its cost is paid, before it enters play (4.3.3), and abilities
        // apply only while their card is in play (1.6.1): the played card sees its own play only
        // through "When you play this …" (4.3.4.1) or its own "this or another" (`own_play`).
        // Babyhead - Leader of Sid's Toys' "Whenever you pay 2 ⬡ or less to play a card" misses
        // his own play. A covered Shift base is another card and still sees it (4.3.4.2,
        // `covered`). Floating abilities (`queue_floats`, rule 6.2.7.1) are no card's abilities
        // and don't come here.
        let listen = &effect.listen;
        if slot == obs && !covered && bit == 1u32 << EV_PLAYED && listen.self_only == 0 && listen.own_play == 0 {
            return;
        }
        if !self.listen_ok(listen, obs, owner, bit, actor, slot, covered, EMPTY) {
            return;
        }
        // The ability goes into the bag whatever its secondary "if" and its limit: both are
        // checked when it resolves (rules 6.2.4; 6.1.13.2, the Taffyta Muttonfudge example), in
        // `begin_lab`, as Python `_execute` does.
        // The card's own leaving play (Python `event_instance` == `source_instance`): its
        // past-tense text reads the state it had (`departed_state`).
        let own_exit = slot != EMPTY && slot == obs && !covered && bit & DEPART_BITS != 0;
        self.push_lab_ev(owner, obs, ei, self.event_card(slot), self.event_ser(slot), slot, actor, own_exit);
    }

    /// Python events.py `event_matches` with event_patterns.py `matches_extra_event`: whether the
    /// event `bit` by player `actor` on the card in `slot` (EMPTY for a card outside play) is one
    /// the listener of observer `obs`, whose player is `owner`, waits for (rule 6.2.1). `bound`
    /// (not EMPTY) is the card a floating ability listens to instead of "this character".
    #[allow(clippy::too_many_arguments)]
    fn listen_ok(&self, listen: &Listen, obs: u8, owner: u8, bit: u32, actor: u8, slot: u8, covered: bool, bound: u8) -> bool {
        if listen.bits & bit == 0 {
            return false;
        }
        if self.winning_turn_audit.is_some() && listen.filt != 0 && slot == EMPTY
            && bit & ((1u32 << EV_DRAW) | (1u32 << EV_INKWELL) | (1u32 << EV_DROP)) != 0 {
            self.winning_turn_block();
            return false;
        }
        // `alternatives`: one of the listeners must match (rule 6.2.6: two trigger conditions are
        // two triggered abilities; each part of Héctor Rivera's BIG HIT keeps its own "this
        // character", so another character's quest is no match).
        if listen.alt_n > 0 {
            return (0..listen.alt_n as u16).any(|k| {
                let alt = self.db.lab.listens[(listen.alt + k) as usize];
                self.listen_ok(&alt, obs, owner, bit, actor, slot, covered, bound)
            });
        }
        if listen.side == 1 && actor != owner || listen.side == 2 && actor == owner {
            return false;
        }
        // "During your turn" doesn't apply yet while the Ready step readies (3.2.1.1, 3.2.1.2).
        if listen.during == 1 && (self.active != owner || !self.your_turn_effects_apply())
            || listen.during == 2 && self.active == owner
        {
            return false;
        }
        if bound != EMPTY {
            // floating.py `spawn_trigger` with `bind_target`: `fixed_uid` replaces `self`.
            if slot != bound {
                return false;
            }
        } else {
            let same = slot == obs && !covered;
            if listen.self_only != 0 && !same || listen.other != 0 && same {
                return false;
            }
        }
        // Python `matches_extra_event`: `shifted_onto` needs the observer among the event's
        // covered cards, which only a covered card's own listener is.
        if listen.shifted_onto != 0 && !covered {
            return false;
        }
        if listen.together != 0 && self.trail.together == 0 {
            return false;
        }
        if listen.here != 0 {
            // No observer (a floating ability whose location left play, `queue_floats`): nothing
            // is "here".
            let at = if slot != EMPTY && self.occupied[slot as usize] { self.slots[slot as usize].at } else { EMPTY };
            if obs == EMPTY || at != obs {
                return false;
            }
        }
        if listen.shifted_self != 0 && self.trail.shifted == 0 {
            return false;
        }
        if listen.filt != 0 {
            if slot != EMPTY {
                if !self.lab_slot_ok(listen.filt, slot, obs, owner) {
                    return false;
                }
            } else if self.trail.ev_card != u16::MAX && !self.lab_card_ok(listen.filt, self.trail.ev_card) {
                return false;
            }
        }
        // "Whenever you pay N or less to play a card": a play that cost more, or no play, is no match.
        if listen.max_paid != 255 && self.trail.paid > listen.max_paid {
            return false;
        }
        if listen.subj_stat != 0 || listen.subj_state != 0 || listen.subj_under != 0 || listen.subj_kw != 0 {
            if slot == EMPTY || !self.occupied[slot as usize] {
                return false;
            }
            if listen.subj_kw != 0 && !self.slot_has_kw(slot, listen.subj_kw) {
                return false;
            }
            if listen.subj_stat != 0 && !self.stat_test(slot, listen.subj_stat, listen.subj_cmp, listen.subj_val) {
                return false;
            }
            let p = self.slots[slot as usize];
            let state_ok = match listen.subj_state {
                1 => p.exerted == 0,
                2 => p.exerted != 0,
                3 => p.damage > 0,
                _ => true,
            };
            if !state_ok || listen.subj_under != 0 && p.under_len == 0 {
                return false;
            }
        }
        // Python: the event card's type isn't `not_type`; a challenge's other card is `other_type`.
        if listen.not_type != 0 && slot != EMPTY && self.occupied[slot as usize] && self.type_bit_of(slot) == listen.not_type {
            return false;
        }
        if listen.other_type != 0 {
            let other = self.challenge_other(slot);
            if other == EMPTY || !self.occupied[other as usize] || self.type_bit_of(other) != listen.other_type {
                return false;
            }
        }
        if listen.victim_type != 0 {
            let victim = self.challenge_other(slot);
            if victim == EMPTY || !self.occupied[victim as usize] || self.type_bit_of(victim) != listen.victim_type {
                return false;
            }
        }
        if listen.has_other != 0 {
            let other = self.challenge_other(slot);
            if other == EMPTY || !self.occupied[other as usize] {
                return false;
            }
            if listen.other_filt != 0 && !self.lab_slot_ok(listen.other_filt, other, obs, owner) {
                return false;
            }
            if listen.other_stat != 0 && !self.stat_test(other, listen.other_stat, listen.other_cmp, listen.other_val) {
                return false;
            }
        }
        // `defending`: the card is the defender of the challenge in progress, so "When this
        // character is challenged and banished" misses its banish as the challenger (4.6).
        if listen.defending != 0 && (slot == EMPTY || self.challenge.map_or(true, |c| c.defender != slot)) {
            return false;
        }
        // `by_owner`: "Whenever you remove damage from one of your characters" needs both the
        // character (`side`) and the removal (`by_owner`) to be the observer's player's.
        if listen.by_owner != 0 && self.trail.detail.by != owner {
            return false;
        }
        // `origin_zone`: "into your discard from your deck" (Mamá Coco - Visiting the Park).
        if listen.origin != 0 && self.trail.detail.origin != listen.origin {
            return false;
        }
        // `choosing_source_types`: "chosen for an action or an item's ability" (Tod - Knows All
        // the Tricks).
        if listen.src_types != 0 && listen.src_types & self.trail.detail.src_type == 0 {
            return false;
        }
        // "damage_dealt" details: "Whenever one of your actions deals damage to an opposing
        // character" (Merida - Formidable Archer), "whenever this character deals damage to
        // another character in a challenge" (Wasabi - Called into Battle).
        if listen.dmg_src_owner != 0 && self.trail.detail.src_owner != owner {
            return false;
        }
        if listen.dmg_src_type != 0 && self.trail.detail.src_type != listen.dmg_src_type {
            return false;
        }
        if listen.dmg_origin != 0 && self.trail.detail.dmg_origin != listen.dmg_origin {
            return false;
        }
        if listen.by_source != 0 && (self.trail.detail.by_slot == EMPTY || self.trail.detail.by_slot != obs) {
            return false;
        }
        if listen.cond != 0 && !self.lab_pred(listen.cond, owner, obs) {
            return false;
        }
        // `ordinal`: "whenever you play a third action", "the first time … each turn": this event
        // must be exactly the n-th such event this turn, itself included.
        if listen.ord_n != 0 && self.ordinal_count(listen, obs, actor) != listen.ord_n {
            return false;
        }
        true
    }

    /// event_patterns.py `matches_extra_event` `ordinal`: this turn's history rows of the ordinal's
    /// event, by the event's player unless its side is "any", at the observer (`here`), of the
    /// observer itself (`source`) and whose card matches its filter. The event being matched was
    /// recorded before its listeners are asked, so it counts. Rows are matched to the observer by
    /// slot and entry into play (Python compares uids): a new card in the same slot this turn
    /// (a replayed Héctor Rivera, another Vine Entrance) doesn't inherit the old one's rows.
    fn ordinal_count(&self, listen: &Listen, obs: u8, actor: u8) -> u8 {
        if self.winning_turn_audit.is_some() && listen.ord_filt != 0 {
            self.winning_turn_block();
            return 0;
        }
        let mut n = 0u8;
        for h in self.turn_hist() {
            if h.ev != listen.ord_ev {
                continue;
            }
            if listen.ord_any == 0 && h.player != actor {
                continue;
            }
            if listen.ord_here != 0 && !self.hist_is(obs, h.at, h.at_seq) {
                continue;
            }
            if listen.ord_src != 0 && !self.hist_is(obs, h.slot, h.seq) {
                continue;
            }
            if listen.ord_filt != 0 && !self.lab_card_ok(listen.ord_filt, h.card) {
                continue;
            }
            n = n.saturating_add(1);
        }
        n
    }

    /// Python `requirements_match` stat tests compare the current value: "ge" at least, "le" at most.
    fn stat_test(&self, slot: u8, stat: u8, cmp: u8, value: i8) -> bool {
        let v = match stat {
            2 => self.willpower_of(slot),
            3 => self.lore_of(slot),
            4 => self.db.cards[self.slots[slot as usize].card as usize].cost as i16,
            _ => self.strength_of(slot),
        };
        match cmp {
            1 => v <= value as i16,
            0 => v >= value as i16,
            _ => true,
        }
    }

    /// Python's keyword tests read the current keywords: printed or granted, numbered or not.
    fn slot_has_kw(&self, slot: u8, kw: u16) -> bool {
        let card = &self.db.cards[self.slots[slot as usize].card as usize];
        let p = self.slots[slot as usize];
        // `flags` has the printed keywords already, less any a rule takes away (Flash - Efficient
        // Clerk: "All characters lose Rush" — Peter Pan's Shadow's "your other characters with
        // Rush" then no longer counts them). Only the keywords tested are worked out
        // (`flags_only`, engine.py `keywords(only=…)`).
        if kw & 0x03ff != 0 && self.flags_only(slot, kw & 0x03ff) & kw & 0x03ff != 0 {
            return true;
        }
        (kw & (1 << 10) != 0 && (card.kw.challenger + p.challenger_turn) as i16 + self.ref_amount(slot, 1) > 0)
            || (kw & (1 << 11) != 0 && self.resist_of(slot) > 0)
            || (kw & KW_SINGER_BIT != 0
                && (card.kw.singer > 0
                    || self.lab_aura_amount(slot, KW_SINGER_BIT) > 0
                    || self.ref_singer(slot) > 0
                    || (p.grant_turn | p.grant_long[0] | p.grant_long[1]) & KW_SINGER_BIT != 0
                    || p.singer_turn > 0
                    || self.ref_keywords(slot) & KW_SINGER_BIT != 0))
            || (kw & (1 << 13) != 0 && card.kw.boost >= 0)
            || (kw & (0x7c00) != 0 && self.lab_aura_amount(slot, kw & 0x1c00) > 0)
    }

    /// The same test on a card outside play: its printed keywords.
    fn card_has_kw(&self, card: u16, kw: u16) -> bool {
        let def = &self.db.cards[card as usize];
        def.kw.flags & kw & 0x03ff != 0
            || (kw & (1 << 10) != 0 && def.kw.challenger > 0)
            || (kw & (1 << 11) != 0 && def.kw.resist > 0)
            || (kw & (1 << 12) != 0 && def.kw.singer > 0)
            || (kw & (1 << 13) != 0 && def.kw.boost >= 0)
    }

    fn type_bit_of(&self, slot: u8) -> u8 {
        self.card_type_bit(self.slots[slot as usize].card)
    }

    fn card_type_bit(&self, card: u16) -> u8 {
        match self.db.cards[card as usize].ctype {
            CType::Character => TYPE_CHAR,
            CType::Item => TYPE_ITEM,
            CType::Location => TYPE_LOC,
            CType::Action => TYPE_ACTION,
        }
    }

    /// The other character of the challenge in progress, seen from `slot` (the defender for the
    /// attacker, and otherwise the attacker), also for a combatant that has left play; EMPTY when
    /// the other one has left it (`in_the_challenge`: a card later put into its slot is another
    /// card, rule 4.6.9).
    fn challenge_other(&self, slot: u8) -> u8 {
        let Some(c) = self.challenge else { return EMPTY };
        let other = if c.attacker == slot { c.defender } else { c.attacker };
        if self.in_the_challenge(other) {
            other
        } else {
            EMPTY
        }
    }

    /// `limit_ok` without counting a use.
    fn limit_left(&self, slot: u8, effect: u16, limit: u8) -> bool {
        limit == 0 || self.lim_uses(self.lim_id(slot), effect) < limit
    }

    /// The limited ability `effect` of the card on top of `slot` may resolve once more in its
    /// period (rule 6.1.13.2); if so, that use is counted.
    fn limit_ok(&mut self, slot: u8, effect: u16, limit: u8) -> bool {
        if limit == 0 {
            return true;
        }
        let card = self.lim_id(slot);
        if self.lim_uses(card, effect) >= limit {
            return false;
        }
        self.lim_write(card, effect, |n| n.saturating_add(1));
        true
    }

    /// The name of the card on top of `slot` for `Trail::lims` (`Trail::lim_top`); 0 off the
    /// board (an action's abilities). After the card leaves play it stays its name until another
    /// card is put into that place.
    fn lim_id(&self, slot: u8) -> u16 {
        self.trail.lim_top.get(slot as usize).copied().unwrap_or(0)
    }

    /// A name for `Trail::lim_top` that no card has had this game (never 0). A game puts far fewer
    /// than 65,535 cards into play or on top of a stack.
    fn new_lim_id(&mut self) -> u16 {
        let id = self.trail.lim_next.max(1);
        self.trail.lim_next = id.wrapping_add(1);
        id
    }

    /// How many times the card named `card` has fully resolved its limited ability `effect` this
    /// turn: its own uses only (rule 6.1.13.2), never another card's, even one in the same place:
    /// a card shifted on top doesn't gain the text of the card under it (8.10.5, 5.1.1.6).
    fn lim_uses(&self, card: u16, effect: u16) -> u8 {
        self.trail.lims[..self.trail.lim_n as usize]
            .iter()
            .find(|r| r.card == card && r.effect == effect)
            .map_or(0, |r| r.uses)
    }

    /// Sets that card's count for `effect` to `f` of its current one, adding its row if it has none
    /// (the table moves to the heap past its inline rows: every use of a turn is kept, D07).
    fn lim_write(&mut self, card: u16, effect: u16, f: impl FnOnce(u8) -> u8) {
        let n = self.trail.lim_n as usize;
        if let Some(r) = self.trail.lims[..n].iter_mut().find(|r| r.card == card && r.effect == effect) {
            r.uses = f(r.uses);
            return;
        }
        assert!(n < u16::MAX as usize, "lim_write: {n} limited uses already this turn (lim_n is a u16)");
        self.trail.lims.put(n, LimUse { card, effect, uses: f(0) });
        self.trail.lim_n += 1;
    }

    /// For `trail_key`: this turn's uses, each with where its card is (`lim_where`) instead of its
    /// name, which depends on the order cards entered; in any order. A row no reader can reach
    /// again is left out: positions that play the same keep one key.
    fn lim_key_rows(&self) -> Vec<(u8, u8, u16, u8)> {
        let mut rows: Vec<(u8, u8, u16, u8)> = self.trail.lims[..self.trail.lim_n as usize]
            .iter()
            .filter_map(|r| self.lim_where(r.card).map(|(s, d)| (s, d, r.effect, r.uses)))
            .collect();
        rows.sort_unstable();
        rows
    }

    /// Where the card named `card` is, for `trail_key`: its place and its depth below that place's
    /// top card (0 the top card, 1 the card the latest Shift there covered, and so on); (EMPTY, 0)
    /// for name 0 (an action's abilities); (EMPTY, 1) for a card in no stack whose uses can still
    /// be read: by an ability of it waiting in the bag or resolving, or by a floating ability it
    /// created, put in the bag from its old place while no other card has taken that place
    /// (`Float::source`, `push_bag`); None for any other card.
    fn lim_where(&self, card: u16) -> Option<(u8, u8)> {
        if card == 0 {
            return Some((EMPTY, 0));
        }
        if let Some(s) = (0..MAX_SLOTS).find(|&s| self.occupied[s] && self.trail.lim_top[s] == card) {
            return Some((s as u8, 0));
        }
        let mut depth = [0u8; MAX_SLOTS];
        for c in self.trail.lim_cov[..self.trail.lim_cov_n as usize].iter() {
            let s = c.slot as usize;
            if s < MAX_SLOTS {
                depth[s] = depth[s].saturating_add(1);
                if c.card == card && self.occupied[s] {
                    return Some((c.slot, depth[s]));
                }
            }
        }
        let waiting = (self.frame.active && self.frame.src_lim == card)
            || self.bag[..self.bag_len as usize].iter().any(|b| b.src_lim == card)
            || self.trail.floats.iter().any(|f| self.lim_id(f.source) == card);
        waiting.then_some((EMPTY, 1))
    }

    /// A card's own triggered ability (Python `_queue`): its event names the place the card is.
    fn push_lab(&mut self, controller: u8, slot: u8, effect: u16) {
        let ev = self.ev_facts(slot, EMPTY, true);
        self.push_lab_item(controller, slot, effect, u16::MAX, 0, EMPTY, EMPTY, false, ev);
    }

    /// A triggered lab ability with its event's card (Python's `event_instance` in the
    /// `event_context` that `_emit` gives the program), the event's slot (Python
    /// `event_context['event_uid']`, for `ref: event_subject`), kept in `ctx_player`, which a lab
    /// item doesn't otherwise use, and the event's player (`event_player`).
    ///
    /// It also keeps how many cards were under the event's card as the event happened (Python
    /// `event_under_count`), whether the event was the ability's own card leaving play
    /// (`own_exit`), and the location the event named (`ev_facts`).
    #[allow(clippy::too_many_arguments)]
    fn push_lab_ev(&mut self, controller: u8, slot: u8, effect: u16, ev_card: u16, ev_ser: u16, subject: u8, actor: u8, own_exit: bool) {
        let ev = self.ev_facts(slot, subject, false);
        self.push_lab_item(controller, slot, effect, ev_card, ev_ser, subject, actor, own_exit, ev);
    }

    #[allow(clippy::too_many_arguments)]
    fn push_lab_item(
        &mut self,
        controller: u8,
        slot: u8,
        effect: u16,
        ev_card: u16,
        ev_ser: u16,
        subject: u8,
        actor: u8,
        own_exit: bool,
        ev: EvFacts,
    ) {
        let ev_under = if subject != EMPTY && (subject as usize) < MAX_SLOTS && self.occupied[subject as usize] {
            self.slots[subject as usize].under_len
        } else {
            0
        };
        self.push_bag(BagItem {
            slot,
            ability: 181,
            controller,
            ctx_card: effect,
            ctx_player: subject,
            ev_card,
            ev_ser,
            ev_player: actor,
            // Python `{**context, **context['event']}`: the event's `amount` ("damage_dealt").
            amount: self.trail.detail.amount,
            src_seq: u16::MAX,
            src_lim: 0,
            src_card: u16::MAX,
            ev_under,
            own_exit,
            ev,
        });
    }

    /// The location a triggered ability from `slot` takes from its trigger when it is added to the
    /// bag (Python's `event_context`), with that location's ◊ (`_emit`'s `location` and
    /// `location_lore`): where the event's card `subject` is, or that card itself when it is a
    /// location (the location just played, `event_uid`); for a card's own trigger (`own`, Python
    /// `_queue`: `b.location`), where the card is.
    ///
    /// It also keeps which card the event's card in play is (`subj_seq`): a card that leaves play
    /// and the card later put into its slot are different cards (7.1.6); and that card itself, the
    /// top card of its stack, by its name (`subj_lim`), which the stack doesn't share with a card
    /// a Temporary Shift return uncovers (8.10.8.5; A46).
    fn ev_facts(&self, slot: u8, subject: u8, own: bool) -> EvFacts {
        let in_play = |s: u8| s != EMPTY && (s as usize) < MAX_SLOTS && self.occupied[s as usize];
        let subj_seq = if in_play(subject) { self.slots[subject as usize].seq } else { u16::MAX };
        let subj_lim = if in_play(subject) { self.lim_id(subject) } else { 0 };
        let at_of = |s: u8| {
            let at = if in_play(s) { self.slots[s as usize].at } else { EMPTY };
            if in_play(at) && self.is_location(at) {
                at
            } else {
                EMPTY
            }
        };
        let loc = if own {
            at_of(slot)
        } else if in_play(subject) && self.is_location(subject) {
            subject
        } else {
            at_of(subject)
        };
        if loc == EMPTY {
            return EvFacts { subj_seq, subj_lim, ..EvFacts::NONE };
        }
        let loc_lore = self.lore_of(loc).clamp(i8::MIN as i16, i8::MAX as i16) as i8;
        EvFacts { loc, loc_seq: self.slots[loc as usize].seq, loc_lore, subj_seq, subj_lim }
    }

    /// engine.py `_remember_departure` for a location: the abilities waiting in the bag, and the
    /// one resolving, whose event named this location keep its last known ◊ (rule 6.7.7: "the last
    /// known detail for that characteristic from before the card left play"). `note_departed`
    /// calls it, so every way a card leaves play does, before the card leaves.
    fn remember_location(&mut self, slot: u8) {
        if slot == EMPTY || !self.is_location(slot) {
            return;
        }
        let seq = self.slots[slot as usize].seq;
        let lore = self.lore_of(slot).clamp(i8::MIN as i16, i8::MAX as i16) as i8;
        for item in self.bag[..self.bag_len as usize].iter_mut() {
            if item.ev.loc == slot && item.ev.loc_seq == seq {
                item.ev.loc_lore = lore;
            }
        }
        if self.frame.ev.loc == slot && self.frame.ev.loc_seq == seq {
            self.frame.ev.loc_lore = lore;
        }
    }

    /// The discard serial of the card of an event without a slot (`event_card`), when that card is
    /// in a discard pile; 0 otherwise.
    fn event_ser(&self, slot: u8) -> u16 {
        if slot != EMPTY && self.occupied.get(slot as usize).copied().unwrap_or(false) {
            0
        } else {
            self.trail.ev_ser
        }
    }

    /// The card an event is about, as `note` records it: the subject in play, or the card of an
    /// event without a slot.
    fn event_card(&self, slot: u8) -> u16 {
        if slot != EMPTY && self.occupied.get(slot as usize).copied().unwrap_or(false) {
            self.slots[slot as usize].card
        } else {
            self.trail.ev_card
        }
    }

    fn queue_native(&mut self, slot: u8, trigger: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        let card = self.slots[slot as usize].card;
        let Some(lix) = self.lab_ix(card) else { return };
        let lab_card = self.db.lab.cards[lix];
        let owner = self.slots[slot as usize].owner;
        for i in 0..lab_card.n_effects {
            let ei = lab_card.effects as usize + i as usize;
            let effect = self.db.lab.effects[ei];
            let hit = effect.trigger == trigger
                || (effect.trigger == TR_PLAYED_OR_LEAVES && (trigger == TR_PLAYED || trigger == TR_LEAVES));
            if !hit {
                continue;
            }
            // Condition and limit are checked when it resolves (`begin_lab`; rules 6.2.4, 6.1.13.2).
            self.push_lab(owner, slot, ei as u16);
        }
        if trigger == TR_PLAYED && self.trail.entry_choice != 0 {
            for s in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + s as usize];
                if st.kind == 3 && st.n_eff > 0 {
                    for k in 0..st.n_eff {
                        let ei = st.eff as usize + k as usize;
                        self.push_lab(owner, slot, ei as u16);
                    }
                }
            }
        }
    }

    /// The first instruction of `eff` (inside any `effect_block`) chooses one target and has
    /// none: Python `_choices` / `first_operation`, which read `selector` on every op but the
    /// group and batch ones (and a `ref_uid`). The targets are those a pick would offer
    /// (`lab_choice_targets`: less an opposing card with Ward, 8.15.1).
    fn lab_first_pick_empty(&self, eff: LabEffect) -> bool {
        let mut ip = eff.ops as usize;
        let mut op = match self.db.lab.ops.get(ip) {
            Some(op) => *op,
            None => return false,
        };
        while op.kind == OpKind::EffectBlock {
            if op.nchild == 0 {
                return false;
            }
            ip = op.child as usize;
            op = match self.db.lab.ops.get(ip) {
                Some(op) => *op,
                None => return false,
            };
        }
        if op.flags & F_SELECTOR == 0 || op.sel == 0 || op.ref_subject || op.ref_last || Self::lab_acts_on_all(op) {
            return false;
        }
        if matches!(op.kind, OpKind::Group | OpKind::ChooseGroup | OpKind::PlayerChoose | OpKind::BatchDamage | OpKind::BatchBanish | OpKind::BatchExert) {
            return false;
        }
        // "This character" once its card has left play: a new card in its slot isn't it (7.1.6;
        // `ensure_target`).
        if self.db.lab.filts.get(op.sel as usize).is_some_and(|f| f.self_only != 0) && !self.live_src(self.frame.source) {
            return true;
        }
        self.lab_choice_targets(op.sel, self.frame.controller, self.frame.source).is_empty()
    }

    fn begin_lab(&mut self, controller: u8, source: u8, effect: u16) {
        let seq = if source != EMPTY && (source as usize) < MAX_SLOTS && self.occupied[source as usize] {
            self.slots[source as usize].seq
        } else {
            u16::MAX
        };
        // An ability that starts at once (an activated ability, an action's effect) is the card
        // on top of `source` now: its limit counts that card's uses (`Frame::src_lim`).
        self.begin_lab_from(controller, source, effect, seq, self.lim_id(source), false, 0);
    }

    /// `begin_lab` for a bag item: which card the source was when the ability was put in the bag
    /// (`src_seq`, and its name for limited uses, `src_lim`), whether that card's own leaving
    /// triggered it (`own_exit`), and how many cards were under the event's card (`ev_under`). Its
    /// "if" (6.2.4) is checked with them.
    #[allow(clippy::too_many_arguments)]
    pub(crate) fn begin_lab_from(
        &mut self,
        controller: u8,
        source: u8,
        effect: u16,
        src_seq: u16,
        src_lim: u16,
        own_exit: bool,
        ev_under: u8,
    ) {
        if self.winning_turn_foreign_controller(controller) {
            self.winning_turn_block();
            return;
        }
        if effect as usize >= self.db.lab.effects.len() {
            return;
        }
        let eff = self.db.lab.effects[effect as usize];
        if eff.nops == 0 {
            return;
        }
        // Rule 6.1.13.2: a limited ability checks, as it resolves, whether it has already fully
        // resolved in its period (as many times as its limit allows); if so it resolves with no
        // effect. Python `_execute`. It is the ability of the card it was put in the bag for
        // (`src_lim`; Python computes `limit_key` with the observer's instance as it queues it):
        // a card shifted onto that one since doesn't make it that card's ability (8.10.5,
        // 5.1.1.6), and a card covered since keeps its own uses.
        if eff.limit > 0 && self.lim_used(source, src_lim, effect) >= eff.limit {
            return;
        }
        // Python `_execute`: an ability whose condition doesn't hold when it resolves does nothing
        // (Absorbing Bloom: "If a character was banished in a challenge this turn, draw a card").
        // A false "if" (6.2.4) or a declined "may" (6.1.4) leaves it not fully resolved (6.1.1), so
        // nothing is counted against its limit.
        // An action's own effect knows how the action was played (engine.py's action context
        // `played_with_drop`): the action is the first in the Play zone, whose effects
        // `start_limbo` starts (rule 6.7.8.1).
        let action_drop = source == EMPTY && eff.trigger == TR_ACTION && self.limbo_n > 0 && self.limbo[0].drop;
        if eff.cond != 0 {
            let saved = self.frame;
            self.frame.active = true;
            self.frame.source = source;
            self.frame.src_seq = src_seq;
            // The ability's own card by its name (`hist_count` reads it: the card it was put in
            // the bag for, whichever card is on top of its stack now), not the last frame's.
            self.frame.src_lim = src_lim;
            self.frame.own_exit = own_exit;
            self.frame.ev_under = ev_under;
            self.frame.action_drop = action_drop;
            let holds = self.lab_pred(eff.cond, controller, source);
            self.frame = saved;
            if !holds {
                return;
            }
        }
        let revealed0 = self.frame.revealed[0];
        let revealed_owner = self.frame.revealed_owner;
        self.frame = Frame::inactive();
        // CardNet's bookkeeping: a new ability has picked nothing yet; no rule reads it.
        self.cardnet_frame_start();
        self.frame.active = true;
        self.frame.lab = true;
        self.frame.ip = eff.ops;
        self.frame.end = eff.ops + eff.nops;
        self.frame.controller = controller;
        self.frame.source = source;
        self.frame.src_seq = src_seq;
        self.frame.src_lim = src_lim;
        self.frame.own_exit = own_exit;
        self.frame.ev_under = ev_under;
        self.frame.action_drop = action_drop;
        self.frame.bound = EMPTY;
        self.frame.success = 1;
        self.frame.revealed[0] = revealed0;
        self.frame.revealed_owner = revealed_owner;
        self.frame.lim_fx = if eff.limit > 0 { effect } else { u16::MAX };
        // Python `_execute` marks an activated ability's context (`activated`): its cost was paid
        // before its effect resolves (4.4.3.4, 4.4.4).
        self.frame.activated = eff.trigger == TR_ACTIVATE;
        // Python `_choices` (engine.py): a "you may" ability whose first instruction chooses a target
        // offers those targets and "skip"; with no legal target only "skip" is left. "You may banish
        // chosen item of yours. If you do, draw a card and get 1 ink drop" (Honey Lemon - Testing the
        // Limits) with no item of yours does nothing at all: [A] can't be performed, so [B] doesn't
        // happen (rule 6.1.5.1, Example A). Accepting used to run the rest of the program. (An
        // activated ability with a cost paid before it resolves keeps its frame for that cost.)
        if eff.optional != 0 && eff.alt_banish == 0 && eff.cost_extra == 0 && self.lab_first_pick_empty(eff) {
            self.frame.active = false;
            return;
        }
        if eff.alt_banish != 0 {
            // "[A] or banish her" (Mamá Imelda - No-Nonsense Ancestor's LET ME THROUGH) is an "[A]
            // or [B]" effect: "If [A] can't be chosen, then [B] has to be chosen, and vice versa"
            // (6.1.5.2). A mode can't be chosen only when it can't be done at all (decision 4,
            // RULES-DECISIONS section 8): [A] with no card it could move (`lab_mode_open`), [B]
            // once she is no longer the card in play here (7.1.6, `live_src`). [A] with fewer
            // cards than it names can be chosen and is done as far as possible (1.2.3, 6.1.2:
            // `zt_start`). With neither open the effect resolves with no effect (1.7.7).
            let open = self.lab_mode_open(eff.ops, eff.nops) as u8 | (self.live_src(source) as u8) << 1;
            if open == 0 {
                self.frame.active = false;
                return;
            }
            self.frame.branch_open = open;
        }
        if eff.optional != 0 || eff.alt_banish != 0 {
            self.frame.gate = if eff.alt_banish != 0 { 2 } else { 1 };
            self.pending = if eff.alt_banish != 0 { Pending::Branch } else { Pending::YesNo };
            self.choosing = true;
        }
    }

    fn run_lab(&mut self) {
        if !recurse_enter() {
            self.frame.active = false;
            self.pending = Pending::None;
            return;
        }
        if matches!(self.frame.lk_stage, ACT_DISCARD | ACT_BANISH | ACT_REVEAL) {
            if !self.frame.choice_ready {
                self.pending = Pending::Look;
                self.choosing = true;
                recurse_leave();
                return;
            }
            let owner = self.frame.controller;
            if self.frame.lk_stage == ACT_REVEAL {
                // Python `pay_extra_costs`: the revealed cards stay in the hand; the name they
                // share is the `revealed_name` fact.
                if !self.frame.declined {
                    self.frame.revealed_name = self.frame.choice;
                }
            } else if self.frame.lk_stage == ACT_BANISH {
                // Python `pay_extra_costs` (costs.py): the card paying the cost is banished, and
                // recorded as chosen (`record_chosen`) only when the cost says "chosen" (rules
                // 1.7.3, 6.1.3: Lonely Grave yes, The Claw's "one of your characters" no).
                let target = (self.frame.choice & 0xff) as u8;
                if !self.frame.declined && (target as usize) < MAX_SLOTS && self.frame.slot_pool & (1u64 << target) != 0 && self.occupied[target as usize] {
                    if self.frame.cost_chosen {
                        self.note_chosen(owner, target);
                    }
                    if self.is_character(target) {
                        self.frame.cost_card = self.slots[target as usize].card;
                    }
                    self.banish(target);
                }
                self.frame.slot_pool = 0;
            } else if let Some((c, dser)) = self.discard_from_hand(owner, (self.frame.choice & 0xff) as u8) {
                self.note_discarded(owner, c, dser);
            }
            self.frame.lk_stage = 0;
            self.clear_choice();
            if self.frame.gate != 0 {
                self.pending = if self.frame.gate == 2 { Pending::Branch } else { Pending::YesNo };
                self.choosing = true;
                recurse_leave();
                return;
            }
        }
        if self.frame.gate != 0 && self.frame.choice_ready {
            let gate = self.frame.gate;
            self.frame.gate = 0;
            // The "[A] or banish her" modes `begin_lab_from` left open are used up by this choice.
            self.frame.branch_open = 0;
            if self.frame.declined || (gate == 2 && self.frame.choice != 0) {
                if gate == 2 && self.frame.choice != 0 {
                    // "Or banish her" banishes the ability's own card only (`live_src`): a card put
                    // into her slot after she left play is another card (7.1.6).
                    let src = self.frame.source;
                    if self.live_src(src) {
                        self.banish(src);
                        // "[A] or banish this character" (6.1.5.2) with the banish chosen: the
                        // ability fully resolved.
                        if self.frame.lim_fx != u16::MAX {
                            self.lim_record(self.frame.source, self.frame.src_lim, self.frame.lim_fx);
                        }
                    }
                }
                self.frame.active = false;
                self.clear_choice();
                recurse_leave();
                return;
            }
            self.clear_choice();
        }
        let mut steps = 0;
        while self.frame.active && self.frame.lab && self.pending == Pending::None && self.outcome == Outcome::Ongoing {
            // Rules 6.5.3 and 6.5.7: a replacement choice the last operation's damage left owed is
            // made before the next operation runs (`owe_replacement`).
            if self.ask_replacement() {
                break;
            }
            // An effect resolves in full (1.7.2): this used to end the effect silently after 80
            // steps (D07). A program runs each of its ops once per entry into the op's block (the
            // only jumps enter a child block and return to the op after it); an op that repeats
            // (`Flow::Stay`) repeats once per card it handles, and a choice ends this call (the next
            // call counts afresh). The largest Core program has about ten ops, so a legal effect
            // stays far below `LAB_STEPS_MAX`; past it a program loops, which the engine stops on.
            steps += 1;
            assert!(
                steps <= LAB_STEPS_MAX,
                "run_lab: an effect ran {LAB_STEPS_MAX} steps without a choice (a looping program?); effects must fully resolve (1.7.2)"
            );
            self.note_lim_progress();
            if self.frame.ip >= self.frame.end {
                if self.frame.sp > 0 {
                    self.frame.sp -= 1;
                    let (ip, end) = self.frame.stack[self.frame.sp as usize];
                    self.frame.ip = ip;
                    self.frame.end = end;
                    continue;
                }
                self.frame.active = false;
                // The program ran to its end: the ability's resolution is over.
                self.finish_lim_use();
                break;
            }
            let op = self.db.lab.ops[self.frame.ip as usize];
            if op.flags & (1 << 5) != 0 && self.frame.success == 0 {
                self.frame.ip = self.frame.ip.saturating_add(1);
                continue;
            }
            let flow = self.lab_step(op);
            if !matches!(flow, Flow::Wait) {
                // resolution.py settles keywords after every primitive it performs (rule 8.1.2).
                self.settle_keywords();
            }
            match flow {
                Flow::Cont => {
                    self.frame.ip = self.frame.ip.saturating_add(1);
                    self.clear_choice();
                }
                Flow::Jump(ip) => {
                    self.frame.ip = ip;
                    self.clear_choice();
                }
                Flow::Stay => {
                    self.clear_choice();
                }
                Flow::Wait => break,
            }
        }
        recurse_leave();
    }

    fn enter_ops(&mut self, at: u16, n: u16, ret: u16) -> Flow {
        if n == 0 {
            return Flow::Cont;
        }
        // The return address of each block the effect is inside (`Frame::stack`). A block is
        // entered from an op of its parent and left before the parent goes on (a repeating op
        // re-enters its block only after leaving it), so the stack is as deep as the program's
        // blocks are nested, a property of the card's program: a full stack used to drop the
        // address silently, skipping the rest of the enclosing block (1.7.2: effects fully
        // resolve). The engine stops there instead.
        assert!(
            (self.frame.sp as usize) < self.frame.stack.len(),
            "enter_ops: a program's blocks are nested deeper than the effect frame's {} return addresses",
            self.frame.stack.len()
        );
        self.frame.stack[self.frame.sp as usize] = (ret, self.frame.end);
        self.frame.sp += 1;
        self.frame.end = at + n;
        Flow::Jump(at)
    }

    fn lab_step(&mut self, op: LabOp) -> Flow {
        if !self.winning_turn_op_allowed(op) {
            self.winning_turn_block();
            return Flow::Cont;
        }
        if op.kind == OpKind::EffectBlock {
            return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
        }
        if op.kind == OpKind::If {
            let ok = op.pred == 0 || self.lab_pred(op.pred, self.frame.controller, self.frame.source);
            // Python `if`: a false condition with no "Otherwise" means the effect doesn't apply
            // (6.1.16.2), `success` False. "If X, A. Otherwise, B" is one effect with two
            // alternatives: doing B leaves `success` as it was, so the ability can still be fully
            // resolved (6.1.1).
            if ok || op.else_n == 0 {
                self.frame.success = ok as u8;
            }
            let (at, n) = if ok { (op.child, op.nchild) } else { (op.else_at, op.else_n) };
            return self.enter_ops(at, n, self.frame.ip.saturating_add(1));
        }
        // Every "pay N ⬡ …" step is `lab_pay` (an effect's own "may" gate is answered and cleared in
        // `run_lab` before any instruction runs).
        if op.kind == OpKind::Pay {
            return self.lab_pay(op);
        }
        if op.kind == OpKind::Optional || op.kind == OpKind::Branch || op.kind == OpKind::ChoiceMode {
            self.frame.act_yes = false;
            // Rule 6.7.2.1: its "if" (`Pred::Bound`: Widow Tweed - Kindly Soul's "If that character
            // is named Tod, you may play him for free") is checked first; when it is false the
            // effect resolves with no effect, so there is no "may" to offer (6.1.4, 6.1.16.2).
            // Python `bound_play_condition_holds`.
            if op.kind == OpKind::Optional
                && op.pred != 0
                && !self.frame.choice_ready
                && !self.lab_pred(op.pred, self.frame.controller, self.frame.source)
            {
                self.frame.success = 0;
                return Flow::Cont;
            }
            let modal = op.kind == OpKind::Branch || op.kind == OpKind::ChoiceMode;
            if !self.frame.choice_ready {
                if modal {
                    // Rule 6.1.5.2: only a mode that can be chosen is offered (Python
                    // `open_modes`); with none, the effect resolves with no effect (1.7.7, 6.1.1).
                    let open = self.lab_mode_open(op.child, op.nchild) as u8 | (self.lab_mode_open(op.else_at, op.else_n) as u8) << 1;
                    if open == 0 {
                        self.frame.success = 0;
                        self.frame.lim_unres = true;
                        return Flow::Cont;
                    }
                    self.frame.branch_open = open;
                    self.frame.branch_opp = op.kind == OpKind::ChoiceMode;
                }
                self.pending = if modal { Pending::Branch } else { Pending::YesNo };
                self.choosing = true;
                return Flow::Wait;
            }
            if modal {
                self.frame.branch_open = 0;
                self.frame.branch_opp = false;
            }
            let no = self.frame.declined || (modal && self.frame.choice != 0);
            if no && op.kind != OpKind::Branch && op.kind != OpKind::ChoiceMode {
                self.frame.success = 0;
                return self.enter_ops(op.else_at, op.else_n, self.frame.ip.saturating_add(1));
            }
            let (at, n) = if no { (op.else_at, op.else_n) } else { (op.child, op.nchild) };
            return self.enter_ops(at, n, self.frame.ip.saturating_add(1));
        }
        if op.kind == OpKind::ChooseGroup || op.kind == OpKind::PlayerChoose {
            return self.lab_choose(op);
        }
        if op.kind == OpKind::Group {
            return self.lab_group(op);
        }
        if op.kind == OpKind::SelfOp {
            // "This character" is the ability's own card, and only while it is still in play
            // (`live_src`). Once it has left play it is a new card (7.1.6), and a card later put
            // into its slot is another card, so the instruction on it has no target and doesn't
            // happen (6.1.1, 6.1.11.1); damage counters, for one, can be placed only on characters
            // or locations in play (1.13.1.1). An empty slot is the same as a refilled one: the
            // step failed (`success` 0), so an "If you do" [B] doesn't follow (6.1.5.1: "If [A]
            // can't be completely performed, the effect can't continue in sequence"). Lady
            // Tremaine - Scornful Snob's DELICATE SENSIBILITIES drew its card when the song that
            // triggered it had banished her and left her slot empty (A50).
            let src = self.frame.source;
            if !self.live_src(src) {
                self.frame.success = 0;
                self.frame.lim_unres = true;
                return Flow::Cont;
            }
            self.frame.bound = self.frame.source;
            self.frame.use_bound = 1;
            return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
        }
        // These choose their own group of characters (lab_reveal.rs), not one target.
        if op.kind == OpKind::DamageChooseGroup {
            return self.lab_damage_group(op);
        }
        if op.kind == OpKind::DamageBanishGroup {
            return self.lab_budget_banish(op);
        }
        if op.kind == OpKind::LinkedHealSpread {
            return self.lab_heal_spread(op);
        }
        if op.kind == OpKind::ZoneConditionalReturn {
            return self.lab_conditional_return(op);
        }
        if op.kind == OpKind::ZonePermanentChoice && op.ext != 0 {
            return self.lab_permanent_choice(op);
        }
        if op.kind == OpKind::LinkedFamily {
            return self.lab_linked_family(op);
        }
        if op.kind == OpKind::ZoneMassMove && op.dest == 1 {
            return self.lab_mass_bottom(op);
        }
        // zone_rules.py `zone_put_under` (mode `choose`): with no card in the deck to put under,
        // nothing is chosen and the placement fails.
        if op.kind == OpKind::ZonePutUnder && !op.each_other && op.sel != 0 && self.dk_len(self.frame.controller) == 0 {
            self.frame.success = 0;
            return Flow::Cont;
        }
        if self.frame.lk_stage == 0 {
            if let Some(flow) = self.ensure_target(op) {
                return flow;
            }
        }
        // Python: an op on "this character" (`self_op`) or a group member that has left play has
        // no target and doesn't happen (6.1.1, 6.1.11.1).
        if self.frame.use_bound != 0 && (self.frame.bound == EMPTY || !self.occupied[self.frame.bound as usize]) {
            self.frame.lim_unres = true;
        }
        let flow = self.apply_lab(op);
        if self.frame.use_bound == 0 {
            self.frame.bound = EMPTY;
        }
        flow
    }

    /// Rule 6.1.5.2 ("[A] or [B]": "If [A] can't be chosen, then [B] has to be chosen, and vice
    /// versa"; Megara: "If the player doesn't or can't choose and discard a card, they must banish
    /// Megara"): whether one mode of a "choose one", the ops at `at..at + n`, can be chosen. Python
    /// `mode_choosable` (resolution.py). A mode can't be chosen only when it can't be done at all
    /// (docs/RULES-DECISIONS.md section 8, decision 4); a mode that can be done in part can be
    /// chosen, and it is done as far as possible (6.1.5.2 has no "completely"; 1.2.3, 6.1.2), so a
    /// mode is open while any part of it is (`lab_part_open`). A part can't be done at all when it
    /// would do nothing whatever the player does:
    /// - a required choice with no legal option: a choice is legal only if it meets all defined
    ///   requirements without violating any limiters (6.7.3, 6.1.3.1), and an opposing card with
    ///   Ward can't be chosen (8.15.1); with no legal choice the effect resolves with no effect
    ///   (1.7.7);
    /// - an "if" whose condition is false: the effect doesn't apply (6.1.16.2) and resolves with no
    ///   effect (6.7.2.1);
    /// - an "each"/"all" instruction over no card, a draw or mill from an empty deck: it moves or
    ///   changes no card, so it resolved with no effect and didn't happen (6.1.1; decision 2,
    ///   RULES-DECISIONS section 6);
    /// - a "may" whose instruction has no legal card to act on (6.1.4 gives the player the choice of
    ///   doing it; 1.7.7 leaves nothing to do);
    /// - an instruction on "this character" once the ability's card has left play, its slot empty or
    ///   holding a card put there since: it has no card to act on and doesn't happen (7.1.6, 6.1.1,
    ///   6.1.11.1; `lab_step`'s `SelfOp`, A50), so it does nothing whatever the player chooses.
    fn lab_mode_open(&self, at: u16, n: u16) -> bool {
        let mut previous = true;
        for i in at..at.saturating_add(n) {
            let Some(op) = self.db.lab.ops.get(i as usize).copied() else {
                break;
            };
            // "[A]. If you do, [B]": [B] counts only after an [A] that can be done.
            if op.flags & (1 << 5) != 0 && !previous {
                continue;
            }
            previous = self.lab_part_open(op);
            if previous {
                return true;
            }
        }
        false
    }

    /// Whether one part of a mode can be done at all (`lab_mode_open`). Python
    /// `_mode_part_choosable` (resolution.py).
    fn lab_part_open(&self, op: LabOp) -> bool {
        if !self.winning_turn_op_allowed(op) {
            self.winning_turn_block();
            return false;
        }
        let owner = self.frame.controller;
        let source = self.frame.source;
        // An op-level condition: Python's VM skips the op while it is false (`_run_program_steps`):
        // while the checked condition is false the effect doesn't apply (6.1.16.2), so the op does
        // nothing. The catalog's only ones are an `Optional`'s bound "if" (`Pred::Bound`, read by
        // `lab_step` before its "may"); Rust's VM reads `pred` only on `If` and `Optional`.
        if op.kind != OpKind::If && op.pred != 0 && !self.lab_pred(op.pred, owner, source) {
            return false;
        }
        match op.kind {
            OpKind::EffectBlock => self.lab_mode_open(op.child, op.nchild),
            // "If [Condition], [Effect]": while the condition is false the effect doesn't apply
            // (6.1.16.2), and the effect resolves with no effect (6.7.2.1). Only the instructions
            // the check selects can be done: the "then" ones while it holds, the "Otherwise" ones
            // (`else`) while it doesn't. Firefly Swarm: "If 2 or more other cards were put into
            // your discard this turn, banish chosen character"; Rivera Family Photo: "If you have
            // 10 or more cards in your discard, gain 1 lore".
            OpKind::If => {
                if op.pred == 0 || self.lab_pred(op.pred, owner, source) {
                    self.lab_mode_open(op.child, op.nchild)
                } else {
                    self.lab_mode_open(op.else_at, op.else_n)
                }
            }
            OpKind::Branch | OpKind::ChoiceMode => {
                self.lab_mode_open(op.child, op.nchild) || self.lab_mode_open(op.else_at, op.else_n)
            }
            // "You may [A]": the player chooses whether it happens as it resolves (6.1.4), so it
            // can be done while [A] can; with no legal card for [A] it resolves with no effect
            // (1.7.7). Buzz Lightyear - Providing Cover: "You may return an action card with cost 2
            // or less from your discard to your hand" with no such card in the discard. A decline
            // that runs instructions of its own (`else`) can be done when those can.
            OpKind::Optional => self.lab_mode_open(op.child, op.nchild) || self.lab_mode_open(op.else_at, op.else_n),
            // "This character ..." (`self_op`) acts on the ability's own card only while that card is
            // still in play (`live_src`), as `lab_step` runs it: once it has left play it is a new card
            // (7.1.6), and a card put into its slot since is another card, so the instruction has no
            // card to act on and doesn't happen (6.1.1, 6.1.11.1; A50). Such a mode can't be done at
            // all, whatever the player does, so it can't be chosen (decision 4; 6.1.5.2) and the other
            // mode has to be. While the card is in play the mode is its instruction on that card.
            // Tramp - Quick on His Feet, GIVE CHASE: "This character gains Rush this turn" after The
            // Robot Queen's damage banished him leaves "Exert chosen character with 1 ¤ or less";
            // Camilo Madrigal - Prankster's and Mrs. Incredible - Super Stretchy's modes are all on
            // "this character", so with the card gone the effect resolves with no effect (1.7.7).
            OpKind::SelfOp => self.live_src(source) && self.lab_mode_open(op.child, op.nchild),
            // "Each [X] ...": every match, Ward cards too, since nothing is chosen (8.15.2): the list
            // `lab_group` walks. Over no card it does nothing (6.1.1; decision 2, RULES-DECISIONS
            // section 6): Trust In Me's "Each opposing character gets -1 ◊ until the start of your
            // next turn" with no opposing character.
            OpKind::Group => op.sel != 0 && !self.lab_targets(op.sel, owner, source).is_empty(),
            // A draw or a mill takes cards from the top of a deck (glossary, "draw": "A player can
            // draw only from their deck"); from an empty deck it moves no card (6.1.1, the draw
            // `apply_lab` marks as not done). Fewer cards than the text says is done in part
            // (1.2.3). Baloo - Carefree Bear: "Each player draws a card"; Rivera Family Photo: "Put
            // the top 2 cards of your deck into your discard".
            OpKind::Draw => self.dk_len(self.lab_who(op.side)) > 0 && self.lab_target_open(op),
            OpKind::DrawBoth => self.dk_len(0) > 0 || self.dk_len(1) > 0,
            OpKind::ZoneMill | OpKind::ZoneMillType => self.dk_len(owner) > 0,
            // A card to return from the discard (`lab_recover_choice`'s pool) or to play for free
            // (`lab_play_rule`'s options): with none there is no legal choice (1.7.7).
            OpKind::Recover if op.ext != 0 => self.rv_spec(op.ext).is_some_and(|spec| {
                let player = if spec.side == 1 { 1 - owner } else { owner };
                !self.rc_pool(&spec, player).is_empty()
            }),
            OpKind::Recover => {
                let p = &self.players[self.lab_who(op.side) as usize];
                p.discard[..p.discard_len as usize].iter().any(|&c| op.filt == 0 || self.lab_card_ok(op.filt, c))
            }
            OpKind::PlayFree if op.ext != 0 => self.rv_spec(op.ext).is_some_and(|spec| !self.pr_options(&spec, owner).is_empty()),
            OpKind::PlayFree => {
                let p = &self.players[owner as usize];
                p.hand[..p.hand_len as usize].iter().any(|&c| {
                    // No board-size condition: a play past MAX_SLOTS stops the engine in `enter_fresh` (D07).
                    (op.filt == 0 || self.lab_card_ok(op.filt, c)) && self.lab_can_play(owner, c)
                })
            }
            // "[Player] chooses and discards N cards": the choice needs a card in that hand. The
            // number is `apply_lab`'s: a computed one may be 0, a missing one is 1.
            OpKind::Discard | OpKind::DiscardPlayer => {
                let amount = self.lab_amount(op);
                let n = if op.qty != 0 { amount } else { amount.max(1) };
                n <= 0 || self.hand_len(self.lab_who(op.side)) > 0
            }
            // `lab_choose`'s pool: the chooser's legal choices, less opposing Ward cards (8.15.1).
            OpKind::PlayerChoose => {
                let chooser = if op.side == 2 { 1 - owner } else { owner };
                !self.lab_choice_targets(op.sel, chooser, source).is_empty()
            }
            // "Put N cards from your discard ...": the cards `zt_start` would offer (`zt_open`).
            // With none it moves no card, so it can't be done at all (1.7.7; decision 4:
            // Mamá Imelda - No-Nonsense Ancestor with an empty discard); fewer than N is done in
            // part (1.2.3).
            OpKind::ZoneTransform if op.ext != 0 => self.rv_spec(op.ext).is_some_and(|spec| self.zt_open(&spec, owner)),
            _ => self.lab_target_open(op),
        }
    }

    /// `ensure_target`'s own test, asked before the mode is chosen: an op that `ensure_target` asks
    /// one chosen target for can be done only if a legal one exists (6.7.3, 6.1.3.1; Ward 8.15.1;
    /// 1.7.7). A target that can be declined (`F_OPTIONAL`, "you may ... chosen ...") is the same:
    /// the player may decline it as it resolves (6.1.4), but with no legal target it can't be done
    /// at all. Every other op needs no choice here: the ops `lab_step` runs before `ensure_target`
    /// (`lab_part_open` judges `Optional`, `Group` and `SelfOp` itself), and those `ensure_target`
    /// gives no target step (no selector, a bound card, an inkwell mass move, a batch, a choice its
    /// own stage makes, every match). "This character" as a selector (`self_only`) needs no choice
    /// either, but `ensure_target` gives it no card once the ability's card has left play (7.1.6,
    /// `live_src`), so the op then does nothing (6.1.1) and can't be done at all. Python
    /// `_mode_target_open` asks its VM's target step the same.
    fn lab_target_open(&self, op: LabOp) -> bool {
        let owner = self.frame.controller;
        let dispatched = matches!(
            op.kind,
            OpKind::Pay
                | OpKind::ChooseGroup
                | OpKind::SelfOp
                | OpKind::DamageChooseGroup
                | OpKind::LinkedHealSpread
                | OpKind::ZoneConditionalReturn
                | OpKind::LinkedFamily
        ) || (op.kind == OpKind::ZonePermanentChoice && op.ext != 0);
        let no_step = op.sel == 0
            || (self.frame.use_bound != 0 && self.frame.bound != EMPTY)
            || (op.kind == OpKind::ZoneMassMove && op.dest == 2)
            || matches!(op.kind, OpKind::BatchExert | OpKind::BatchDamage | OpKind::BatchBanish)
            || (op.ext != 0 && matches!(op.kind, OpKind::ChoiceRefusalDraw | OpKind::DamagePayment | OpKind::ZoneSourceUnder))
            || Self::lab_acts_on_all(op);
        if dispatched || no_step {
            return true;
        }
        // No Core "choose one" mode has a `self_only` selector (theirs are `self_op`); this keeps a
        // mode written that way from being offered once its card is gone.
        if self.db.lab.filts[op.sel as usize].self_only != 0 {
            return self.live_src(self.frame.source);
        }
        self.lab_targets(op.sel, owner, self.frame.source).into_iter().any(|s| self.lab_choosable(s, owner))
    }

    fn lab_group(&mut self, op: LabOp) -> Flow {
        if self.frame.group_on == 0 {
            self.frame.group_on = 1;
            self.frame.group_i = 0;
        }
        let targets = if op.sel == 0 {
            Vec::new()
        } else {
            self.lab_targets(op.sel, self.frame.controller, self.frame.source)
        };
        if self.frame.group_i as usize >= targets.len() {
            self.frame.group_on = 0;
            self.frame.use_bound = 0;
            self.frame.bound = EMPTY;
            self.frame.success = (!targets.is_empty()) as u8;
            return Flow::Cont;
        }
        let slot = targets[self.frame.group_i as usize];
        self.frame.group_i = self.frame.group_i.saturating_add(1);
        self.frame.bound = slot;
        self.frame.use_bound = 1;
        self.enter_ops(op.child, op.nchild, self.frame.ip)
    }

    fn ensure_target(&mut self, op: LabOp) -> Option<Flow> {
        if self.frame.use_bound != 0 && self.frame.bound != EMPTY {
            return None;
        }
        // zone_rules.py `zone_mass_move` into the inkwell takes every match (`chosen=False`).
        if op.kind == OpKind::ZoneMassMove && op.dest == 2 {
            return None;
        }
        // "Exert all …", "deal N damage to each …", "banish all …" affect every match and choose
        // nothing (rules 6.1.3, 1.7.3; Python `_choices` gives every batch op no target step).
        // They used to ask for a placeholder target.
        if matches!(op.kind, OpKind::BatchExert | OpKind::BatchDamage | OpKind::BatchBanish) {
            return None;
        }
        // The Robot Queen's `damage_payment`, Hades - Looking for a Deal's `choice_refusal_draw`
        // and `zone_source_under` choose their card in their own stage (lab_reveal.rs:
        // `DPAY_TARGET` with the payment, `CR_TARGET`, `ZSU_TARGET`), as Python does
        // (damage_rules.py `damage_choices`, choice_rules.py `choice_choices`, zone_rules.py
        // `zone_source_under_target`; `_choices` gives them no target step): one choice, not a
        // first pick that the stage then asks again, announcing "chosen" twice (Flynn Rider -
        // High-Climbing Rogue would discard twice, Tod - Knows All the Tricks use both readies).
        if op.ext != 0 && matches!(op.kind, OpKind::ChoiceRefusalDraw | OpKind::DamagePayment | OpKind::ZoneSourceUnder) {
            return None;
        }
        if op.sel == 0 {
            if op.ref_subject {
                // Python `_run_program_steps`: `ref: event_subject` takes the event's card
                // (`context['event']['event_uid']`); gone from play, the op fails and does nothing,
                // even when another card now holds its slot (7.1.6, 6.1.11.1: `event_subject`).
                let t = self.event_subject();
                if t == EMPTY {
                    self.frame.success = 0;
                    return Some(Flow::Cont);
                }
                self.frame.bound = t;
                self.frame.last_target = t;
                self.frame.success = 1;
                return None;
            }
            if op.ref_last {
                // Python `_run_program_steps`: `ref: last_target` takes `context['target']`; with
                // no chosen character still in play the op fails and does nothing (Dinner Bell with
                // no character of yours must not banish itself).
                let t = self.frame.last_target;
                if t == EMPTY || !self.occupied[t as usize] {
                    self.frame.success = 0;
                    return Some(Flow::Cont);
                }
                self.frame.bound = t;
                self.frame.success = 1;
            }
            return None;
        }
        if !self.frame.choice_ready {
            // "This character" is the ability's own card (`Frame::src_seq`): once that card has
            // left play, a new card in its slot isn't it (7.1.6), so the instruction has no target
            // and does nothing (`live_src`).
            let own_card = self.db.lab.filts.get(op.sel as usize).is_some_and(|f| f.self_only != 0);
            let targets = if own_card && !self.live_src(self.frame.source) { Vec::new() } else { self.lab_pick_targets(op.sel) };
            if targets.is_empty() {
                self.frame.success = 0;
                return Some(Flow::Cont);
            }
            self.frame.pick_sel = op.sel;
            self.pending = Pending::Slots {
                filt: Filt::chars(),
                optional: op.flags & 1 != 0,
            };
            self.choosing = true;
            return Some(Flow::Wait);
        }
        if self.frame.declined {
            self.frame.pick_sel = 0;
            self.frame.success = 0;
            return Some(Flow::Cont);
        }
        self.frame.bound = self.frame.choice as u8;
        self.set_last_target(self.frame.bound);
        self.frame.pick_sel = 0;
        // Python `_run_program_steps` -> `record_chosen`: the card picked for an op's selector
        // joins the ability's `selected_targets` (6.1.6) and is chosen when the pick is a choice
        // (`note_pick`: when the ability's text chooses it, docs/RULES-DECISIONS.md section 17;
        // Pluto - Rescue Dog's "one of your characters" and Recovered Page's "one of your
        // characters or locations with Boost" don't), unless the selector is "this character" or
        // the op acts on every match and the pick is only a placeholder.
        let own_card = self.db.lab.filts.get(op.sel as usize).map_or(false, |f| f.self_only != 0);
        let bound = self.frame.bound;
        if !own_card && !Self::lab_acts_on_all(op) && bound != EMPTY {
            self.note_pick(op, op.sel, self.frame.controller, bound);
        }
        None
    }

    /// Python `_run_program_steps` (resolution.py): a chosen target becomes `context['target']`
    /// and its player `context['target_owner']`, which stays "its player" once the card has
    /// left play (Edna Mode - Fashion Designer: "return chosen item … its player draws a card").
    fn set_last_target(&mut self, slot: u8) {
        self.frame.last_target = slot;
        if slot != EMPTY && self.occupied[slot as usize] {
            self.frame.target_owner = self.slots[slot as usize].owner;
        }
    }

    /// The triggering event's card in play (`Frame::subject`, Python `event_uid`), or EMPTY once
    /// that card has left play. A card that leaves play becomes a new card (7.1.6), so a card put
    /// into its slot while the ability waited in the bag is not "that character" / "them":
    /// the part of the effect looking for it in play fails (6.1.11.1). The card is told apart by
    /// its `Perm::seq` as the ability was added to the bag (`EvFacts::subj_seq`).
    ///
    /// The stack keeps its slot and `Perm::seq` when a Temporary Shift card returns to the hand
    /// alone (8.10.8.5: "return only that card to your hand"), and two copies of one card share
    /// everything else a stack holds. So the event's card itself, the top card of the stack when
    /// the event happened, is also checked by its name (`EvFacts::subj_lim`): "them" is that card
    /// while it is still in the stack, on top (`Trail::lim_top`) or covered by a Shift onto it since
    /// (`Trail::lim_cov`; 8.10.5: the shifted character "does keep any effects that apply to that
    /// character"). Once it has left the stack it is a new card in another zone (7.1.6), and the
    /// card a return uncovered was never that character (5.1.1.5, 5.1.1.8). A covered copy that
    /// returns from the middle of the stack, under the character the damage was removed from
    /// (the official Attack of the Vine ruling, 1.1.4), is another card and leaves "them" on top.
    /// Python resolution.py `_run_program_steps` checks the same with the card's instance: on top
    /// of the stack or under it (A46). A Duo or Combo Shift onto "them" keeps them too, whichever
    /// base the event's card is: as the second base its stack joins the first base's slot, and the
    /// waiting ability follows it there (`absorb_slot_limits`, `Trail::lim_abs`; D23 (a), interim
    /// reading (a) of B26, as Python's `uid_aliases`).
    pub(crate) fn event_subject(&self) -> u8 {
        let t = self.frame.subject;
        if t == EMPTY || t as usize >= MAX_SLOTS || !self.occupied[t as usize] {
            return EMPTY;
        }
        let seq = self.frame.ev.subj_seq;
        if seq != u16::MAX && self.slots[t as usize].seq != seq {
            return EMPTY;
        }
        let name = self.frame.ev.subj_lim;
        if name != 0 && !self.lim_in_stack(t, name) {
            return EMPTY;
        }
        t
    }

    /// The card of the stack in `slot` named `name` (`Trail::lim_top`, `Trail::lim_cov`): its top
    /// card, or a card a Shift covered there that is still in its pile. None for any other name.
    fn stack_card_named(&self, slot: u8, name: u16) -> Option<u16> {
        if name == 0 || slot as usize >= MAX_SLOTS || !self.occupied[slot as usize] {
            return None;
        }
        if self.lim_id(slot) == name {
            return Some(self.slots[slot as usize].card);
        }
        let p = &self.slots[slot as usize];
        (0..p.under_len as usize).find(|&i| self.pile_lim(slot, i) == name).map(|i| p.under[i])
    }

    /// The mark (`Hist::top`) of the physical card named `name` (`card` its card) in the stack in
    /// `slot` with entry `seq`, from this turn's rows: its own rows' mark by name; else the mark of
    /// the loader's rows of its card (name unknown); with no name, the highest mark of the rows of
    /// its card, as before. 0 for a card with no rows this turn (in the stack since before it).
    fn card_mark(&self, slot: u8, seq: u16, name: u16, card: u16) -> u8 {
        let rows = || self.turn_hist().filter(move |h| h.slot == slot && h.seq == seq);
        let of_card = |h: &Hist| card == u16::MAX || h.card == card;
        if name != 0 {
            if let Some(mark) = rows().filter(|h| h.name == name).map(|h| h.top).max() {
                return mark;
            }
            return rows().filter(|h| h.name == 0 && of_card(h)).map(|h| h.top).max().unwrap_or(0);
        }
        rows().filter(|h| of_card(h)).map(|h| h.top).max().unwrap_or(0)
    }

    /// Whether the card named `name` (`Trail::lim_top`) is in the stack in `slot`: its top card,
    /// a card a Shift covered there that is still in its pile (`Trail::lim_cov`), or a card a Duo
    /// or Combo Shift's second base brought into its pile that is still there (`Trail::lim_abs`).
    fn lim_in_stack(&self, slot: u8, name: u16) -> bool {
        self.lim_id(slot) == name
            || self.trail.lim_cov[..self.trail.lim_cov_n as usize].iter().any(|c| c.slot == slot && c.card == name)
            || self.trail.lim_abs[..self.trail.lim_abs_n as usize].iter().any(|a| a.slot == slot && a.card == name)
    }

    /// `absorb_stack`, before `src` (the second base of a Duo or Combo Shift, 8.10.8.3, 8.10.8.4) is
    /// emptied, its top card at `at` in the merged pile (counted before `cover_slot_limits(dest)`
    /// puts `dest`'s own top card first). An ability waiting in the bag (or resolving) for a card
    /// of `src` ("them": `ref: event_subject`, `exclude_event_subject`) now looks for it in `dest`,
    /// as when that card is the first base: interim reading (a) of the open question B26, the
    /// stack the shifted card joined is "them" (8.10.5: the shifted character keeps the effects that
    /// applied to the characters it was put on top of), so the answer no longer depends on which
    /// base had the lower slot (`How::Duo { a, b }`, a < b). Python follows the merged stack the
    /// same way (`uid_aliases`). This used to leave "them" in the vacated slot, where it found no
    /// card (D23 (a)). So does an ability waiting with a card of `src` as its source ("this
    /// character": `BagItem::slot` and `src_seq`, `Frame::source`), keeping that card's name
    /// (`src_lim`; unit second_base_follow). The card such an ability names (its top card or one a
    /// Shift covered there, `lim_cov`, or one an earlier Duo or Combo brought there, `lim_abs`) is
    /// kept by name at its place in the merged pile (`Trail::lim_abs`), so reading (b) finds it
    /// covered (`live_src_with`) as it finds a first base; a card no waiting ability names gets no
    /// row, since an ability added to the bag later names a stack's top card (`ev_facts`, `push_bag`).
    /// And a challenge in progress that names `src` as one of its two characters names the stack
    /// (A53), as it does when that character is the first base.
    ///
    /// A Temporary Shift return waiting for a card of `src` (ability 253, `queue_end`: "At the end
    /// of your turn, if this card is in play, ... return only that card", 8.10.8.5) can't follow it
    /// into the merged pile (`resolve_temp_shift` looks in `src`, and a second base's cards have no
    /// return names, `pile_lim`), so the engine stops rather than lose the return (Python returns
    /// it). No Core Temporary Shift card can be in a Duo or Combo base's stack: none has, or can be
    /// under a card with, one of their names.
    pub(crate) fn absorb_slot_limits(&mut self, dest: u8, src: u8, at: usize) {
        let (from, into) = (self.slots[src as usize].seq, self.slots[dest as usize].seq);
        // The second base's history rows name the stack from now on (`merged_entry`).
        self.merged.push((src, from, dest, into));
        let lost = self.bag[..self.bag_len as usize]
            .iter()
            .any(|b| b.ability == 253 && b.slot == src && (b.src_seq == u16::MAX || b.src_seq == from));
        assert!(
            !lost,
            "absorb_stack: a Temporary Shift return waiting in the bag (8.10.8.5) is for a card of the stack a Duo or \
             Combo Shift takes as its second base (8.10.8.3, 8.10.8.4); this engine can't follow it into the merged \
             stack and would lose the return (latent limit, unit event_latents; no Core Temporary Shift card can be \
             in a Duo or Combo base's stack)"
        );
        // The waiting abilities move to `dest`; the names they look for (none, as a rule).
        let mut wanted: Vec<u16> = Vec::new();
        for item in self.bag[..self.bag_len as usize].iter_mut() {
            if item.ability == 181 && item.ctx_player == src && item.ev.subj_seq == from {
                item.ctx_player = dest;
                item.ev.subj_seq = into;
                wanted.push(item.ev.subj_lim);
            }
            // An ability waiting with a card of `src` as its source moves too: the second base's own
            // (Mickey Mouse - Best in Town's HOT DOG!, Minnie Mouse - Urban Visionary's ALL BY
            // DESIGN: "if this character is exerted") and one tied to it (Mystical Inkcaster's
            // "At the end of your turn, banish them", queued from `Perm::end_banish` at the end of
            // the turn). "This character" is the stack it joined, as for the first base (interim
            // reading (a): `stack_read`, `live_src_with`); it keeps its card's name
            // (`BagItem::src_lim`), so its limited uses stay that card's and reading (b) finds that
            // card covered (`lim_in_stack`, the row kept below), as it finds a first base's. These
            // used to stay with the vacated slot, where "this character" found no card (D23 (a)
            // follow-up, unit second_base_follow). `absorb_effects` does the same for a banish not
            // yet queued (`Perm::end_banish`) and for a floating ability tied to the card
            // (`Float::bound`).
            if item.slot == src && item.src_seq == from {
                item.slot = dest;
                item.src_seq = into;
                wanted.push(item.src_lim);
            }
        }
        if self.frame.active && self.frame.subject == src && self.frame.ev.subj_seq == from {
            self.frame.subject = dest;
            self.frame.ev.subj_seq = into;
            wanted.push(self.frame.ev.subj_lim);
        }
        if self.frame.active && self.frame.source == src && self.frame.src_seq == from {
            self.frame.source = dest;
            self.frame.src_seq = into;
            wanted.push(self.frame.src_lim);
        }
        // The challenge in progress, when the second base is one of its two characters (A53): the
        // stack it joined is that character, "in the challenge" until its damage step (4.6.2, 4.6.6),
        // as when it is the first base, whose slot and `Perm::seq` the stack keeps (8.10.5; interim
        // reading (a) of B26, as for the abilities above; Python's `cover_shift_bases` points
        // `s.challenge`'s attacker and defender through `resolve_uid`). The challenge used to keep
        // naming the emptied slot, so `in_the_challenge` found no card there and the Challenge Damage
        // step ended the challenge with no damage dealt either way (`challenge_damage`, 4.6.9). In
        // Core it is the challenger. A challenged character's player can play a card mid-challenge
        // (Chernabog - Unnatural Force's DARK DANCE, Fairy Godmother - Magical Benefactor's STUNNING
        // TRANSFORMATION), but only for free, and a card played for free can't use Shift (6.1.7,
        // 1.5.5.2; both compile with `pr_allow_shift` false), while every Core play that allows
        // Shift needs the active player (FRESH START: "During your turn"). The defender follows the
        // same way all the same. Not wired to `stack_read`, as the first base's challenge never was:
        // a ruling for reading (b) would take both out of the challenge here.
        if let Some(c) = self.challenge.as_mut() {
            if c.attacker == src && c.seq[1] == from {
                c.attacker = dest;
                c.seq[1] = into;
            }
            if c.defender == src && c.seq[0] == from {
                c.defender = dest;
                c.seq[0] = into;
            }
        }
        let mut rows: Vec<LimAbs> = Vec::new();
        if wanted.iter().any(|&w| w != 0) {
            rows.push(LimAbs { slot: dest, at: at as u8, card: self.lim_id(src) });
            let covered = self.trail.lim_cov[..self.trail.lim_cov_n as usize].iter().filter(|c| c.slot == src);
            rows.extend(covered.enumerate().map(|(j, c)| LimAbs { slot: dest, at: (at + 1 + j) as u8, card: c.card }));
            let absorbed = self.trail.lim_abs[..self.trail.lim_abs_n as usize].iter().filter(|a| a.slot == src);
            rows.extend(absorbed.map(|a| LimAbs { slot: dest, at: (at + 1 + a.at as usize) as u8, card: a.card }));
            rows.retain(|r| r.card != 0 && wanted.contains(&r.card));
        }
        self.abs_retain(|a| a.slot != src);
        for row in rows {
            self.abs_push(row);
        }
    }

    /// Keeps the `Trail::lim_abs` rows for which `keep` holds, in order.
    fn abs_retain(&mut self, keep: impl Fn(&LimAbs) -> bool) {
        let mut kept = 0usize;
        for i in 0..self.trail.lim_abs_n as usize {
            let row = self.trail.lim_abs[i];
            if keep(&row) {
                self.trail.lim_abs[kept] = row;
                kept += 1;
            }
        }
        self.trail.lim_abs_n = kept as u8;
    }

    /// Adds a `Trail::lim_abs` row (the table moves to the heap past its inline rows).
    fn abs_push(&mut self, row: LimAbs) {
        let n = self.trail.lim_abs_n as usize;
        assert!(n < u8::MAX as usize, "abs_push: {n} absorbed cards named by waiting abilities (lim_abs_n is a u8)");
        self.trail.lim_abs.put(n, row);
        self.trail.lim_abs_n += 1;
    }

    /// `vacate`: the stack in `slot` left play, and with it every card a Duo or Combo Shift's second
    /// base brought there (`Trail::lim_abs`).
    pub(crate) fn abs_leave_slot(&mut self, slot: u8) {
        self.abs_retain(|a| a.slot != slot);
    }

    /// The name (`Trail::lim_cov`) of the card at `index` of the pile under `slot` when a Shift
    /// covered it there: the covered cards are the pile's first, in order (`cov_index`). 0 for any
    /// other card of the pile: a Boost or put-under card, or a card of the second base a Duo or
    /// Combo Shift put under it (`absorb_stack`).
    fn pile_lim(&self, slot: u8, index: usize) -> u16 {
        self.cov_index(slot, index).map_or(0, |i| self.trail.lim_cov[i].card)
    }

    /// The characters the pending single-target pick (`ensure_target`, the op at `frame.ip`)
    /// offers: engine.py `targets(chosen=True)` leaves out an opposing character with Ward
    /// (8.15.1). An op that acts on every match only pauses on a placeholder pick here, and it
    /// still affects Ward characters (8.15.2), so it keeps the full list.
    fn lab_pick_targets(&self, sel: u16) -> Vec<u8> {
        let owner = self.frame.controller;
        let mut targets = self.lab_targets(sel, owner, self.frame.source);
        let op = self.db.lab.ops.get(self.frame.ip as usize).copied();
        let each = op.is_some_and(Self::lab_acts_on_all);
        if !each {
            targets.retain(|s| self.lab_choosable(*s, owner));
            // engine.py `_choices` for `move_damage`: a character is a legal first choice only if
            // the second choice can then be made, a destination other than itself (rule 1.9.2.4:
            // damage can't be moved back onto the card it came from). The requirement below is
            // applied to the origins that are left.
            if let Some(op) = op.filter(|op| op.kind == OpKind::MoveDamage) {
                let dests = self.md_destinations(op);
                targets.retain(|t| dests.iter().any(|d| d != t));
            }
            // target_rules.py `filter_required_targets` (engine.py `targets(required=True)`): an
            // opposing card that its opponents must choose if able is the only choice while it is
            // a legal one (John Smith - Undaunted Protector: "Opponents must choose this character
            // for actions and abilities if able"; card text over the rules, 1.2.1; rule 6.7.3,
            // examples A and B). "This character" names its source and is no choice.
            if !self.db.lab.filts.get(sel as usize).is_some_and(|f| f.self_only != 0) {
                targets = self.filter_required(targets, owner);
            }
        }
        targets
    }

    /// The characters a `move_damage` op may move counters to (engine.py `_choices`:
    /// `targets(destination, required=False)`): its destination selector's matches, less any
    /// opposing card with Ward (8.15.1). Each origin then leaves itself out (1.9.2.4).
    fn md_destinations(&self, op: LabOp) -> Vec<u8> {
        self.lab_choice_targets(op.dest_sel, self.frame.controller, self.frame.source)
    }

    /// target_rules.py `required_target_ids`: the cards of a legal pool that `chooser` must
    /// choose if able (an opposing John Smith - Undaunted Protector whose rule applies).
    fn required_ids(&self, pool: &[u8], chooser: u8) -> Vec<u8> {
        pool.iter().copied().filter(|s| self.must_be_chosen(*s, chooser)).collect()
    }

    /// target_rules.py `filter_required_targets`: one choice from a legal pool. While the pool
    /// holds a card `chooser` must choose, only such cards are legal (rule 6.7.3); with two of
    /// them, either one (6.7.3, example B).
    fn filter_required(&self, pool: Vec<u8>, chooser: u8) -> Vec<u8> {
        let required = self.required_ids(&pool, chooser);
        if required.is_empty() {
            pool
        } else {
            required
        }
    }

    /// target_rules.py `required_group_choices`: for a choice of up to `maximum` cards from
    /// `pool`, made one card at a time (`chosen` so far), the cards that may be picked next and
    /// whether the choice may end now. While a card `chooser` must choose is in the pool, the
    /// choice may end only once one such card is chosen, and a pick is legal only if the choice
    /// can still be completed that way. `canonical`: each set of cards is offered once, in slot
    /// order.
    fn required_group_choices(&self, pool: &[u8], chooser: u8, chosen: &[u8], maximum: u8, canonical: bool) -> (Vec<u8>, bool) {
        let required = if maximum > 0 { self.required_ids(pool, chooser) } else { Vec::new() };
        let satisfied = required.is_empty() || required.iter().any(|r| chosen.contains(r));
        if chosen.len() >= maximum as usize {
            return (Vec::new(), satisfied);
        }
        let last = chosen.last().copied();
        let later = |a: u8, b: u8| !canonical || a > b;
        let candidates = pool
            .iter()
            .copied()
            .filter(|u| last.map_or(true, |l| later(*u, l)) && !chosen.contains(u))
            .filter(|u| {
                satisfied
                    || required.contains(u)
                    || chosen.len() + 1 < maximum as usize && required.iter().any(|o| o != u && !chosen.contains(o) && later(*o, *u))
            })
            .collect();
        (candidates, satisfied)
    }

    /// target_rules.py `required_target_ids`: the card in `slot` has a `target_requirement` rule
    /// (the catalog's only form: opponents must choose this character if able) that holds, and
    /// `chooser` is its player's opponent.
    fn must_be_chosen(&self, slot: u8, chooser: u8) -> bool {
        let p = self.slots[slot as usize];
        if p.owner == chooser {
            return false;
        }
        let Some(lix) = self.lab_ix(p.card) else { return false };
        let lab_card = self.db.lab.cards[lix];
        (0..lab_card.n_statics).any(|k| {
            let st = self.db.lab.statics[lab_card.statics as usize + k as usize];
            st.kind == STATIC_TARGET_REQUIREMENT && (st.cond == 0 || self.lab_pred(st.cond, p.owner, slot))
        })
    }

    /// Rule 8.15.1: a player can't choose an opposing card with Ward (engine.py `targets`).
    fn lab_choosable(&self, slot: u8, chooser: u8) -> bool {
        self.slots[slot as usize].owner == chooser || !self.slot_has_kw(slot, KW_WARD)
    }

    /// The cards a choice of the selector `sel` offers `chooser` (engine.py `targets(chosen=True)`,
    /// as the choice lists of lab_reveal.rs use it): its matches, less an opposing card with Ward
    /// ("Your opponents can't choose this card when resolving an effect", rule 8.15.1). An effect
    /// that chooses nothing still affects Ward cards (8.15.2), so it keeps using `lab_targets`.
    fn lab_choice_targets(&self, sel: u16, chooser: u8, source: u8) -> Vec<u8> {
        let mut v = self.lab_targets(sel, chooser, source);
        v.retain(|s| self.lab_choosable(*s, chooser));
        v
    }

    /// Ops whose `apply_lab` arm acts on every match of the selector, not on the picked one.
    fn lab_acts_on_all(op: LabOp) -> bool {
        matches!(
            op.kind,
            OpKind::DamageAll
                | OpKind::BatchDamage
                | OpKind::DamageChooseGroup
                | OpKind::BanishAll
                | OpKind::BatchBanish
                | OpKind::BatchExert
                | OpKind::DamageBanishGroup
                | OpKind::DamageBanishStatGroup
                | OpKind::ZoneMassMove
        ) || (op.kind == OpKind::Damage && op.flags & (1 << 3) != 0)
    }

    fn apply_lab(&mut self, op: LabOp) -> Flow {
        let amount = self.lab_amount(op).max(0) as u8;
        let who = self.lab_who(op.side);
        // The op's card is its target (`bound`), or else "this card / this character": the
        // ability's own card while it is still the card in its slot (`live_src`). Once that card
        // has left play it is a new card (7.1.6), and a card put into its slot later is another
        // card, so an op on "this character" acts on no card (Python finds no source). Player ops
        // (draw, lore, ink) don't read `slot`; every arm that does checks `slot != EMPTY`.
        let slot = if self.frame.bound != EMPTY {
            self.frame.bound
        } else if self.live_src(self.frame.source) {
            self.frame.source
        } else {
            EMPTY
        };
        match op.kind {
            OpKind::PlayerDraw if op.ext != 0 => return self.lab_player_draw(op),
            OpKind::DiscardForDamage => return self.lab_discard_for_damage(op, slot),
            OpKind::ZoneCard if op.ext != 0 => return self.lab_zone_card(op),
            OpKind::ChoiceOptionalPlayer if op.ext != 0 => return self.lab_choice_optional(op),
            OpKind::ChoiceDiscardOrBanish => return self.lab_discard_or_banish(op),
            OpKind::ZoneSourceMove if op.dest == 3 || op.dest == 1 => return self.lab_source_move(op),
            OpKind::PlayruleInstruction | OpKind::PlayFree if op.ext != 0 => return self.lab_play_rule(op),
            OpKind::PlayruleTop if op.ext != 0 => return self.lab_play_top(op),
            OpKind::SpawnTrigger if op.ext != 0 => self.lab_spawn(op),
            OpKind::MoveFree | OpKind::MoveFromHere if op.ext != 0 => return self.lab_move_free(op),
            OpKind::ZoneTransform if op.ext != 0 => return self.lab_zone_transform(op),
            OpKind::ChoiceRefusalDraw if op.ext != 0 => return self.lab_refusal_draw(op),
            OpKind::ChoiceOpponentDiscard => return self.lab_opponent_discard(op),
            OpKind::ChoiceUnlessPay => return self.lab_unless_pay(op),
            OpKind::DamagePayment if op.ext != 0 => return self.lab_damage_payment(op),
            OpKind::MoveGroup if op.ext != 0 => return self.lab_move_group(op),
            OpKind::MoveMany if op.ext != 0 => return self.lab_move_many(op),
            OpKind::ZoneUnderToInk => return self.lab_under_to_ink(),
            OpKind::ZoneSourceUnder if op.ext != 0 => return self.lab_source_under(op),
            OpKind::ZonePutUnder if op.each_other => return self.lab_put_under_each(op),
            OpKind::ZoneUnderDeparted => return self.lab_under_departed(op),
            OpKind::Recover if op.ext != 0 => return self.lab_recover_choice(op),
            // linked_rules.py `linked_draw`: as many cards as the target's current stat, static
            // bonuses included (Scar - Finally King: "draw cards equal to the ¤ of chosen Ally
            // character of yours", where his own BE GRATEFUL gives that Ally +1 ¤).
            // "[A]. If you do, [B]": [B] follows only a draw that was completely performed (rule
            // 6.1.5.1: "If [A] can't be completely performed, the effect can't continue in
            // sequence"). To draw is to put the top card of the deck into the hand (1.12.1), so a deck
            // with fewer cards than the stat draws fewer, and STICK WITH ME doesn't go on to "choose
            // and discard 2 cards and banish that character". Drawing no card (a stat of 0, an empty
            // deck) didn't happen at all (6.1.1). Python `linked_draw` sets `success` the same way.
            OpKind::LinkedDraw if op.stat != 0 => {
                let mut complete = false;
                if slot != EMPTY && self.occupied[slot as usize] {
                    let n = match op.stat {
                        2 => self.willpower_of(slot),
                        3 => self.lore_of(slot),
                        _ => self.strength_of(slot),
                    };
                    let n = n.clamp(0, 255) as u8;
                    let before = self.dk_len(who);
                    self.draw_n(who, n);
                    complete = n > 0 && before - self.dk_len(who) == n as usize;
                }
                self.frame.success = complete as u8;
            }
            OpKind::Draw | OpKind::PlayerDraw | OpKind::LinkedDraw | OpKind::ChoiceDraw => {
                // A computed number of cards may be 0 (Scrooge McDuck - Ebenezer Scrooge: "draw a
                // card for each 1 lore lost this way").
                let n = if op.qty != 0 { amount } else { amount.max(1) };
                // Rule 6.1.1: drawing no card (a computed 0, or an empty deck) didn't happen. Drawing
                // fewer cards than the text says because the deck runs out is doing as much as
                // possible, a normal resolution (1.2.3, 6.7.2.3; Python `_run_program_steps`, `draw`).
                if op.kind == OpKind::Draw && (n == 0 || self.dk_len(who) == 0) {
                    self.frame.lim_unres = true;
                }
                let before = self.dk_len(who);
                self.draw_n(who, n);
                let complete = n > 0 && before - self.dk_len(who) == n as usize;
                // A "you may draw N. If you do, [B]" draw (`choice_draw`, The Queen - Devious
                // Disguise's EVIL SCHEME: "you may draw a card. If you do, each opponent gains 2
                // lore") reports whether it drew all N, so [B] follows only a complete draw (6.1.5.1,
                // 1.12.1): with an empty deck no opponent gains lore. Python `choice_draw` sets
                // `success` to "drew the full amount". A plain draw sets no outcome (no catalog
                // program gates a step on one), so a short "draw N" stays a normal resolution for a
                // once-per-turn limit (1.2.3, 6.1.13.2) as above.
                if matches!(op.kind, OpKind::ChoiceDraw | OpKind::LinkedDraw) {
                    self.frame.success = complete as u8;
                }
            }
            OpKind::DrawBoth => {
                self.draw_n(0, amount.max(1));
                self.draw_n(1, amount.max(1));
            }
            OpKind::ZoneDrawBottom => {
                self.draw_bottom(who);
            }
            OpKind::Lore | OpKind::ChoiceLore => {
                let n = self.lab_amount(op);
                if op.kind == OpKind::Lore && n <= 0 {
                    self.frame.lim_unres = true;
                }
                if op.side == 3 {
                    self.gain_lore(0, n);
                    self.gain_lore(1, n);
                } else {
                    self.gain_lore(who, n);
                }
            }
            OpKind::OpponentLosesLore => {
                let n = self.lab_amount(op);
                let before = self.players[0].lore + self.players[1].lore;
                if op.side == 3 {
                    self.gain_lore(0, -n);
                    self.gain_lore(1, -n);
                } else {
                    self.gain_lore(1 - self.frame.controller, -n);
                }
                // Python `lore_lost`: what was actually lost.
                self.frame.lost = (before - self.players[0].lore - self.players[1].lore).clamp(0, 255) as u8;
            }
            OpKind::GainDrops => return self.lab_gain_drops(op),
            OpKind::InkRampPlayers => {
                // ink_rules.py `ink_ramp_players`: the top `count` cards of each deck, the active
                // player first.
                for p in [self.active, 1 - self.active] {
                    self.ramp_deck(p, op.count, op.flags & (1 << 1) != 0);
                }
            }
            OpKind::InkExert => {
                let p = &mut self.players[self.frame.controller as usize];
                p.ink_exerted = p.ink_len;
            }
            OpKind::ReadyInk => {
                self.players[self.frame.controller as usize].ink_exerted = 0;
            }
            OpKind::RampTop => {
                // An empty deck: nothing goes into the inkwell (rule 6.1.1).
                if self.dk_len(self.frame.controller) == 0 {
                    self.frame.lim_unres = true;
                }
                self.ramp_deck(self.frame.controller, 1, op.flags & (1 << 1) != 0);
            }
            OpKind::LinkedSameNameBanish => self.lab_same_name_banish(op, slot),
            OpKind::Banish | OpKind::BanishSource => {
                // "Banish him" (Abu - Wise Sultan's RULER FOR A DAY, John Smith's Compass's
                // SPINNING ARROW) is the ability's own card while it is still in play (`live_src`):
                // a card put into its slot after it left is another card (7.1.6).
                let own = self.frame.source;
                let target = if op.kind != OpKind::BanishSource {
                    slot
                } else if self.live_src(own) {
                    own
                } else {
                    EMPTY
                };
                if target != EMPTY && self.occupied[target as usize] {
                    self.banish(target);
                }
            }
            OpKind::BanishAll | OpKind::BatchBanish => {
                let slots = if op.sel != 0 {
                    self.lab_targets(op.sel, self.frame.controller, self.frame.source)
                } else {
                    self.all_chars()
                };
                // batch_rules.py `remove_batch`: they leave play together (rule 7.4.3; its example
                // is Be Prepared, "banish all characters").
                self.banish_together(&slots, &[]);
            }
            // DiscardForDamage and DamagePayment have their own arms above (lab_reveal.rs).
            OpKind::Damage | OpKind::DamageAll | OpKind::BatchDamage | OpKind::DamagePayment => {
                // "This damage can't be reduced by Resist" is still dealt (damage_rules.py
                // `ignore_resist`), not put.
                let put = op.method == 1;
                let no_resist = op.flags & F_IGNORE_RESIST != 0;
                if matches!(op.kind, OpKind::DamageAll | OpKind::BatchDamage) || op.flags & (1 << 3) != 0 {
                    let slots = if op.sel != 0 {
                        self.lab_targets(op.sel, self.frame.controller, self.frame.source)
                    } else if op.kind == OpKind::DamageAll {
                        // damage_rules.py `ability_damage_rows`: damage_all hits each opposing
                        // character (s.players[1-owner].board), never the controller's own.
                        let opp = 1 - self.frame.controller;
                        self.all_chars().into_iter().filter(|&s| self.slots[s as usize].owner == opp).collect()
                    } else {
                        self.all_chars()
                    };
                    for s in slots {
                        self.lab_hurt_ex(s, amount, put, no_resist);
                    }
                } else if slot != EMPTY {
                    // resolution.py `_run_program_steps`: `damaged_amount` replaces the amount when
                    // the chosen character has damage as the effect resolves (Air Drop: "If that
                    // character has damage, deal 5 damage instead").
                    let amount = if op.damaged_amount > 0 && self.occupied[slot as usize] && self.slots[slot as usize].damage > 0 {
                        op.damaged_amount.clamp(0, u8::MAX as i16) as u8
                    } else {
                        amount
                    };
                    self.lab_hurt_ex(slot, amount, put, no_resist);
                }
            }
            OpKind::DamageBanishStatGroup => self.lab_stat_group_banish(op),
            // Dispatched by `lab_step` before a target is asked for: the chosen characters within
            // the ¤ total, banished together (lab_reveal.rs).
            OpKind::DamageBanishGroup => return self.lab_budget_banish(op),
            // lab.rs gives every `move_damage` instruction its `RevealSpec` (`ext`), so
            // `lab_move_damage` (`md_execute`) is the one path. The generic arm that took damage off
            // the chosen card without moving it is gone (D13 item 4).
            OpKind::MoveDamage => {
                assert!(op.ext != 0, "D13: a move_damage instruction without its RevealSpec");
                return self.lab_move_damage(op, slot);
            }
            OpKind::Heal if op.flags & (1 << 3) == 0 => return self.lab_heal(op, slot),
            // damage_rules.py `resume_damage` (`damage_move_each`): the chosen character is the
            // recipient; up to `amount` damage moves to it from each other character (Morgana
            // Macawber - Reformed Spellcaster).
            OpKind::DamageMoveEach => {
                if slot != EMPTY && self.occupied[slot as usize] {
                    let donors = self.lab_move_donors(slot);
                    // `resume_damage` -> `start_damage_batch`: it happened if the recipient took
                    // damage (not when a replacement took its place).
                    let taken = self.lab_move_counters(slot, &donors, amount);
                    self.frame.success = (taken > 0) as u8;
                } else {
                    self.frame.success = 0;
                }
            }
            // zone_rules.py `zone_move_all_damage`: `destination: last_target` with `origin:
            // all_other` moves all damage from every other character to the character chosen
            // earlier in the ability (Can't Hold It Back Anymore); otherwise all damage moves from
            // the chosen character to this one.
            OpKind::ZoneMoveAllDamage => {
                let src = self.frame.source;
                if op.ref_last {
                    if slot != EMPTY && self.occupied[slot as usize] {
                        let donors = self.lab_move_donors(slot);
                        self.lab_move_counters(slot, &donors, u8::MAX);
                    }
                } else if slot != EMPTY && slot != src && self.live_src(src) && self.occupied[slot as usize] {
                    // "To this one": the ability's own card while it is still in play (`live_src`,
                    // 7.1.6), never a card put into its slot after it left.
                    self.lab_move_counters(src, &[slot], u8::MAX);
                } else {
                    self.frame.success = 0;
                }
            }
            // damage_rules.py `damage_barrier`: "until the start of your next turn, the next time
            // they would be dealt damage they take no damage instead" (Rapunzel - Ready for
            // Adventure); several instances end together when one applies (6.5.8).
            OpKind::DamageBarrier => {
                if slot != EMPTY && self.occupied[slot as usize] {
                    let until = self.clock + if self.active == self.frame.controller { 2 } else { 1 };
                    self.slots[slot as usize].prevent = self.slots[slot as usize].prevent.max(until);
                } else {
                    self.frame.success = 0;
                }
            }
            OpKind::Heal => {
                if slot != EMPTY && self.occupied[slot as usize] {
                    let before = self.slots[slot as usize].damage;
                    let heal = if op.flags & (1 << 3) != 0 { before } else { amount.max(1).min(before) };
                    self.slots[slot as usize].damage = before - heal;
                    self.frame.removed = heal;
                    if heal > 0 {
                        self.note_removed(self.frame.controller, slot, heal);
                    }
                }
            }
            // linked_rules.py `linked_singers_ready`: when at least `minimum` characters sang this
            // song, each of them still in play readies and can't quest for the rest of the turn.
            // I2I: "If 2 or more characters sang this song, ready them. They can't quest for the
            // rest of this turn." Python readies each through `_ready`: a singer that can't ready
            // (STONE BY DAY with 3 or more cards in hand, once "Each player draws 2 cards" has
            // resolved) stays exerted, and `readied` is noted only for one that was exerted. "They
            // can't quest" is a sentence of its own (rule 6.1.2) and applies to every singer.
            OpKind::LinkedSingersReady => {
                let singers = self.trail.singers;
                if singers.count_ones() >= op.count.max(1) as u32 {
                    for s in 0..MAX_SLOTS {
                        if singers & (1u64 << s) != 0 && self.occupied[s] {
                            let readied = self.slots[s].exerted != 0 && !self.effect_ready_blocked(s as u8);
                            if readied {
                                self.slots[s].exerted = 0;
                            }
                            self.slots[s].cant_quest = 1;
                            if readied {
                                self.note(EV_READIED, self.slots[s].owner, s as u8);
                            }
                        }
                    }
                }
            }
            OpKind::Ready => {
                // Readying turns an exerted card upright (rule 5.1.1.1), so a card that is already
                // ready isn't readied, and neither is one that "can't ready" (engine.py `_ready` /
                // `can_ready`: Brooklyn - Second in Command's STONE BY DAY stops readying by any
                // means). Either way the step didn't happen (rule 6.1.1); Python's `success` is "was
                // exerted and is now ready".
                let here = slot != EMPTY && self.occupied[slot as usize];
                let blocked = here && self.effect_ready_blocked(slot);
                let performed = here && !blocked && self.slots[slot as usize].exerted != 0;
                if !performed {
                    self.frame.lim_unres = true;
                }
                self.frame.success = performed as u8;
                if here {
                    if performed {
                        self.slots[slot as usize].exerted = 0;
                    }
                    // "[A]. If you do, they can't quest …" (`restriction_conditional`): [B] follows
                    // only a ready that happened (rule 6.1.5.1: "If [A] can't be completely
                    // performed, the effect can't continue in sequence"). Goofy - Marley's Clumsy
                    // Spirit choosing a ready character, or Abby Park - Over the Top while she is
                    // ready, restricts nothing. Without the flag the restriction applies either way.
                    if performed || op.flags & F_RESTRICT_IF_DONE == 0 {
                        if op.flags & (1 << 6) != 0 {
                            self.slots[slot as usize].cant_quest = 1;
                        }
                        if op.flags & (1 << 7) != 0 {
                            self.slots[slot as usize].cant_challenge = 1;
                        }
                    }
                    if performed {
                        self.note(EV_READIED, self.slots[slot as usize].owner, slot);
                    }
                }
            }
            OpKind::Exert | OpKind::BatchExert => {
                let slots = if op.kind == OpKind::BatchExert && op.sel != 0 {
                    self.lab_targets(op.sel, self.frame.controller, self.frame.source)
                } else if slot != EMPTY {
                    vec![slot]
                } else {
                    Vec::new()
                };
                let mut exerted = false;
                for s in slots {
                    if self.occupied[s as usize] && self.slots[s as usize].exerted == 0 {
                        self.slots[s as usize].exerted = 1;
                        self.note(EV_EXERTED, self.slots[s as usize].owner, s);
                        exerted = true;
                    }
                }
                // Exerting turns a card sideways (rule 5.1.1.2), so a card that is already exerted,
                // or one no longer in play, isn't exerted: the step didn't happen (6.1.1). In "[A] to
                // [B]" (Stitch - Rock Star's ADORING FANS: "you may exert them to draw a card") [A]
                // then can't be completely performed and [B] doesn't follow (6.1.5.1): a Bodyguard
                // character that entered play exerted, or the one a second Rock Star's ADORING FANS
                // already exerted, draws nothing. Python `_run_program_steps` sets `success` to "was
                // ready and is now exerted"; the matching ready case is docs/RULES-DECISIONS.md
                // section 4. "Exert all …" (`batch_exert`) reports no outcome, as in Python.
                if op.kind == OpKind::Exert {
                    self.frame.success = exerted as u8;
                }
            }
            OpKind::ReturnHand => {
                if slot != EMPTY && self.occupied[slot as usize] {
                    self.bounce(slot);
                }
            }
            OpKind::ZoneSourceReturn => self.lab_source_return(),
            // zone_rules.py `zone_mass_move` to the inkwell (Spooky Sight): every match, unchosen.
            OpKind::ZoneMassMove if op.dest == 2 => {
                let slots = self.lab_targets(op.sel, self.frame.controller, self.frame.source);
                self.ink_batch(&slots, op.flags & (1 << 1) != 0);
            }
            OpKind::ToInk | OpKind::ZoneMassMove => {
                if op.dest == 1 {
                    self.lab_bottom_slot(slot);
                } else if slot != EMPTY {
                    self.ink_batch(&[slot], op.flags & (1 << 1) != 0);
                }
            }
            OpKind::BottomDeck => return self.lab_bottom_deck(slot),
            OpKind::ZoneHandBottom => return self.lab_hand_bottom(op),
            OpKind::DiscardPayment => return self.lab_discard_payment(op),
            OpKind::Discard | OpKind::DiscardPlayer => {
                // A computed number of cards may be 0 (Goofy - Ghost of Jacob Marley: "each
                // opponent chooses and discards a card for each card that was under him"; Python
                // `quantity` gives 0 and the discard asks for no card). Only a missing amount means 1.
                let n = if op.qty != 0 { amount } else { amount.max(1) };
                return self.discard_n(who, n);
            }
            OpKind::DiscardOwnHand => self.discard_hand(self.frame.controller),
            // Discards at random, never chosen: zone_rules.py `zone_random_discard` (the
            // controller, `count` cards) and linked_rules.py `linked_random_discard` (`amount`
            // cards each, the active player first when `side` is both).
            OpKind::ZoneRandomDiscard => {
                let want = op.count.max(1);
                let got = self.random_discard(self.frame.controller, want, false).0;
                self.frame.success = (got >= want) as u8;
            }
            OpKind::LinkedRandomDiscard => {
                let amount = self.lab_amount(op).max(0) as u8;
                let players = if op.side == 3 { [self.active, 1 - self.active] } else { [self.frame.controller, EMPTY] };
                let mut actions = 0u8;
                for p in players {
                    if p != EMPTY {
                        actions = actions.saturating_add(self.random_discard(p, amount, true).1);
                    }
                }
                self.frame.disc_actions = actions;
            }
            OpKind::ZoneMill | OpKind::ZoneMillType => return self.lab_mill(op),
            // Ported from reveal_rules.py / resolution.py (`look`); see lab_reveal.rs.
            OpKind::Look | OpKind::RevealTop | OpKind::RevealLook | OpKind::RevealMany | OpKind::RevealBoth
            | OpKind::RevealHand | OpKind::RevealSearch | OpKind::RevealName | OpKind::RevealNamePair
            | OpKind::RevealPartition | OpKind::RevealInkwell => return self.lab_reveal(op),
            OpKind::RecoverEvent => self.lab_recover_event(op),
            OpKind::Recover | OpKind::ZoneCard => self.lab_recover(op),
            OpKind::ZoneShuffleDiscards => self.lab_shuffle_discards(op, who),
            OpKind::ShuffleDeck => {
                self.rng.shuffle(&mut {
                    let p = &mut self.players[who as usize];
                    let n = p.deck_len as usize;
                    &mut p.deck[..n]
                });
                // Nobody knows any position in a shuffled deck (knowledge.rs).
                self.know_shuffle(who);
            }
            OpKind::UnderTop | OpKind::ZonePutUnder | OpKind::ZoneSourceUnder => {
                self.lab_under(slot);
                // zone_rules.py: `reward_operations` run only when the placement happened.
                if op.kind == OpKind::ZonePutUnder && op.nchild > 0 && self.frame.success != 0 {
                    return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
                }
            }
            OpKind::TakeUnder | OpKind::ZoneTakeUnder | OpKind::ZoneUnderRandom => {
                self.lab_take_under(slot, op);
            }
            OpKind::PlayrulePermission => self.lab_play_permission(op),
            OpKind::PlayFree | OpKind::PlayruleInstruction | OpKind::PlayruleTop | OpKind::SpawnTrigger => {
                self.lab_play_free(op);
            }
            OpKind::Apply => {
                self.lab_apply(op, slot);
                if op.kind == OpKind::Apply && op.ext != 0 {
                    self.lab_grant(op, slot);
                }
            }
            // applied_rules.py `start_applied` for `next_entry_modifier`: a row for the next
            // character played this turn, not an effect on a card in play.
            OpKind::NextEntryModifier => self.lab_next_entry(op),
            OpKind::SourceBoundApply => self.lab_source_bound(op, slot),
            OpKind::NextReadyCap => self.lab_ready_cap(op),
            OpKind::PaymentModifier | OpKind::NamedPaymentModifier => {
                self.lab_discount(op);
            }
            // movement_rules.py `start_movement`: "draw cards equal to that location's ◊", the
            // location this ability's move chose (`moved_location`: Touch the Sky), else the one its
            // event named (Carl Fredricksen - On the Move, ADVENTURE AWAITS: where he quested),
            // wherever he is now and whether or not he is still in play (6.1.11, 7.7). A location
            // that has left play counts its last known ◊ (6.7.7; `location_lore`).
            OpKind::MoveDrawLocation => {
                let loc = self.frame.moved_loc;
                let seq = self.frame.moved_loc_seq;
                let ev = self.frame.ev;
                let lore = if loc != EMPTY {
                    if self.is_location(loc) && self.slots[loc as usize].seq == seq {
                        Some(self.lore_of(loc))
                    } else {
                        // The moved-to location has left play: its last known ◊ (6.7.7), which
                        // `note_departed` kept for its place with its `seq`. It used to draw nothing
                        // (D13 item 9). A location that entered that place since is another card
                        // (7.1.6; `moved_loc_seq`), never read as the moved-to one. Touch the Sky's
                        // draw follows its move at once, so nothing can remove the location in
                        // between today; a place whose last departure isn't that location stops
                        // here rather than drawing a wrong number.
                        let gone = self.trail.gone[loc as usize];
                        assert!(
                            seq != u16::MAX
                                && gone != u16::MAX
                                && self.db.cards[gone as usize].ctype == CType::Location
                                && self.trail.snap[loc as usize].seq == seq,
                            "D13: the moved-to location of a move_draw_location has no last-known ◊"
                        );
                        Some(self.trail.snap[loc as usize].lore as i16)
                    }
                } else if ev.loc != EMPTY {
                    if self.is_location(ev.loc) && self.slots[ev.loc as usize].seq == ev.loc_seq {
                        Some(self.lore_of(ev.loc))
                    } else {
                        Some(ev.loc_lore as i16)
                    }
                } else {
                    // No event location (Python `source_location`): where the source is.
                    let s = self.frame.source;
                    // A source that left play is at no location; a card put into its slot is
                    // another card (7.1.6, `live_src`; Python `source_location` finds no source).
                    let at = if self.live_src(s) { self.slots[s as usize].at } else { EMPTY };
                    (at != EMPTY && self.is_location(at)).then(|| self.lore_of(at))
                };
                if let Some(n) = lore {
                    self.draw_n(self.frame.controller, n.clamp(0, u8::MAX as i16) as u8);
                }
            }
            OpKind::MoveFree | OpKind::MoveGroup | OpKind::MoveMany | OpKind::MoveFromHere => {
                if slot != EMPTY && self.frame.bound != EMPTY && self.occupied[slot as usize] {
                    if self.slots[slot as usize].at == self.frame.bound {
                        // Rule 4.7.2: a character moved to the location it is already at doesn't
                        // move, so nothing "moves here" and an "If you do" doesn't follow (as for
                        // the chosen move, MV_LOC in lab_reveal.rs).
                        self.frame.success = 0;
                    } else {
                        self.slots[slot as usize].at = self.frame.bound;
                        self.note(EV_MOVED, self.slots[slot as usize].owner, slot);
                    }
                }
            }
            OpKind::RuleChallengesForbidden => {
                // applied_rules.py: a timed row `global_restriction: challenge` for every
                // character until the start of its controller's next turn (Pocahontas -
                // Peacekeeper: "characters can't challenge until the start of your next turn").
                // It used to stop only the source.
                let owner = self.frame.controller;
                let next_owner = self.clock + if self.active == owner { 2 } else { 1 };
                self.add_referee_effect(None, RESTRICT_CHALLENGE, 0, 0, 0, 0, true, 0, next_owner, UNTIL_START, None);
            }
            OpKind::RulePlayForbidden => self.lab_play_forbid(op),
            OpKind::RefillHand => return self.lab_refill(op),
            OpKind::LinkedShuffle | OpKind::LinkedShuffleTarget => {
                // Python: the target (and the cards under it) goes into its owner's deck, which is
                // shuffled; "this card" needs its source still in play (Genie - Supportive Friend).
                let src = self.frame.source;
                // "Shuffle this card": the ability's own card while it is still in play
                // (`live_src`): a card put into its slot after it left is another card (7.1.6),
                // so [A] can't be done and [B] doesn't follow (6.1.5.1, Example B).
                if op.kind == OpKind::LinkedShuffle && !self.live_src(src) {
                    self.frame.success = 0;
                } else if slot != EMPTY && self.occupied[slot as usize] {
                    let owner = self.slots[slot as usize].owner;
                    // Knowledge (knowledge.rs, `know_stack_out`): faceup cards were public; a
                    // facedown one only whoever knew it follows; the shuffle loses every place.
                    let cards = self.know_stack_out(slot, Out::unseen(KNOW_DECK), true);
                    self.leave_play(slot);
                    for (c, _, kn) in cards {
                        self.put_bottom(owner, c, kn);
                    }
                    self.shuffle_deck(owner);
                }
            }
            OpKind::LinkedBanishDraw => {
                // Python: banish the chosen character; if it reached the discard, draw (more if it
                // had a card under it).
                if slot != EMPTY && self.occupied[slot as usize] {
                    let spec = self.db.lab.reveals.get(op.ext as usize).copied().unwrap_or_default();
                    let n = if self.slots[slot as usize].under_len > 0 && op.ext != 0 {
                        spec.lb_under
                    } else {
                        self.lab_amount(op)
                    };
                    let owner = self.slots[slot as usize].owner;
                    let before = self.players[owner as usize].discard_len;
                    self.banish(slot);
                    let reached = self.players[owner as usize].discard_len > before;
                    self.frame.success = reached as u8;
                    if reached {
                        self.draw_n(self.frame.controller, n.max(0) as u8);
                    }
                } else {
                    self.frame.success = 0;
                }
            }
            OpKind::LinkedEventCard => {
                // Python `linked_event_card`: the other character of the triggering challenge,
                // removed to the discard (a banish).
                let other = self.challenge_other(self.frame.source);
                if other != EMPTY && self.occupied[other as usize] {
                    self.banish(other);
                    self.frame.success = 1;
                } else {
                    self.frame.success = 0;
                }
            }
            // linked_rules.py `linked_apply_if`: the op's own changes, keywords and permissions go
            // to the character chosen earlier in the ability (`context['target']`) when it meets
            // the op's tests (One Last Hope: "If a Hero character is chosen, they may also
            // challenge ready characters this turn"; card text over rule 4.6.4.2, rule 1.2.1).
            OpKind::LinkedApplyIf => self.lab_linked_apply_if(op),
            OpKind::ChoiceRefusalDraw | OpKind::ChoiceOptionalPlayer | OpKind::LinkedFamily => {
                if op.nchild > 0 {
                    return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
                }
            }
            OpKind::LinkedPlayer => {
                // linked_rules.py `linked_player`: "its player" is `context['target_owner']`, the
                // player of the last chosen target even once it has left play; they draw, or
                // (task ramp, `dest` 2) put their top card into their inkwell. No target yet, or
                // no card to ramp, fails the step.
                let player = self.frame.target_owner;
                if player == EMPTY {
                    self.frame.success = 0;
                } else if op.dest == 2 {
                    // Facedown from the top of the deck (7.5.6): only a player who knew that card
                    // follows it into the inkwell.
                    match self.pop_deck(player, Out::unseen(KNOW_INK)) {
                        Some((card, kn)) => self.rv_to_ink(player, card, op.flags & (1 << 1) != 0, kn),
                        None => self.frame.success = 0,
                    }
                } else {
                    self.draw_n(player, amount);
                }
            }
            OpKind::EffectBlock | OpKind::If | OpKind::Optional | OpKind::Pay | OpKind::Branch | OpKind::ChoiceMode
            | OpKind::Group | OpKind::ChooseGroup | OpKind::PlayerChoose | OpKind::SelfOp => {}
            // Dispatched by `lab_step` before a target is asked for.
            OpKind::DamageChooseGroup => return self.lab_damage_group(op),
            OpKind::LinkedHealSpread => return self.lab_heal_spread(op),
            OpKind::ZoneConditionalReturn => return self.lab_conditional_return(op),
            OpKind::ZoneSourceMove | OpKind::ZonePermanentChoice | OpKind::ZoneTransform => {
                if op.dest == 1 {
                    self.lab_bottom_slot(slot);
                } else if op.dest == 2 || op.zone == 3 {
                    if slot != EMPTY {
                        // Leaving play for the inkwell, announced (batch_rules.py `remove_batch`).
                        self.ink_batch(&[slot], true);
                    }
                } else if slot != EMPTY {
                    self.bounce(slot);
                }
            }
        }
        Flow::Cont
    }

    /// ink_rules.py `_put_inkwell` from the deck: the top `n` cards (fewer when the deck runs
    /// out) go into the player's inkwell together, then one "inkwell_entered" event each.
    /// Returns how many went.
    fn ramp_deck(&mut self, player: u8, n: u8, exerted: bool) -> u8 {
        // The top cards go into the inkwell together: only the top card before the move is one a
        // player may have seen faceup (knowledge.rs, `know_together`).
        let moved = self.know_together(player, |g| {
            let mut moved = 0u8;
            for _ in 0..n {
                // Facedown, unrevealed (4.2.3.2, 7.5.6): only a player who knew the top card follows it.
                let Some((card, kn)) = g.pop_deck(player, Out::unseen(KNOW_INK)) else { break };
                g.push_ink(player, card, exerted, kn);
                moved += 1;
            }
            moved
        });
        for _ in 0..moved {
            self.note(EV_INKWELL, player, EMPTY);
        }
        moved
    }

    /// batch_rules.py `remove_batch` into the inkwell (`to_ink`, `zone_mass_move`): the
    /// characters leave play together (each announced, its "leaves play" abilities triggered,
    /// before any moves), each with the cards under it into its player's inkwell; then the
    /// "inkwell_entered" events, character by character.
    fn ink_batch(&mut self, slots: &[u8], exerted: bool) {
        let slots: Vec<u8> = slots.iter().copied().filter(|s| *s != EMPTY && self.occupied[*s as usize]).collect();
        for &s in &slots {
            self.announce_leave(s);
        }
        let mut entered: Vec<(u8, u8)> = Vec::new();
        for &s in &slots {
            if !self.occupied[s as usize] {
                continue;
            }
            let owner = self.slots[s as usize].owner;
            let before = self.players[owner as usize].ink_len;
            self.to_inkwell(s, exerted);
            entered.push((owner, self.players[owner as usize].ink_len.saturating_sub(before)));
        }
        for (owner, n) in entered {
            for _ in 0..n {
                self.note(EV_INKWELL, owner, EMPTY);
            }
        }
    }

    fn add_drops(&mut self, player: u8, n: u8) {
        self.players[player as usize].ink_drops = self.players[player as usize].ink_drops.saturating_add(n);
        for _ in 0..n {
            self.note(26, player, EMPTY);
        }
    }

    fn lab_hurt(&mut self, slot: u8, amount: u8, put: bool) {
        self.lab_hurt_ex(slot, amount, put, false);
    }

    /// damage_rules.py `ability_damage_rows` and `_continue_damage_batch` for one card. Damage put
    /// on it (`put`, 1.9.2.2) isn't dealt: Resist doesn't reduce it (8.8.3) and there is no
    /// "damage_dealt" event (damage_rules.py emits it for the method "deal" alone). Dealt damage
    /// (1.9.2.1) is reduced by Resist unless the effect says it can't be (`no_resist`: Piercing
    /// Attack, Don Karnage - Debonair Pirate); a card that can't be dealt damage is dealt none, and
    /// then nothing is announced. Then the replacements (`replace_damage`); a replaced event
    /// announces nothing (6.5.4). Otherwise the counters are placed, then "damage_dealt" for dealt
    /// damage (the effect deals its damage even when Resist takes it to 0: 1.9.5, the Merida -
    /// Formidable Archer example), its amount the total after Resist (rules 1.9.4.3, 8.8.1), then
    /// "damage" for the counters taken.
    fn lab_hurt_ex(&mut self, slot: u8, amount: u8, put: bool, no_resist: bool) {
        if !self.occupied[slot as usize] || amount == 0 {
            return;
        }
        let (dealt, total) = self.lab_damage_calc(slot, amount, put, no_resist);
        self.lab_deal_calculated(slot, dealt, total, put);
    }

    /// The damage an effect deals `slot` as it is calculated (rules 1.9.4.1-1.9.4.3, 6.7.2.2):
    /// (dealt before modifiers, total after them: what it would take). Put damage isn't dealt
    /// (1.9.2.2); a card that can't be dealt damage is dealt none; Resist reduces dealt damage
    /// unless the effect says it can't be (`no_resist`).
    fn lab_damage_calc(&self, slot: u8, amount: u8, put: bool, no_resist: bool) -> (u8, u8) {
        if put {
            (0, amount)
        } else if self.lab_forbids(slot, LAB_NO_DAMAGE) {
            (0, 0)
        } else if no_resist {
            (amount, amount)
        } else {
            (amount, amount.saturating_sub(self.resist_of(slot).max(0) as u8))
        }
    }

    /// Deals damage already calculated (`lab_damage_calc`): the replacements, the counters and the
    /// events, as `lab_hurt_ex` describes. An effect that calculated its damage before performing
    /// its other instructions (rules 6.7.2.2, 6.7.2.3) deals it here without applying Resist again
    /// (Python's `prepared` damage row).
    fn lab_deal_calculated(&mut self, slot: u8, dealt: u8, total: u8, put: bool) {
        if !self.occupied[slot as usize] || (dealt == 0 && total == 0) {
            return;
        }
        let Some(taken) = self.replace_damage(slot, total, dealt) else { return };
        if taken > 0 {
            self.slots[slot as usize].damage = self.slots[slot as usize].damage.saturating_add(taken);
            self.note_hurt_by(slot);
        }
        if put {
            self.note_vanish(slot);
        }
        if dealt > 0 {
            self.note_dealt(slot, total);
        }
        if taken > 0 {
            self.note_damaged(slot);
        }
    }

    /// Rule 1.8.1.4, second clause: "A character or location banished as a result of … taking
    /// damage from a character's ability since the last game state check is considered banished by
    /// that character." `slot` just took damage (1.9.3: "whenever damage is placed on it, by any
    /// means": dealt, put or moved) from the resolving ability: when that ability is a character's
    /// and the character is in play, the card remembers it (`Perm::hurt_by`) until the next game
    /// state check reads it (`game_state_check`). An action's, an item's or a location's ability
    /// credits no character. A cost is paid before the ability's frame begins (`frame.active`), and
    /// an "enters play with damage" static puts its counters on before the card is in play
    /// (`apply_entry`): neither credits anyone, whether they should being an open question (D13
    /// residuals review). damage_rules.py `_continue_damage_batch` keeps the same record
    /// (`State.damage_credit`).
    pub(crate) fn note_hurt_by(&mut self, slot: u8) {
        let src = self.frame.source;
        if !self.frame.active || !self.live_src(src) || !self.is_character(src) {
            return;
        }
        self.credit_hurt(slot, src);
    }

    /// `slot` took damage from the ability of the character in `by` (rule 1.8.1.4, second clause):
    /// the card remembers that character and which card it is (`Perm::seq`) until the next game
    /// state check (`Perm::hurt_by`). Nothing is credited to a card that isn't a character in play.
    pub(crate) fn credit_hurt(&mut self, slot: u8, by: u8) {
        if slot == EMPTY || by == EMPTY || !self.occupied[slot as usize] || !self.is_character(by) {
            return;
        }
        let seq = self.slots[by as usize].seq;
        let p = &mut self.slots[slot as usize];
        p.hurt_by = by;
        p.hurt_by_seq = seq;
    }

    /// Python's "damage_dealt" for damage an ability deals (damage_rules.py `ability_damage_rows`):
    /// the event's player is the damaged card's owner; the damage came from the ability's player
    /// (`damage_source_owner`) and its card's type (`damage_source_type`, "Action" for an action).
    /// `amount` is the damage dealt, after Resist (`EvDetail::amount`).
    fn note_dealt(&mut self, slot: u8, amount: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        let detail = EvDetail {
            src_type: self.frame_source_type(),
            src_owner: self.frame.controller,
            dmg_origin: DMG_ABILITY,
            amount,
            ..NO_DETAIL
        };
        self.note_with(EV_DAMAGE, self.slots[slot as usize].owner, slot, detail);
    }

    /// Python's "damage_dealt" for challenge damage (engine.py `_challenge_damage`'s rows, emitted
    /// by damage_rules.py `_continue_damage_batch`): `by`, the other combatant, dealt it (`by_uid`;
    /// origin "challenge", source type Character, `damage_source_owner` its player), `amount` after
    /// Resist (`EvDetail::amount`). Wasabi - Called into Battle and Mulan - Elite Archer listen to
    /// it ("whenever this character deals damage to another character in a challenge").
    fn note_challenge_dealt(&mut self, slot: u8, by: u8, amount: u8) {
        if !self.occupied[slot as usize] || by == EMPTY || !self.occupied[by as usize] {
            return;
        }
        let detail = EvDetail {
            src_type: TYPE_CHAR,
            src_owner: self.slots[by as usize].owner,
            dmg_origin: DMG_CHALLENGE,
            by_slot: by,
            amount,
            ..NO_DETAIL
        };
        self.note_with(EV_DAMAGE, self.slots[slot as usize].owner, slot, detail);
    }

    /// The characters that give damage to `recipient` in a move from "each other character", in
    /// Python's board order (seat 0, then seat 1): those with damage on them.
    fn lab_move_donors(&self, recipient: u8) -> Vec<u8> {
        let mut out = Vec::new();
        for seat in 0..2u8 {
            for s in self.all_chars() {
                if s != recipient && self.slots[s as usize].owner == seat && self.slots[s as usize].damage > 0 {
                    out.push(s);
                }
            }
        }
        out
    }

    /// Moves damage counters to `recipient`, at most `cap` from each donor (1.9.2.4): every
    /// removal first, then the recipient takes the total (damage_rules.py `resume_damage`,
    /// zone_rules.py `_zone_move_damage`). Moved damage isn't dealt: no Resist, no "damage_dealt".
    /// The recipient takes the moved damage unless a replacement (Lilo - Bundled Up: "the first
    /// time this character would take damage", 1.9.3) takes its place; the removals stand.
    /// Returns what the recipient took.
    fn lab_move_counters(&mut self, recipient: u8, donors: &[u8], cap: u8) -> u8 {
        let mut total = 0u8;
        let mut gave = Vec::new();
        for &d in donors {
            let n = self.slots[d as usize].damage.min(cap);
            if n > 0 {
                self.slots[d as usize].damage -= n;
                total = total.saturating_add(n);
                gave.push((d, n));
            }
        }
        // Each donor's removal is its own "healed" event with its own amount (damage_rules.py
        // `resume_damage`, zone_rules.py `_zone_move_damage`).
        for (d, n) in gave {
            self.note_removed(self.frame.controller, d, n);
        }
        let mut taken = 0u8;
        if total > 0 && self.occupied[recipient as usize] {
            taken = self.replace_damage(recipient, total, 0).unwrap_or(0);
        }
        if taken > 0 {
            self.slots[recipient as usize].damage = self.slots[recipient as usize].damage.saturating_add(taken);
            self.note_hurt_by(recipient);
            self.note_vanish(recipient);
            self.note_damaged(recipient);
        }
        self.frame.removed = total;
        self.frame.success = (total > 0) as u8;
        taken
    }

    /// damage_rules.py `challenge_base_damage`: the stat (STAT_*) a character deals challenge
    /// damage with when a `challenge_damage_stat` rule of its player applies to it (Dale - Ready
    /// for His Shot: "your characters deal damage with their ⛉"), else `None`.
    fn lab_challenge_stat(&self, slot: u8) -> Option<i16> {
        if !self.occupied[slot as usize] || !self.is_character(slot) {
            return None;
        }
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 16 || !self.scope_ok(st, s as u8, slot) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                return Some(st.amount);
            }
        }
        None
    }

    /// damage_rules.py `damage_replacement_options` and `_apply_damage_replacement` for a
    /// `first_damage_prevention` rule (Lilo - Bundled Up: "During each opponent's turn, the first
    /// time this character would take damage, she takes no damage instead."): `slot` is about to
    /// take damage; if the rule still applies this turn, its use is counted and the damage is
    /// replaced by none (rules 1.9.5, 6.5.3).
    fn first_damage_prevented(&mut self, slot: u8) -> bool {
        match self.first_damage_rule(slot) {
            Some((si, limit)) => self.limit_ok(slot, 0x8000 | si, limit),
            None => false,
        }
    }

    /// The `first_damage_prevention` rule (static index, uses a turn) that can replace damage
    /// `slot` would take now, without using it.
    fn first_damage_rule(&self, slot: u8) -> Option<(u16, u8)> {
        if !self.occupied[slot as usize] {
            return None;
        }
        let lix = self.lab_ix(self.slots[slot as usize].card)?;
        let lab_card = self.db.lab.cards[lix];
        let owner = self.slots[slot as usize].owner;
        for k in 0..lab_card.n_statics {
            let si = lab_card.statics + k as u16;
            let st = self.db.lab.statics[si as usize];
            if st.kind != 17
                || st.during == 2 && self.active == owner
                || st.during == 1 && (self.active != owner || !self.your_turn_effects_apply())
            {
                continue;
            }
            if st.cond != 0 && !self.lab_pred(st.cond, owner, slot) {
                continue;
            }
            // Counted per turn as Python's `prevent_damage:…:{turn}` key; kept apart from
            // triggered abilities' limits by the high bit.
            let limit = st.amount.max(1) as u8;
            if self.limit_left(slot, 0x8000 | si, limit) {
                return Some((si, limit));
            }
        }
        None
    }

    /// Rule 6.5.7 (damage_rules.py `damage_replacement_options` offering both): `slot`'s player
    /// chooses which replacement applies to the damage event it was just dealt. The choice is
    /// asked as soon as the operation (or challenge damage step) that dealt the damage is done,
    /// before the next one runs (`ask_replacement`): one operation damages a card at most once,
    /// and its other cards' damage doesn't depend on the choice (damage_rules.py
    /// `start_damage_batch` asks row by row before placing the batch).
    fn owe_replacement(&mut self, slot: u8) {
        self.trail.repl_owed |= 1u64 << slot;
    }

    /// Asks for an owed replacement choice (`owe_replacement`): `Pending::Replacement`, the active
    /// player's cards first, each player's in the order they entered play (damage_rules.py
    /// `start_damage_batch` order).
    ///
    /// The choice belongs to the event (6.5.7.2), which met both replacements, so it used up both
    /// whichever is chosen (`resolve_replacement`; KNOWN-ISSUES B01, RULES-DECISIONS §18). If one
    /// of the two is gone by the time the choice would be asked while the card is still in play,
    /// only the other is left to choose, and the event was its occasion too (6.5.1, 1.2.1): it is
    /// used up as the answer would have used it (D17). This used to drop the choice and keep the
    /// remaining replacement for the card's next damage event. A card that left play has no choice
    /// left: `vacate` drops it, and its replacements ended with it (7.1.6). No Core sequence gets
    /// here: one operation damages a card at most once, and nothing between the event and the ask
    /// ends a damage barrier or uses up Lilo - Bundled Up's EXTRA LAYERS.
    fn ask_replacement(&mut self) -> bool {
        if self.trail.repl_owed == 0 {
            return false;
        }
        let mut owed: Vec<u8> = (0..MAX_SLOTS as u8).filter(|s| self.trail.repl_owed & (1u64 << s) != 0).collect();
        owed.sort_by_key(|&s| {
            let p = self.slots[s as usize];
            (!self.occupied[s as usize] || p.owner != self.active, p.seq)
        });
        for slot in owed {
            if self.occupied[slot as usize] && self.slots[slot as usize].prevent != 0 && self.first_damage_rule(slot).is_some() {
                self.pending = Pending::Replacement { slot };
                return true;
            }
            // Nothing left to choose between: the one remaining (if any) is used up, and the
            // owed choice is done (`resolve_replacement` does both; either answer leaves the same
            // state).
            self.resolve_replacement(slot, 0);
        }
        false
    }

    /// The answer to `Pending::Replacement` (rule 6.5.7.2: "if any other replacement effects can
    /// apply, choose one"): `Choose(0)` applies Lilo - Bundled Up's prevention, `Choose(1)` the
    /// damage barrier; the card takes no damage from this event either way. Both are used up
    /// whichever is chosen (KNOWN-ISSUES B01, decided by the text): each names one occasion
    /// (1.2.1), "the first time this character would take damage" in each opponent's turn and "the
    /// next time they would be dealt damage", and this event is that occasion for both. A
    /// replacement waits for its stated condition (6.5.1), which occurred; the official Winterspell
    /// Q&A on Lilo - Bundled Up: "It doesn't apply to damage she would take after that." 6.5.7.3
    /// asks only whether the other applies to the modified event, which deals no damage. So her
    /// prevention's use this turn is counted and the barrier ends (6.5.8 ends its other instances),
    /// as damage_rules.py `_apply_damage_replacement` spends every option the event offered.
    fn resolve_replacement(&mut self, slot: u8, _choice: u16) {
        self.trail.repl_owed &= !(1u64 << slot);
        if !self.occupied[slot as usize] {
            return;
        }
        self.first_damage_prevented(slot);
        self.slots[slot as usize].prevent = 0;
    }

    fn lab_bottom_slot(&mut self, slot: u8) {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return;
        }
        // Leaving play for the deck triggers "leaves play" abilities too (7.4.3; resolution.py
        // `bottom_deck` goes through `_remove`), after the card is remembered (6.7.7,
        // `announce_leave`), and characters at a location that leaves stay in play at no location
        // (5.6.6, `vacate`).
        self.announce_leave(slot);
        let owner = self.slots[slot as usize].owner;
        // Faceup cards are followed by both (7.2.3); a facedown one only by whoever knew it (8.4.2),
        // its owner at its place (knowledge.rs, `know_stack_out`).
        let cards = self.know_stack_out(slot, Out::unseen(KNOW_DECK), true);
        self.vacate(slot);
        for (card, _, kn) in cards {
            self.put_bottom(owner, card, kn);
        }
    }

    fn lab_mill(&mut self, op: LabOp) -> Flow {
        let who = self.frame.controller;
        let n = if op.kind == OpKind::ZoneMillType { 1 } else { op.count.max(op.amount.max(0) as u8).max(1) };
        let mut last_type = 0u8;
        let mut items = 0u8;
        let mut milled = Vec::with_capacity(n as usize);
        for _ in 0..n {
            // Into the discard, a public zone.
            if let Some((card, _)) = self.pop_deck(who, Out::PUBLIC) {
                last_type = self.card_type_bit(card);
                items += (last_type == TYPE_ITEM) as u8;
                milled.push(card);
            }
        }
        // zone_rules.py `zone_mill`: the milled cards enter the discard as one batch from the deck
        // (announced, but not "discarded").
        self.discard_batch(who, &milled, ORIGIN_DECK);
        // zone_rules.py `zone_mill`: `milled_item_count` for "for each item card put into your
        // discard this way" (Quackerjack - Loony Toymaker).
        self.frame.milled_items = items;
        if op.kind == OpKind::ZoneMillType {
            // Jack-Jack Parr - Incredible Potential, WEIRD THINGS ARE HAPPENING: "you may put the
            // top card of your deck into your discard. If its card type is: …". With an empty deck
            // no card is put into the discard (the player does as much as possible, rule 1.2.3, and
            // that is nothing), so there is no "its card type" and no branch applies; the step
            // didn't happen (6.1.1). It used to read the unset type 0 as an action and give him
            // +2 ◊. Python `zone_mill_type` sets `success` False and runs no branch.
            if milled.is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.success = 1;
            let (at, n) = match last_type {
                TYPE_CHAR => (op.b_char, op.n_char as u16),
                TYPE_ITEM => (op.b_item, op.n_item as u16),
                TYPE_LOC => (op.b_loc, op.n_loc as u16),
                TYPE_ACTION => (op.b_act, op.n_act as u16),
                _ => (0, 0),
            };
            if n > 0 {
                return self.enter_ops(at, n, self.frame.ip.saturating_add(1));
            }
        }
        Flow::Cont
    }

    /// linked_rules.py `linked_same_name_banish`: every card in play of the listed types that
    /// shares a printed name with the chosen one (`shares_name`) is banished, the chosen one too
    /// unless `exclude_target` (One and Only: "Banish all other characters with the same name as
    /// that character"; Sabotage: "Banish chosen item or location and all other items or
    /// locations with the same name"). Python's `remove_batch` takes them seat by seat in board
    /// order; they are banished one after another, as `BatchBanish` is here.
    fn lab_same_name_banish(&mut self, op: LabOp, slot: u8) {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return;
        }
        let target = &self.db.cards[self.slots[slot as usize].card as usize];
        let mut hit: Vec<u8> = (0..MAX_SLOTS as u8)
            .filter(|&s| {
                self.occupied[s as usize]
                    && (s != slot || op.flags & F_EXCLUDE_TARGET == 0)
                    && self.lab_card_ok(op.filt, self.slots[s as usize].card)
                    && self.shares_name(target, s)
            })
            .collect();
        hit.sort_by_key(|&s| (self.slots[s as usize].owner, self.slots[s as usize].seq));
        // linked_rules.py `remove_batch`: they leave play together (rule 7.4.3).
        self.banish_together(&hit, &[]);
    }

    /// damage_rules.py `damage_banish_stat_group` (Wreck-It Ralph - Raging Wrecker's WHO'S COMIN'
    /// WITH ME?: "When this character is banished, banish all characters with ¤ equal to or less
    /// than the ¤ he had in play"): every character in play whose ¤ is at most the limit leaves
    /// together (Python `remove_batch`, seat by seat in board order; rule 7.4.3, as `BatchBanish`
    /// is). The limit is the source's ¤ as it last was in play: expressions.py
    /// `source_stat` reads the departure snapshot (`source_strength`) once the source is gone, so
    /// POWERED UP's +1 for each card under him counts. It used to deal 1 damage to every character.
    fn lab_stat_group_banish(&mut self, op: LabOp) {
        // `source_stat` reads the departed source's last known ¤ (`note_departed`), of that card
        // only (`departed_snap`).
        let maximum = self.lab_amount(op);
        let stat = |g: &Self, s: u8| match op.stat {
            2 => g.willpower_of(s),
            3 => g.lore_of(s),
            _ => g.strength_of(s),
        };
        let mut hit: Vec<u8> = self.all_chars().into_iter().filter(|&s| stat(self, s) <= maximum).collect();
        hit.sort_by_key(|&s| (self.slots[s as usize].owner, self.slots[s as usize].seq));
        self.frame.success = !hit.is_empty() as u8;
        self.banish_together(&hit, &[]);
    }

    /// zone_rules.py `zone_shuffle_discards`: the cards in the player's discard that match the
    /// filter go to the bottom of their deck (Python `deck.extend`), each one announced as leaving
    /// the discard, and the deck is shuffled even when nothing moved (DunBroch Family Tapestry:
    /// "Each player shuffles all character cards from their discard into their deck", an op for
    /// the `active` player and one for the `nonactive` player).
    fn lab_shuffle_discards(&mut self, op: LabOp, who: u8) {
        let n = self.players[who as usize].discard_len as usize;
        let mut moved = Vec::new();
        let mut i = 0;
        for _ in 0..n {
            let card = self.players[who as usize].discard[i];
            if self.lab_card_ok(op.filt, card) {
                self.disc_remove(who, i);
                moved.push(card);
            } else {
                i += 1;
            }
        }
        for &card in &moved {
            // From the discard, a public zone; the shuffle below then hides their places.
            self.put_bottom(who, card, Kn::BOTH);
        }
        for &card in &moved {
            self.note_discard_left(who, card);
        }
        self.shuffle_deck(who);
    }

    fn lab_recover(&mut self, op: LabOp) {
        let who = self.lab_who(op.side);
        let p = &self.players[who as usize];
        let mut found = None;
        for i in 0..p.discard_len {
            if op.filt == 0 || self.lab_card_ok(op.filt, p.discard[i as usize]) {
                found = Some(i);
                break;
            }
        }
        if let Some(i) = found {
            let card = self.players[who as usize].discard[i as usize];
            let in_hand = self.players[who as usize].hand_len;
            self.take_discard_index(who, i);
            if self.players[who as usize].hand_len > in_hand {
                self.frame.rec_hand = in_hand;
                self.frame.rec_card = card;
            }
            self.note(EV_DISCARD_LEFT, who, EMPTY);
        } else {
            self.frame.success = 0;
        }
    }

    /// The card of the event that fired this ability (Python `context['event_instance']`), kept
    /// on the bag item when the ability was queued (`push_lab_ev`).
    fn ev_card(&self) -> Option<u16> {
        (self.frame.ev_card != u16::MAX).then_some(self.frame.ev_card)
    }

    /// Python `recover_event` (resolution.py): the event's card (Belle - Snowfield Strategist:
    /// "you may put that card from your discard into your inkwell"), or with `reference: source`
    /// this ability's own card, leaves the controller's discard for `destination` (the inkwell,
    /// exerted or not, the hand, or the bottom of the deck); not in that discard, the step fails.
    /// That card is the one card the event or the source names, by its discard serial (rules
    /// 6.1.11, 6.1.11.1): once it has left the discard the step fails, even if another card with
    /// its name is there or it came back (a new card, 7.1.6).
    fn lab_recover_event(&mut self, op: LabOp) {
        let owner = self.frame.controller;
        let (card, ser) = if op.flags & F_REF_SOURCE != 0 {
            (self.source_card(), self.source_ser())
        } else {
            (self.frame.ev_card, self.frame.ev_ser)
        };
        if !self.take_from_discard(owner, card, ser) {
            self.frame.success = 0;
            return;
        }
        self.frame.success = 1;
        // From the discard, a public zone: both players know where it went.
        match op.dest {
            2 => self.push_ink(owner, card, op.flags & (1 << 1) != 0, Kn::BOTH),
            1 | 6 => self.put_bottom(owner, card, Kn::BOTH),
            _ => self.push_hand(owner, card, Kn::BOTH),
        }
        // `_put_inkwell(origin_zone='discard')` announces the card leaving the discard, then the
        // card entering the inkwell.
        self.note_discard_left(owner, card);
        if op.dest == 2 {
            self.note(EV_INKWELL, owner, EMPTY);
        }
    }

    /// Python `zone_source_return` (zone_rules.py): this card goes to its player's hand, from
    /// play while it is still there, otherwise from the controller's discard (Nibs - Lost Boy:
    /// "When this character is banished in a challenge, return this card to your hand").
    /// "This card" is the ability's own card (`live_src`, `source_card`): a card that left play is
    /// a new card (7.1.6), and a card later put into its slot is never it, so that card stays in
    /// play and this card comes from the discard: the card its leaving put there (`source_ser`),
    /// not another copy, and nothing once that card has left the discard (6.1.11.1).
    fn lab_source_return(&mut self) {
        let src = self.frame.source;
        if self.live_src(src) {
            self.bounce(src);
            self.frame.success = 1;
            return;
        }
        let owner = self.frame.controller;
        let card = self.source_card();
        if !self.take_from_discard(owner, card, self.source_ser()) {
            self.frame.success = 0;
            return;
        }
        // From the discard, a public zone.
        self.push_hand(owner, card, Kn::BOTH);
        self.note_discard_left(owner, card);
        self.frame.success = 1;
    }

    /// This ability's own card (Python `source_instance`): the card in its slot while that card is
    /// still the one the ability came from (`live_src`), otherwise the card that left that slot,
    /// found by `Frame::src_seq` (`departed_rec`): still that card after a later card entered the
    /// slot and left play too (7.1.6; D03). u16::MAX when there is none.
    fn source_card(&self) -> u16 {
        match self.frame.source {
            EMPTY => u16::MAX,
            s if self.live_src(s) => self.slots[s as usize].card,
            s => self.departed_rec(s).map_or(u16::MAX, |(card, _)| card),
        }
    }

    /// The discard serial of this ability's own card once its leaving play put it into a discard
    /// (`Snap::ser`); 0 while it is in play, when it went elsewhere, and for no source.
    fn source_ser(&self) -> u16 {
        self.departed_snap(self.frame.source).map_or(0, |s| s.ser)
    }

    /// Take `card` out of a player's discard: the one card with discard serial `ser` (Python's
    /// exact card instance; rules 6.1.11, 6.1.11.1). False when that card isn't there, though
    /// another card with its name may be: it left the discard, or it came back as a new card
    /// with a new serial (7.1.6), or no serial names it (0).
    fn take_from_discard(&mut self, player: u8, card: u16, ser: u16) -> bool {
        if ser == 0 {
            return false;
        }
        let p = &self.players[player as usize];
        let Some(i) = (0..p.discard_len as usize).find(|&i| p.discard[i] == card && self.disc_ser_at(player, i) == ser) else {
            return false;
        };
        self.disc_remove(player, i);
        true
    }

    /// Python `_emit(s, 'discard_left', player, card=cid)`.
    fn note_discard_left(&mut self, player: u8, card: u16) {
        let saved = self.trail.ev_card;
        self.trail.ev_card = card;
        self.note(EV_DISCARD_LEFT, player, EMPTY);
        self.trail.ev_card = saved;
    }

    /// Python `under_top` / `zone_put_under` (resolution.py, zone_rules.py): the top card of the
    /// deck goes facedown under the card; nothing to put (no card left in the deck) is a step that
    /// didn't happen (`success` False), which "If you do" rewards read.
    fn lab_under(&mut self, slot: u8) {
        let host = self.under_host(slot);
        // No rule limits a pile (5.1.1.7, 8.4.1): a big pile doesn't make the effect fail (D07;
        // `push_under`, MAX_UNDER).
        if host == EMPTY || !self.occupied[host as usize] {
            self.frame.success = 0;
            return;
        }
        let owner = self.slots[host as usize].owner;
        // Facedown under a card without being looked at (8.4.2): whoever knew the top card remembers
        // it there, and nobody else learns it (knowledge.rs).
        if let Some((card, kn)) = self.pop_deck(owner, Out::unseen(KNOW_UNDER)) {
            self.push_under(host, card, true, kn);
            self.note(EV_UNDER, owner, host);
            self.frame.success = 1;
        } else {
            self.frame.success = 0;
        }
    }

    /// Remember the last-known information of the card leaving `slot` (rule 6.7.7; engine.py
    /// `_remember_departure`, expressions.py `source_snapshot`), in place of the snapshot of the
    /// card that left that slot before: the card itself; its ¤ (Challenger included while
    /// challenging), ⛉ and ◊ as it left (engine.py `stat`, as `source_stat` reads them in play),
    /// its last known characteristic values for `source_stat`; its state; and the pile under it
    /// (Python's `under_instances`). Called by every way a card leaves play, before the slot is
    /// emptied. A location's last known ◊ also goes to the triggered abilities whose event named it
    /// (`remember_location`, the location half of `_remember_departure`).
    ///
    /// The facts are the departing card's, not its place's (D03): if the card that left this
    /// place before still has an ability waiting to read its facts (`departure_read`), they move
    /// to `Trail::older` rather than being overwritten (rules 6.1.11, 6.7.7, 7.1.6; Python keeps
    /// them in each waiting ability's event context, `_remember_departure`). Earlier facts no
    /// waiting ability reads any more are dropped here.
    pub(crate) fn note_departed(&mut self, slot: u8) {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return;
        }
        let ix = slot as usize;
        let mut older = std::mem::take(&mut self.trail.older);
        older.retain(|d| self.departure_read(d.slot, d.snap.seq));
        if self.trail.gone[ix] != u16::MAX && self.departure_read(slot, self.trail.snap[ix].seq) {
            older.push(Departed { slot, card: self.trail.gone[ix], snap: self.trail.snap[ix] });
        }
        // Each kept departure is read by a waiting ability of its own card (a bag item, the
        // resolving frame, or a floating ability it made that can still trigger: `departure_read`,
        // `Float::source_seq`), and no departure is kept twice (one card, one seq), so the list
        // never outgrows those readers. Not MAX_BAG: the bag has no limit (6.2.3; it spills past
        // MAX_BAG since D07), and neither has this list, nor the floating abilities (6.2.7.1).
        let floats = self.trail.floats.iter().filter(|f| f.source_seq != u16::MAX && self.float_live(f)).count();
        assert!(
            older.len() <= self.bag_len as usize + 1 + floats,
            "D03: {} earlier departures kept, more than the {} waiting abilities, the resolving one and the {} floating abilities can read",
            older.len(),
            self.bag_len,
            floats
        );
        self.trail.older = older;
        self.remember_location(slot);
        let clamp = |v: i16| v.clamp(i8::MIN as i16, i8::MAX as i16) as i8;
        let p = self.slots[slot as usize];
        let mut flags = 0u8;
        if p.exerted != 0 {
            flags |= SNAP_EXERTED;
        }
        if p.at != EMPTY {
            flags |= SNAP_AT;
        }
        if p.played_drop != 0 {
            flags |= SNAP_DROP;
        }
        if self.has_faceup_under(slot) {
            flags |= SNAP_SHIFTED;
        }
        if self.exerted_here(slot) {
            flags |= SNAP_EXERTED_HERE;
        }
        self.trail.gone[slot as usize] = p.card;
        self.trail.snap[slot as usize] = Snap {
            strength: clamp(self.live_stat(slot, 1)),
            willpower: clamp(self.live_stat(slot, 2)),
            lore: clamp(self.live_stat(slot, 3)),
            damage: p.damage,
            under: p.under_len,
            flags,
            seq: p.seq,
            cards: p.under,
            // Given when the departure puts the cards into the discard (`banish_together`).
            ser: 0,
            under_ser: [0; MAX_UNDER],
        };
    }

    /// `read` made for the cards in play as they are (`IN_STATIC`): a static's own card, or the
    /// card whose ability is being used, is the card in its slot now. While an ability resolves,
    /// its source slot may hold a new card (its own card left play, 7.7.4.2), and that new card's
    /// own "other" / "this character" statics are about itself (6.1.6, 7.1.6), not about the
    /// resolving ability's card (`live_src`). D05 part (3): `lab_move_cost`, `lab_ability_lost`,
    /// `lab_rule_rows`, `lab_rule_challenge_ready`, `cost_banish_pool` and `scope_ok`. With no
    /// ability resolving, or inside a static read already, every read is of the card in its slot
    /// anyway (each `in_static` test is made with `frame.active`), so nothing is entered.
    fn static_read<T>(&self, read: impl FnOnce() -> T) -> T {
        if !self.frame.active || in_static() {
            return read();
        }
        static_enter();
        let value = read();
        static_leave();
        value
    }

    /// The resolving ability's own card is in `source` and still in play: the card there is the
    /// one that was there when the ability was put in the bag (`Frame::src_seq`, Python's
    /// `live_source` comparing `source_instance`). Any other `source` is read as the card there.
    /// A card shifted onto the ability's card since keeps its slot and `Perm::seq`; whether the
    /// stack is then still the ability's card is the reading `stack_read` names (`live_src_with`).
    pub(crate) fn live_src(&self, source: u8) -> bool {
        self.live_src_with(source, stack_read())
    }

    /// `live_src` under a reading of a Shift onto the ability's card while it waited: with `stack`
    /// (reading (a), `stack_read`) the stack is its card while it stays in play; without, the card
    /// shifted onto it covers its card, which isn't in play (5.1.1.8), so it isn't live (reading
    /// (b)). The ability's card is told by its name for limited uses (`Frame::src_lim`): covered
    /// when it is in the pile under another card (`lim_in_stack`). With `stack` a constant true,
    /// this is the test it always was.
    pub(crate) fn live_src_with(&self, source: u8, stack: bool) -> bool {
        if source == EMPTY || source as usize >= MAX_SLOTS || !self.occupied[source as usize] {
            return false;
        }
        if !(self.frame.active && source == self.frame.source && self.frame.src_seq != u16::MAX) {
            return true;
        }
        // A new card in the slot (7.1.6), except for reads of the cards in play as they are.
        if self.slots[source as usize].seq != self.frame.src_seq {
            return in_static();
        }
        // The same entry into play: its card, or a stack a card was shifted onto since.
        stack || in_static() || {
            let name = self.frame.src_lim;
            name == 0 || name == self.lim_id(source) || !self.lim_in_stack(source, name)
        }
    }

    /// The last-known information of the card that was `source` once it has left play (rule
    /// 6.7.7; Python reads the departure snapshot when `live_source` is None). None while that
    /// card is in play, for no source, and when no departure of that card is kept.
    pub(crate) fn departed_snap(&self, source: u8) -> Option<Snap> {
        self.departed_rec(source).map(|(_, snap)| snap)
    }

    /// The card that was `source` once it has left play, and its last-known information. For the
    /// resolving ability's own source it is the card the ability was put in the bag for
    /// (`Frame::src_seq`), wherever its facts are kept (`departed_of`): a later card that entered
    /// the same place, and maybe left play too, is another card (7.1.6; D03). Any other `source`
    /// is the card that last left that place. None while the card is in play and for no source.
    fn departed_rec(&self, source: u8) -> Option<(u16, Snap)> {
        if source == EMPTY || source as usize >= MAX_SLOTS || self.live_src(source) {
            return None;
        }
        if self.frame.active && source == self.frame.source && self.frame.src_seq != u16::MAX && !in_static() {
            return self.departed_of(source, self.frame.src_seq);
        }
        let ix = source as usize;
        (self.trail.gone[ix] != u16::MAX).then(|| (self.trail.gone[ix], self.trail.snap[ix]))
    }

    /// The departure of the card with `Perm::seq` `seq` from `slot`: the latest one from that place
    /// (`Trail::gone`, `Trail::snap`) or an earlier one a waiting ability still reads
    /// (`Trail::older`). None when that card's departure isn't kept.
    fn departed_of(&self, slot: u8, seq: u16) -> Option<(u16, Snap)> {
        let ix = slot as usize;
        if self.trail.gone[ix] != u16::MAX && self.trail.snap[ix].seq == seq {
            return Some((self.trail.gone[ix], self.trail.snap[ix]));
        }
        self.trail.older.iter().find(|d| d.slot == slot && d.snap.seq == seq).map(|d| (d.card, d.snap))
    }

    /// An ability of the card with `Perm::seq` `seq` that left `slot` waits to read that card's
    /// departure facts: one in the bag (`BagItem::src_seq`), the one resolving
    /// (`Frame::src_seq`), or a floating ability it made that can still trigger (`Float::source_seq`;
    /// its instances read that card's last-known information, 6.7.7).
    fn departure_read(&self, slot: u8, seq: u16) -> bool {
        seq != u16::MAX
            && ((self.frame.active && self.frame.source == slot && self.frame.src_seq == seq)
                || self.bag[..self.bag_len as usize].iter().any(|b| b.slot == slot && b.src_seq == seq)
                || self.trail.floats.iter().any(|f| f.source == slot && f.source_seq == seq && self.float_live(f)))
    }

    /// The state the source had as it left play (damage, exerted, at a location, the cards under
    /// it), for an ability triggered by that card's own leaving only (`Frame::own_exit`): its text
    /// is in the past tense ("for each card that was under him", "if he had a card under him").
    /// Every other ability reads the state now (6.2.4), and a card that left play has none: it is
    /// no character (5.3.1), its damage is gone (1.9.6), its cards are no stack (5.1.1.7), and
    /// 6.7.7 keeps only characteristics. Python engine.py `condition_holds` / expressions.py
    /// `departed_state`.
    fn departed_state(&self, source: u8) -> Option<Snap> {
        if !(self.frame.own_exit && source == self.frame.source) {
            return None;
        }
        self.departed_snap(source)
    }

    /// An exerted character is at the location in `slot` (Python `source_exerted_here`).
    fn exerted_here(&self, slot: u8) -> bool {
        (0..MAX_SLOTS).any(|s| self.occupied[s] && self.slots[s].at == slot && self.slots[s].exerted != 0 && self.is_character(s as u8))
    }

    /// A faceup card is under `slot` (a Shift base; 8.10.1, 5.1.1.9).
    pub(crate) fn has_faceup_under(&self, slot: u8) -> bool {
        let p = &self.slots[slot as usize];
        (0..p.under_len as usize).any(|i| p.under_down & (1 << i) == 0)
    }

    /// The cards that were under `src` when it was banished and are still in `owner`'s discard
    /// (Python `zone_under_departed`: `under_instances` that are in the discard), by the discard
    /// serials they got as they entered it with `src` (`Snap::under_ser`), in pile order: those
    /// cards only, not other cards with their names, and not one that left the discard and came
    /// back (rules 6.1.11, 6.1.11.1, 7.1.6).
    fn departed_in_discard(&self, owner: u8, src: u8) -> Vec<u16> {
        let Some(d) = self.departed_snap(src) else {
            return Vec::new();
        };
        let p = &self.players[owner as usize];
        (0..d.under as usize)
            .filter(|&k| {
                let s = d.under_ser[k];
                s != 0 && (0..p.discard_len as usize).any(|i| self.disc_ser_at(owner, i) == s && p.discard[i] == d.cards[k])
            })
            .map(|k| d.under_ser[k])
            .collect()
    }

    /// The card a put-under or take-under op acts on: its target, or else "this character / this
    /// location", the ability's own card only while it is still the card in its slot (`live_src`).
    /// A card put into that slot after it left play is another card (7.1.6): Graveyard of
    /// Christmas Future's NEW ARRIVAL and ANOTHER CHANCE, Alice - Well-Read Whisper's MYSTICAL
    /// INSIGHT. EMPTY when there is none.
    fn under_host(&self, slot: u8) -> u8 {
        if slot != EMPTY && self.occupied[slot as usize] {
            slot
        } else if self.live_src(self.frame.source) {
            self.frame.source
        } else {
            EMPTY
        }
    }

    /// Every card from under a card goes to the hand or inkwell of that card's player, or to the
    /// bottom of their deck. Taking "all cards from under" a card with no card under it moves no
    /// card: that effect resolved with no effect, so it didn't happen (6.1.1) and `success` is 0. "If you do, banish this location"
    /// (the op's banish flag, Graveyard of Christmas Future - Lonely Resting Place's ANOTHER
    /// CHANCE: "you may put all cards from under this location into your hand. If you do, banish
    /// this location.") then doesn't follow (6.1.5.1; decision 2, RULES-DECISIONS section 6).
    fn lab_take_under(&mut self, slot: u8, op: LabOp) {
        let host = self.under_host(slot);
        if host == EMPTY || !self.occupied[host as usize] {
            self.frame.success = 0;
            return;
        }
        let owner = self.slots[host as usize].owner;
        // resolution.py `take_under` / zone_rules.py `zone_take_under`: every card under it, Boost
        // cards too (one pile, `b.under`; Alice - Well-Read Whisper: "put all cards from under her
        // into your hand").
        let faces = self.under_entries(host);
        // Who knows each card where it goes (knowledge.rs, `know_under_out`): faceup cards were
        // public; a facedown one is followed by whoever knew it, and seen by its owner as it reaches
        // their hand (7.3.2); nobody looks at it in a deck or an inkwell (7.2.2, 7.5.4).
        let to_ink = op.dest == 2 || op.kind == OpKind::ZoneUnderToInk;
        let out = match op.kind {
            OpKind::ZoneUnderRandom => Out::unseen(KNOW_DECK),
            _ if to_ink => Out::unseen(KNOW_INK),
            _ => Out::seen_by(Kn::only(owner), KNOW_HAND),
        };
        let kns = self.know_pile_out(host, out);
        let mut cards = self.take_all_under(host);
        let moved = !cards.is_empty();
        self.frame.success = moved as u8;
        // zone_rules.py `zone_under_random` (Come Out and Fight!: "Put all cards from under chosen
        // character, item, or location on the bottom of their player's deck in a random order"):
        // shuffled, then under the deck of the chosen card's player.
        if op.kind == OpKind::ZoneUnderRandom {
            self.rng.shuffle(&mut cards);
            for card in cards {
                // In a random order nobody knows which card is where.
                self.put_bottom(owner, card, Kn::NONE);
            }
            // The faceup ones (public, 5.1.1.9) are known to be in that deck, and so is each
            // facedown one by whoever knew it.
            for (&(card, _), &kn) in faces.iter().zip(&kns) {
                self.know_float_in(owner, card, kn, KNOW_DECK);
            }
            return;
        }
        for ((card, _), kn) in faces.into_iter().zip(kns) {
            if to_ink {
                self.push_ink(owner, card, true, kn);
            } else {
                self.push_hand(owner, card, kn);
            }
        }
        // "If you do" is met only when a card moved (6.1.5.1; decision 2).
        if op.flags & (1 << 9) != 0 && moved {
            self.banish(host);
        }
    }

    fn lab_play_free(&mut self, op: LabOp) {
        let who = self.frame.controller;
        let p = &self.players[who as usize];
        for i in 0..p.hand_len {
            let card = p.hand[i as usize];
            if (op.filt != 0 && !self.lab_card_ok(op.filt, card)) || !self.lab_can_play(who, card) {
                continue;
            }
            // Any playable card, a full board included: a play past MAX_SLOTS stops the engine in
            // `enter_fresh` rather than being skipped (D07).
            self.do_play(i, How::Cast { exerted: false }, true);
            return;
        }
        self.frame.success = 0;
    }

    /// Python `resume_applied` for `source_bound_apply` (applied_rules.py): the chosen card has the
    /// op's changes, keywords and restrictions with duration `while_source`, as long as this card
    /// stays in play (The Magic Feather: "While this item is in play, that character gains
    /// Evasive"), not only this turn. A source already gone establishes nothing.
    fn lab_source_bound(&mut self, op: LabOp, slot: u8) {
        // "While this item is in play": the item is the ability's own card (`live_src`). Once it has
        // left play, a card put into its slot is another card (7.1.6) and nothing is tied to it.
        let src = self.frame.source;
        if slot == EMPTY || !self.occupied[slot as usize] || !self.live_src(src) {
            self.frame.success = 0;
            return;
        }
        let mut restrict = 0u8;
        for (lab, r) in [
            (LAB_NO_QUEST, RESTRICT_QUEST),
            (LAB_NO_CHALLENGE, RESTRICT_CHALLENGE),
            (LAB_NO_BE_CHALLENGED, RESTRICT_BE_CHALLENGED),
            (LAB_NO_SING, RESTRICT_SING),
            (LAB_NO_READY, RESTRICT_READY),
            (LAB_NO_CHALLENGE_DAMAGE, RESTRICT_CHALLENGE_DAMAGE),
            (LAB_NO_DAMAGE_CHALLENGING, RESTRICT_DAMAGE_CHALLENGING),
        ] {
            if op.restrict & lab != 0 {
                restrict |= r;
            }
        }
        let ctl = self.frame.controller;
        let change = |g: &Self, v: i16, flag: u32| -> i8 {
            if op.flags & flag != 0 {
                g.lab_qty(v as u16, ctl, src) as i8
            } else {
                v as i8
            }
        };
        let (d_str, d_wp, d_lore) = (change(self, op.d_str, 1 << 20), change(self, op.d_wp, 1 << 21), change(self, op.d_lore, 1 << 22));
        // durations.py `add_timed`: a keyword the chosen card can't gain isn't granted (Buzz
        // Lightyear - Grounded gets no Evasive from The Magic Feather).
        let kw = op.kw & 0x03ff & !self.lab_cannot_gain(slot);
        self.add_referee_effect(Some(slot), restrict, kw, d_str, d_wp, d_lore, true, 0, 0, 0, Some(src));
    }

    /// Python `start_applied` for `next_ready_cap` (Marshmallow - Cranky Climber: "each opponent
    /// can't ready more than 1 of their characters at the start of their next turn"): a row for the
    /// opponent's next ready step; with several, the smallest cap holds (`begin_capped_ready`).
    fn lab_ready_cap(&mut self, op: LabOp) {
        let player = 1 - self.frame.controller;
        let i = player as usize;
        let at = self.clock + if self.active == player { 2 } else { 1 };
        if self.trail.ready_cap_at[i] == at {
            self.trail.ready_cap[i] = self.trail.ready_cap[i].min(op.maximum);
        } else {
            self.trail.ready_cap[i] = op.maximum;
            self.trail.ready_cap_at[i] = at;
        }
    }

    /// Python `start_applied` for `rule_play_forbidden` (applied_rules.py): a row that keeps the
    /// other player from playing cards its filter matches until the start of the controller's
    /// next turn (Toulouse - Rough and Tumble: "opponents can't play actions until the start of
    /// your next turn"). `lab_can_play` reads it; it needs no target.
    fn lab_play_forbid(&mut self, op: LabOp) {
        let owner = self.frame.controller;
        let cm = self.db.lab.reveals.get(op.ext as usize).map(|r| r.filter).unwrap_or(0);
        let (clock, until) = (self.clock, self.clock + if self.active == owner { 2 } else { 1 });
        self.push_forbid(clock, Forbid { owner, cm, until });
    }

    /// Add a play restriction, dropping the rows whose `until` has come (`forbid`: no limit).
    fn push_forbid(&mut self, clock: u16, row: Forbid) {
        self.trail.forbid.retain(|r| r.until > clock);
        self.trail.forbid.push(row);
    }

    /// durations.py `add_timed` with `effects`: the character in `slot` gains the `apply`'s
    /// triggered abilities ("gains '…' this turn"; rule 6.1.13.4). Only "this turn" (`dur` 0) is
    /// kept here, and `end_grants` ends it with the turn; every catalog grant is one (the test
    /// `r5_every_granted_ability_lasts_this_turn` fails if a card with another duration appears).
    fn lab_grant(&mut self, op: LabOp, slot: u8) {
        let Some(spec) = self.db.lab.reveals.get(op.ext as usize).copied() else { return };
        if spec.grant_n == 0 || slot == EMPTY || !self.occupied[slot as usize] {
            return;
        }
        debug_assert_eq!(op.dur, 0, "a triggered ability granted for a duration other than this turn");
        if op.dur != 0 {
            return;
        }
        let seq = self.slots[slot as usize].seq;
        self.add_grant(slot, seq, spec.grant_eff, spec.grant_n, 1);
    }

    /// Record `copies` more instances of the abilities `eff..eff + n` on the character in `slot`.
    /// Entries of characters that have left play are dropped first (the live ones keep their
    /// order, the order they were gained in), so the room never runs out while one entry per
    /// character and granted ability fits (`GRANT_N`).
    fn add_grant(&mut self, slot: u8, seq: u16, eff: u16, n: u8, copies: u8) {
        if let Some(g) =
            self.trail.grants.iter_mut().find(|g| g.copies != 0 && g.slot == slot && g.seq == seq && g.eff == eff)
        {
            g.copies = g.copies.saturating_add(copies);
            return;
        }
        let mut kept = 0;
        for i in 0..GRANT_N {
            let g = self.trail.grants[i];
            if self.grant_live(&g) {
                self.trail.grants[kept] = g;
                kept += 1;
            }
        }
        for g in self.trail.grants[kept..].iter_mut() {
            g.copies = 0;
        }
        // Checked in release builds too: a grant dropped here would be an ability the character
        // gained but doesn't have (6.1.13.4; D07). Live entries are one per character and granted
        // ability, so this holds while the catalog has at most two granted abilities (`GRANT_N`).
        assert!(kept < GRANT_N, "add_grant: the granted-ability table (GRANT_N = {GRANT_N}) is full");
        self.trail.grants[kept] = Grant { copies, slot, seq, eff, n };
    }

    /// Rules 8.10.5 and 8.10.8 (Duo Shift, Combo Shift): the shifted character keeps the effects
    /// that apply to each character it is put on top of, so the abilities the absorbed one gained
    /// go with it (Python's timed rows follow the merged stack, engine.py `resolve_uid`).
    pub(crate) fn move_grants(&mut self, src: u8, dest: u8) {
        if src == dest || !self.occupied[src as usize] || !self.occupied[dest as usize] {
            return;
        }
        let (src_seq, dest_seq) = (self.slots[src as usize].seq, self.slots[dest as usize].seq);
        // `add_grant` compacts the entries, so take the absorbed character's first.
        let mut moved = Vec::new();
        for g in self.trail.grants.iter_mut() {
            if g.copies != 0 && g.slot == src && g.seq == src_seq {
                moved.push(*g);
                g.copies = 0;
            }
        }
        for g in moved {
            self.add_grant(dest, dest_seq, g.eff, g.n, g.copies);
        }
    }

    /// The end of the turn ends "this turn" grants (durations.py `expire_timed`, phase "end").
    pub(crate) fn end_grants(&mut self) {
        for g in self.trail.grants.iter_mut() {
            g.copies = 0;
        }
    }

    /// applied_rules.py `start_applied` for `next_entry_modifier` (Powhatan's Staff: "The next
    /// character you play this turn enters play exerted and gains Bodyguard until the start of
    /// your next turn"): a row that lasts this turn (6.1.13.4) until a character of the
    /// controller's that the filter matches is played and uses it up (`use_entry_rows`).
    fn lab_next_entry(&mut self, op: LabOp) {
        let row = Self::entry_row(op, self.frame.controller, self.clock);
        let clock = self.clock;
        self.trail.entry.retain(|e| e.on != 0 && e.turn == clock);
        self.trail.entry.push(row);
    }

    /// The row a `next_entry_modifier` op makes for `owner` in referee turn `turn`.
    fn entry_row(op: LabOp, owner: u8, turn: u16) -> EntryMod {
        EntryMod {
            on: 1,
            owner,
            filt: op.filt,
            // lab.rs `F_EXERTED` (the op's `exerted`).
            exerted: (op.flags & (1 << 1) != 0) as u8,
            kw: op.kw,
            kw_n: op.kw_n,
            dur: op.dur,
            turn,
        }
    }

    /// engine.py `apply_entry`: a card entering play as it is played uses up every pending
    /// "next character you play this turn" row of its player that it matches (each such effect
    /// names that same next character). Rule 6.7.9: the effect applies as the card is played,
    /// before it is in play, so it enters exerted and with the keywords before any "when you
    /// play" ability sees it; on a Shift, rule 8.10.3.
    fn use_entry_rows(&mut self, slot: u8) {
        let owner = self.slots[slot as usize].owner;
        let card = self.slots[slot as usize].card;
        // Every row (`entry` has no limit), by index: applying a row's keywords adds no row.
        let mut i = 0;
        while i < self.trail.entry.len() {
            let row = self.trail.entry[i];
            i += 1;
            if row.on == 0 || row.turn != self.clock || row.owner != owner || !self.lab_pay_match(row.filt, card) {
                continue;
            }
            self.trail.entry[i - 1].on = 0;
            if row.exerted != 0 {
                self.slots[slot as usize].exerted = 1;
            }
            if row.kw != 0 {
                // durations.py `add_timed(s, target_owner, b, {duration, keywords})`.
                let mut op = LabOp::default();
                op.kw = row.kw;
                op.kw_n = row.kw_n;
                op.dur = row.dur;
                let saved = self.frame.controller;
                self.frame.controller = owner;
                self.lab_apply(op, slot);
                self.frame.controller = saved;
            }
        }
    }

    /// linked_rules.py `linked_apply_if`: when the character chosen earlier in this ability is
    /// still in play and meets the op's tests (a filter, a card under it, enough opponents), it
    /// gets the op's own effect for the op's duration (`add_timed`). One Last Hope: "If a Hero
    /// character is chosen, they may also challenge ready characters this turn"; Hana's
    /// Inkcaster: "If they have a card under them, they gain Resist +1 …".
    fn lab_linked_apply_if(&mut self, op: LabOp) {
        let t = self.frame.last_target;
        if t == EMPTY || !self.occupied[t as usize] {
            return;
        }
        // A two-player game has one opponent (Flippant Taunt asks for 2 or more).
        if op.maximum > 1 {
            return;
        }
        if op.flags & F_UNDER_REQ != 0 && self.slots[t as usize].under_len == 0 {
            return;
        }
        if op.filt != 0 && !self.lab_slot_ok(op.filt, t, self.frame.source, self.frame.controller) {
            return;
        }
        self.lab_apply(op, t);
    }

    fn lab_apply(&mut self, op: LabOp, slot: u8) {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return;
        }
        let who = self.frame.controller;
        // A change written as a quantity holds the quantity's id; evaluate it (it was being added
        // as a number: Ranger Team-Up gave +25 ¤).
        let mut op = op;
        let (src, ctl) = (self.frame.source, self.frame.controller);
        if op.flags & (1 << 20) != 0 {
            op.d_str = self.lab_qty(op.d_str as u16, ctl, src);
        }
        if op.flags & (1 << 21) != 0 {
            op.d_wp = self.lab_qty(op.d_wp as u16, ctl, src);
        }
        if op.flags & (1 << 22) != 0 {
            op.d_lore = self.lab_qty(op.d_lore as u16, ctl, src);
        }
        match op.dur {
            0 => {
                self.slots[slot as usize].str_mod = self.slots[slot as usize].str_mod.saturating_add(op.d_str as i8);
                self.slots[slot as usize].wp_mod = self.slots[slot as usize].wp_mod.saturating_add(op.d_wp as i8);
                self.slots[slot as usize].lore_mod = self.slots[slot as usize].lore_mod.saturating_add(op.d_lore as i8);
                // durations.py `add_timed`: each application is its own row, and
                // `rule_singing_value` adds every row's `singing_bonus` (8.11.3).
                self.slots[slot as usize].sing_bonus_turn =
                    self.slots[slot as usize].sing_bonus_turn.saturating_add(op.singing_bonus);
                self.grant_kw(slot, op, true);
            }
            1 | 3 => {
                // "Counts as having +N cost to sing songs" lasting past this turn has no store here
                // (only `sing_bonus_turn`, which ends with the turn): applying it would drop it at
                // the end of this turn or never apply it (8.11.3). Only Ancestral Guitar has a
                // singing bonus, "this turn" (D13 item 3), so this stops instead.
                assert!(
                    op.singing_bonus == 0,
                    "D13 item 3: a singing bonus lasting past this turn (8.11.3) has no store; only \"this turn\" is kept"
                );
                let idx = if op.dur == 3 { self.slots[slot as usize].owner } else { who };
                let i = idx as usize;
                self.slots[slot as usize].str_long[i] = self.slots[slot as usize].str_long[i].saturating_add(op.d_str as i8);
                self.slots[slot as usize].wp_long[i] = self.slots[slot as usize].wp_long[i].saturating_add(op.d_wp as i8);
                self.slots[slot as usize].lore_long[i] = self.slots[slot as usize].lore_long[i].saturating_add(op.d_lore as i8);
                self.grant_kw(slot, op, false);
            }
            _ => {
                let holder = if op.dur == 2 || op.dur == 3 {
                    self.slots[slot as usize].owner
                } else {
                    who
                };
                self.push_aura(slot, op, holder);
            }
        }
        // A timed classification (Detective's Badge: "Chosen character gains Resist +1 and the
        // Detective classification until the start of your next turn"; Magical Hunny Staff),
        // kept as the keywords are (durations.py `add_timed` keeps `classifications` on the timed
        // row). Each duration explicitly: "this turn" ends with the turn, "until the start of your
        // next turn" at the controller's next ready step. lab.rs refuses to load a class grant
        // with any other duration.
        if op.grant_class != 0 {
            let held = match op.dur {
                0 => &mut self.slots[slot as usize].class_turn,
                1 => &mut self.slots[slot as usize].class_long[who as usize],
                d => unreachable!("class grant with duration code {d}, refused when the catalog loads"),
            };
            if !held.contains(&op.grant_class) {
                if let Some(free) = held.iter_mut().find(|c| **c == 0) {
                    *free = op.grant_class;
                }
            }
        }
        // A restriction lasts as long as its duration says (Python `add_timed`); only "this turn"
        // ones use the per-turn flags. "Can't ready" was dropped entirely (Tía Victoria).
        let timed = op.dur != 0 && op.restrict != 0;
        if op.flags & (1 << 6) != 0 || (!timed && op.restrict & LAB_NO_QUEST != 0) {
            self.slots[slot as usize].cant_quest = 1;
        }
        if op.flags & (1 << 7) != 0 || (!timed && op.restrict & LAB_NO_CHALLENGE != 0) {
            self.slots[slot as usize].cant_challenge = 1;
        }
        if timed {
            self.timed_restrict(slot, op.restrict, op.dur);
        } else if op.restrict & (LAB_NO_CHALLENGE_DAMAGE | LAB_NO_DAMAGE_CHALLENGING) != 0 {
            // "Takes no damage while challenging this turn" (Pushing Boundaries): a row to the end
            // of this turn (durations.py `add_timed` "this_turn").
            self.timed_restrict(slot, op.restrict & (LAB_NO_CHALLENGE_DAMAGE | LAB_NO_DAMAGE_CHALLENGING), 0);
        }
        // Every such permission in the catalog lasts this turn.
        if op.flags & F_MAY_CHALLENGE_READY != 0 {
            self.slots[slot as usize].may_challenge_ready = 1;
        }
    }

    /// Python durations as timed rows: "until the start of your next turn" (`next_start`), "during
    /// their next turn" (`target_next_turn`), "at the start of their next turn" for readying
    /// (`target_next_ready`), "this challenge".
    fn timed_restrict(&mut self, slot: u8, lab_bits: u16, dur: u8) {
        let owner = self.frame.controller;
        let target_owner = self.slots[slot as usize].owner;
        let next_owner = self.clock + if self.active == owner { 2 } else { 1 };
        let next_target = self.clock + if self.active == target_owner { 2 } else { 1 };
        let mut bits = 0u8;
        for (lab, r) in [
            (LAB_NO_QUEST, RESTRICT_QUEST),
            (LAB_NO_CHALLENGE, RESTRICT_CHALLENGE),
            (LAB_NO_BE_CHALLENGED, RESTRICT_BE_CHALLENGED),
            (LAB_NO_SING, RESTRICT_SING),
            (LAB_NO_READY, RESTRICT_READY),
            (LAB_NO_CHALLENGE_DAMAGE, RESTRICT_CHALLENGE_DAMAGE),
            (LAB_NO_DAMAGE_CHALLENGING, RESTRICT_DAMAGE_CHALLENGING),
        ] {
            if lab_bits & lab != 0 {
                bits |= r;
            }
        }
        match dur {
            0 => self.add_referee_effect(Some(slot), bits, 0, 0, 0, 0, true, 0, self.clock, UNTIL_END, None),
            1 => self.add_referee_effect(Some(slot), bits, 0, 0, 0, 0, true, 0, next_owner, UNTIL_START, None),
            2 => self.add_referee_effect(Some(slot), bits, 0, 0, 0, 0, false, next_target, next_target, UNTIL_END, None),
            3 => {
                if bits & RESTRICT_READY != 0 {
                    // Only that ready step: `do_ready` uses `cant_ready` up.
                    self.slots[slot as usize].cant_ready = 1;
                }
                let rest = bits & !RESTRICT_READY;
                if rest != 0 {
                    self.add_referee_effect(Some(slot), rest, 0, 0, 0, 0, false, next_target, next_target, UNTIL_READY, None);
                }
            }
            4 => self.add_referee_effect(Some(slot), bits, 0, 0, 0, 0, true, 0, self.clock, UNTIL_CHALLENGE, None),
            _ => {}
        }
    }

    fn grant_kw(&mut self, slot: u8, op: LabOp, this_turn: bool) {
        // durations.py `add_timed`: a keyword the card can't gain right now isn't granted.
        let kw = op.kw & !self.lab_cannot_gain(slot);
        if kw == 0 {
            return;
        }
        // Singer gained without a number (Ancestral Guitar: "Chosen character gains Singer") is
        // still the keyword (8.11; engine.py `keywords` keeps `Singer: 0`), kept as its keyword bit
        // so "a character with Singer" counts it (`slot_has_kw`). Its singing value stays the
        // character's cost (`sing_value`). Singer doesn't stack: like the other keywords without
        // "+N", the grant ceases to exist once the character also has Singer printed or from a
        // static ability (rule 8.1.2, `settle_keywords`).
        //
        // A numbered Singer (no Core card grants one this way, D13 item 3) keeps its number: Singer
        // N means the character can sing "as though they had cost N" (8.11.1). "This turn" keeps
        // it in `singer_turn`, which `sing_value` reads and `settle_keywords` ends with the bit
        // (8.1.2). A longer duration has no store for the number, so it stops instead of becoming
        // a numberless Singer.
        let flags = kw & (0x03ff | KW_SINGER_BIT);
        let n = op.kw_n.max(1);
        let singer_n = if kw & KW_SINGER_BIT != 0 { op.kw_n.max(0) } else { 0 };
        assert!(
            this_turn || singer_n == 0,
            "D13 item 3: a numbered Singer lasting past this turn (8.11.1, 8.1.2) has no store for its number"
        );
        let p = &mut self.slots[slot as usize];
        if this_turn {
            p.grant_turn |= flags;
            if singer_n > 0 {
                p.singer_turn = p.singer_turn.max(singer_n);
            }
            if kw & (1 << 10) != 0 {
                p.challenger_turn = p.challenger_turn.saturating_add(n);
            }
            if kw & (1 << 11) != 0 {
                p.resist_turn = p.resist_turn.saturating_add(n);
            }
        } else {
            let i = self.frame.controller as usize;
            p.grant_long[i] |= flags;
            // Challenger +N until the start of your next turn keeps its number (Angela - Night
            // Warrior: "give chosen character Challenger +2 and Resist +2 until the start of your
            // next turn"; engine.py `keywords` adds up the timed rows).
            if kw & (1 << 10) != 0 {
                p.challenger_long[i] = p.challenger_long[i].saturating_add(n);
            }
            if kw & (1 << 11) != 0 {
                p.resist_long[i] = p.resist_long[i].saturating_add(n);
            }
        }
    }

    fn push_aura(&mut self, slot: u8, op: LabOp, who: u8) {
        let phase = match op.dur {
            4 => 4,
            2 => 3,
            _ => 2,
        };
        // An aura row has no singing bonus (8.11.3): only "this turn" keeps one (`lab_apply`,
        // `sing_bonus_turn`). No Core program gives one for another duration (D13 item 3).
        assert!(
            op.singing_bonus == 0,
            "D13 item 3: a singing bonus lasting past this turn (8.11.3) has no store; only \"this turn\" is kept"
        );
        let stat = if op.d_str != 0 { 1 } else if op.d_wp != 0 { 2 } else if op.d_lore != 0 { 3 } else { 0 };
        let amt = if op.d_str != 0 { op.d_str as i8 } else if op.d_wp != 0 { op.d_wp as i8 } else { op.d_lore as i8 };
        self.push_aura_row(slot, stat, amt, op.kw, op.kw_n, phase, who);
    }

    /// A timed row on the card in `slot` (`Aura`): a change of one stat (`stat` 1 ¤, 2 ⛉, 3 ◊, 0
    /// none, by `amt`), keywords (`kw`, a numbered keyword's amount in `kw_n`), ending at `phase`
    /// (4 "this challenge"; 3 "during their next turn", with the end of `who`'s turn; 2 the start
    /// of the next turn). The lab's `push_aura` and the native `apply_buff` / `apply_grant`
    /// "during their next turn" (D15) both make their rows here.
    ///
    /// "During their next turn" (`who` is the target's player) applies only in that player's next
    /// turn (rule 6.1.13.1; durations.py `add_timed`: `active_turn` = `next_target`): it waits
    /// until then. John Silver - Alien Pirate's Reckless and the Adventurous of Cobra Bubbles -
    /// Dedicated Official, This Growing Pressure, Ariel - Curious Traveler and Gaston - Frightful
    /// Bully applied for the rest of the granting turn.
    ///
    /// Keywords the card can't gain are left out (durations.py `add_timed`; B03 reading (A),
    /// checked when the card gains the keyword, which both engines keep), and a numbered keyword
    /// keeps its number (`lab_aura_sum`, `lab_aura_amount`). A row in force gains them now; a row
    /// waiting for its turn gives nothing before that turn (6.1.13.1), so it is checked when it
    /// starts applying (`finish_ready_step`), not now (D15: a "can't gain" rule gone by then took
    /// the keyword away, and one that arrived since didn't).
    fn push_aura_row(&mut self, slot: u8, stat: u8, amt: i8, kw: u16, kw_n: i8, phase: u8, who: u8) {
        let start = if phase == 3 { self.clock + if self.active == who { 2 } else { 1 } } else { 0 };
        let kw = if start == 0 { kw & !self.lab_cannot_gain(slot) } else { kw };
        // Every row is kept (no limit: D07; the 16-row table dropped the seventeenth live one).
        self.trail.timed.push(Aura { slot, stat, amt, kw, kw_n, phase, who, start });
    }

    fn lab_discount(&mut self, op: LabOp) {
        // Every discount is kept, however many are pending (`push_reduction`; a 9th used to be
        // dropped, D07).
        // cost_patterns.py `start_cost_pattern`: `named_payment_modifier` discounts only cards with
        // the name its reveal cost bound (Python raises without one).
        let name = if op.kind == OpKind::NamedPaymentModifier { self.frame.revealed_name } else { 0 };
        if op.kind == OpKind::NamedPaymentModifier && name == 0 {
            return;
        }
        // Python `payment_modifier` (resolution.py) keeps the op's filter and `shift_only`.
        self.push_reduction(Reduction {
            player: self.frame.controller,
            amt: self.lab_amount(op).max(0) as u8,
            kind: Kind::Any,
            filt: op.filt,
            shift_only: op.shift_only,
            name,
        });
    }

    /// Python `card_matches` on a payment modifier's filter (Buzz's Arm: "the next action or
    /// item"; `lab_card_ok` reads its `any_of`). 0 matches every card.
    fn lab_pay_match(&self, sel: u16, card: u16) -> bool {
        sel == 0 || self.lab_card_ok(sel, card)
    }

    fn discard_hand(&mut self, player: u8) {
        let n = self.players[player as usize].hand_len;
        for _ in 0..n {
            if let Some((card, dser)) = self.discard_from_hand(player, 0) {
                self.note_discarded(player, card, dser);
            }
        }
    }

    fn draw_bottom(&mut self, player: u8) {
        let p = &self.players[player as usize];
        // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
        if p.deck_len == 0 || p.hand_len as usize >= MAX_ZONE {
            return;
        }
        // A draw (Merlin - Envisioning the Future, from the bottom): its owner sees it; the other
        // player knows it only if they knew the bottom card (knowledge.rs).
        let kn = self.know_deck_out(player, 0, Out::seen_by(Kn::only(player), KNOW_HAND));
        let p = &mut self.players[player as usize];
        let card = p.deck[0];
        for i in 0..(p.deck_len as usize - 1) {
            p.deck[i] = p.deck[i + 1];
        }
        p.deck_len -= 1;
        let h = p.hand_len as usize;
        self.know_hand_in(player, h, card, kn);
        let p = &mut self.players[player as usize];
        p.hand[h] = card;
        p.hand_len += 1;
        self.note(EV_DRAW, player, EMPTY);
    }

    fn all_chars(&self) -> Vec<u8> {
        (0..MAX_SLOTS)
            .filter(|s| self.occupied[*s] && self.is_character(*s as u8))
            .map(|s| s as u8)
            .collect()
    }

    /// Discard `k` cards at random from a player's hand; returns how many were discarded and how
    /// many of them were actions. `batch` follows engine.py `discard_hand_cards` (cards in hand
    /// order); otherwise the cards go in the order drawn (zone_rules.py `zone_random_discard`).
    /// Either way every card enters the discard before any of the "discarded" events. In the
    /// lockstep harness `random_hint` holds the cards Python's random draw took, and those are
    /// picked first, so both engines discard the same cards.
    fn random_discard(&mut self, player: u8, k: u8, batch: bool) -> (u8, u8) {
        let n = self.players[player as usize].hand_len as usize;
        let k = (k as usize).min(n);
        let mut picks: Vec<usize> = Vec::with_capacity(k);
        for _ in 0..k {
            let mut chosen = None;
            if let Some(hint) = self.random_hint.as_mut() {
                let want = &mut hint[player as usize];
                for i in 0..n {
                    if picks.contains(&i) {
                        continue;
                    }
                    let c = self.players[player as usize].hand[i];
                    if let Some(pos) = want.iter().position(|&w| w == c) {
                        want.swap_remove(pos);
                        chosen = Some(i);
                        break;
                    }
                }
            }
            let i = match chosen {
                Some(i) => i,
                None => {
                    let free: Vec<usize> = (0..n).filter(|i| !picks.contains(i)).collect();
                    free[self.rng.gen_index(free.len())]
                }
            };
            picks.push(i);
        }
        // With each card's `hand_ser`: a card that came from the discard continues its trips there
        // (`link_trip`, rule 6.1.6).
        let mut cards: Vec<(usize, u16, u16)> = picks
            .iter()
            .map(|&i| (i, self.players[player as usize].hand[i], self.players[player as usize].hand_ser[i]))
            .collect();
        if batch {
            cards.sort_unstable_by_key(|&(i, _, _)| i);
        }
        let mut gone: Vec<usize> = picks.clone();
        gone.sort_unstable_by(|a, b| b.cmp(a));
        for i in gone {
            // Discarded at random: each is public as it goes to the discard.
            self.take_hand(player, i as u8, Out::PUBLIC);
        }
        let mut actions = 0u8;
        let mut sers = Vec::with_capacity(cards.len());
        for &(_, card, hser) in &cards {
            if self.db.cards[card as usize].ctype == CType::Action {
                actions += 1;
            }
            let ser = self.push_discard_ser(player, card);
            self.link_trip(ser, hser);
            sers.push(ser);
        }
        for (&(_, card, _), &ser) in cards.iter().zip(&sers) {
            self.note_discarded(player, card, ser);
        }
        (k as u8, actions)
    }

    /// "Discarded" with its card (events.py `_emit(s,'discarded',owner,card=cid)`), so listeners
    /// that test the discarded card (Rapunzel & Flynn Rider - Unlikely Pair) and the turn history
    /// see the real card.
    fn note_discarded(&mut self, player: u8, card: u16, ser: u16) {
        let saved = (self.trail.ev_card, self.trail.ev_ser);
        (self.trail.ev_card, self.trail.ev_ser) = (card, ser);
        self.note(EV_DISCARDED, player, EMPTY);
        (self.trail.ev_card, self.trail.ev_ser) = saved;
    }

    fn lab_who(&self, side: u8) -> u8 {
        match side {
            2 => 1 - self.frame.controller,
            4 => self.active,
            // resolution.py `discard_player` / zone_rules.py `_zone_seat`: any other side is
            // the non-active player.
            SIDE_NONACTIVE => 1 - self.active,
            0 | 3 => self.frame.controller,
            _ => self.frame.controller,
        }
    }

    fn lab_amount(&self, op: LabOp) -> i16 {
        if op.qty != 0 {
            self.lab_qty(op.qty, self.frame.controller, self.frame.source)
        } else {
            op.amount
        }
    }

    fn lab_qty(&self, id: u16, owner: u8, source: u8) -> i16 {
        let Some(q) = self.db.lab.qtys.get(id as usize) else {
            return 0;
        };
        match *q {
            Qty::Num(n) => n,
            Qty::Mul(f, inner) => f.saturating_mul(self.lab_qty(inner, owner, source)),
            Qty::Min(a, b) => self.lab_qty(a, owner, source).min(self.lab_qty(b, owner, source)),
            Qty::Add(a, b) => self.lab_qty(a, owner, source).saturating_add(self.lab_qty(b, owner, source)),
            Qty::SourceStat(stat) => self.source_stat(source, stat),
            // Its damage and the cards under it are its state: read now, or, for an ability its
            // own leaving triggered, as it left (`departed_state`; Goofy - Ghost of Jacob Marley:
            // "for each card that was under him").
            Qty::SourceDamage => {
                if self.live_src(source) {
                    self.slots[source as usize].damage as i16
                } else {
                    self.departed_state(source).map_or(0, |snap| snap.damage as i16)
                }
            }
            Qty::Under => {
                if self.live_src(source) {
                    self.slots[source as usize].under_len as i16
                } else {
                    self.departed_state(source).map_or(0, |snap| snap.under as i16)
                }
            }
            Qty::Ctx(1) => self.frame.removed as i16,
            // events.py `_emit`: `event_under_count`, how many cards were under the event's card
            // when the event happened (Donald Duck - Fred Honeywell's WELL WISHES: "draw a card
            // for each card that was under them"), kept with the trigger (`BagItem::ev_under`).
            Qty::Ctx(2) => self.frame.ev_under as i16,
            Qty::Ctx(3) => self.frame.lost as i16,
            Qty::Ctx(9) => self.frame.disc_actions as i16,
            Qty::Ctx(10) => self.frame.milled_items as i16,
            Qty::Ctx(33) => self.frame.ev_amount as i16,
            Qty::Ctx(k @ 4..=8) => {
                let t = self.frame.last_target;
                if t == EMPTY || !self.occupied[t as usize] {
                    return 0;
                }
                match k {
                    4 => self.strength_of(t).max(0),
                    5 => self.willpower_of(t),
                    6 => self.lore_of(t).max(0),
                    7 => self.slots[t as usize].damage as i16,
                    _ => self.slots[t as usize].under_len as i16,
                }
            }
            Qty::Ctx(_) => 0,
            Qty::Count(ix) | Qty::Board(ix) | Qty::Hist(ix) => self.lab_count(ix, owner, source),
            Qty::Player(side, field) => self.player_value(self.side_player(side, owner), field),
        }
    }

    fn side_player(&self, side: u8, owner: u8) -> u8 {
        match side {
            2 => 1 - owner,
            0 => owner,
            _ => owner,
        }
    }

    fn player_value(&self, player: u8, field: u8) -> i16 {
        let p = &self.players[player as usize];
        match field {
            2 => p.ink_len as i16,
            3 => p.hand_len as i16,
            _ => p.lore,
        }
    }

    fn lab_count(&self, ix: u16, owner: u8, source: u8) -> i16 {
        if !self.winning_turn_count_allowed(ix, owner) {
            self.winning_turn_block();
            return 0;
        }
        let Some(spec) = self.db.lab.counts.get(ix as usize).copied() else {
            return 0;
        };
        if spec.mode == 2 {
            return self.hist_count(spec, owner, source);
        }
        let mut n = 0i16;
        // expressions.py `count` with `distinct`: how many different names or ink colors the
        // counted cards have, not how many cards.
        let mut names: Vec<u16> = Vec::new();
        let mut inks = 0u8;
        let mut tally = |n: &mut i16, card: u16| {
            match spec.distinct {
                1 => inks |= self.db.cards[card as usize].inks,
                2 => {
                    let name = self.db.cards[card as usize].name;
                    if !names.contains(&name) {
                        names.push(name);
                    }
                }
                _ => *n += 1,
            }
        };
        let seats = match spec.side {
            2 => vec![1 - owner],
            0 => vec![0, 1],
            _ => vec![owner],
        };
        for seat in seats {
            if spec.mode == 1 || spec.zone == 6 {
                for s in 0..MAX_SLOTS {
                    if !self.occupied[s] || self.slots[s].owner != seat {
                        continue;
                    }
                    if spec.other != 0 && s as u8 == source {
                        continue;
                    }
                    // "here": at the source location (Casa Madrigal, White Agony Plains).
                    if spec.at_source != 0 && (source == EMPTY || self.slots[s].at != source) {
                        continue;
                    }
                    if spec.state == 2 && self.slots[s].exerted == 0 || spec.state == 1 && self.slots[s].exerted != 0 {
                        continue;
                    }
                    if spec.state == 3 && self.slots[s].damage == 0 {
                        continue;
                    }
                    // "with a card under them" (Webby, Lena Sabrewing, Flintheart Glomgold): `_pr_board` tests
                    // `b.under`, which holds Shift bases and Boost / put-under cards alike.
                    if spec.under != 0 && self.slots[s].under_len == 0 {
                        continue;
                    }
                    if spec.filt != 0 && !self.lab_slot_ok(spec.filt, s as u8, source, owner) {
                        continue;
                    }
                    tally(&mut n, self.slots[s].card);
                }
            } else {
                let p = &self.players[seat as usize];
                let (zone, len) = match spec.zone {
                    1 => (&p.hand[..], p.hand_len),
                    2 => (&p.discard[..], p.discard_len),
                    3 => (&p.ink[..], p.ink_len),
                    _ => (&p.deck[..], p.deck_len),
                };
                for i in 0..len {
                    if spec.filt == 0 || self.lab_card_ok(spec.filt, zone[i as usize]) {
                        tally(&mut n, zone[i as usize]);
                    }
                }
            }
        }
        match spec.distinct {
            1 => inks.count_ones() as i16,
            2 => names.len() as i16,
            _ => n,
        }
    }

    fn hist_count(&self, spec: CountSpec, owner: u8, source: u8) -> i16 {
        // The source's card, as a row names it: its slot and its entry into play (`Perm::seq`;
        // Python compares the row's uid). A card that leaves play becomes a new card (rule 7.1.6),
        // so a card that held the slot earlier this turn is another card (6.1.6): its rows are
        // neither "this character's" (Willie the Giant - Ghost of Christmas Present: "unless you
        // put a card under him this turn") nor left out by "another" (Judy Hopps - Always
        // Vigilant: "if you played another character this turn"). While an ability resolves, its
        // source is the card it was put in the bag for (`Frame::src_seq`), even once that card has
        // left play (as `live_src` reads it); otherwise the card in the slot, or the last card
        // that left it (`departed_snap`).
        let ix = source as usize;
        let (src_seq, src_card) = if source == EMPTY || ix >= MAX_SLOTS {
            (u16::MAX, u16::MAX)
        } else {
            let seq = if self.frame.active && source == self.frame.source && self.frame.src_seq != u16::MAX && !in_static() {
                self.frame.src_seq
            } else if self.occupied[ix] {
                self.slots[ix].seq
            } else if self.trail.gone[ix] != u16::MAX {
                self.trail.snap[ix].seq
            } else {
                u16::MAX
            };
            // The card itself: a Shift card is put "on top of another character" (8.10.1) and keeps
            // its slot and entry, and the card under it is still another card (6.1.6). Python's
            // "other" compares the row's `card_instance` too.
            let card = if self.occupied[ix] && self.slots[ix].seq == seq {
                self.slots[ix].card
            } else if self.trail.gone[ix] != u16::MAX && self.trail.snap[ix].seq == seq {
                self.trail.gone[ix]
            } else {
                u16::MAX
            };
            (seq, card)
        };
        // Which cards of the stack the rows are about (`Hist::name`, the physical card each row was
        // written about). With the stack still in play: the ability's own card is the one it was put
        // in the bag for (`Frame::src_lim`) while it resolves, else the card on top. It is on top,
        // covered by a card shifted onto it since (`stack_read`), or gone from the stack (a returned
        // Temporary card, a new card: 7.1.6). A row written by a card that has left play since is
        // another card's (7.1.6, D05 part (3) site 4). A stack that has left play reads as before.
        let in_stack = source != EMPTY && ix < MAX_SLOTS && self.occupied[ix] && self.slots[ix].seq == src_seq;
        let own_frame = self.frame.active && source == self.frame.source && self.frame.src_seq != u16::MAX && !in_static();
        let top_name = if in_stack { self.lim_id(source) } else { 0 };
        let card_name = if !in_stack {
            0
        } else if own_frame && self.frame.src_lim != 0 {
            self.frame.src_lim
        } else {
            top_name
        };
        let covered = card_name != 0 && card_name != top_name && self.lim_in_stack(source, card_name);
        let gone = card_name != 0 && !self.lim_in_stack(source, card_name);
        let name_card = if in_stack { self.stack_card_named(source, card_name).unwrap_or(src_card) } else { src_card };
        // That card's mark (`Hist::top`, kept per physical card): a card shifted onto the stack gets a
        // higher mark than every card under it. A card under it is another card even when it is
        // another copy of the same card (6.1.6, 8.10.1): Judy Hopps - Always Vigilant shifted onto a
        // copy played this turn finds that copy's play.
        let src_top = if (spec.other != 0 || spec.source != 0) && source != EMPTY {
            self.card_mark(source, src_seq, card_name, name_card)
        } else {
            0
        };
        // A row about the ability's own card: by name where both are known, else (a stack that has
        // left play, or a row the position loader recorded about a card a Shift covered later) by
        // mark and card, as before.
        let own_card = |h: &Hist| -> bool {
            h.slot == source
                && h.seq == src_seq
                && if card_name != 0 && h.name != 0 { h.name == card_name } else { h.top == src_top && (name_card == u16::MAX || h.card == name_card) }
        };
        // A row about the stack written by a card still in it (one of unknown name, the loader's, is
        // taken for one).
        let by_stack = |h: &Hist| -> bool { h.slot == source && h.seq == src_seq && (h.name == 0 || self.lim_in_stack(source, h.name)) };
        // "This character": the stack's rows (a Shift keeps the slot and entry, as Python's uid
        // follows the stack), less those of a card that has left it since. For an ability whose card
        // was covered by a Shift while it waited, the reading `stack_read` names; for one whose card
        // has left the stack, that card's own rows.
        let this_rows = |h: &Hist| -> bool {
            if !in_stack {
                h.slot == source && h.seq == src_seq
            } else if gone {
                own_card(h)
            } else if covered && !stack_read() {
                own_card(h) || (by_stack(h) && h.top < src_top)
            } else {
                by_stack(h)
            }
        };
        // "Another"/"other" leaves out the ability's own card (6.1.6): for a covered card, every card
        // of its stack under the reading `stack_read` names.
        let not_other = |h: &Hist| -> bool { if covered && stack_read() { this_rows(h) } else { own_card(h) } };
        // An action's own effect (it is the first card in the Play zone, whose effects
        // `start_limbo` has started; not a listener's condition, read `in_static`): the physical
        // card's own earlier trips to the discard this turn are not "other" cards (rule 6.1.6;
        // RULES-CHECK B32: Firefly Swarm cast, returned to the hand and cast again). Another copy's
        // trips are other cards.
        let own: Vec<u16> = if spec.other != 0
            && source == EMPTY
            && self.frame.active
            && self.frame.lab
            && !in_static()
            && self.limbo_n > 0
            && self.limbo[0].next > 0
        {
            self.own_trips(self.limbo[0].ser)
        } else {
            Vec::new()
        };
        let mut n = 0i16;
        for h in self.turn_hist() {
            if spec.event != 255 && h.ev != spec.event {
                continue;
            }
            if spec.side == 1 && h.player != owner || spec.side == 2 && h.player == owner {
                continue;
            }
            // "This character": the stack's rows (`this_rows`).
            if spec.source != 0 && !this_rows(&h) {
                continue;
            }
            // predicate_rules.py `pr_history_count`: "other" leaves out the rows of the source's own
            // card. An action's source has no place in play, and while its effect resolves the card
            // is in the Play zone (6.7.1.2), so this trip isn't in any row yet (Firefly Swarm: "If 2
            // or more other cards were put into your discard this turn"); its earlier trips this
            // turn are its own rows.
            if spec.other != 0 && source != EMPTY && not_other(&h) {
                continue;
            }
            if h.ser != 0 && own.contains(&h.ser) {
                continue;
            }
            // predicate_rules.py `pr_history_count`: `by_owner` rows are the counting player's doing.
            if spec.by_owner != 0 && h.by != owner {
                continue;
            }
            if spec.filt != 0 && h.card != 0 && !self.lab_card_ok(spec.filt, h.card) {
                continue;
            }
            n += 1;
        }
        n
    }

    fn lab_pred(&self, id: u16, owner: u8, source: u8) -> bool {
        if id == 0 {
            return true;
        }
        let Some(pred) = self.db.lab.preds.get(id as usize) else {
            return true;
        };
        match *pred {
            Pred::Yes => true,
            Pred::Not(i) => !self.lab_pred(i, owner, source),
            Pred::And(a, b) => self.lab_pred(a, owner, source) && self.lab_pred(b, owner, source),
            Pred::Or(a, b) => self.lab_pred(a, owner, source) || self.lab_pred(b, owner, source),
            Pred::Cmp(l, r, cmp) => {
                let a = self.lab_qty(l, owner, source);
                let b = self.lab_qty(r, owner, source);
                match cmp {
                    1 => a <= b,
                    2 => a > b,
                    3 => a < b,
                    4 => a == b,
                    _ => a >= b,
                }
            }
            // engine.py `condition_holds`: the source's state as it is now (6.2.4: "if this
            // character is exerted", "if there's a card under this character"); a card that left
            // play has none. Only an ability its own leaving triggered reads the state it had,
            // as its past-tense text asks (`departed_state`; Merlin - Completing His Research:
            // "When this character is banished in a challenge, if he had a card under him, draw
            // 2 cards").
            Pred::HasUnder => match self.live_src(source) {
                true => self.slots[source as usize].under_len > 0,
                false => self.departed_state(source).is_some_and(|snap| snap.under > 0),
            },
            Pred::Undamaged => match self.live_src(source) {
                true => self.slots[source as usize].damage == 0,
                false => self.departed_state(source).is_some_and(|snap| snap.damage == 0),
            },
            Pred::Damaged => match self.live_src(source) {
                true => self.slots[source as usize].damage > 0,
                false => self.departed_state(source).is_some_and(|snap| snap.damage > 0),
            },
            Pred::AtLoc => match self.live_src(source) {
                true => self.slots[source as usize].at != EMPTY,
                false => self.departed_state(source).is_some_and(|snap| snap.flags & SNAP_AT != 0),
            },
            // How the card was played stays true of it after it left play.
            Pred::Shifted => match self.live_src(source) {
                true => self.has_faceup_under(source),
                false => self.departed_snap(source).is_some_and(|snap| snap.flags & SNAP_SHIFTED != 0),
            },
            Pred::Exerted => match self.live_src(source) {
                true => self.slots[source as usize].exerted != 0,
                false => self.departed_state(source).is_some_and(|snap| snap.flags & SNAP_EXERTED != 0),
            },
            // Not while the Ready step readies (3.2.1.1 before 3.2.1.2): `your_turn_effects_apply`.
            Pred::YourTurn => self.active == owner && self.your_turn_effects_apply(),
            Pred::OppTurn => self.active != owner,
            Pred::OppHand => self.players[(1 - owner) as usize].hand_len > self.players[owner as usize].hand_len,
            Pred::HasDrop => self.players[owner as usize].ink_drops > 0,
            // "All cards in your inkwell are exerted" (RULES-DECISIONS section 13): a card in an
            // inkwell is either ready or exerted (5.1.2.4, 5.1.1.1, 5.1.1.2), so the condition is
            // the game state "no card in your inkwell is ready" (6.1.15), true for an empty inkwell
            // too, as the rules' own "all" conditions hold when there is nothing to check (4.5.3,
            // 3.2.3.2, 4.6.5, 4.6.7, 4.7.5). Ink drops are counters, not cards (1.13.2), so they
            // don't count either way.
            Pred::InkExerted => self.players[owner as usize].ready_ink() == 0,
            // engine.py `condition_holds`: an action's own context says whether it was played with
            // an ink drop (Jousting Match: "If you removed an ink drop to play this action").
            Pred::PlayedDrop if source == EMPTY => self.frame.action_drop,
            // How a card was played stays true of it once it has left play (the departure
            // snapshot): Madam Mim - Resourceful Trickster's UPPER HAND and Wasabi - Future
            // Thinker's SAFETY FIRST ("if you removed an ink drop to play her / him") after the card
            // left play.
            Pred::PlayedDrop => match self.live_src(source) {
                true => self.slots[source as usize].played_drop != 0,
                false => self.departed_snap(source).is_some_and(|snap| snap.flags & SNAP_DROP != 0),
            },
            Pred::HighestCost => self.highest_cost(owner, source),
            // predicate_rules.py `pr_source_sung`: the action's context `sang_this_song`.
            Pred::Sung => self.trail.sang != 0,
            // predicate_rules.py `pr_had_exerted_here`: The Frozen Vine - Monstrous Plant's
            // past-tense "if there was an exerted character here", on its own banishing, reads the
            // characters that were at it as it left (`departed_state`).
            Pred::ExertedHere => match self.live_src(source) {
                true => self.exerted_here(source),
                false => self.departed_state(source).is_some_and(|snap| snap.flags & SNAP_EXERTED_HERE != 0),
            },
            Pred::UniqueName(ty) => {
                if !self.winning_turn_frame_event_public() { self.winning_turn_block(); false }
                else { self.event_name_unique(owner, ty) }
            },
            Pred::NameInDiscard => {
                if !self.winning_turn_frame_event_public() { self.winning_turn_block(); false }
                else { self.event_name_in_discard(owner) }
            },
            Pred::Challenged => self.is_challenged(source),
            Pred::History(ix) => self.lab_count(ix, owner, source) > 0,
            Pred::PlayerCmp(field) => self.player_value(1 - owner, field) > self.player_value(owner, field),
            Pred::DiscardSong => (0..self.players[owner as usize].discard_len).any(|i| {
                self.db.cards[self.players[owner as usize].discard[i as usize] as usize].is_song
            }),
            Pred::Bound(bound, filter) => {
                if self.winning_turn_audit.is_some() && bound == BOUND_UNDER {
                    self.winning_turn_block();
                    false
                } else {
                    self.bound_cards_match(bound, filter, source)
                }
            },
        }
    }

    /// `Pred::Bound`: one of the cards a play instruction is bound to matches `filter` (Python
    /// `bound_play_condition_holds`; rules 6.7.2.1, 6.1.16.2). The "if" is about those cards
    /// themselves, the cards the play reads (`pr_exact_ok`, `pr_under_left`):
    /// - `BOUND_RECOVERED`: the card this ability's `recover` returned (`Frame::rec_card`); with
    ///   none returned there is no "that character", so the "if" is false;
    /// - `BOUND_DISCARDED`: the cards this ability's discard choice put into a discard, found
    ///   there by their discard serials (`discarded_this_way`, which stops the engine past the 4
    ///   the frame keeps); nothing discarded: false. Nothing else resolves between that discard and
    ///   this "if" (an ability triggered meanwhile waits in the bag until this one has fully
    ///   resolved: 7.7.3.1, 7.7.4.2), so they are still there;
    /// - `BOUND_UNDER`: the cards that were under the source as it left play (`departed_snap`:
    ///   `Snap::cards`, `Snap::under` of them), wherever they are now, however many other piles
    ///   left play with it.
    fn bound_cards_match(&self, bound: u8, filter: u16, source: u8) -> bool {
        let hit = |c: u16| self.card_matches(filter, c, false);
        match bound {
            BOUND_RECOVERED => self.frame.rec_card != u16::MAX && hit(self.frame.rec_card),
            BOUND_DISCARDED => self.discarded_this_way().iter().any(|&ser| {
                ser != 0
                    && (0..2u8).any(|p| {
                        (0..self.players[p as usize].discard_len as usize)
                            .any(|i| self.disc_ser_at(p, i) == ser && hit(self.players[p as usize].discard[i]))
                    })
            }),
            BOUND_UNDER => self.departed_snap(source).is_some_and(|snap| snap.cards.iter().take(snap.under as usize).any(|&c| hit(c))),
            _ => true,
        }
    }

    /// predicate_rules.py `pr_unique_event_name` (Ariel - Collector of Oddities, ONE OF A KIND, and
    /// Spyglass Hat, HAT COUTURE: "if the item you played has a different name than each other item
    /// you have in play"): no other card of that type its controller has in play has a name of the
    /// card just played (rules 5.2.6, 5.2.6.1). The card played is the event's card and subject
    /// (`frame.ev_card`, `frame.subject`, set before the "if" is checked as the ability resolves,
    /// 6.2.4).
    fn event_name_unique(&self, owner: u8, ty: u8) -> bool {
        let card = self.frame.ev_card;
        if card == u16::MAX {
            return false;
        }
        let played = self.frame.subject;
        !(0..MAX_SLOTS).any(|s| {
            self.occupied[s]
                && s as u8 != played
                && self.slots[s].owner == owner
                && self.type_bit_of(s as u8) == ty
                && self.share_a_name(self.slots[s].card, card)
        })
    }

    /// predicate_rules.py `pr_event_name_in_discard` (Jukebox, ON REPEAT: "whenever you play a
    /// song, if it has the same name as another card in your discard"): a card in its controller's
    /// discard other than the card played has one of its names (5.2.6, 5.2.6.1). By the time this
    /// "if" is checked (6.2.4) the song has resolved and left the Play zone (4.3.3.2, 5.4.1.2,
    /// 6.7.1.2). Into the discard, it is "it", not "another" card (6.1.6; 7.1.6: "Some abilities
    /// and effects may still refer to the card in its new zone"); put elsewhere instead, as Max
    /// Goof - Chart Topper and Lady Tremaine - Sinister Socialite put it "on the bottom of your deck
    /// instead of into your discard" (1.2.1, 6.5), every card in the discard is another card.
    /// Copies share a card id, so the song is told apart by the discard serial its play was
    /// announced with (`frame.ev_ser`, `play_ser`), as Python tells it by the card's `instance`:
    /// only the card with that serial is skipped. It used to skip one card with the song's id
    /// whenever there was one, so a song on the bottom of the deck with exactly one other copy in
    /// the discard read false (A03).
    fn event_name_in_discard(&self, owner: u8) -> bool {
        let card = self.frame.ev_card;
        if card == u16::MAX {
            return false;
        }
        // Discard serials are never 0, so with no serial known (0) no card is skipped.
        let ser = self.frame.ev_ser;
        let p = &self.players[owner as usize];
        (0..p.discard_len as usize).any(|i| self.disc_ser_at(owner, i) != ser && self.share_a_name(p.discard[i], card))
    }

    /// Python `pr_highest_cost`: "you have a character in play with the highest cost, or tied for
    /// the highest cost", counting every character in play on both sides.
    fn highest_cost(&self, owner: u8, _source: u8) -> bool {
        let chars = (0..MAX_SLOTS).filter(|s| self.occupied[*s] && self.is_character(*s as u8));
        let Some(top) = chars.clone().map(|s| self.db.cards[self.slots[s].card as usize].cost).max() else {
            return false;
        };
        chars.into_iter().any(|s| self.slots[s].owner == owner && self.db.cards[self.slots[s].card as usize].cost == top)
    }

    /// expressions.py `source_stat`: the source's stat as engine.py `stat` gives it. Every
    /// modifier counts, continuous and timed ones too, and Challenger while it challenges (rule
    /// 6.6.1.2: all modifiers combine; 8.5.1, Challenger +N: "While this character is challenging,
    /// they get +N ¤", until the challenge's bag is empty, 4.6.7, so Wasabi - Called into Battle's
    /// TWIN BLADES, resolving in that bag, counts it); a negative ¤ or ◊ counts as 0 (6.6.2,
    /// 6.6.3). Mulan - Resourceful Recruit: "gain lore equal to her ¤, to a maximum of 6 lore".
    /// Once the source has left play it reads the value it had as it left (the departure
    /// snapshot's `source_strength`, `source_willpower`, `source_lore`; rule 6.7.7, last known
    /// information, recorded by `note_departed` however it left), and its ink cost, which 6.7.7
    /// lists among the characteristics too (Python's snapshot has no cost and reads 0; no Core
    /// program reads a departed source's cost). Only the card that was the source counts: a card
    /// played into the place it left is not it (`departed_snap`, `live_src`). It used to read the
    /// printed stat plus this turn's modifiers only, and 0 for a source that had left play.
    fn source_stat(&self, slot: u8, stat: u8) -> i16 {
        // The departed card and its facts together (`departed_rec`): its cost is that card's, not
        // the cost of a later card that left the same place (7.1.6; D03).
        if let Some((card, snap)) = self.departed_rec(slot) {
            return match stat {
                1 => snap.strength as i16,
                2 => snap.willpower as i16,
                3 => snap.lore as i16,
                4 => self.db.cards[card as usize].cost as i16,
                _ => 0,
            };
        }
        if !self.live_src(slot) {
            return 0;
        }
        self.live_stat(slot, stat)
    }

    /// The stat of the card in play in `slot` as engine.py `stat` gives it (`source_stat`).
    fn live_stat(&self, slot: u8, stat: u8) -> i16 {
        match stat {
            2 => self.willpower_of(slot),
            3 => self.lore_of(slot).max(0),
            4 => self.db.cards[self.slots[slot as usize].card as usize].cost as i16,
            // `strength_of` counts Challenger while the character is challenging (8.5.1, 4.6.7).
            _ => self.strength_of(slot).max(0),
        }
    }

    fn lab_targets(&self, sel: u16, owner: u8, source: u8) -> Vec<u8> {
        // Rule 6.1.6: "another" or "other" refers to a card the ability doesn't originate from
        // or "one that wasn't already selected by the ability" (engine.py `targets` skips the
        // resolution's `selected_targets`; Three Arrows: "Deal 2 damage to chosen character.
        // Then, you may deal 1 damage to another chosen character").
        let skip = if self.frame.active && sel != 0 { self.frame.chosen } else { 0 };
        let mut v = Vec::new();
        for s in 0..MAX_SLOTS {
            if self.lab_target_ok(sel, s as u8, source, owner, skip) {
                v.push(s as u8);
            }
        }
        v
    }

    /// `lab_slot_ok`, and an "other" selector also leaves out the cards in `skip` (`lab_targets`):
    /// engine.py `targets` tests `other` against `selected_targets` in each of a selector's
    /// `alternatives` too (`lab_slot_ok`'s `filt_alts`).
    fn lab_target_ok(&self, sel: u16, slot: u8, source: u8, owner: u8, skip: u64) -> bool {
        if skip == 0 || sel == 0 {
            return self.lab_slot_ok(sel, slot, source, owner);
        }
        let f = self.db.lab.filts[sel as usize];
        if f.alt_n > 0 {
            let alts = &self.db.lab.filt_alts[f.alt as usize..f.alt as usize + f.alt_n as usize];
            let any = alts.iter().any(|&a| self.lab_target_ok(a, slot, source, owner, skip));
            if f.alt_all == 0 || !any {
                return any;
            }
        }
        if f.other != 0 && skip & (1u64 << slot) != 0 {
            return false;
        }
        self.lab_slot_ok(sel, slot, source, owner)
    }

    fn lab_slot_ok(&self, sel: u16, slot: u8, source: u8, owner: u8) -> bool {
        if sel == 0 || !self.occupied[slot as usize] {
            return false;
        }
        let f = self.db.lab.filts[sel as usize];
        if f.alt_n > 0 {
            let alts = &self.db.lab.filt_alts[f.alt as usize..f.alt as usize + f.alt_n as usize];
            let any = alts.iter().any(|&a| self.lab_slot_ok(a, slot, source, owner));
            // engine.py `targets`: a selector's `alternatives` is the union of its children alone.
            // predicate_rules.py `_pr_definition_matches`: a filter's `any_of` must hold and so must
            // every other key (it used to answer alone).
            if f.alt_all == 0 || !any {
                return any;
            }
        }
        let card = &self.db.cards[self.slots[slot as usize].card as usize];
        // engine.py `targets`: a card one of whose printed names is in `not_names` is skipped
        // (Mor'du - Savage Cursed Prince: "exert all your characters not named Mor'du").
        if f.not_name != 0 && card.has_name(f.not_name) {
            return false;
        }
        if f.types != 0 {
            let bit = match card.ctype {
                CType::Character => TYPE_CHAR,
                CType::Item => TYPE_ITEM,
                CType::Location => TYPE_LOC,
                CType::Action => 8,
            };
            if f.types & bit == 0 {
                return false;
            }
        }
        if f.not_type != 0 {
            let bit = match card.ctype {
                CType::Character => TYPE_CHAR,
                CType::Item => TYPE_ITEM,
                CType::Location => TYPE_LOC,
                CType::Action => 8,
            };
            if f.not_type & bit != 0 {
                return false;
            }
        }
        let seat = self.slots[slot as usize].owner;
        if f.side == 1 && seat != owner || f.side == 2 && seat == owner {
            return false;
        }
        // "Another"/"other" leaves out the card the ability comes from (6.1.6) and "this
        // character" is that card: the card in `source` while it is still the card the ability
        // came from (`live_src`). A card put into that slot after the ability's card left play is
        // a new card (7.1.6), so it is "another" card and never "this" one (Mulan - Elite
        // Archer's TRIPLE SHOT, Isabela Madrigal - Perfectly in Control's FEEL BETTER).
        let own = slot == source && self.live_src(source);
        if f.other != 0 && own || f.self_only != 0 && !own {
            return false;
        }
        if f.state == 1 && self.slots[slot as usize].exerted != 0 || f.state == 2 && self.slots[slot as usize].exerted == 0 {
            return false;
        }
        if f.state == 3 && self.slots[slot as usize].damage == 0 {
            return false;
        }
        if f.stat != 0 {
            let value = match f.stat {
                2 => self.willpower_of(slot),
                3 => self.lore_of(slot),
                4 => card.cost as i16,
                _ => self.strength_of(slot),
            };
            let want = f.stat_n as i16;
            let ok = match f.cmp {
                1 => value <= want,
                2 => value > want,
                3 => value < want,
                4 => value == want,
                _ => value >= want,
            };
            if !ok {
                return false;
            }
        }
        // engine.py selectors: `b.under` holds Shift, Boost and put-under cards alike.
        if f.under != 0 && self.slots[slot as usize].under_len == 0 {
            return false;
        }
        if f.at_source != 0 && (source == EMPTY || self.slots[slot as usize].at != source) {
            return false;
        }
        if f.at_loc != 0 && self.slots[slot as usize].at == EMPTY {
            return false;
        }
        // predicate_rules.py `_pr_definition_matches` and engine.py `targets` test a card in play
        // against its live classifications (Nick Wilde - Providing Backup counts the characters
        // Chief Bogo - Calling the Shots makes Detectives).
        if f.class_id != 0 && !self.slot_has_class(slot, f.class_id) {
            return false;
        }
        if f.name_id != 0 && !card.has_name(f.name_id) && (f.name2 == 0 || !card.has_name(f.name2)) {
            return false;
        }
        if f.kw != 0 && !self.slot_has_kw(slot, f.kw) {
            return false;
        }
        if card.cost > f.max_cost || card.cost < f.min_cost || (f.exact_cost != 255 && card.cost != f.exact_cost) {
            return false;
        }
        if f.song == 1 && !card.is_song {
            return false;
        }
        if f.color != 0 && card.inks & f.color == 0 {
            return false;
        }
        true
    }

    fn lab_card_ok(&self, sel: u16, card: u16) -> bool {
        if sel == 0 || card as usize >= self.db.cards.len() {
            return sel == 0;
        }
        let f = self.db.lab.filts[sel as usize];
        // Python `card_matches` (resolution.py): `any_of` holds when one alternative matches, and
        // is ANDed with every other key; a selector's `alternatives` is their union alone. Both
        // used to be ignored here (Belle - Reflective Writer: "an item card named Belle's City
        // Guide or an action card"; Buzz's Arm: "the next action or item").
        if f.alt_n > 0 {
            let alts = &self.db.lab.filt_alts[f.alt as usize..f.alt as usize + f.alt_n as usize];
            let any = alts.iter().any(|&a| self.lab_card_ok(a, card));
            if f.alt_all == 0 || !any {
                return any;
            }
        }
        let def = &self.db.cards[card as usize];
        if f.types != 0 {
            let bit = match def.ctype {
                CType::Character => TYPE_CHAR,
                CType::Item => TYPE_ITEM,
                CType::Location => TYPE_LOC,
                CType::Action => 8,
            };
            if f.types & bit == 0 {
                return false;
            }
        }
        if f.class_id != 0 && !def.has_class(f.class_id) {
            return false;
        }
        if f.name_id != 0 && !def.has_name(f.name_id) && (f.name2 == 0 || !def.has_name(f.name2)) {
            return false;
        }
        if def.cost > f.max_cost {
            return false;
        }
        if f.song == 1 && !def.is_song {
            return false;
        }
        // The rest of Python `card_matches` (Ichabod Crane: "a character with cost 5 or more").
        if def.cost < f.min_cost || (f.exact_cost != 255 && def.cost != f.exact_cost) {
            return false;
        }
        if f.color != 0 && def.inks & f.color == 0 {
            return false;
        }
        if f.kw != 0 && !self.card_has_kw(card, f.kw) {
            return false;
        }
        true
    }

    fn lab_aura_stat(&self, slot: u8, stat: Stat) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let mut total = 0i16;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let card = self.slots[s].card;
            let Some(lix) = self.lab_ix(card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 1 {
                    continue;
                }
                let (flat, qty) = match stat {
                    Stat::Strength => (st.d_str, st.str_q),
                    Stat::Willpower => (st.d_wp, st.wp_q),
                    Stat::Lore => (st.d_lore, st.lore_q),
                };
                // Only rules that change this stat matter, tested before the rule's filter, and their
                // conditions are checked last, as in engine.py `_continuous`: Monterey Jack's condition
                // counts characters by willpower, and Donald Duck - Ruby Champion's lore bonus filters
                // on live strength, so checking them while computing that stat would never end.
                if flat == 0 && qty == 0 || !self.scope_ok(st, s as u8, slot) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                total += self.static_change(flat, qty, self.slots[s].owner, s as u8);
            }
        }
        // Timed changes in force (a "during their next turn" row only within that turn: 6.1.13.1).
        for a in &self.trail.timed {
            if !a.in_force() || a.slot != slot {
                continue;
            }
            let want = match stat {
                Stat::Strength => 1,
                Stat::Willpower => 2,
                Stat::Lore => 3,
            };
            if a.stat == want {
                total += a.amt as i16;
            }
        }
        total
    }

    fn static_change(&self, flat: i16, qty: u16, owner: u8, source: u8) -> i16 {
        if qty != 0 {
            self.lab_qty(qty, owner, source)
        } else {
            flat
        }
    }

    /// The keywords statics and timed auras give `slot`, those a `lose_and_cannot_gain` rule
    /// takes from it whatever their source (Python `rule_keywords` runs after every grant), and
    /// those a `cannot_gain` rule keeps statics from giving it (Buzz Lightyear - Grounded: "This
    /// character can't gain Evasive"): (gained, lost, can't gain). Timed grants were checked when
    /// they were made (`lab_cannot_gain`), so a grant gained earlier stays (static_rules.py
    /// `rule_keywords`: printed, granted and timed keywords are retained). Only the rules granting,
    /// taking or barring a keyword in `want` are tested, before their scope and filter (engine.py
    /// `_continuous(keyword=…)`; see `flags_only`).
    fn lab_aura_flags(&self, slot: u8, want: u16) -> (u16, u16, u16) {
        let (lasting, during, lost, cannot) = self.lab_static_parts(slot, want);
        let mut f = (lasting | during) & !cannot;
        // Timed grants in force: John Silver - Alien Pirate's "gains Reckless during their next
        // turn" gives nothing before that turn (rule 6.1.13.1).
        for a in &self.trail.timed {
            if a.in_force() && a.slot == slot {
                f |= a.kw & 0x03ff;
            }
        }
        (f, lost, cannot)
    }

    /// durations.py `settle_keywords` (rule 8.1.2): a keyword without "+N" doesn't stack, and of
    /// two effects giving it the one with the longer duration applies; the other ceases to exist.
    /// Python runs it at every check (`_check`) and after every primitive it performs
    /// (resolution.py); this runs before each game state check (`advance_inner`) and after every
    /// lab op (`run_lab`).
    ///
    /// - A keyword from a source that specifies no duration (printed: "indefinite" in 8.1.2's
    ///   example; a continuous static in play: 6.4.1) outlasts every applied grant, so the applied
    ///   grant is dropped and doesn't come back when the static's card leaves play (Eeyore - Hunny
    ///   Scholar's Ward until the start of your next turn, given while Aurora - Dreaming Guardian's
    ///   "Your other characters gain Ward" applies). "While" statics count here too: rule 6.1.13.5
    ///   gives them no end to compare, the rules leave it open (RULES-CHECK B34), and both engines
    ///   keep this behaviour.
    /// - A static that applies "during your turn" (Robin Hood - Unrivaled Archer: "During your
    ///   turn, this character gains Evasive") has a duration: it applies only within that period
    ///   (rule 6.1.13.1, Triton's example; 6.4.1 sets statics that specify a duration apart from
    ///   those lasting as long as their card is in play). Its keyword lasts until this turn ends, so
    ///   only applied grants that end by then cease to exist. One that lasts until the start of a
    ///   later turn (Stand Out: "until the start of your next turn", rule 6.1.13.3) is the longer
    ///   and applies, so Robin Hood keeps Evasive through the opponent's turn. When both end with
    ///   this turn ("this turn" Alert under Judy Hopps - Lead Detective) neither is longer; the
    ///   rules leave it open and the grant is dropped as before (B34).
    /// - Singer has no "+N" either (8.1.2; Python's `nonstack` lists it), whatever the number of
    ///   the Singer a static gives: Ancestral Guitar's "Chosen character gains Singer and counts as
    ///   having +2 cost to sing songs this turn" ceases to exist while the character has Singer
    ///   printed or from a static (Mickey Mouse - Amber Champion's FRIENDLY CHORUS, Miguel Rivera -
    ///   Street Musician's SHARE THE MUSIC: "while" statics, B34), and doesn't come back when that
    ///   static ends later in the turn. The "+2 to sing songs" is a separate effect and stays
    ///   (8.11.3, `sing_bonus_turn`).
    /// - The position loader's rows for this card (`ref_fx`) are applied grants too, except those
    ///   lasting while another card stays in play (`while_slot`, next bullet). A loaded row that
    ///   ends by the end of this turn ("this turn", "this challenge") is a short one.
    /// - A grant lasting while its source stays in play (a `ref_fx` row with a `while_slot`: The
    ///   Magic Feather's NOW YOU CAN FLY!, "While this item is in play, that character gains
    ///   Evasive"; Bunch of Balloons' FLOAT AWAY for a location; the loader's rows of Python's
    ///   "source" duration) counts with the keywords that specify no duration: it outlasts every
    ///   applied grant with an end, so Stand Out's "gains Evasive until the start of your next
    ///   turn" on that character ceases to exist, in either order, and doesn't come back when
    ///   GROUNDED returns the Feather. Such a row is itself never dropped (durations.py
    ///   `settle_keywords` gives a "source" row the unending expiry and never removes one).
    ///   RULES-CHECK B34 (c), KNOWN-ISSUES B06: provisional, for engine consistency; not a
    ///   publisher ruling (Alex's review OQ-5). 8.1.2 keeps "the longer duration"; 6.4.1 says a
    ///   static without a duration lasts "for as long as the card generating the effect is in
    ///   play", the period this grant names, but 6.1.13.5 makes "while" a duration whose end isn't
    ///   known when the grant resolves, so the text doesn't decide which one is longer. This reads
    ///   it as the B34 (a) "while" statics are read here, as Python does.
    /// - A static a `cannot_gain` rule keeps from giving the keyword gives the card nothing
    ///   (`flags_only`), so it takes nothing from an applied grant.
    /// - Only the statics giving, taking or barring a keyword some applied grant here gives are
    ///   tested (`want`, as in `flags_only`).
    /// - A grant "during their next turn" that hasn't started (the native `grant_next`, an aura row
    ///   waiting for its turn) gives the card nothing yet (rule 6.1.13.1), so the card doesn't
    ///   "get that same keyword" from it (8.1.2) before then: it is neither compared nor dropped
    ///   until it starts (`finish_ready_step`), as Python's `timed_for` yields only the rows in
    ///   force.
    /// - Between two applied grants of Singer, the one that ends first ceases to exist, its
    ///   number with it (`settle_applied_singer`; D13 item 3).
    fn settle_keywords(&mut self) {
        self.settle_keywords_in(0..MAX_SLOTS);
    }

    /// `settle_keywords` for the cards in `slots` only (the position loader settles each card it
    /// has just given a Singer number, once every card is loaded: `settle_loaded_singers`).
    fn settle_keywords_in(&mut self, slots: std::ops::Range<usize>) {
        const NONSTACK: u16 =
            KW_BODYGUARD | KW_EVASIVE | KW_RECKLESS | KW_RUSH | KW_WARD | KW_SUPPORT | KW_ALERT | KW_ADVENTUROUS | KW_SINGER_BIT;
        // A loaded row's keywords, its Singer number counting as Singer.
        let row_kw = |fx: &RefFx| fx.keywords | if fx.singer > 0 { KW_SINGER_BIT } else { 0 };
        for s in slots {
            if !self.occupied[s] {
                continue;
            }
            let p = self.slots[s];
            // The applied grants in force (not `grant_next`, nor a row waiting for its turn). A
            // numbered Singer kept for this turn (`singer_turn`: a lab grant, the native
            // `apply_grant`, or the position loader's `settle_loaded_singers`) is one of them, a
            // short one (D13 item 3).
            let mut timed = p.grant_turn | p.grant_long[0] | p.grant_long[1];
            if p.singer_turn > 0 {
                timed |= KW_SINGER_BIT;
            }
            for a in &self.trail.timed {
                if a.in_force() && a.slot == s as u8 {
                    timed |= a.kw;
                }
            }
            for fx in &self.ref_fx[..self.ref_n as usize] {
                if fx.slot == s as u8 && fx.while_slot == EMPTY && self.ref_live(fx) {
                    timed |= row_kw(fx);
                }
            }
            timed &= NONSTACK;
            if timed == 0 {
                continue;
            }
            if timed & KW_SINGER_BIT != 0 {
                self.settle_applied_singer(s);
            }
            let card = &self.db.cards[p.card as usize];
            let mut lasting = card.kw.flags | if card.kw.singer > 0 { KW_SINGER_BIT } else { 0 };
            let mut during = 0u16;
            if recurse_enter() {
                static_enter();
                let (l, d, _, cannot) = self.lab_static_parts(s as u8, timed);
                lasting |= l & !cannot;
                during |= d & !cannot;
                if self.static_count > 0 {
                    let (l, d) = self.static_flag_parts(s as u8);
                    lasting |= l & !cannot;
                    during |= d & !cannot;
                }
                static_leave();
                recurse_leave();
            }
            // A grant lasting while its source stays in play counts as lasting (RULES-CHECK B34
            // (c), provisional for engine consistency, Alex's review OQ-5; see above). Not masked
            // by `cannot`: "can't gain" is checked when the grant is made (B03, both engines), and
            // `flags_only` adds these rows (`ref_keywords`) unmasked too.
            for fx in &self.ref_fx[..self.ref_n as usize] {
                if fx.slot == s as u8 && fx.while_slot != EMPTY && self.ref_live(fx) {
                    lasting |= row_kw(fx);
                }
            }
            // Dropped from every applied grant.
            let drop = lasting & timed;
            // Dropped only from applied grants that end by the end of this turn.
            let drop_short = during & !lasting & timed;
            if drop | drop_short == 0 {
                continue;
            }
            let (active, clock) = (self.active, self.clock);
            let p = &mut self.slots[s];
            p.grant_turn &= !(drop | drop_short);
            p.grant_long[0] &= !drop;
            p.grant_long[1] &= !drop;
            // The number of a Singer granted this turn ceases to exist with it (8.1.2).
            if (drop | drop_short) & KW_SINGER_BIT != 0 {
                p.singer_turn = 0;
            }
            for a in self.trail.timed.iter_mut() {
                if a.in_force() && a.slot == s as u8 {
                    // "This challenge" (phase 4), or "during their next turn" when that turn is
                    // this one (phase 3, ending with `who`'s turn), ends by the end of this turn.
                    let short = a.phase == 4 || (a.phase == 3 && a.who == active);
                    a.kw &= !(drop | if short { drop_short } else { 0 });
                }
            }
            for i in 0..self.ref_n as usize {
                let fx = self.ref_fx[i];
                if fx.slot != s as u8 || fx.while_slot != EMPTY || !self.ref_live(&fx) {
                    continue;
                }
                let short = fx.until_phase == UNTIL_CHALLENGE
                    || (fx.until_turn != 0 && fx.until_turn <= clock && fx.until_phase == UNTIL_END);
                let gone = (drop | if short { drop_short } else { 0 }) & row_kw(&fx);
                self.ref_fx[i].keywords &= !gone;
                if gone & KW_SINGER_BIT != 0 {
                    self.ref_fx[i].singer = 0;
                }
            }
        }
    }

    /// Rule 8.1.2 between applied grants of Singer (`settle_keywords`): "If a card with a keyword
    /// that doesn't stack would get that same keyword from an ability or action, the resolving
    /// effect that generates the keyword with the longer duration applies, and the other one
    /// ceases to exist." Of the Singer grants in force on the card in `s` that have an end (this
    /// turn's `grant_turn` bit and `singer_turn` number, `grant_long`, an aura row in force, a
    /// position loader row not tied to a source), each one that ends before the longest one
    /// ceases to exist, its number with it, as durations.py `settle_keywords` drops every row
    /// whose expiry is below the longest. So Baloo - Laid-Back Bear given Singer 5 "this turn" and
    /// Singer without a number "until the start of your next turn", in either order, sings at
    /// his cost; the Singer 5 used to stay next to the longer grant (D13 item 3).
    ///
    /// - Only Singer is compared here: its grants can carry different numbers. Two grants of an
    ///   on/off keyword give the card the same keyword whichever is kept, and the shorter one
    ///   ends first anyway.
    /// - Grants that end at the same moment are all kept and `sing_value` takes the larger
    ///   number, as Python's `keywords` takes the larger Singer of its rows: 8.1.2 names no
    ///   longer one there (an open point, with the texts, in the unit report).
    /// - Between the turn change and the end of the Ready step (`finish_ready_step`), the grants
    ///   that end at the start of this turn are still stored (`grant_long` of the active player),
    ///   so nothing is compared then; the next settle, at the step's end, compares what is left.
    fn settle_applied_singer(&mut self, s: usize) {
        if self.phase == Phase::Ready || self.pending == Pending::ReadyCap {
            return;
        }
        // When each grant ends, as (turn, moment in that turn): its start, its Ready step, the end
        // of a challenge in it, its end. A loaded row without an end (`until_turn` 0) never ends.
        const START: u8 = 0;
        const READY: u8 = 1;
        const CHALLENGE: u8 = 2;
        const END: u8 = 3;
        let (active, clock) = (self.active, self.clock);
        // `grant_long[i]`: until the start of player i's next turn (`finish_ready_step`).
        let long_end = move |i: u8| (clock + if i == active { 2 } else { 1 }, START);
        // "This challenge" ends with the challenge; "during their next turn" with that turn, which
        // is this one while the row is in force.
        let aura_end = move |a: &Aura| match a.phase {
            4 => (clock, CHALLENGE),
            3 => (clock + if a.who == active { 0 } else { 1 }, END),
            _ => (clock + 1, START),
        };
        let row_end = |fx: &RefFx| match fx.until_turn {
            0 => (u16::MAX, END),
            t => (
                t,
                match fx.until_phase {
                    UNTIL_START => START,
                    UNTIL_READY => READY,
                    UNTIL_CHALLENGE => CHALLENGE,
                    _ => END,
                },
            ),
        };
        let row_singer = |fx: &RefFx| fx.slot == s as u8 && fx.while_slot == EMPTY && (fx.keywords & KW_SINGER_BIT != 0 || fx.singer > 0);
        let p = self.slots[s];
        let mut longest = (0u16, 0u8);
        if p.grant_turn & KW_SINGER_BIT != 0 || p.singer_turn > 0 {
            longest = longest.max((clock, END));
        }
        for i in 0..2u8 {
            if p.grant_long[i as usize] & KW_SINGER_BIT != 0 {
                longest = longest.max(long_end(i));
            }
        }
        for a in &self.trail.timed {
            if a.in_force() && a.slot == s as u8 && a.kw & KW_SINGER_BIT != 0 {
                longest = longest.max(aura_end(a));
            }
        }
        for fx in &self.ref_fx[..self.ref_n as usize] {
            if row_singer(fx) && self.ref_live(fx) {
                longest = longest.max(row_end(fx));
            }
        }
        let p = &mut self.slots[s];
        if (clock, END) < longest {
            p.grant_turn &= !KW_SINGER_BIT;
            p.singer_turn = 0;
        }
        for i in 0..2u8 {
            if long_end(i) < longest {
                p.grant_long[i as usize] &= !KW_SINGER_BIT;
            }
        }
        for a in self.trail.timed.iter_mut() {
            if a.in_force() && a.slot == s as u8 && aura_end(a) < longest {
                a.kw &= !KW_SINGER_BIT;
            }
        }
        for i in 0..self.ref_n as usize {
            let fx = self.ref_fx[i];
            if row_singer(&fx) && self.ref_live(&fx) && row_end(&fx) < longest {
                self.ref_fx[i].keywords &= !KW_SINGER_BIT;
                self.ref_fx[i].singer = 0;
            }
        }
    }

    /// Whether a static's condition is a bare "during your turn" / "during an opponent's turn"
    /// (rule 6.1.13.1), the duration `settle_keywords` compares with an applied grant's.
    fn during_only(&self, cond: u16) -> bool {
        cond != 0 && matches!(self.db.lab.preds.get(cond as usize), Some(Pred::YourTurn) | Some(Pred::OppTurn))
    }

    /// The keywords continuous statics in play whose conditions hold now give `slot`, split by
    /// duration (rule 8.1.2, `settle_keywords`): those from statics without a "during"
    /// condition and those from statics that apply "during" a turn (6.1.13.1); then those a
    /// `lose_and_cannot_gain` rule takes and those a `cannot_gain` rule bars (`lab_aura_flags`).
    /// Only rules naming a keyword in `want`. The on/off keywords, and Singer's bit for a static
    /// giving Singer with any number (Singer has no "+N": 8.1.2); the other numbered keywords add
    /// up and aren't kept here.
    fn lab_static_parts(&self, slot: u8, want: u16) -> (u16, u16, u16, u16) {
        const KEPT: u16 = 0x03ff | KW_SINGER_BIT;
        if !self.occupied[slot as usize] {
            return (0, 0, 0, 0);
        }
        let mut f = 0u16;
        let mut during = 0u16;
        let mut lost = 0u16;
        let mut cannot = 0u16;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let card = self.slots[s].card;
            let Some(lix) = self.lab_ix(card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                let lose = st.kind == 8 && st.rule == RULE_LOSE_KEYWORD;
                let no_gain = st.kind == 8 && st.rule == RULE_CANNOT_GAIN;
                if (st.kind == 1 || lose || no_gain) && st.kw & want != 0 && self.scope_ok(st, s as u8, slot) {
                    if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                        continue;
                    }
                    if lose {
                        lost |= st.kw & KEPT;
                    } else if no_gain {
                        cannot |= st.kw & KEPT;
                    } else if self.during_only(st.cond) {
                        during |= st.kw & KEPT;
                    } else {
                        f |= st.kw & KEPT;
                    }
                }
            }
        }
        (f, during, lost, cannot)
    }

    /// The keywords `slot` can't gain right now (static_rules.py `rule_restricted(…,'gain_'+k)`:
    /// a `cannot_gain` or `lose_and_cannot_gain` rule that applies to it). durations.py
    /// `add_timed` and the `grant` op leave these out of a grant, so the grant gives them
    /// nothing even after the rule stops applying (Flash - Efficient Clerk: "All characters lose
    /// Rush and can't gain Rush"; Buzz Lightyear - Grounded with The Magic Feather). A grant
    /// "during their next turn" is checked when that turn starts it (`finish_ready_step`,
    /// `start_referee`; Python `start_waiting_rows`), when the card gains the keyword (D15).
    fn lab_cannot_gain(&self, slot: u8) -> u16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let mut bits = 0u16;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 8 || (st.rule != RULE_CANNOT_GAIN && st.rule != RULE_LOSE_KEYWORD) || st.kw == 0 {
                    continue;
                }
                if !self.scope_ok(st, s as u8, slot) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                bits |= st.kw;
            }
        }
        bits
    }

    /// The number a static ability in play grants `slot` for a numbered keyword (bit 1 << 10
    /// Challenger, 1 << 11 Resist, 1 << 12 Singer), largest grant whose condition holds. Example:
    /// Miguel Rivera - Street Musician "… gains Singer 3" while you have a song card in your discard.
    /// `lab_aura_flags` keeps only the on/off keywords, so these numbers were never read.
    fn lab_aura_amount(&self, slot: u8, bit: u16) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let mut best = 0i16;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 1 && st.kw & bit != 0 && self.scope_ok(st, s as u8, slot) {
                    if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                        continue;
                    }
                    best = best.max(self.static_kw_n(st, s as u8));
                }
            }
        }
        // Timed grants in force (6.1.13.1: not one waiting for its turn).
        for a in &self.trail.timed {
            if a.in_force() && a.slot == slot && a.kw & bit != 0 {
                best = best.max(a.kw_n.max(1) as i16);
            }
        }
        best
    }

    /// The total a numbered keyword gains from static abilities in play whose condition holds
    /// (Resist and Challenger add up in the Python engine; Edgar Balthazar - Long-Suffering
    /// Butler: "While this character has no damage, he gains Resist +2").
    fn lab_aura_sum(&self, slot: u8, bit: u16) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let mut total = 0i16;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 1 && st.kw & bit != 0 && self.scope_ok(st, s as u8, slot) {
                    if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                        continue;
                    }
                    total += self.static_kw_n(st, s as u8);
                }
            }
        }
        // Timed grants of a numbered keyword ("this challenge", "during their next turn") add up
        // with the rest (engine.py `keywords`) while they are in force (6.1.13.1).
        for a in &self.trail.timed {
            if a.in_force() && a.slot == slot && a.kw & bit != 0 {
                total += a.kw_n.max(1) as i16;
            }
        }
        total
    }

    /// A continuous rule's numbered keyword amount: fixed, or a quantity engine.py `keywords`
    /// evaluates for the rule's source (`self.quantity(s,value,_owner,_source)`).
    fn static_kw_n(&self, st: LabStatic, source: u8) -> i16 {
        if st.kw_q != 0 {
            self.lab_qty(st.kw_q, self.slots[source as usize].owner, source)
        } else {
            st.kw_n as i16
        }
    }

    fn base_shift_discount(&self, slot: u8) -> u8 {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return 0;
        }
        let Some(lix) = self.lab_ix(self.slots[slot as usize].card) else {
            return 0;
        };
        let lab_card = &self.db.lab.cards[lix];
        let mut n = 0i16;
        for i in 0..lab_card.n_statics {
            let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
            if st.kind == 7 {
                n += st.amount;
            }
        }
        n.max(0) as u8
    }

    fn board_has_shift_discount(&self, player: u8) -> bool {
        self.controlled_slots(player).any(|s| self.base_shift_discount(s as u8) > 0)
    }

    /// The base's `shift_discount` comes off the ink cost; a variant Shift's `drops` are removed
    /// besides it (shift_rules.py `variant_shift_actions`).
    fn can_shift_onto(&self, player: u8, base_cost: u8, drops: u8, onto: u8) -> bool {
        self.can_pay(player, base_cost.saturating_sub(self.base_shift_discount(onto)).saturating_add(drops))
    }

    fn banish_goes_to_ink(&self, slot: u8) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return false;
        }
        let Some(lix) = self.lab_ix(self.slots[slot as usize].card) else {
            return false;
        };
        let lab_card = &self.db.lab.cards[lix];
        (0..lab_card.n_statics).any(|i| {
            let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
            st.kind == 11 && st.zone == 3
        })
    }

    fn lab_forbids(&self, slot: u8, bit: u16) -> bool {
        if bit == 0 || !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return false;
        }
        if !recurse_enter() {
            return false;
        }
        let mut forbidden = false;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                // Python `restricted`: continuous restrictions, then `rule_restricted`'s rule rows
                // (Mor'du - Savage Cursed Prince: "your characters not named Mor'du can't ready at
                // the start of your turn"), each within its own scope.
                let bits = match st.kind {
                    1 => st.restrict,
                    8 => st.rule_restrict,
                    _ => 0,
                };
                if bits & bit == 0 {
                    continue;
                }
                // A restriction with a condition ("while you have an exerted character named
                // Sulley…") applies only while it holds, judged for the card's controller, as every
                // other continuous static here does. Found by planner/engine_check.py on Boo - In Disguise.
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                if self.scope_ok(st, s as u8, slot) {
                    forbidden = true;
                    break;
                }
            }
            if forbidden {
                break;
            }
        }
        recurse_leave();
        forbidden
    }

    /// Python's `permitted(s,b,key)` (durations.py) over continuous statics: some static in play
    /// whose scope reaches `slot`, and whose condition holds, carries the permission.
    fn lab_permits(&self, slot: u8, bit: u16) -> bool {
        if bit == 0 || !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return false;
        }
        // A permission an effect applied this turn (Python's timed rows are in `_continuous`).
        if bit & LAB_MAY_CHALLENGE_READY != 0 && self.slots[slot as usize].may_challenge_ready != 0 {
            return true;
        }
        // The same permission in a timed effect the position loader read from the referee.
        if bit & LAB_MAY_CHALLENGE_READY != 0 && self.ref_permits(slot, PERMIT_CHALLENGE_READY) {
            return true;
        }
        if !recurse_enter() {
            return false;
        }
        let mut permitted = false;
        'slots: for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 1 || st.permit & bit == 0 {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                if self.scope_ok(st, s as u8, slot) {
                    permitted = true;
                    break 'slots;
                }
            }
        }
        recurse_leave();
        permitted
    }

    fn lab_ink_bonus(&self, player: u8) -> u8 {
        let mut n = 0u8;
        for s in self.controlled_slots(player) {
            let card = self.slots[s].card;
            let Some(lix) = self.lab_ix(card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 5 && st.zone == 0 {
                    n = n.saturating_add(st.amount.max(1) as u8);
                }
            }
        }
        n
    }

    /// ink_rules.py `ink_enters_exerted`: an `ink_entry` rule in play whose condition holds makes
    /// cards enter its own side's inkwell exerted, or its opponents' with `side: opponent` (Daisy
    /// Duck - Paranormal Investigator: "While this character is exerted, cards enter opponents'
    /// inkwells exerted").
    fn lab_ink_enters_exerted(&self, player: u8) -> bool {
        (0..MAX_SLOTS).any(|s| {
            if !self.occupied[s] {
                return false;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { return false };
            let src_owner = self.slots[s].owner;
            let lab_card = &self.db.lab.cards[lix];
            (0..lab_card.n_statics).any(|i| {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                st.kind == 12
                    && st.exerted != 0
                    && (if st.scope == 2 { src_owner != player } else { src_owner == player })
                    && (st.cond == 0 || self.lab_pred(st.cond, src_owner, s as u8))
            })
        })
    }

    /// engine.py `move_cost`: the location's move cost less what the mover's `move_payment`
    /// statics take off — the location's own ("Your Toy characters can move here for free",
    /// Pizza Planet - Spaceport; "Your exerted characters…", Ring of Stones - Place of Legends),
    /// or a `global` one's for every location — each only while its condition holds and the
    /// character matches its filter and state.
    fn lab_move_cost(&self, owner: u8, character: u8, location: u8) -> u8 {
        self.static_read(|| self.lab_move_cost_in(owner, character, location))
    }

    fn lab_move_cost_in(&self, owner: u8, character: u8, location: u8) -> u8 {
        let mut cost = self.db.cards[self.slots[location as usize].card as usize].move_cost as i16;
        for s in self.controlled_slots(owner) {
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 10 || st.scope == 0 && s as u8 != location {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, owner, s as u8) {
                    continue;
                }
                if st.state == 2 && self.slots[character as usize].exerted == 0
                    || st.filt != 0 && !self.lab_slot_ok(st.filt, character, s as u8, owner)
                {
                    continue;
                }
                if st.amount == MOVE_FREE {
                    return 0;
                }
                cost -= st.amount;
            }
        }
        cost.clamp(0, u8::MAX as i16) as u8
    }

    /// static_rules.py `optional_move_discounts`: during its owner's turn, the character's own
    /// "Once during your turn, you may pay 1 ⬡ less to move this character to a location" (Raksha
    /// - Fearless Mother) whose condition holds and that is under its `limit` this turn, as
    /// (amount, static index). No card has two.
    fn move_discount(&self, character: u8) -> Option<(u8, u8)> {
        if !self.occupied[character as usize] {
            return None;
        }
        let owner = self.slots[character as usize].owner;
        if owner != self.active {
            return None;
        }
        let lab_card = self.db.lab.cards[self.lab_ix(self.slots[character as usize].card)?];
        (0..lab_card.n_statics).find_map(|i| {
            let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
            let open = st.kind == 8
                && st.rule == RULE_MOVE_DISCOUNT
                && (st.cond == 0 || self.lab_pred(st.cond, owner, character))
                && self.pay_used(character, i) < st.limit;
            open.then_some((st.amount.max(0) as u8, i))
        })
    }

    /// static_rules.py `move_payment_options` × engine.py `payments`: each way to pay for the move
    /// (`Pending::MoveDiscount`), as the drops spent, with `MOVE_DISC` when the discount is used.
    /// The discount is a payment modifier: it affects only the amount paid (rules 1.5.4, 4.7.3.3),
    /// so it is offered only when it lowers that amount. On a move whose total is already 0 (Carl's
    /// House - Flying High's move cost, or "for free") it takes nothing off: it would resolve with
    /// no effect, so the ability isn't fully resolved (6.1.1) and its once isn't used up
    /// (6.1.13.2; RULES-DECISIONS section 16). Offering it there would only spend the once.
    fn move_payments(&self, character: u8, location: u8) -> Vec<u16> {
        let owner = self.slots[character as usize].owner;
        let full = self.lab_move_cost(owner, character, location);
        let discounted = self
            .move_discount(character)
            .map(|(amount, _)| full.saturating_sub(amount))
            .filter(|&cost| cost < full)
            .map(|cost| (cost, MOVE_DISC));
        let p = &self.players[owner as usize];
        let mut out = Vec::new();
        for (cost, flag) in [(full, 0)].into_iter().chain(discounted) {
            for drops in cost.saturating_sub(p.ready_ink())..=cost.min(p.ink_drops) {
                out.push(flag | drops as u16);
            }
        }
        out
    }

    /// ink_rules.py `ink_from_discard_allowed`: the player controls an `ink_permission` for the
    /// discard whose condition holds ("You can ink cards from your discard", Moana - Curious
    /// Explorer).
    fn lab_ink_from_discard(&self, player: u8) -> bool {
        self.controlled_slots(player).any(|s| {
            let Some(lix) = self.lab_ix(self.slots[s].card) else { return false };
            let lab_card = &self.db.lab.cards[lix];
            (0..lab_card.n_statics).any(|i| {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                st.kind == 5 && st.zone == 2 && (st.cond == 0 || self.lab_pred(st.cond, player, s as u8))
            })
        })
    }

    /// static_rules.py (legal actions): while its player controls a `hand_inkable` rule modifier
    /// whose condition holds (`_rule_rows`), any card in their hand may be inked (Madam Mim -
    /// Hummingbird: "All cards in your hand count as having ◉").
    fn lab_hand_inkable(&self, player: u8) -> bool {
        self.controlled_slots(player).any(|s| {
            let Some(lix) = self.lab_ix(self.slots[s].card) else { return false };
            let lab_card = &self.db.lab.cards[lix];
            (0..lab_card.n_statics).any(|i| {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                st.kind == 8 && st.rule == RULE_HAND_INKABLE && (st.cond == 0 || self.lab_pred(st.cond, player, s as u8))
            })
        })
    }

    /// engine.py `can_ready` for a ready instruction: "this character can't ready" from STONE BY DAY
    /// ("If you have 3 or more cards in your hand, this character can't ready") or a timed
    /// "can't ready" row stops readying by any means. "Can't ready at the start of their next
    /// turn" (`cant_ready`) and a ready-step-only rule restrict only that ready step and are left
    /// to `do_ready`.
    pub(crate) fn effect_ready_blocked(&self, slot: u8) -> bool {
        let hand = self.players[self.slots[slot as usize].owner as usize].hand_len;
        self.cant_ready_by_hand(slot, hand) || self.ref_blocks(slot, RESTRICT_READY)
    }

    /// "If you have N or more cards in your hand, this character can't ready" (STONE BY DAY), as
    /// the catalog's `cannot_ready_hand_at_least` static or as the printed text's `CantReadyIfHand`,
    /// unless the character has lost that ability (engine.py `can_ready` skips the static when
    /// cost_patterns.py `named_ability_lost` holds: Angela - Night Warrior's ETERNAL NIGHT, "Your
    /// Gargoyle characters lose the Stone by Day ability"). The ready step (`do_ready`) and
    /// readying by an effect (`effect_ready_blocked`) both ask it.
    pub(crate) fn cant_ready_by_hand(&self, slot: u8, hand: u8) -> bool {
        if !self.occupied[slot as usize] {
            return false;
        }
        let mut lost = false;
        if let Some(lix) = self.lab_ix(self.slots[slot as usize].card) {
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != STATIC_CANT_READY_HAND {
                    continue;
                }
                if self.lab_ability_lost(slot, st.ability) {
                    lost = true;
                } else if hand >= st.amount.max(0) as u8 {
                    return true;
                }
            }
        }
        // The printed text's static is the same printed ability, so it is lost with it.
        !lost
            && self.static_any_on(slot, |fx| match fx {
                StaticFx::CantReadyIfHand(n) => hand >= n,
                _ => false,
            })
    }

    /// cost_patterns.py `named_ability_lost`: a `named_ability_loss` static on a card in play of
    /// the same player as `slot`, whose condition holds and whose filter takes `slot`, names the
    /// printed ability `ability` (case and spacing aside). Angela - Night Warrior: "Your Gargoyle
    /// characters lose the Stone by Day ability."
    fn lab_ability_lost(&self, slot: u8, ability: u16) -> bool {
        self.static_read(|| self.lab_ability_lost_in(slot, ability))
    }

    fn lab_ability_lost_in(&self, slot: u8, ability: u16) -> bool {
        if ability == 0 || !self.occupied[slot as usize] {
            return false;
        }
        let owner = self.slots[slot as usize].owner;
        (0..MAX_SLOTS).any(|s| {
            if !self.occupied[s] || self.slots[s].owner != owner {
                return false;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { return false };
            let lab_card = &self.db.lab.cards[lix];
            (0..lab_card.n_statics).any(|i| {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                st.kind == STATIC_NAMED_ABILITY_LOSS
                    && st.ability == ability
                    && (st.cond == 0 || self.lab_pred(st.cond, owner, s as u8))
                    && (st.filt == 0 || self.lab_slot_ok(st.filt, slot, s as u8, owner))
            })
        })
    }

    /// Python `rule_can_play` (static_rules.py): the card's own `play_unless` rule ("You can't
    /// play this character unless you played another character this turn") is judged for the
    /// player about to play it, with no source (Python passes `None`). It gates every way of
    /// playing the card: cast, shift, sing, and plays from effects.
    fn lab_can_play(&self, player: u8, card: u16) -> bool {
        // Another player's timed `play_forbidden` row whose filter matches (Toulouse - Rough and
        // Tumble, Keep the Ancient Ways).
        let clock = self.clock;
        if self.trail.forbid.iter().any(|r| r.until > clock && r.owner != player && self.card_matches(r.cm, card, false)) {
            return false;
        }
        // Another player's `play_forbidden` rule modifier (`_rule_rows`: in play, its condition
        // holding for its controller), whatever its scope says (Gizmoduck - Duckburg Defender).
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.slots[s].owner == player {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lc = &self.db.lab.cards[lix];
            for i in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + i as usize];
                if st.kind == 8
                    && st.rule == RULE_PLAY_FORBIDDEN
                    && (st.cond == 0 || self.lab_pred(st.cond, self.slots[s].owner, s as u8))
                    && self.card_matches(st.cm, card, false)
                {
                    return false;
                }
            }
        }
        let Some(lix) = self.lab_ix(card) else {
            return true;
        };
        let lab_card = &self.db.lab.cards[lix];
        (0..lab_card.n_statics).all(|i| {
            let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
            st.kind != 8 || st.rule != RULE_PLAY_UNLESS || self.lab_pred(st.cond, player, EMPTY)
        })
    }

    /// Python `rule_action_filter` (static_rules.py): while a `one_challenger` rule is in play
    /// (Prince Charming - Protector of the Realm: "Each turn, only one character can challenge"),
    /// once some character has challenged this turn only a character that did may challenge.
    fn lab_one_challenger_blocks(&self, attacker: u8) -> bool {
        self.one_challenger_blocks_with(attacker, stack_read())
    }

    /// Test helper: `lab_one_challenger_blocks` under B29's reading `stack` ((a) true, (b) false),
    /// as `test_live_src_with` does for "this character".
    pub fn test_one_challenger_blocks_with(&self, attacker: u8, stack: bool) -> bool {
        self.one_challenger_blocks_with(attacker, stack)
    }

    /// Prince Charming - Protector of the Realm's PROTECTIVE PRESENCE ("Each turn, only one character
    /// can challenge.", known issue A52): whether `attacker` is kept from challenging because another
    /// character has challenged this turn. This turn's "challenges" events (Python's history holds
    /// only the current turn) name the character that challenged as the card that was in play then
    /// (`hist_is`: the same slot and the same entry into play, Python's uid), followed into a Duo or
    /// Combo Shift's stack when it was a second base (`merged_entry`; 8.10.8.3, 8.10.5; Python
    /// `resolve_uid`), so a card that has entered the slot since is another character (7.1.6). A card
    /// shifted onto it keeps its entry (decision 21, 8.10.5); whether the stack is still the
    /// character that challenged follows B29's interim reading (`stack`: the one switch
    /// `stack_read`, Python SHIFTED_ONTO_SOURCE_IS_STACK). With reading (b) only the physical card that
    /// challenged is, still on top (`Hist::name`; the card id for a loader row with no name).
    fn one_challenger_blocks_with(&self, attacker: u8, stack: bool) -> bool {
        if self.lab_rule_rows(RULE_ONE_CHALLENGER).is_empty() {
            return false;
        }
        let mut prior = false;
        for h in self.turn_hist() {
            if h.ev != EV_CHALLENGES {
                continue;
            }
            let (slot, seq) = self.merged_entry(h.slot, h.seq);
            let top = if h.name != 0 { h.name == self.lim_id(attacker) } else { h.card == self.slots[attacker as usize].card };
            if self.hist_is(attacker, slot, seq) && (stack || top) {
                return false;
            }
            prior = true;
        }
        prior
    }

    /// Where the card that was in `slot` with entry `seq` is now, through this turn's Duo and Combo
    /// Shift merges (`merged`): a second base is the stack it joined (8.10.8.3, 8.10.5; Python
    /// `resolve_uid` through `uid_aliases`). Only `one_challenger_blocks_with` reads it so far; the
    /// second base's other history readers are known issue D26 (2).
    fn merged_entry(&self, mut slot: u8, mut seq: u16) -> (u8, u16) {
        for _ in 0..self.merged.len() {
            match self.merged.iter().find(|&&(s, q, _, _)| s == slot && q == seq) {
                Some(&(_, _, d, dq)) => (slot, seq) = (d, dq),
                None => break,
            }
        }
        (slot, seq)
    }

    /// Rule-modifier statics in play of one `rule` kind whose condition holds, as (source slot,
    /// static) pairs (Python `_rule_rows`, static_rules.py).
    fn lab_rule_rows(&self, rule: u8) -> Vec<(u8, LabStatic)> {
        self.static_read(|| self.lab_rule_rows_in(rule))
    }

    fn lab_rule_rows_in(&self, rule: u8) -> Vec<(u8, LabStatic)> {
        let mut rows = Vec::new();
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 8 && st.rule == rule && (st.cond == 0 || self.lab_pred(st.cond, self.slots[s].owner, s as u8)) {
                    rows.push((s as u8, st));
                }
            }
        }
        rows
    }

    /// Roz - Always Watching, ALWAYS: "Each opponent plays with the top card of their deck
    /// faceup." The top card of `player`'s deck while an opponent of theirs has a
    /// `public_deck_top` rule in play whose condition holds (static_rules.py `public_deck_top`,
    /// `_rule_rows`). The card's text supersedes the facedown deck (1.2.1, 7.2.2): that card is
    /// faceup, so it is publicly known to all players, its owner included (5.1.1.9), and only it
    /// stops being private (7.1.3). `None` while no such rule applies or the deck is empty. The
    /// deck order itself is unchanged.
    pub fn public_deck_top(&self, player: u8) -> Option<u16> {
        let pl = &self.players[player as usize];
        if pl.deck_len == 0 {
            return None;
        }
        let public = self
            .lab_rule_rows(RULE_PUBLIC_DECK_TOP)
            .iter()
            .any(|(src, _)| self.slots[*src as usize].owner != player);
        public.then(|| pl.deck[pl.deck_len as usize - 1])
    }

    /// Python `rule_stat` (static_rules.py): `value` raised to the printed `stat` (STAT_*) of
    /// `slot`'s card while a `printed_floor` rule in play reaches it. Rule 6.6.4: "that
    /// characteristic's value can't be less than the specified value after modifiers to determine
    /// that characteristic's value have been applied" (Elisa Maza - Transformed Gargoyle, FOREVER
    /// STRONG: "Your characters' ¤ can't be reduced below their printed value").
    pub(crate) fn lab_stat_floor(&self, slot: u8, stat: i16, value: i16) -> i16 {
        if !self.occupied[slot as usize] {
            return value;
        }
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 8 || st.rule != RULE_PRINTED_FLOOR || st.amount != stat || !self.scope_ok(st, s as u8, slot) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                let card = &self.db.cards[self.slots[slot as usize].card as usize];
                let printed = match stat {
                    STAT_STRENGTH => card.strength as i16,
                    STAT_WILLPOWER => card.willpower as i16,
                    _ => card.lore as i16,
                };
                return value.max(printed);
            }
        }
        value
    }

    /// The singing bonus the `singing_bonus` rules in play give `slot` (static_rules.py
    /// `rule_singing_value` with `_rule_applies`): Atlantica - Concert Hall, "Characters count as
    /// having +2 cost to sing songs while here", adds 2 for a character at it (rule 8.11.3).
    fn lab_singing_bonus(&self, slot: u8) -> i16 {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return 0;
        }
        let mut total = 0i16;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 8 || st.rule != RULE_SINGING_BONUS || !self.scope_ok(st, s as u8, slot) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                total += st.amount;
            }
        }
        total
    }

    /// Python `rule_challenge_ready`: a `challenge_ready_filter` rule that applies to the attacker
    /// lets it challenge a ready defender that matches the rule's target filter (Darkwing Duck -
    /// Cool Under Pressure: "This character can challenge ready Villain characters").
    fn lab_rule_challenge_ready(&self, attacker: u8, defender: u8) -> bool {
        self.static_read(|| self.lab_rule_challenge_ready_in(attacker, defender))
    }

    fn lab_rule_challenge_ready_in(&self, attacker: u8, defender: u8) -> bool {
        self.lab_rule_rows(RULE_CHALLENGE_READY).into_iter().any(|(src, st)| {
            self.scope_ok(st, src, attacker)
                && (st.tfilt == 0 || self.lab_slot_ok(st.tfilt, defender, src, self.slots[src as usize].owner))
        })
    }

    /// Python `rule_action_filter`: a `challenge_cost_limit` rule whose scope reaches the defender
    /// forbids attackers with that printed cost or less (Club Door: "Your locations can't be
    /// challenged by characters with cost 2 or less").
    fn lab_cost_limited(&self, attacker: u8, defender: u8) -> bool {
        let cost = self.db.cards[self.slots[attacker as usize].card as usize].cost as i16;
        self.lab_rule_rows(RULE_CHALLENGE_COST_LIMIT)
            .into_iter()
            .any(|(src, st)| self.scope_ok(st, src, defender) && cost <= st.amount)
    }

    /// Ink a character must pay to quest or challenge (`bit` is `LAB_NO_QUEST` or
    /// `LAB_NO_CHALLENGE`): its own printed action-tax statics naming that action whose condition
    /// holds, summed, as choice_rules.py `turn_action_tax` does (RC - Remote-Controlled Car).
    fn lab_action_tax(&self, slot: u8, bit: u16) -> u8 {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return 0;
        }
        let Some(lix) = self.lab_ix(self.slots[slot as usize].card) else { return 0 };
        let lab_card = &self.db.lab.cards[lix];
        let owner = self.slots[slot as usize].owner;
        let mut n = 0i16;
        for i in 0..lab_card.n_statics {
            let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
            if st.kind != 18 || st.tax & bit == 0 {
                continue;
            }
            if st.cond == 0 || self.lab_pred(st.cond, owner, slot) {
                n += st.amount;
            }
        }
        n.clamp(0, u8::MAX as i16) as u8
    }

    fn lab_pay_off(&self, player: u8, card: u16) -> u8 {
        let mut n = 0i16;
        if let Some(lix) = self.lab_ix(card) {
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 2 && st.scope == 0 {
                    if st.cond == 0 || self.lab_pred(st.cond, player, EMPTY) {
                        n += if st.qty != 0 { self.lab_qty(st.qty, player, EMPTY) } else { st.amount };
                    }
                }
                if st.kind == 6 && self.turn == 1 && player != self.starting {
                    n += st.amount as i16;
                }
            }
        }
        for s in self.controlled_slots(player) {
            let src = self.slots[s].card;
            let Some(lix) = self.lab_ix(src) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind == 2 && st.scope == 1 {
                    // engine.py `play_cost`: a limited one already used up this turn, then the
                    // filter, then its condition judged for this source.
                    if st.limit > 0 && self.pay_used(s as u8, i) >= st.limit {
                        continue;
                    }
                    if !self.pay_static_fits(st, card) {
                        continue;
                    }
                    if st.cond != 0 && !self.lab_pred(st.cond, player, s as u8) {
                        continue;
                    }
                    n += if st.qty != 0 { self.lab_qty(st.qty, player, s as u8) } else { st.amount };
                }
                // Shift discounts apply only to the shift cost of the base, not to every play.
            }
        }
        n.max(0) as u8
    }

    /// static_rules.py `shift_base_matches` past the base's own names: a rule row in play (its
    /// condition holding for its controller) that applies to the base (`_rule_applies`) lets it
    /// take any Shift (`shift_any`, Morph - Little Imitator) or counts it as named as the row
    /// says (`shift_alias`, Incrediboy - Buddy Pine: "also counts as being named Syndrome for
    /// Shift") when one of those names is among the shifting card's.
    fn lab_shift_alias(&self, card: &crate::card::CardDef, base: u8) -> bool {
        self.lab_shift_base(base, |n| card.has_name(n))
    }

    /// The rule rows of `lab_shift_alias`, asked of a base alone: `shift_any` (Morph - Little
    /// Imitator, ADVANCED MIMICRY: "You can shift any character on top of this character. (This
    /// includes all Shift variants.)") holds for every Shift; a `shift_alias` row holds when
    /// `named` takes one of its names. With `|_| false` only `shift_any` is asked: a
    /// [Classification] or Potato Shift matches a classification or an item, not a name (rules
    /// 8.10.8.1, 8.10.8.6), so a name alias is no base for it (static_rules.py
    /// `shift_base_matches` reads `shift_alias` only for a predicate with names).
    fn lab_shift_base(&self, base: u8, named: impl Fn(u16) -> bool) -> bool {
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lc = &self.db.lab.cards[lix];
            for i in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + i as usize];
                if st.kind != 8 || (st.rule != RULE_SHIFT_ALIAS && st.rule != RULE_SHIFT_ANY) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                if !self.scope_ok(st, s as u8, base) {
                    continue;
                }
                if st.rule == RULE_SHIFT_ANY {
                    return true;
                }
                let alias = self.db.lab.cmatch.get(st.cm as usize).map(|m| m.names.as_slice()).unwrap_or(&[]);
                if alias.iter().any(|n| named(*n)) {
                    return true;
                }
            }
        }
        false
    }

    /// Whether a payment-modifier static's filter takes this card.
    fn pay_static_fits(&self, st: LabStatic, card: u16) -> bool {
        (st.filt == 0 || self.lab_card_ok(st.filt, card))
            && (st.class_id == 0 || self.db.cards[card as usize].has_class(st.class_id))
    }

    fn pay_used(&self, slot: u8, index: u8) -> u8 {
        self.slots[slot as usize].pay_used.get(index as usize).copied().unwrap_or(0)
    }

    /// engine.py `consume_static_payments`: every play of a card that a limited payment modifier
    /// of the player's (condition holding) would take counts against that modifier this turn,
    /// whether or not it lowered what was paid.
    fn consume_static_payments(&mut self, player: u8, card: u16) {
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.slots[s].owner != player {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lc = self.db.lab.cards[lix];
            for i in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + i as usize];
                if st.kind != 2 || st.limit == 0 || !self.pay_static_fits(st, card) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, player, s as u8) {
                    continue;
                }
                if let Some(used) = self.slots[s].pay_used.get_mut(i as usize) {
                    *used = used.saturating_add(1);
                }
            }
        }
    }

    fn act_effects(&self, slot: u8) -> Vec<u16> {
        let mut out = Vec::new();
        if !self.occupied[slot as usize] {
            return out;
        }
        let owner = self.slots[slot as usize].owner;
        let card = self.slots[slot as usize].card;
        let push = |effect: u16, out: &mut Vec<u16>| {
            if effect as usize >= self.db.lab.effects.len() {
                return;
            }
            let eff = self.db.lab.effects[effect as usize];
            if eff.trigger != TR_ACTIVATE {
                return;
            }
            if eff.limit > 0 && self.once_spent(slot, effect) {
                return;
            }
            if eff.cost_exert != 0 && !self.can_exert_for_cost(slot) {
                return;
            }
            if !self.can_pay(owner, self.activation_ink(eff)) {
                return;
            }
            if self.activation_needs_discard(eff) && self.players[owner as usize].hand_len == 0 {
                return;
            }
            // Python `extra_cost_choices`: no card of yours to banish, no way to pay (Lonely
            // Grave with no character of yours).
            if eff.cost_extra == 5 && self.cost_banish_pool(slot, eff) == 0 {
                return;
            }
            // Nor without 2 cards in hand that share a name (Merlin's Wand).
            if eff.cost_extra == 6 && self.reveal_pair_names(owner).is_empty() {
                return;
            }
            // Nor "Deal 1 damage to this character" while it can't be dealt damage: a cost must be
            // paid in full (1.5.2, 1.5.3, 4.4.3.4; Python `extra_cost_choices` has no way to pay).
            if eff.cost_extra == 4 && self.lab_forbids(slot, LAB_NO_DAMAGE) {
                return;
            }
            // A condition on a costed ability is checked when it resolves; it doesn't hide the
            // ability (its cost is still paid). A costless "Once during your turn, [if …,] you may
            // [A] …" ability (HeiHei - At the Crosswalk, Pongo - Determined Father) is used by
            // choosing to do [A] (8.4.1): while its "if" is false the effect doesn't apply
            // (6.1.16.2), and when [A] can't be done the use would change nothing, so neither is
            // offered. Otherwise such a use, which doesn't fully resolve (6.1.1) and so doesn't
            // use up the once (6.1.13.2), could be repeated without end. Python `legal_actions`.
            // [A] is the activated ability's cost (1.6.1, 1.6.1.2) and must be payable in full to use
            // it (1.5.2, 4.4.3.4), whether it pays ⬡, discards or moves: see `act_first_step_possible`.
            if self.costless_activation(eff) {
                if eff.cond != 0 && !self.lab_pred(eff.cond, owner, slot) {
                    return;
                }
                if !self.act_first_step_possible(slot, eff) {
                    return;
                }
            }
            out.push(effect);
        };
        if let Some(lix) = self.lab_ix(card) {
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_effects {
                push(lab_card.effects + i as u16, &mut out);
            }
        }
        // Rule 6.1.13.2: "If a player has two or more abilities with the same name, each ability
        // checks independently." The once records are kept by place and effect (`once_spent`,
        // `mark_once`). A card's own abilities and the ones each static gives are separate effects,
        // so each has its own record; but two copies of one card whose static gives a limited
        // activated ability would give this card two instances of one effect, sharing one record,
        // and using either would spend both. No Core static gives a limited ability, so this stops
        // the engine, naming the limit, rather than key the records by instance (D07). Empty, so
        // with no allocation, unless a static gives a limited activated ability.
        let mut granted_once: Vec<u16> = Vec::new();
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let src = self.slots[s].card;
            let Some(lix) = self.lab_ix(src) else { continue };
            let lab_card = &self.db.lab.cards[lix];
            for i in 0..lab_card.n_statics {
                let st = self.db.lab.statics[lab_card.statics as usize + i as usize];
                if st.kind != 1 || st.n_eff == 0 || !self.scope_ok(st, s as u8, slot) {
                    continue;
                }
                // engine.py `abilities` reads `_continuous`, which drops a rule whose condition fails:
                // the granted ability is gone, not just inert (Aladdin - Barreling Through: "While
                // there's a card under this character, your characters with Reckless gain …").
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[s].owner, s as u8) {
                    continue;
                }
                for k in 0..st.n_eff {
                    let effect = st.eff + k as u16;
                    if self.db.lab.effects.get(effect as usize).is_some_and(|e| e.trigger == TR_ACTIVATE && e.limit > 0) {
                        assert!(
                            !granted_once.contains(&effect),
                            "act_effects: the card in slot {slot} has two instances of one limited activated ability (lab effect \
                             {effect}, given by two copies of a static); rule 6.1.13.2 has each check only itself, but the once \
                             records are kept by place and effect, so they would share one (D07)"
                        );
                        granted_once.push(effect);
                    }
                    push(effect, &mut out);
                }
            }
        }
        out
    }

    /// An activated lab ability with no cost at all: the "Once during your turn, you may …" kind.
    fn costless_activation(&self, eff: LabEffect) -> bool {
        eff.trigger == TR_ACTIVATE && eff.cost_exert == 0 && eff.cost_ink == 0 && eff.cost_extra == 0
    }

    /// Ink that must be paid to use the ability: its cost only. A "you may pay 2 ⬡ to …" inside the
    /// effect (Pongo - Determined Father) is paid as the effect resolves, and if it can't be paid the
    /// effect does nothing (rules 6.1.4.1 and 6.1.5.1), so it doesn't stop the ability being used.
    fn activation_ink(&self, eff: LabEffect) -> u8 {
        eff.cost_ink
    }

    /// Whether using the ability needs a card to discard. Only a discard that is part of the cost
    /// ("Choose and discard a card — …", Jasmine - Fearless Princess) does. "You may discard a card
    /// to …" inside the effect (Rapunzel - Escaping the Tower) is paid while resolving (rule 6.1.5.1).
    fn activation_needs_discard(&self, eff: LabEffect) -> bool {
        eff.cost_extra == 2
    }

    /// The cards that can pay a "banish chosen card of yours" cost, one bit per slot. Python
    /// `extra_cost_choices` (costs.py): the source's controller's cards matching the atom's
    /// filter (`_pr_definition_matches`), not the source itself when the atom says `other`.
    fn cost_banish_pool(&self, slot: u8, eff: LabEffect) -> u64 {
        self.static_read(|| self.cost_banish_pool_in(slot, eff))
    }

    fn cost_banish_pool_in(&self, slot: u8, eff: LabEffect) -> u64 {
        let owner = self.slots[slot as usize].owner;
        let mut pool = 0u64;
        for s in 0..MAX_SLOTS as u8 {
            if !self.occupied[s as usize] || self.slots[s as usize].owner != owner || (eff.cost_other && s == slot) {
                continue;
            }
            if eff.cost_filt == 0 || self.lab_slot_ok(eff.cost_filt, s, slot, owner) {
                pool |= 1u64 << s;
            }
        }
        pool
    }

    /// The moves of a pending "pay N ⬡" step (`lab_pay`; resolution.py `pay` choices): each way
    /// its controller can pay it in full (`Choose(1 + drops)`, `drop_range`), then not paying when
    /// the payment is a "may" (the op's `optional`, which a costless "you may pay" ability used to
    /// pay has already answered: `act_yes`). A payment that can't be made in full leaves only not
    /// paying (1.5.3; 6.1.4.1 for a "may"). False when the pending yes/no is not such a step.
    fn pay_moves(&self, out: &mut MoveList) -> bool {
        if !(self.frame.active && self.frame.lab) || self.frame.gate != 0 {
            return false;
        }
        let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
            return false;
        };
        if op.kind != OpKind::Pay {
            return false;
        }
        match self.drop_range(self.frame.controller, op.amount.max(0) as u8) {
            Some((lo, hi)) => {
                for d in lo..=hi {
                    out.push(Move::Choose(1 + d as u16));
                }
                if op.flags & 1 != 0 && !self.frame.act_yes {
                    out.push(Move::Decline);
                }
            }
            None => out.push(Move::Decline),
        }
        true
    }

    /// The pending yes/no is the "may" of an effect (`begin_lab`, gate 1) whose first instruction
    /// pays for the rest, The Robot Queen's `damage_payment` ("you may pay 1 ⬡ and banish this item
    /// to deal 2 damage to chosen character"), and that payment can't be made: its item is gone,
    /// the ⬡ can't be paid in full, or there is no character it may choose. Saying yes would
    /// change nothing (6.1.4.1: unable to pay is treated as choosing not to; 1.7.7: with no legal
    /// choice the effect resolves with no effect), so only declining is offered, as for `lab_pay`.
    fn gate_payment_impossible(&self) -> bool {
        if !(self.frame.active && self.frame.lab) || self.frame.gate != 1 {
            return false;
        }
        let mut ip = self.frame.ip;
        // resolution.py `first_operation`: through effect blocks to the first instruction.
        for _ in 0..8 {
            let Some(op) = self.db.lab.ops.get(ip as usize).copied() else {
                return false;
            };
            match op.kind {
                OpKind::EffectBlock if op.nchild > 0 => ip = op.child,
                OpKind::DamagePayment if op.ext != 0 => return !self.lab_dpay_ready(op),
                _ => return false,
            }
        }
        false
    }

    /// resolution.py `pay`: "you may pay N ⬡ to …", paid as the effect resolves (6.1.5.1). Its
    /// controller declines (`Decline`) or pays in full with `Choose(1 + d)`, d of it in ink drops:
    /// how many drops pay toward it is the player's choice (1.13.1.2, 4.3.2.4, 4.4.3.4), and Python
    /// lists each split of `payments` as its own move (`pay_moves`). A payment that can't be made
    /// in full leaves only declining (1.5.3, 6.1.4.1). Using a costless "Once during your turn,
    /// you may pay N ⬡ to …" ability was the choice to pay (`act_yes`, see `do_activate`): only
    /// the split is asked then, when there is more than one.
    fn lab_pay(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        let cost = op.amount.max(0) as u8;
        let range = self.drop_range(owner, cost);
        if !self.frame.choice_ready {
            if self.frame.act_yes {
                match range {
                    None => {
                        self.frame.act_yes = false;
                        self.frame.success = 0;
                        return Flow::Cont;
                    }
                    Some((lo, hi)) if lo == hi => {
                        self.frame.act_yes = false;
                        self.drops_plan = lo;
                        self.pay(owner, cost);
                        self.frame.success = 1;
                        return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
                    }
                    _ => {}
                }
            }
            self.pending = Pending::YesNo;
            self.choosing = true;
            return Flow::Wait;
        }
        self.frame.act_yes = false;
        match range {
            Some((lo, hi)) if !self.frame.declined => {
                self.drops_plan = (self.frame.choice.saturating_sub(1).min(255) as u8).clamp(lo, hi);
                self.pay(owner, cost);
                // resolution.py `resume_vm`: `success` is whether it was paid.
                self.frame.success = 1;
                self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1))
            }
            Some(_) => {
                self.frame.success = 0;
                self.enter_ops(op.else_at, op.else_n, self.frame.ip.saturating_add(1))
            }
            None => {
                self.frame.success = 0;
                Flow::Cont
            }
        }
    }

    /// `mark_loaded_ability`: the referee's `resolved_counts` row, the number of times a limited
    /// ability has fully resolved this turn (rules 6.1.1, 6.1.13.2), as `lim_used` reads it: an
    /// activated ability is spent for the turn (`once_fx`); a triggered one counts against its
    /// limit (`trail.lim_*`).
    fn loaded_ability(&mut self, slot: u8, index: u8, uses: u8) -> bool {
        let Some(lix) = self.lab_ix(self.slots[slot as usize].card) else { return false };
        let lab_card = self.db.lab.cards[lix];
        if index >= lab_card.n_effects {
            return false;
        }
        let ei = lab_card.effects + index as u16;
        let eff = self.db.lab.effects[ei as usize];
        if eff.limit == 0 {
            return false;
        }
        if eff.trigger == TR_ACTIVATE {
            if uses >= eff.limit {
                self.mark_once(slot, ei);
            }
            return true;
        }
        // The uses are the card in `slot`'s own, under its name: the row its abilities read, not
        // a card shifted on top of it later (6.1.13.2, 8.10.5).
        self.lim_write(self.lim_id(slot), ei, |_| uses);
        true
    }

    /// `mark_loaded_prevention`: the use count `first_damage_rule` reads, under its key.
    fn loaded_prevention(&mut self, slot: u8, index: u8, uses: u8) -> bool {
        let Some(lix) = self.lab_ix(self.slots[slot as usize].card) else { return false };
        let lab_card = self.db.lab.cards[lix];
        if index >= lab_card.n_statics {
            return false;
        }
        let si = lab_card.statics + index as u16;
        if self.db.lab.statics[si as usize].kind != 17 {
            return false;
        }
        self.lim_write(self.lim_id(slot), 0x8000 | si, |_| uses);
        true
    }

    /// `load_history_event`: the event joins this turn's history as `note` records it, without
    /// queueing any listener.
    /// `at`: the event's location (Python's `location` detail), else where the card is now; `by`:
    /// its `by_owner` detail.
    /// `top`: the row is about the card now on top of its stack (the loader knows it), so it is
    /// named after that card (`Hist::name`); otherwise its name is unknown (0) and it is told apart
    /// by its mark and card, as before.
    #[allow(clippy::too_many_arguments)]
    fn loaded_history(&mut self, event: &str, player: u8, slot: Option<u8>, card: Option<u16>, at: Option<u8>, by: Option<u8>, top: bool) -> bool {
        // Python also announces a batch of drops ("gain_drops") after one event per drop; this
        // engine records only the single events, so that batch would count twice. A discard batch
        // ("cards_discard_entered") has its own event, as here.
        if event == "gain_drops" {
            return false;
        }
        let Some(ev) = event_code(event) else { return false };
        let slot = slot.filter(|s| self.occupied.get(*s as usize).copied().unwrap_or(false)).unwrap_or(EMPTY);
        let card = card.unwrap_or(if slot != EMPTY { self.slots[slot as usize].card } else { 0 });
        let at = at.unwrap_or(if slot != EMPTY { self.slots[slot as usize].at } else { EMPTY });
        let name = if top && slot != EMPTY { self.lim_id(slot) } else { 0 };
        self.push_hist(Hist { ev, player, slot, card, turn: self.clock, at, by: by.unwrap_or(255), seq: 0, at_seq: 0, top: 0, name, ser: 0, prev: 0 });
        true
    }

    /// Position loader: a "can't play …" row (applied_rules.py `rule_play_forbidden`) that binds
    /// every player but `owner` until clock `until` starts. `matching` is what its filter takes
    /// among `universe` (the cards of both decklists), as the referee judged; the row uses the
    /// first card match of this engine's catalog that takes exactly those. False when none does.
    pub fn load_play_forbid(&mut self, owner: u8, until: u16, matching: &[u16], universe: &[u16]) -> bool {
        let fits = |g: &Self, cm: u16| universe.iter().all(|c| g.card_matches(cm, *c, false) == matching.contains(c));
        let Some(cm) = (0..self.db.lab.cmatch.len() as u16).find(|cm| fits(self, *cm)) else { return false };
        self.push_forbid(self.clock, Forbid { owner: owner.min(1), cm, until });
        true
    }

    /// Position loader: a discount on the next card `player` plays this turn (Python's
    /// `payment_modifier` row). `matching` and `universe` as for `load_play_forbid`, against what a
    /// discount reads (`reduction_fits`): a card filter of the catalog (`lab_pay_match`), else one
    /// printed name of the listed cards, for a `named_payment_modifier` row's `{'names': [name]}`
    /// (Merlin's Wand), which no catalog filter need match. False only when no filter fits: every
    /// row is kept, however many (`push_reduction`; a 9th used to be refused, D07).
    pub fn load_reduction(&mut self, player: u8, amount: u8, shift_only: bool, matching: &[u16], universe: &[u16]) -> bool {
        let takes = |g: &Self, f: u16, name: u16, c: u16| g.lab_pay_match(f, c) && (name == 0 || g.printed_names(c).contains(&name));
        let fits = |g: &Self, f: u16, name: u16| universe.iter().all(|c| takes(g, f, name, *c) == matching.contains(c));
        let names: Vec<u16> = matching.first().map(|c| self.printed_names(*c).to_vec()).unwrap_or_default();
        let found = (0..self.db.lab.filts.len() as u16)
            .map(|f| (f, 0))
            .chain(names.into_iter().map(|n| (0, n)))
            .find(|(f, n)| fits(self, *f, *n));
        let Some((filt, name)) = found else { return false };
        self.push_reduction(Reduction { player: player.min(1), amt: amount, kind: Kind::Any, filt, shift_only, name });
        true
    }

    /// Position loader: at most `maximum` of `player`'s characters ready in the ready step at
    /// clock `at` (Python's `ready_cap` row, applied_rules.py `next_ready_cap`).
    pub fn load_ready_cap(&mut self, player: u8, maximum: u8, at: u16) {
        let i = player.min(1) as usize;
        if self.trail.ready_cap_at[i] == at {
            self.trail.ready_cap[i] = self.trail.ready_cap[i].min(maximum);
        } else {
            self.trail.ready_cap[i] = maximum;
            self.trail.ready_cap_at[i] = at;
        }
    }

    /// The operations of ability `ability` of `card`'s lab program (the ability's position in the
    /// card's program, as the referee's `source_ability` and `used_this_turn` give it), each
    /// followed by the operations nested in it: its blocks, branches and alternatives. An ability an
    /// operation creates (`spawn_eff`, `grant_eff`) is another ability, not part of this one.
    fn ability_ops(&self, card: u16, ability: u8) -> Vec<LabOp> {
        let Some(lix) = self.lab_ix(card) else { return Vec::new() };
        let lc = self.db.lab.cards[lix];
        if ability >= lc.n_effects {
            return Vec::new();
        }
        let eff = self.db.lab.effects[lc.effects as usize + ability as usize];
        let mut out = Vec::new();
        self.nested_ops(eff.ops, eff.nops, 0, &mut out);
        out
    }

    fn nested_ops(&self, at: u16, n: u16, depth: u8, out: &mut Vec<LabOp>) {
        if depth > 32 {
            return;
        }
        for i in at as usize..at as usize + n as usize {
            let Some(op) = self.db.lab.ops.get(i).copied() else { return };
            out.push(op);
            for (child, len) in
                [(op.child, op.nchild), (op.else_at, op.else_n), (op.b_char, op.n_char as u16), (op.b_item, op.n_item as u16),
                 (op.b_act, op.n_act as u16), (op.b_loc, op.n_loc as u16)]
            {
                self.nested_ops(child, len, depth + 1, out);
            }
        }
    }

    /// Position loader: the character in `slot` gained "this turn" the triggered abilities that
    /// ability `ability` of `card` gives (Mulan - Martial Arts Master's WAY OF THE HERO, Hero Work;
    /// the referee's `lasting_effects` row with `source_ability`, durations.py `add_timed` with
    /// `effects`), as `lab_grant` records them. Rule 6.1.13.4: a triggered ability gained "this
    /// turn" is the character's own until the turn ends (`end_grants`). One row is one instance:
    /// two rows trigger twice. The row ends at `until_phase` of referee turn `until_turn`; only one
    /// ending with this turn is kept here, as `lab_grant` keeps only those. False when it isn't,
    /// when the slot is empty, or when that ability grants no triggered ability.
    pub fn load_grant(&mut self, slot: u8, card: u16, ability: u8, until_turn: u16, until_phase: u8) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) || until_phase != UNTIL_END || until_turn != self.clock {
            return false;
        }
        let spec = self
            .ability_ops(card, ability)
            .into_iter()
            .filter(|op| op.kind == OpKind::Apply && op.dur == 0)
            .filter_map(|op| self.rv_spec(op.ext))
            .find(|spec| spec.grant_n != 0);
        let Some(spec) = spec else { return false };
        let seq = self.slots[slot as usize].seq;
        self.add_grant(slot, seq, spec.grant_eff, spec.grant_n, 1);
        true
    }

    /// Position loader: a pending "the next character you play this turn enters play …" row of
    /// `owner`'s that ability `ability` of `card` made (Powhatan's Staff's STEP FORWARD; the
    /// referee's `next_entry` player effect), as `lab_next_entry` makes it. It lasts this turn,
    /// referee turn `turn`, and the next character of `owner`'s it matches uses it up as it is
    /// played (rule 6.7.9, `use_entry_rows`). False when the row isn't this turn's or that ability
    /// makes no such row (the rows have no limit, as `lab_next_entry` keeps them).
    pub fn load_next_entry(&mut self, owner: u8, card: u16, ability: u8, turn: u16) -> bool {
        if turn != self.clock {
            return false;
        }
        let Some(op) = self.ability_ops(card, ability).into_iter().find(|op| op.kind == OpKind::NextEntryModifier) else {
            return false;
        };
        let row = Self::entry_row(op, owner.min(1), self.clock);
        let clock = self.clock;
        self.trail.entry.retain(|e| e.on != 0 && e.turn == clock);
        self.trail.entry.push(row);
        true
    }

    /// Position loader: this turn's permission of `owner`'s to play cards from their discard
    /// (Remember Me) or from under an item (The Black Cauldron's RISE AND JOIN ME!) that ability
    /// `ability` of `card` gave (the referee's `play_permission` player effect), as
    /// `lab_play_permission` makes it. `source` is that item's slot, for a permission to play from
    /// under it; `used` are the names already played this turn through a name-locking permission
    /// (`used_names`: Remember Me's "with a different name"). It ends with the turn
    /// (`clear_this_turn`). False when that ability gives no such permission, an item's permission
    /// has no item in play, or 64 permissions (all a move can name) are already there.
    pub fn load_play_permission(&mut self, owner: u8, card: u16, ability: u8, source: Option<u8>, used: &[String]) -> bool {
        let spec = self
            .ability_ops(card, ability)
            .into_iter()
            .filter(|op| op.kind == OpKind::PlayrulePermission)
            .find_map(|op| self.rv_spec(op.ext));
        let Some(spec) = spec else { return false };
        let zone = if spec.pr_zones & (1 << 3) != 0 { 3 } else { 2 };
        let src = source.filter(|s| self.occupied.get(*s as usize).copied().unwrap_or(false)).unwrap_or(EMPTY);
        // `lab_play_permission` keeps every permission up to the 64 a move can name (6 bits).
        if (zone == 3 && src == EMPTY) || self.play_perms.len() >= 64 {
            return false;
        }
        let mut row = PlayPerm {
            owner: owner.min(1),
            zone,
            source: if zone == 3 { src } else { EMPTY },
            source_card: if zone == 3 { self.slots[src as usize].card } else { 0 },
            // The item in play at `source` now is the one the permission is about (`under_origin`).
            source_seq: if zone == 3 { self.slots[src as usize].seq } else { 0 },
            filter: spec.filter,
            forced: spec.exerted,
            name_lock: spec.pr_name_lock,
            ..PlayPerm::empty()
        };
        for name in used {
            let Some(id) = self.db.names.get(name) else { continue };
            if !row.used.contains(&id) {
                row.used.push(id);
            }
        }
        self.play_perms.push(row);
        true
    }

    /// Position loader: a floating triggered ability of `owner`'s (rule 6.2.7.1; the referee's
    /// `floating`) that ability `ability` of `card` created (Medallion Weights' DISCIPLINE AND
    /// STRENGTH, Next Stop, Olympus, Wisdom of the Willow, Yama - Notorious Criminal), as
    /// `lab_spawn` makes it: `source` is the slot of the card it came from while that card is in
    /// play, `bound` the slot of the character it is tied to ("they", "that character"). That
    /// character in play now is the card it is about (`bound_seq`, rule 7.1.6). False when that
    /// ability creates no floating ability, or one tied to a character that isn't in play.
    pub fn load_float(&mut self, owner: u8, card: u16, ability: u8, source: Option<u8>, bound: Option<u8>) -> bool {
        let spec = self
            .ability_ops(card, ability)
            .into_iter()
            .filter(|op| op.kind == OpKind::SpawnTrigger)
            .find_map(|op| self.rv_spec(op.ext));
        let Some(spec) = spec else { return false };
        let live = |s: &u8| self.occupied.get(*s as usize).copied().unwrap_or(false);
        let (bound, bound_seq) = if spec.spawn_bind {
            match bound.filter(live) {
                Some(b) => (b, self.slots[b as usize].seq),
                None => return false,
            }
        } else {
            (EMPTY, u16::MAX)
        };
        let source = source.filter(live).unwrap_or(EMPTY);
        let source_seq = if source == EMPTY { u16::MAX } else { self.slots[source as usize].seq };
        self.trail.floats.push(Float {
            effect: spec.spawn_eff,
            owner: owner.min(1),
            source,
            source_seq,
            bound,
            bound_seq,
            once: spec.spawn_once as u8,
            this_turn: spec.spawn_this_turn as u8,
        });
        true
    }

    /// Position loader: whether the floating triggered ability that ability `ability` of `card`
    /// creates can be loaded without the card it came from (`load_float` with `source` None), as
    /// the referee's `floating` row shows it once that card is not in play (`source` null).
    ///
    /// - An action's ability runs with no card in play as its source (`start_limbo`: an action is
    ///   never in play, 7.1.5), so a floating ability it creates has none here either (`lab_spawn`
    ///   keeps `frame.source`): Wisdom of the Willow, Next Stop, Olympus.
    /// - Any other card's floating ability exists on its own once that card has left play (rule
    ///   6.2.7.1), and the card became a new card (7.1.6). The ability still refers to it where its
    ///   trigger or its effect names it, through its last known characteristics (6.7.7), and the
    ///   protocol carries none of them, nor which card it was: `lab_spawn` keeps the card's old place
    ///   and its departure facts (`Trail::gone`, `Trail::snap`), which a loaded position can't
    ///   rebuild. So only one that never names its card loads (`float_reads_source`): every Core one
    ///   (Medallion Weights' "you may draw a card", Yama - Notorious Criminal's "get 1 ink drop"). The
    ///   loader refuses a position with any other (D10).
    ///
    /// True when the ability creates no floating ability too: `load_float` refuses it.
    pub fn float_loads_without_source(&self, card: u16, ability: u8) -> bool {
        let Some(lix) = self.lab_ix(card) else { return true };
        let lab_card = self.db.lab.cards[lix];
        if ability >= lab_card.n_effects {
            return true;
        }
        if self.db.lab.effects[lab_card.effects as usize + ability as usize].trigger == TR_ACTION {
            return true;
        }
        let spec = self
            .ability_ops(card, ability)
            .into_iter()
            .filter(|op| op.kind == OpKind::SpawnTrigger)
            .find_map(|op| self.rv_spec(op.ext));
        spec.map_or(true, |spec| !self.float_reads_source(spec.spawn_eff, spec.spawn_bind))
    }

    /// Whether floating ability `effect` (`Float::effect`; tied to a character when `bound`) may
    /// read the card it came from, `Float::source`. Conservative: false only when every part of it
    /// is known not to.
    /// - Its trigger (`listen_ok`, whose observer is that card): "this character" or "another
    ///   character" unless it is tied to a character ("they" replaces "this", `bound`), "here", a
    ///   filter on the event's card or on the other character of a challenge that says "other",
    ///   "this" or "at this location" (`filt_reads_source`), "dealt by this card", an ordinal counted
    ///   at that card or of it, a condition, and the parts only a card's own listener has (its own
    ///   play, a Shift onto it, a card in the discard).
    /// - Its effect: a condition (6.2.4), a limit kept by that card (6.1.13.2), a cost, and any
    ///   instruction but a fixed number of cards drawn, of lore gained or lost, or of ink drops got,
    ///   by the players it names (`apply_lab`'s arms for those read only `amount` and `side`).
    fn float_reads_source(&self, effect: u16, bound: bool) -> bool {
        let Some(eff) = self.db.lab.effects.get(effect as usize).copied() else { return true };
        if eff.cond != 0 || eff.limit != 0 || eff.cost_ink != 0 || eff.cost_exert != 0 || eff.cost_extra != 0 || eff.alt_banish != 0 {
            return true;
        }
        if self.listen_reads_source(&eff.listen, bound, 0) {
            return true;
        }
        let mut ops = Vec::new();
        self.nested_ops(eff.ops, eff.nops, 0, &mut ops);
        ops.iter().any(|op| {
            !matches!(op.kind, OpKind::Draw | OpKind::Lore | OpKind::OpponentLosesLore | OpKind::GainDrops)
                || op.qty != 0
                || op.pred != 0
                || op.sel != 0
                || op.filt != 0
                || op.ext != 0
                || op.nchild != 0
                || op.else_n != 0
        })
    }

    /// `float_reads_source` for a trigger and its alternatives (rule 6.2.6).
    fn listen_reads_source(&self, listen: &Listen, bound: bool, depth: u8) -> bool {
        if listen.alt_n > 0 {
            return depth > 8
                || (0..listen.alt_n as u16).any(|k| {
                    self.db.lab.listens.get((listen.alt + k) as usize).map_or(true, |alt| self.listen_reads_source(alt, bound, depth + 1))
                });
        }
        (!bound && (listen.self_only != 0 || listen.other != 0))
            || listen.here != 0
            || listen.by_source != 0
            || listen.cond != 0
            || (listen.ord_n != 0 && (listen.ord_here != 0 || listen.ord_src != 0))
            || listen.own_play != 0
            || listen.shifted_onto != 0
            || listen.in_discard != 0
            || self.filt_reads_source(listen.filt, 0)
            || self.filt_reads_source(listen.other_filt, 0)
    }

    /// A card filter that reads the card the ability comes from (`lab_slot_ok`'s `source`): "other",
    /// "this", "at this location", in it or in one of its alternatives.
    fn filt_reads_source(&self, filt: u16, depth: u8) -> bool {
        if filt == 0 {
            return false;
        }
        let Some(f) = self.db.lab.filts.get(filt as usize) else { return true };
        if f.other != 0 || f.self_only != 0 || f.at_source != 0 || depth > 8 {
            return true;
        }
        if f.alt_n == 0 {
            return false;
        }
        match self.db.lab.filt_alts.get(f.alt as usize..f.alt as usize + f.alt_n as usize) {
            Some(alts) => alts.iter().any(|&a| self.filt_reads_source(a, depth + 1)),
            None => true,
        }
    }

    /// Position loader: `player` may put `additional` more cards into their inkwell this turn (the
    /// referee's `ink_allowance` player effect; ink_rules.py `apply_ink_allowance`, "This turn, you
    /// may ink an additional card": rule 4.2.3.1 adjusts 4.2.3's once-per-turn limit while it
    /// applies). It ends with the turn (`clear_this_turn`), so only a row that ends at the end of
    /// this turn (`until`: referee turn `until_turn`, this engine's `clock`, phase `until_phase`) is
    /// loaded; false for any other, which the engine has no place for (D10). No Core card makes an
    /// ink allowance, and Python's always ends with the turn it was made in.
    pub fn load_ink_allowance(&mut self, player: u8, additional: u8, until_turn: u16, until_phase: u8) -> bool {
        if until_turn != self.clock || until_phase != UNTIL_END {
            return false;
        }
        let i = player.min(1) as usize;
        self.trail.ink_extra[i] = self.trail.ink_extra[i].saturating_add(additional);
        true
    }

    /// How many times this limited lab ability of the card named `card` (`Trail::lim_top`), in
    /// `slot` when the ability was put in the bag or started, has fully resolved this turn:
    /// activated ones are kept in `once_*` by place (what `act_effects` reads), triggered ones in
    /// `trail.lims` by card.
    fn lim_used(&self, slot: u8, card: u16, effect: u16) -> u8 {
        if self.db.lab.effects[effect as usize].trigger == TR_ACTIVATE {
            return self.once_spent(slot, effect) as u8;
        }
        self.lim_uses(card, effect)
    }

    /// Count one full resolution of a limited lab ability of the card named `card` (rules 6.1.1,
    /// 6.1.13.2), whichever card is on top of `slot` now.
    fn lim_record(&mut self, slot: u8, card: u16, effect: u16) {
        if self.db.lab.effects[effect as usize].trigger == TR_ACTIVATE {
            // `once_*` is kept by place, for the card on top of it. A card no longer on top there
            // (it was covered, or left play and another card took the place, while its ability
            // resolved) can't use the ability again this turn, and the record would be the other
            // card's (6.1.13.2).
            if self.lim_id(slot) == card {
                self.mark_once(slot, effect);
            }
            return;
        }
        self.lim_write(card, effect, |n| n.saturating_add(1));
    }

    /// Python `_note_limited_progress`: `success` 0 means the previous step didn't happen (a
    /// declined "may" or payment, no legal target, a failed "[A]" and the skipped "[B]"), unless
    /// that step performed an "otherwise" alternative (`lim_alt`).
    fn note_lim_progress(&mut self) {
        if self.frame.lim_fx == u16::MAX {
            return;
        }
        if self.frame.success == 0 {
            if !self.frame.lim_alt {
                self.frame.lim_unres = true;
            }
        } else {
            self.frame.lim_alt = false;
        }
    }

    /// Python `_finish_limited_use`: the limited ability's program has ended; count the use if
    /// every effect fully resolved (rule 6.1.1).
    fn finish_lim_use(&mut self) {
        let fx = self.frame.lim_fx;
        if fx == u16::MAX {
            return;
        }
        self.frame.lim_fx = u16::MAX;
        if !self.frame.lim_unres {
            self.lim_record(self.frame.source, self.frame.src_lim, fx);
        }
    }

    /// A new card in `slot` is not the card whose limited abilities were recorded there: its own
    /// "once" abilities haven't resolved yet (rule 6.1.13.2: each ability checks independently;
    /// Python keys `resolved_counts` by the card's uid and instance). It gets a new name
    /// (`Trail::lim_top`). The uses of the card that was there stay with that card's name, for an
    /// ability of it still waiting to resolve (`BagItem::src_lim`). No card of the place's pile is
    /// one a Shift covered there (`Trail::lim_cov`).
    fn forget_slot_limits(&mut self, slot: u8) {
        self.forget_slot_once(slot);
        if (slot as usize) < MAX_SLOTS {
            self.cov_leave_all(slot);
            self.trail.lim_top[slot as usize] = self.new_lim_id();
        }
    }

    /// The "once" records of the activated abilities of the card in `slot` (`once_*`) end.
    fn forget_slot_once(&mut self, slot: u8) {
        let mut keep = 0usize;
        for i in 0..self.once_n as usize {
            if self.once_slot[i] == slot {
                continue;
            }
            self.once_slot[keep] = self.once_slot[i];
            self.once_fx[keep] = self.once_fx[i];
            keep += 1;
        }
        self.once_n = keep as u8;
    }

    /// A card is put on top of the card in `slot` (a Shift, 8.10.1; a Duo or Combo Shift onto
    /// its first base, 8.10.8.3-8.10.8.4). It is a new card that doesn't gain the text of the card
    /// under it (8.10.5, 5.1.1.6), so none of its abilities has resolved yet: each checks only its
    /// own resolutions (6.1.13.2), even when the covered card is a copy of it with the same
    /// ability. It gets a new name (`Trail::lim_top`). The covered card keeps its name, so its
    /// uses, as the first covered card of the pile (`Trail::lim_cov`), and counts them again if it
    /// is the top card again (`uncover_slot_limits`); an ability of it still waiting to resolve
    /// checks them too (`BagItem::src_lim`). The covered card's activated abilities' "once"
    /// records (`once_*`, kept by place) end: it can't use them while it is covered (only a card in
    /// play's are used, 6.3.1; 5.1.1.5), and it is the top card again only at the end of its
    /// player's turn (8.10.8.5), after the Main Phase in which they are used (6.3.1, 4.1.2).
    pub(crate) fn cover_slot_limits(&mut self, slot: u8) {
        if slot as usize >= MAX_SLOTS {
            return;
        }
        self.forget_slot_once(slot);
        let covered = self.trail.lim_top[slot as usize];
        self.cov_insert_first(slot, covered);
        self.trail.lim_top[slot as usize] = self.new_lim_id();
        // The covered card goes first in the pile: a second base's cards there move down one.
        let n = self.trail.lim_abs_n as usize;
        for a in self.trail.lim_abs[..n].iter_mut().filter(|a| a.slot == slot) {
            a.at = a.at.saturating_add(1);
        }
    }

    /// The top card of the stack in `slot` leaves it, and the card under it, the latest one a
    /// Shift covered, is the top card again (Temporary Shift's return of "only that card",
    /// 8.10.8.5). The leaving card becomes a new card (7.1.6): its "once" records end with it,
    /// and its uses stay with its old name, for an ability of it still waiting to resolve. The
    /// covered card stayed in the Play zone (5.1.1.5) and is the same card: it takes back its
    /// name, so the times its abilities fully resolved this turn still count for it (6.1.13.2). A
    /// first card no Shift covered here (in a stack the position loader built) gets a new name.
    pub(crate) fn uncover_slot_limits(&mut self, slot: u8) {
        if slot as usize >= MAX_SLOTS {
            return;
        }
        self.forget_slot_once(slot);
        // The pile's first card left the pile to be the top card: a second base's card there is
        // the same card on top (it keeps its name, as a covered card does), and the others move up
        // one. No Core sequence puts a second base's card first in a pile under a Temporary card.
        let first_abs = self.trail.lim_abs[..self.trail.lim_abs_n as usize].iter().position(|a| a.slot == slot && a.at == 0);
        self.trail.lim_top[slot as usize] = match (self.cov_index(slot, 0), first_abs) {
            (Some(i), _) => {
                let card = self.trail.lim_cov[i].card;
                self.cov_remove(i);
                card
            }
            (None, Some(k)) => {
                let card = self.trail.lim_abs[k].card;
                self.abs_retain(|a| a.slot != slot || a.at != 0);
                card
            }
            (None, None) => self.new_lim_id(),
        };
        let n = self.trail.lim_abs_n as usize;
        for a in self.trail.lim_abs[..n].iter_mut().filter(|a| a.slot == slot) {
            a.at = a.at.saturating_sub(1);
        }
    }

    /// The card at `index` of the pile under `slot` leaves the pile (it becomes a new card,
    /// 7.1.6). If a Shift covered it (`Trail::lim_cov`), it is no longer one of the place's covered
    /// cards; its uses stay with its name, for an ability of it still waiting to resolve.
    pub(crate) fn pile_card_limits_leave(&mut self, slot: u8, index: usize) {
        if let Some(i) = self.cov_index(slot, index) {
            self.cov_remove(i);
        }
        // A second base's card leaves with it if it was that card, and those after it move up one.
        self.abs_retain(|a| a.slot != slot || a.at as usize != index);
        let n = self.trail.lim_abs_n as usize;
        for a in self.trail.lim_abs[..n].iter_mut().filter(|a| a.slot == slot && a.at as usize > index) {
            a.at -= 1;
        }
    }

    /// Every card of the pile under `slot` leaves it (7.1.6): none is a covered card any more. The
    /// top card keeps its name and uses.
    pub(crate) fn pile_limits_leave_all(&mut self, slot: u8) {
        self.cov_leave_all(slot);
    }

    /// The `Trail::lim_cov` row of the card at `index` of the pile under `slot`, if a Shift covered
    /// it: the covered cards are the pile's first, in order.
    fn cov_index(&self, slot: u8, index: usize) -> Option<usize> {
        self.trail.lim_cov[..self.trail.lim_cov_n as usize]
            .iter()
            .enumerate()
            .filter(|(_, c)| c.slot == slot)
            .nth(index)
            .map(|(i, _)| i)
    }

    fn cov_remove(&mut self, i: usize) {
        let n = self.trail.lim_cov_n as usize;
        for j in i..n - 1 {
            self.trail.lim_cov[j] = self.trail.lim_cov[j + 1];
        }
        self.trail.lim_cov_n -= 1;
    }

    /// The card named `card` becomes the first covered card of the pile under `slot`.
    fn cov_insert_first(&mut self, slot: u8, card: u16) {
        let n = self.trail.lim_cov_n as usize;
        assert!(n < u16::MAX as usize, "cov_insert_first: {n} covered cards in play (lim_cov_n is a u16)");
        let at = self.cov_index(slot, 0).unwrap_or(n);
        let row = LimCov { slot, card };
        // A new last row (the table moves to the heap past its inline rows), then the rows from
        // `at` move down one.
        self.trail.lim_cov.put(n, row);
        for j in (at + 1..=n).rev() {
            self.trail.lim_cov[j] = self.trail.lim_cov[j - 1];
        }
        self.trail.lim_cov[at] = row;
        self.trail.lim_cov_n += 1;
    }

    fn cov_leave_all(&mut self, slot: u8) {
        let mut keep = 0usize;
        for i in 0..self.trail.lim_cov_n as usize {
            let c = self.trail.lim_cov[i];
            if c.slot != slot {
                self.trail.lim_cov[keep] = c;
                keep += 1;
            }
        }
        self.trail.lim_cov_n = keep as u16;
        // Nor any card a second base brought there (`Trail::lim_abs`).
        self.abs_retain(|a| a.slot != slot);
    }

    fn once_spent(&self, slot: u8, effect: u16) -> bool {
        (0..self.once_n as usize).any(|i| self.once_slot[i] == slot && self.once_fx[i] == effect)
    }

    fn mark_once(&mut self, slot: u8, effect: u16) {
        if self.once_spent(slot, effect) {
            return;
        }
        // A record dropped here would let the ability resolve again within its period (6.1.13.2).
        assert!((self.once_n as usize) < self.once_fx.len(), "mark_once: the once table (ONCE_N = {ONCE_N}) is full");
        let i = self.once_n as usize;
        self.once_slot[i] = slot;
        self.once_fx[i] = effect;
        self.once_n += 1;
    }

    fn clear_once(&mut self, player: u8) {
        let mut keep = 0usize;
        for i in 0..self.once_n as usize {
            let slot = self.once_slot[i];
            let occupied = self.occupied.get(slot as usize).copied().unwrap_or(false);
            // A record for a card that has left play is over as well: it must not pass to the next
            // card in that slot (rule 6.1.13.2, each ability checks only itself; `forget_slot_limits`).
            if !occupied || self.slots[slot as usize].owner == player {
                continue;
            }
            self.once_slot[keep] = slot;
            self.once_fx[keep] = self.once_fx[i];
            keep += 1;
        }
        self.once_n = keep as u8;
    }

    /// Every usable lab ability of the card in `slot` (the first 20 used to be listed and the rest
    /// dropped, D07). A card has its own abilities and one instance per static in play that gives
    /// it one (Dumbo - Ninth Wonder of the Universe: "Your other characters with Evasive gain …"),
    /// far fewer than the `ACT_MAX` a move can name in a legal game; past it the engine stops.
    fn lab_acts(&self, slot: u8, out: &mut MoveList) {
        let acts = self.act_effects(slot);
        assert!(acts.len() <= ACT_MAX, "lab_acts: {} usable abilities on one card; Move::Activate names at most {ACT_MAX}", acts.len());
        for i in 0..acts.len() {
            out.push(Move::Activate {
                slot,
                ability: LAB_ACT_BASE + i as u8,
            });
        }
    }

    /// Removes the rows whose duration ends now: "this challenge" (phase 4) with the challenge;
    /// "during their next turn" (phase 3) at the end of that turn, `who`'s turn in which it is in
    /// force (durations.py `expire_timed`: `expires_turn` = `active_turn`). A row still waiting
    /// for a later turn of `who`'s stays.
    fn expire_timed(&mut self, phase: u8) {
        let active = self.active;
        self.trail.timed.retain(|a| !(a.phase == phase && (phase != 3 || (a.who == active && a.in_force()))));
    }
}
