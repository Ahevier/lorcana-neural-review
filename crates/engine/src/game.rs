//! Rules state machine.
//!
//! `Game` is a plain value: cloning it is a memcpy of a few kilobytes plus an
//! `Arc` bump on the shared card database.
//! Zones are fixed arrays so applying a move does not allocate.

use std::sync::Arc;

use crate::card::CardDb;
use crate::effect::*;
use crate::lab::{
    LAB_NO_BE_CHALLENGED, LAB_NO_CHALLENGE, LAB_NO_CHALLENGE_DAMAGE, LAB_NO_DAMAGE, LAB_NO_DAMAGE_CHALLENGING, LAB_NO_QUEST, LAB_NO_READY,
    LAB_NO_SING, LAB_NO_SING_ALONE, STAT_LORE, STAT_WILLPOWER,
};
use crate::rng::Rng;

/// Permanents in play, both players together. The rules set no limit (a player could have every
/// card they own in play), and slot masks are 64 bits wide, so this is not raised to the 120 cards
/// two 60-card decks hold: a 41st permanent stops the engine (`enter_fresh`), and a play is offered
/// even on a full board, so a legal move is never silently missing (D07).
pub const MAX_SLOTS: usize = 40;
/// Cards in one deck, hand, discard pile or inkwell. A Core deck "consists of 60 or more cards"
/// (glossary "deck"), but the engine takes decks of at most 60 and stops on a longer one where decks
/// are built (`load_deck`, `set_zone_cards`, `from_visible`). Every card goes to its own player's
/// zones (1.12.1, 7.6.1; every Core effect that moves a card puts it into its own player's hand,
/// deck, discard or inkwell, or under one of that player's own cards), so with at most 60 cards each
/// no zone can ever hold more than 60: the full-zone guards below are never reached (D07).
pub const MAX_ZONE: usize = 60;
/// Cards under one permanent (Shift stacks, Boost and put-under cards; 5.1.1.5-5.1.1.7, 8.4.1,
/// 8.10.1). No rule limits a pile. A pile holds only its player's own cards (Shift onto one of your
/// characters, Boost and every Core put-under effect use your own cards), and never its top card,
/// so it holds at most MAX_ZONE - 1: this bound is never reached and a legal Boost or Shift is never
/// refused (D07). It was 4, then 16 (a Boost was refused at 16 cards under, and a Shift onto a
/// 16-card stack was paid and the card discarded).
pub const MAX_UNDER: usize = MAX_ZONE;
/// Triggered abilities waiting in the bag kept inline; more than this spill to the heap (`Spill`),
/// so a 33rd waiting ability is no longer dropped (6.2.3, D07).
pub const MAX_BAG: usize = 32;
pub const LORE_TO_WIN: i16 = 20;
const EMPTY: u8 = 255;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Opening {
    /// Both players keep. Equivalent to choosing the empty mulligan.
    Keep,
    /// Stop on the starting player's mulligan decision.
    Mulligan,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Outcome {
    Ongoing,
    Win(u8),
    Draw,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum How {
    Cast { exerted: bool },
    Shift { onto: u8, exerted: bool },
    Duo { a: u8, b: u8 },
    Sing { a: u8, b: u8, c: u8 },
    SingAll,
    /// Sing Together (Python `begin_singing`): its singers are chosen next, one at a time
    /// (`Pending::Singers`).
    Together,
}

/// A free move made this turn (rule 6.1.10; `Game::free_moves`): the position it was made from, as
/// `Game::loop_parts` gives it, and the move.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
struct FreeMove {
    /// The position without where the characters are.
    base: u64,
    /// Where the characters are (`Game::at_part`).
    at: u64,
    character: u8,
    location: u8,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Move {
    Mulligan(u8),
    Ink(u8),
    /// Inked from the discard (Python `ink` with zone "discard", allowed by an `ink_permission`
    /// for the discard: Moana - Curious Explorer): the card's index there.
    InkDiscard(u8),
    Play { hand: u8, how: How },
    Quest(u8),
    Challenge { attacker: u8, defender: u8 },
    Relocate { character: u8, location: u8 },
    Activate { slot: u8, ability: u8 },
    Boost(u8),
    /// Played through a permission (Python kind `play_rule`; see `legal_play_rules`): the card's
    /// zone (0 hand, 1 discard, 2 under the permission's item) and index there, how it is played,
    /// which permission, and the discard card put on the bottom as the cost (255 for none). From
    /// the discard or under an item, 255 is a paid play, a discard card's index pays the card's
    /// own `self_free_cost` rule (SPRING-LOADED: played for free), and `cost` 0x80 | k uses the
    /// card's own play rule, its static k: a plain "for free" rule (GOOD FRIEND), or an alternate
    /// Shift cost (FOOLS!) whose cards are chosen next.
    PlayRule { zone: u8, index: u8, how: How, perm: u8, cost: u8 },
    EndTurn,
    Choose(u16),
    Decline,
}

/// A permission to play cards from a zone until the end of the turn (play_rules.py
/// `start_play_rule`, `playrule_permission`): Remember Me, The Black Cauldron.
#[derive(Clone, Debug, Hash)]
struct PlayPerm {
    owner: u8,
    /// 2 discard, 3 under the source item.
    zone: u8,
    /// Under: the item's slot and card (Python `source_instance`: that particular item).
    source: u8,
    source_card: u16,
    /// Under: the item's `Perm::seq` when the permission was made. "This item" is that card only
    /// while it stays in play (a Shift keeps the seq); a card put into the slot after it left play
    /// is a new card (7.1.6), even another copy of it, and the permission doesn't reach it.
    source_seq: u16,
    /// `CardMatch` index of the cards it covers.
    filter: u16,
    forced: bool,
    name_lock: bool,
    /// The names of the characters played through it this turn, for a name-locking permission
    /// (Remember Me: "you can't play characters with the same name as characters you played this
    /// way this turn"). The rules set no limit on how many characters are played this way, so
    /// neither does this list: a table of 8 stopped recording the ninth name, and a second card
    /// with that name could be played (D07).
    used: Vec<u16>,
}

impl PlayPerm {
    const fn empty() -> Self {
        Self { owner: 0, zone: 0, source: EMPTY, source_card: 0, source_seq: 0, filter: 0, forced: false, name_lock: false, used: Vec::new() }
    }
}

/// The legal moves of a position. The first 512 are kept inline; a longer list moves to the heap
/// (`more`), so no legal move is ever dropped (D07: `push` used to drop the 513th).
#[derive(Clone, Debug)]
pub struct MoveList {
    items: [std::mem::MaybeUninit<Move>; 512],
    /// Every move once there are more than `items` holds (empty until then).
    more: Vec<Move>,
    pub len: usize,
}

impl Default for MoveList {
    fn default() -> Self {
        Self {
            // MaybeUninit is valid without writing the moves. Only `len` slots are read.
            items: unsafe { std::mem::MaybeUninit::uninit().assume_init() },
            more: Vec::new(),
            len: 0,
        }
    }
}

impl MoveList {
    pub fn push(&mut self, m: Move) {
        if self.more.is_empty() {
            if self.len < self.items.len() {
                self.items[self.len].write(m);
                self.len += 1;
                return;
            }
            let inline = unsafe { std::slice::from_raw_parts(self.items.as_ptr() as *const Move, self.len) };
            self.more.extend_from_slice(inline);
        }
        self.more.truncate(self.len);
        self.more.push(m);
        self.len += 1;
    }

    pub fn as_slice(&self) -> &[Move] {
        if self.more.is_empty() {
            unsafe { std::slice::from_raw_parts(self.items.as_ptr() as *const Move, self.len) }
        } else {
            &self.more[..self.len]
        }
    }
}

/// A table of rows kept inline up to `N`, so cloning a `Game` stays a copy of its bytes, that moves
/// to the heap once a row past `N` is added: the rules set no limit on the waiting triggered
/// abilities (6.2.3), the lasting effects or the quoted payments, so a full table must not drop a
/// row (D07). Its owner keeps the row count, as it did for the fixed arrays: rows below the count
/// are read and written by index, and `put` writes any row up to the count (the count itself adds
/// one).
#[derive(Clone, Debug, Hash)]
pub(crate) struct Spill<T: Copy, const N: usize> {
    inline: [T; N],
    /// Every row once there are more than `N` (empty until then).
    heap: Vec<T>,
}

impl<T: Copy, const N: usize> Spill<T, N> {
    pub(crate) fn new(fill: T) -> Self {
        Self { inline: [fill; N], heap: Vec::new() }
    }

    /// Write row `i` (`i` at most the owner's row count; equal to it adds a row).
    pub(crate) fn put(&mut self, i: usize, row: T) {
        if self.heap.is_empty() {
            if i < N {
                self.inline[i] = row;
                return;
            }
            self.heap.extend_from_slice(&self.inline);
        }
        if i < self.heap.len() {
            self.heap[i] = row;
        } else {
            assert!(i == self.heap.len(), "Spill::put: row {i} skips past the {} rows", self.heap.len());
            self.heap.push(row);
        }
    }

    /// Whether the rows have moved to the heap (cloning the table then allocates).
    pub(crate) fn spilled(&self) -> bool {
        !self.heap.is_empty()
    }

    fn rows(&self) -> &[T] {
        if self.heap.is_empty() {
            &self.inline
        } else {
            &self.heap
        }
    }

    fn rows_mut(&mut self) -> &mut [T] {
        if self.heap.is_empty() {
            &mut self.inline
        } else {
            &mut self.heap
        }
    }
}

impl<T: Copy, const N: usize, I: std::slice::SliceIndex<[T]>> std::ops::Index<I> for Spill<T, N> {
    type Output = I::Output;
    fn index(&self, i: I) -> &I::Output {
        &self.rows()[i]
    }
}

impl<T: Copy, const N: usize, I: std::slice::SliceIndex<[T]>> std::ops::IndexMut<I> for Spill<T, N> {
    fn index_mut(&mut self, i: I) -> &mut I::Output {
        &mut self.rows_mut()[i]
    }
}

#[derive(Clone, Copy, Debug, Hash)]
struct Player {
    deck: [u16; MAX_ZONE],
    deck_len: u8,
    hand: [u16; MAX_ZONE],
    hand_len: u8,
    /// Beside `hand`: the discard serial (`Game::disc_ser`) a card had when it went from its
    /// discard pile to this hand, 0 for none (drawn, or from any other zone); 0 past `hand_len`.
    /// It names the card's own earlier trip to the discard (rule 6.1.6: Firefly Swarm's "2 or more
    /// other cards were put into your discard this turn" leaves it out; RULES-CHECK B32). Not
    /// part of `fingerprint` as raw numbers (`trip_key`).
    hand_ser: [u16; MAX_ZONE],
    discard: [u16; MAX_ZONE],
    discard_len: u8,
    ink: [u16; MAX_ZONE],
    ink_len: u8,
    ink_exerted: u8,
    ink_drops: u8,
    lore: i16,
    opening: u8,
    /// Cards in this player's Play zone that aren't in play and aren't in any permanent's pile:
    /// what is left of a pile when a Temporary card returns alone from its top and the first card
    /// under it is facedown (`resolve_temp_shift`; 8.10.8.5 "return only that card to your hand").
    /// They stay in the Play zone (5.1.1.5), each faceup or facedown as it was (5.1.1.9,
    /// 5.1.1.10), and none of them is in play: a facedown card never is (5.1.1.10), and the cards
    /// under it are under a card (5.1.1.8). In pile order, as left; bit `i` of `play_rest_down`
    /// set: `play_rest[i]` is facedown. Python keeps them in `s.limbo` with zone "play"
    /// (shift_rules.py `resolve_temporary_return`). Not in `summary` (Python's lockstep summary
    /// shows no limbo); counted by `audit`. They are this player's own cards (MAX_ZONE).
    play_rest: [u16; MAX_ZONE],
    play_rest_len: u8,
    play_rest_down: u64,
}

impl Player {
    fn new() -> Self {
        Self {
            deck: [0; MAX_ZONE],
            deck_len: 0,
            hand: [0; MAX_ZONE],
            hand_len: 0,
            hand_ser: [0; MAX_ZONE],
            discard: [0; MAX_ZONE],
            discard_len: 0,
            ink: [0; MAX_ZONE],
            ink_len: 0,
            ink_exerted: 0,
            ink_drops: 0,
            lore: 0,
            opening: 0,
            play_rest: [0; MAX_ZONE],
            play_rest_len: 0,
            play_rest_down: 0,
        }
    }

    fn ready_ink(&self) -> u8 {
        self.ink_len.saturating_sub(self.ink_exerted)
    }
}

#[derive(Clone, Copy, Debug, Hash)]
struct Perm {
    card: u16,
    owner: u8,
    damage: u8,
    exerted: u8,
    drying: u8,
    played_this_turn: u8,
    /// Ink drops were removed to play it (engine.py `played_with_drop`, Madam Mim).
    played_drop: u8,
    at: u8,
    str_mod: i8,
    wp_mod: i8,
    lore_mod: i8,
    str_long: [i8; 2],
    wp_long: [i8; 2],
    lore_long: [i8; 2],
    grant_turn: u16,
    grant_long: [u16; 2],
    grant_next: u16,
    challenger_turn: i8,
    challenger_next: i8,
    /// Challenger +N until the start of a player's next turn, by that player (as `resist_long`).
    challenger_long: [i8; 2],
    resist_turn: i8,
    resist_long: [i8; 2],
    /// Classifications an effect gave it until the start of player i's next turn (applied_rules
    /// `apply` with `classifications`, read by classification_rules.py `_base_classifications`),
    /// two per player, 0 = none.
    class_long: [[u16; 2]; 2],
    /// Classifications an effect gave it this turn ("… gains the X classification this turn",
    /// classification_rules.py `compile_classification`'s `this_turn`), two, 0 = none; gone at the
    /// end of the turn with the other "this turn" grants.
    class_turn: [u16; 2],
    singer_turn: i8,
    /// "Counts as having +N cost to sing songs this turn" applied to it, added up (Ancestral
    /// Guitar; durations.py `add_timed` `singing_bonus`, read by `rule_singing_value`: 8.11.3).
    sing_bonus_turn: i8,
    cant_quest: u8,
    cant_quest_next: u8,
    cant_ready: u8,
    cant_challenge: u8,
    /// "Can challenge ready characters this turn" from an applied effect (Python's timed row
    /// `permissions: {challenge_ready}`, read by `permitted`).
    may_challenge_ready: u8,
    /// 1 + the effect that banishes this character at the end of its player's turn (Mystical
    /// Inkcaster: "At the end of your turn, banish them"); 0 = none. Leaving play clears it.
    end_banish: u16,
    once_used: u8,
    /// Plays counted this turn against its limited payment modifiers, by static index (engine.py
    /// `consume_static_payments`, key `payment:{uid}:{instance}:{index}`), and moves against its
    /// optional move discount (static_rules.py `consume_move_discounts`, key `move:…`).
    pay_used: [u8; 2],
    /// Restrictions from the referee that are not owned by a timed effect.
    ref_lock: u8,
    /// 1: the top card was played with Temporary Shift and the delayed triggered ability that play
    /// created is still waiting for it (8.10.8.5: "At the end of your turn, if this card is in
    /// play, remove all damage from it and return only that card to your hand"; 6.2.7.2). Each
    /// Temporary Shift play has its own, for that card only: the cards of the pile keep theirs in
    /// `temp_under`. A card put on top with Shift or any other variant has none (8.10.1, 8.10.8).
    temp_shift: u8,
    boosted: u8,
    /// A damage barrier ("the next time they would be dealt damage they take no damage instead",
    /// damage_rules.py `next_dealt_prevention`): the clock at whose start it ends, 0 for none.
    prevent: u16,
    /// The cards under this one, as one pile (rules 5.1.1.5-5.1.1.7, 8.4.1, 8.10.1; Python's
    /// `b.under`): Shift bases, Boost cards and every other card put under it, in Python's order
    /// (a Shift puts the covered card and its pile first; Boost and put-under cards go last).
    under: [u16; MAX_UNDER],
    under_len: u8,
    /// Bit `i` set: `under[i]` is facedown (Boost, put-under cards; 8.4.1, 5.1.1.10). Shift bases
    /// and cards put under faceup are faceup (5.1.1.9). 64 bits: one per card a pile can hold.
    under_down: u64,
    /// Bit `i` set: `under[i]` is a Temporary card whose own delayed return is still waiting, as
    /// `temp_shift` is for the top card. A Temporary card covered since its play still returns, from
    /// the middle or the bottom of the stack (official Attack of the Vine ruling, 1.1.4). The bit
    /// moves with its card when the pile changes and ends when the card leaves the pile
    /// (`shift_onto`, `absorb_stack`, `remove_under`, `take_all_under`). Bits past `under_len`
    /// are always clear.
    temp_under: u64,
    /// When it entered play, counted up (Python's permanent `uid` order; a Shift keeps it).
    seq: u16,
    /// The character whose ability last put damage on this card since the last game state check,
    /// and that character's `seq` (`EMPTY`: none). Rule 1.8.1.4: "A character or location banished
    /// as a result of … taking damage from a character's ability since the last game state check
    /// is considered banished by that character." Set by `note_hurt_by`, read and cleared by
    /// `game_state_check`; it leaves play with the card.
    hurt_by: u8,
    hurt_by_seq: u16,
}

impl Perm {
    fn empty() -> Self {
        Self {
            card: 0,
            owner: 0,
            damage: 0,
            exerted: 0,
            drying: 0,
            played_this_turn: 0,
            played_drop: 0,
            at: EMPTY,
            str_mod: 0,
            wp_mod: 0,
            lore_mod: 0,
            str_long: [0; 2],
            wp_long: [0; 2],
            lore_long: [0; 2],
            grant_turn: 0,
            grant_long: [0; 2],
            grant_next: 0,
            challenger_turn: 0,
            challenger_next: 0,
            challenger_long: [0; 2],
            resist_turn: 0,
            resist_long: [0; 2],
            class_long: [[0; 2]; 2],
            class_turn: [0; 2],
            singer_turn: 0,
            sing_bonus_turn: 0,
            cant_quest: 0,
            cant_quest_next: 0,
            cant_ready: 0,
            cant_challenge: 0,
            may_challenge_ready: 0,
            end_banish: 0,
            once_used: 0,
            pay_used: [0; 2],
            ref_lock: 0,
            temp_shift: 0,
            boosted: 0,
            prevent: 0,
            under: [0; MAX_UNDER],
            under_len: 0,
            under_down: 0,
            temp_under: 0,
            seq: 0,
            hurt_by: EMPTY,
            hurt_by_seq: 0,
        }
    }
}

#[derive(Clone, Copy, Debug, Hash)]
struct BagItem {
    slot: u8,
    ability: u8,
    controller: u8,
    ctx_card: u16,
    ctx_player: u8,
    /// A lab trigger's event card (Python `event_instance`), kept after it left play;
    /// u16::MAX when none.
    ev_card: u16,
    /// That card's discard serial (`Game::disc_ser`) when the event is about a card in a discard
    /// pile, so "this card" / "that character" is that one card (rules 6.1.11, 6.1.11.1), or, for
    /// an action played, the serial that card keeps if it goes to the discard (`play_ser`); 0 none.
    /// For a Temporary Shift return (ability 253, `queue_end`), the name its own card has for its
    /// limited uses (`Trail::lim_top`, `Trail::lim_cov`), 0 when it has none.
    ev_ser: u16,
    /// A lab trigger's event player (Python `event_context['event_player']`): the player who
    /// quested, played, … ("their player" of Source of the Vine); EMPTY when none.
    ev_player: u8,
    /// A lab trigger's event `amount` (`EvDetail::amount`: the damage a "damage_dealt" event dealt,
    /// or the damage a "healed" event removed), for the `context` quantity `amount` and, after a
    /// removal, `removed_damage`; 0 when none.
    amount: u8,
    /// The source's `Perm::seq` when the ability was put in the bag (Python `source_instance`),
    /// so a later card in that slot is not taken for it; u16::MAX when unknown (`push_bag` sets
    /// it from the slot).
    src_seq: u16,
    /// The source card's name for its uses of limited abilities (`Trail::lim_top`) when the
    /// ability was put in the bag: the card the ability is of, which checks and counts its own uses
    /// as it resolves (6.1.13.2), even after a card was shifted onto it (8.10.5, 5.1.1.6) or it
    /// left the top of its stack. 0 when unknown (`push_bag` sets it from the slot).
    src_lim: u16,
    /// A native (`queue_trigger`) ability's card: the card whose printed ability `ability` is, as
    /// it was when the ability was put in the bag. Its program is that card's, whatever is in the
    /// slot when it resolves (`resolve_bag_index`): a card put into the slot after it left play is
    /// a new card with its own abilities (7.1.6), and a card shifted onto it doesn't gain its text
    /// (5.1.1.6, 8.10.5). u16::MAX for the other kinds of bag items, which name their program
    /// otherwise (`ctx_card`, `support_ip`).
    src_card: u16,
    /// How many cards were under the event's card when the event happened (Python
    /// `event_under_count`).
    ev_under: u8,
    /// The event was the source's own leaving play (`departed_state`).
    own_exit: bool,
    /// The location the trigger named, as it was when the ability was added to the bag
    /// (`EvFacts`).
    ev: EvFacts,
}

/// The location a triggered ability's event named, kept while the ability waits in the bag (Python
/// `event_context['location']` / `['location_lore']`, recorded by `_emit` and `_queue`). The bag
/// doesn't drop an ability whose card left play (7.7), and its text still means what its trigger
/// named: "that location" is the location the trigger mentioned (6.1.11), and once that location is
/// no longer in play its ◊ is the last known one (6.7.7).
#[derive(Clone, Copy, Debug, Hash)]
struct EvFacts {
    /// The location the event named, EMPTY when none: where the event's card was (Python `_emit`'s
    /// `location`, or `_queue`'s `b.location` for a card's own trigger), or the event's card itself
    /// when it is a location (the location just played: `event_uid`).
    loc: u8,
    /// That location's `Perm::seq`, so a later card in the same slot isn't taken for it.
    loc_seq: u16,
    /// That location's ◊ when the event happened; once the location leaves play, its last known ◊
    /// (6.7.7; engine.py `_remember_departure` updates `location_lore`, here `remember_location`).
    loc_lore: i8,
    /// The `Perm::seq` of the event's card (`BagItem::ctx_player`, Python `event_uid`) when the
    /// ability was added to the bag, so "that character" / "them" is that card only and never a
    /// new card that later took its slot (7.1.6, 6.1.11.1; `event_subject`); u16::MAX when the
    /// event's card wasn't in play.
    subj_seq: u16,
    /// The event's card itself, by its name for limited uses (`Trail::lim_top`) when the ability
    /// was added to the bag: the card on top of `ctx_player`'s stack then. The stack's `Perm::seq`
    /// stays when a Temporary Shift card returns alone (8.10.8.5) and two copies of one card share
    /// everything else a stack holds; the name is that physical card's, kept while it stays in the
    /// stack, covered by a Shift too (`Trail::lim_cov`). 0 when the event's card wasn't in play
    /// (`event_subject`; A46).
    subj_lim: u16,
}

impl EvFacts {
    const NONE: EvFacts = EvFacts { loc: EMPTY, loc_seq: 0, loc_lore: 0, subj_seq: u16::MAX, subj_lim: 0 };
}

/// An action card in the Play zone (rules 5.4.1, 7.4.1: "Actions can be in the Play zone only for
/// as long as their effect is resolving"). The first entry is the action whose effect resolves now;
/// an action played while an effect resolves waits behind it (6.7.8, 6.7.8.1; engine.py
/// `action_queue`). Its effect never enters the bag (5.4.1.2, 7.7.2).
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
struct Limbo {
    owner: u8,
    card: u16,
    /// "Put it on the bottom of your deck instead of into your discard" (play_rules.py
    /// `cleanup_bottom`, `route_play_cleanup`; Max Goof - Chart Topper).
    bottom: bool,
    /// How many of the card's own effects have started (engine.py moves them to `s.pending`).
    next: u8,
    /// The play's context for its effect (engine.py `source_context`: `sang_this_song`,
    /// `song_singers`), kept while it waits.
    sang: u8,
    singers: u64,
    /// An ink drop was removed to play it (engine.py's action context `played_with_drop`:
    /// `bool(action.get('drops'))`), read by "If you removed an ink drop to play this action"
    /// (Jousting Match, Intense Research).
    drop: bool,
    /// The discard serial the card had when it last left a discard pile for the hand it was
    /// played from, or for the Play zone (`Player::hand_ser`); 0 for none. "Other" leaves out
    /// that card's own earlier trips to the discard (rule 6.1.6, `hist_count`), and the trip it
    /// makes when it leaves the Play zone continues them (`link_trip`).
    ser: u16,
}

const LIMBO_N: usize = 4;

/// Referee `restricted` / lasting-effect restriction names.
pub const RESTRICT_QUEST: u8 = 1 << 0;
pub const RESTRICT_CHALLENGE: u8 = 1 << 1;
pub const RESTRICT_BE_CHALLENGED: u8 = 1 << 2;
pub const RESTRICT_READY: u8 = 1 << 3;
pub const RESTRICT_MOVE: u8 = 1 << 4;
pub const RESTRICT_SING: u8 = 1 << 5;
/// "Takes no damage from challenges" for a time (`challenge_damage`: Beast - Snowfield
/// Troublemaker, Rafiki - Mystical Fighter "this challenge").
pub const RESTRICT_CHALLENGE_DAMAGE: u8 = 1 << 6;
/// "Takes no damage while challenging this turn" (`damage_while_challenging`: Pushing Boundaries).
pub const RESTRICT_DAMAGE_CHALLENGING: u8 = 1 << 7;

/// When a lasting effect ends. The effect is gone once that phase of `until_turn` begins.
pub const UNTIL_START: u8 = 1;
pub const UNTIL_READY: u8 = 2;
pub const UNTIL_END: u8 = 3;
pub const UNTIL_CHALLENGE: u8 = 4;

/// Lasting-effect rows (`ref_fx`) and quoted payments (`pays`) kept inline; more spill to the heap
/// (`Spill`). The rules set no limit on either: an effect can restrict every opposing character for
/// a turn, one row each, and the referee quotes each card in a hand of any size (7.3.3). A full
/// table used to drop the row (D07).
const REF_N: usize = 24;
const PAY_N: usize = 16;
/// Pending "you pay N ⬡ less for the next …" discounts (`reductions`) kept inline; more spill to
/// the heap (`Spill`). The rules set no limit: each applies to the next card it fits played this
/// turn (4.3.2.3, 4.3.6), and a turn can make more than 8 (Duckburg - Funso's Funzone with nine
/// characters questing there; Lantern, Pluto - Friendly Pooch and Hamm - Piggy Bank used before a
/// character is played). The 8-row table dropped the 9th (D07).
const RED_N: usize = 8;

#[derive(Clone, Copy, Debug, Hash)]
struct RefFx {
    on: u8,
    /// `EMPTY` means the effect applies to every character.
    slot: u8,
    restrict: u8,
    keywords: u16,
    d_str: i8,
    d_wp: i8,
    d_lore: i8,
    until_turn: u16,
    until_phase: u8,
    /// `EMPTY` unless the effect lasts only while this slot is in play.
    while_slot: u8,
    active: u8,
    from_turn: u16,
    /// `PERMIT_*` bits: what the effect allows (Python's timed row `permissions`).
    permit: u8,
    /// Numeric keywords the effect gives: Challenger +N and Resist +N add up, Singer N is the
    /// larger of all (engine.py `keywords`).
    challenger: i8,
    resist: i8,
    singer: i8,
    /// A classification the effect gives (Detective's Badge, Magical Hunny Staff; Python's timed
    /// row `classifications`, read by classification_rules.py `_base_classifications`); 0 none.
    class: u16,
    /// "Counts as having +N cost to sing songs" (the row's `singing_bonus`): rows add up (8.11.3).
    sing_bonus: i8,
}

impl RefFx {
    const fn empty() -> Self {
        Self {
            on: 0,
            slot: EMPTY,
            restrict: 0,
            keywords: 0,
            d_str: 0,
            d_wp: 0,
            d_lore: 0,
            until_turn: 0,
            until_phase: 0,
            while_slot: EMPTY,
            active: 0,
            from_turn: 0,
            permit: 0,
            challenger: 0,
            resist: 0,
            singer: 0,
            class: 0,
            sing_bonus: 0,
        }
    }
}

/// Referee `lasting_effects` permission names.
pub const PERMIT_CHALLENGE_READY: u8 = 1 << 0;

/// One timed effect from the referee (`lasting_effects`, `global_effects`): what it changes, and
/// when it is in force. `slot` `None` applies it to every character; `from_turn` 0 means it is not
/// waiting to start; `while_slot` `None` means it is not tied to another card staying in play.
#[derive(Clone, Copy, Debug, Default)]
pub struct RefereeEffect {
    pub slot: Option<u8>,
    pub restrict: u8,
    pub keywords: u16,
    pub d_str: i8,
    pub d_wp: i8,
    pub d_lore: i8,
    pub permit: u8,
    pub challenger: i8,
    pub resist: i8,
    pub singer: i8,
    /// The row's `singing_bonus` (guest_match.py `_lasting`; Ancestral Guitar: "counts as having +2
    /// cost to sing songs this turn").
    pub singing_bonus: i8,
    pub active: bool,
    pub from_turn: u16,
    pub until_turn: u16,
    pub until_phase: u8,
    pub while_slot: Option<u8>,
    /// A classification it gives (`classifications`); 0 none.
    pub class: u16,
}

#[derive(Clone, Copy, Debug, Hash)]
struct PayFix {
    on: u8,
    player: u8,
    hand: u8,
    card: u16,
    shift: u8,
    cost: u8,
}

impl PayFix {
    const fn empty() -> Self {
        Self { on: 0, player: 0, hand: 0, card: 0, shift: 0, cost: 0 }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum Phase {
    Mulligan,
    Ready,
    Set,
    Draw,
    Main,
    End,
}

#[derive(Clone, Copy, Debug, Hash)]
struct Challenge {
    /// The combatants' slots. One that has left play stays named here, so the abilities of the
    /// card that left still find the other one (`challenge_other`); `seq` tells whether the card
    /// now in a slot is still that combatant (`in_the_challenge`, `is_challenger`,
    /// `is_challenged`).
    attacker: u8,
    defender: u8,
    /// 0 = declaration triggers still resolving, 1 = damage has been dealt.
    stage: u8,
    /// Who took challenge damage, until the game state check after the damage step reads it
    /// (damage_rules.py `damage_pending`): bit 0, the defender was dealt damage by the attacker;
    /// bit 1, the attacker by the defender. Rule 1.8.1.4: a character banished there "is
    /// considered banished by that character". It is only that credit: whether a combatant is
    /// banished "in a challenge" doesn't depend on it (`in_the_challenge`, `banish_together`).
    hit: u8,
    /// `Perm::seq` of the defender and of the attacker when the challenge was declared: a new card
    /// that later takes the place one of them left is not in the challenge (Python keeps uids;
    /// rule 4.6.9: a combatant that leaves play is out of the challenge).
    seq: [u16; 2],
}

#[derive(Clone, Copy, Debug, Hash)]
struct Frame {
    active: bool,
    ip: u16,
    end: u16,
    controller: u8,
    source: u8,
    sel: [u8; 8],
    sel_len: u8,
    picks_left: u8,
    multi: u8,
    choice_ready: bool,
    choice: u16,
    declined: bool,
    revealed: [u16; 8],
    revealed_len: u8,
    revealed_owner: u8,
    resolving_action: bool,
    lab: bool,
    stack: [(u16, u16); 8],
    sp: u8,
    bound: u8,
    use_bound: u8,
    success: u8,
    group_on: u8,
    group_i: u8,
    gate: u8,
    pick_sel: u16,
    removed: u8,
    /// A look/reveal in progress (`lab_reveal.rs`): its choice stage (0 = none), whose zone,
    /// who chooses, how many looked-at cards remain and from which position, takes and quotas
    /// left, flags, which player of a both-player reveal, and a chosen character. A hand refill
    /// (`lab_refill`) keeps its frozen hand sizes in `lk_quota` and its player in `lk_step`.
    lk_stage: u8,
    lk_player: u8,
    lk_who: u8,
    lk_count: u8,
    lk_offset: u8,
    lk_take: u8,
    lk_quota: [u8; 2],
    lk_flags: u8,
    lk_step: u8,
    lk_target: u8,
    /// The last character chosen in this ability (Python `context['target']`), for
    /// `target_strength` and the other target quantities.
    last_target: u8,
    /// The player whose card `last_target` was (Python `context['target_owner']`), still "its
    /// player" after that card left play; `EMPTY` before any target.
    target_owner: u8,
    /// The card of the event that triggered this ability (Python `event_instance`), u16::MAX
    /// when none.
    ev_card: u16,
    /// The discard serial of `ev_card` (`Game::disc_ser`), 0 when none: "this card" and "that
    /// character" are that one card (rules 6.1.11, 6.1.11.1; Python `exact_instance`).
    ev_ser: u16,
    /// The hand position and card that a `recover` of this ability returned to the hand (Python
    /// `recovered_instance`; Widow Tweed - Kindly Soul: "return a character card from your discard
    /// to your hand. If that character is named Tod, you may play him for free"); EMPTY none.
    rec_hand: u8,
    rec_card: u16,
    /// The discard serials of the cards this ability's discard choice put into the discard
    /// (Python `discarded_cards`; Tiana - Party Hostess: "If you discarded a location card this
    /// way, you may play it from your discard for free"). `disc_n` counts every card that discard
    /// put there; only the first 4 serials are kept, and `discarded_this_way` stops the engine if
    /// it is asked after more (D07).
    disc_ser: [u16; 4],
    disc_n: u8,
    /// `player_choose` / `choose_group` whose inner instructions are running for the chosen
    /// targets (in `sel`), by its position in the program; `u16::MAX` when none.
    pc_ip: u16,
    /// Lore actually lost in this ability (Python `lore_lost`).
    lost: u8,
    /// Action cards discarded at random in this ability (Python `discarded_action_count`).
    disc_actions: u8,
    /// The slots still offered by a stage that keeps its own pool, one bit each: the cards that
    /// can pay an activated ability's banish cost (`ACT_BANISH`), the characters still to get a
    /// card (`PU_ORDER`, `lab_put_under_each`). For a "banish any number of chosen … with total ¤
    /// N or less" choice (`BB_CHOICE`, `lab_budget_banish`), the characters chosen so far.
    slot_pool: u64,
    /// The character banished to pay this ability's cost (Python `banished_cost_card`, costs.py);
    /// u16::MAX when none.
    cost_card: u16,
    /// The name shared by the 2 cards revealed to pay this ability's cost (Python `revealed_name`,
    /// costs.py `pay_extra_costs`), read by `named_payment_modifier`; 0 when none.
    revealed_name: u16,
    /// Item cards among those the last mill of this ability put into the discard (Python
    /// `milled_item_count`, zone_rules.py `zone_mill`).
    milled_items: u8,
    /// The card of the event that triggered this ability (EMPTY = none), for `ref: event_subject`.
    subject: u8,
    /// The player of the event that triggered this ability (Python `event_player`; EMPTY = none),
    /// the payer `linked` of `choice_unless_pay` when no target was chosen (choice_rules.py
    /// `_choice_payer`).
    ev_player: u8,
    /// The triggering event's `amount` (`BagItem::amount`), for the `context` quantity `amount`.
    ev_amount: u8,
    /// The cards this ability has chosen so far, one bit per slot (Python `selected_targets`,
    /// resolution.py `record_chosen`, which `note_chosen` mirrors): "another"/"other" can't pick
    /// them again (rule 6.1.6).
    chosen: u64,
    /// A limited ("once", "twice") lab ability being resolved: its effect index (u16::MAX = not
    /// limited). Its use is counted only when its program ends fully resolved (rules 6.1.1,
    /// 6.1.13.2), never when it is put in the bag or activated.
    lim_fx: u16,
    /// Some effect of that ability didn't happen or resolved with no effect (6.1.1).
    lim_unres: bool,
    /// The step that just set `success` to 0 performed an "otherwise" alternative (Pongo -
    /// Determined Father's "Otherwise, put it on the bottom"), which is a full resolution.
    lim_alt: bool,
    /// The activation's banish cost says "chosen" (Lonely Grave: "Banish chosen character of
    /// yours"); "Banish one of your …" (The Claw) chooses nothing (rules 1.7.3, 6.1.3).
    cost_chosen: bool,
    /// A costless "Once during your turn, you may pay N ⬡ to …" ability was just used: using it
    /// was the choice to pay (8.4.1), so its first payment isn't asked again.
    act_yes: bool,
    /// A "choose one" (lab `branch` / `choice_mode`) waiting for its mode: the modes that can be
    /// chosen, one bit each (rule 6.1.5.2, `lab_mode_open`). 0 when the pending `Pending::Branch`
    /// is another two-way choice, which offers both.
    branch_open: u8,
    /// That "choose one" is made by the controller's opponent ("Chosen opponent chooses one",
    /// rules 1.2.1 and 1.4.3: the card's player decides "unless otherwise specified"; Python
    /// `choice_mode` in choice_rules.py).
    branch_opp: bool,
    /// The source's `Perm::seq` when this ability was put in the bag (u16::MAX = unknown): while
    /// it runs, `source` is that card only (`live_src`, `departed_snap`).
    src_seq: u16,
    /// The source card's name for limited uses (`Trail::lim_top`) when this ability was put in
    /// the bag or started (`BagItem::src_lim`, `begin_lab`; 0 = none): its use is checked and
    /// counted for that card (6.1.13.2), whichever card is on top of `source` as it ends.
    src_lim: u16,
    /// This ability was triggered by its own card leaving play: its past-tense text reads the
    /// state that card had (`departed_state`).
    own_exit: bool,
    /// How many cards were under the triggering event's card (Python `event_under_count`).
    ev_under: u8,
    /// This is an action's own effect and the action was played with an ink drop (Python's action
    /// context `played_with_drop`; `Limbo::drop`).
    action_drop: bool,
    /// The location the last move instruction of this ability chose (Python
    /// `context['moved_location']`, movement_rules.py `_movement_complete`), for "draw cards equal
    /// to that location's ◊" (Touch the Sky); EMPTY when none.
    moved_loc: u8,
    /// The `Perm::seq` of the card in `moved_loc` when the move chose it (u16::MAX: no card was
    /// there): a location that enters that place later is another card (7.1.6), so the draw reads
    /// it only while this one is still there, and otherwise this one's last known ◊ (6.7.7).
    moved_loc_seq: u16,
    /// The location this ability's trigger named (`BagItem::ev`); `EvFacts::NONE` for an ability
    /// that didn't come from the bag.
    ev: EvFacts,
    /// This frame resolves an activated ability (`TR_ACTIVATE`). Its [A] was paid as its cost
    /// before the effect resolves (rules 1.6.1.2, 4.4.3.4, 4.4.4), so the effect sees the state
    /// after the payment.
    activated: bool,
    /// The damage a non-activated "[A] to deal N damage …" effect calculated before performing
    /// [A] (rule 6.7.2.2, with Resist as in 1.9.4.2): (damage dealt before modifiers, total after
    /// them), as `lab_damage_calc` returns it; None when nothing was calculated.
    calc_damage: Option<(u8, u8)>,
    /// Ink drops this ability gives (Python `ink_drop_replacement_chances` and `_applied`,
    /// ink_rules.py): bit `p` once player `p` was offered an ink-drop replacement (the whole
    /// resolving ability is one replacement event, 6.5.2, 6.5.5); bit 2 while the gain in
    /// progress isn't received in full (none to get, or a drop replaced).
    drops: u8,
}

impl Frame {
    fn inactive() -> Self {
        Self {
            active: false,
            ip: 0,
            end: 0,
            controller: 0,
            source: EMPTY,
            sel: [EMPTY; 8],
            sel_len: 0,
            picks_left: 0,
            multi: 0,
            choice_ready: false,
            choice: 0,
            declined: false,
            revealed: [0; 8],
            revealed_len: 0,
            revealed_owner: 0,
            resolving_action: false,
            lab: false,
            stack: [(0, 0); 8],
            sp: 0,
            bound: EMPTY,
            use_bound: 0,
            success: 1,
            group_on: 0,
            group_i: 0,
            gate: 0,
            pick_sel: 0,
            removed: 0,
            lk_stage: 0,
            lk_player: 0,
            lk_who: 0,
            lk_count: 0,
            lk_offset: 0,
            lk_take: 0,
            lk_quota: [0; 2],
            lk_flags: 0,
            lk_step: 0,
            lk_target: EMPTY,
            last_target: EMPTY,
            target_owner: EMPTY,
            ev_card: u16::MAX,
            ev_ser: 0,
            rec_hand: EMPTY,
            rec_card: u16::MAX,
            disc_ser: [0; 4],
            disc_n: 0,
            pc_ip: u16::MAX,
            disc_actions: 0,
            lost: 0,
            slot_pool: 0,
            cost_card: u16::MAX,
            revealed_name: 0,
            milled_items: 0,
            subject: EMPTY,
            ev_player: EMPTY,
            ev_amount: 0,
            chosen: 0,
            lim_fx: u16::MAX,
            lim_unres: false,
            lim_alt: false,
            cost_chosen: false,
            act_yes: false,
            branch_open: 0,
            branch_opp: false,
            src_seq: u16::MAX,
            src_lim: 0,
            own_exit: false,
            ev_under: 0,
            action_drop: false,
            moved_loc: EMPTY,
            moved_loc_seq: u16::MAX,
            ev: EvFacts::NONE,
            activated: false,
            calc_damage: None,
            drops: 0,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
enum Pending {
    None,
    Slots { filt: Filt, optional: bool },
    Hand { player: u8, kind: Kind, optional: bool, max_cost: u8 },
    Discard { player: u8, kind: Kind },
    YesNo,
    Reveal { kind: Kind, optional: bool },
    TopCard,
    Bag,
    Branch,
    /// A look/reveal choice; the moves depend on `Frame::lk_stage` (`look_moves`).
    Look,
    /// How many ink drops pay toward `mv` (see `drops_split`): Choose(k) spends lo + k drops.
    Drops { mv: Move, lo: u8, hi: u8 },
    /// How a move to a location is paid while the character's optional move discount is open
    /// (static_rules.py `move_payment_options` × `payments`): `Choose(k)` spends `k & 0xff` drops
    /// and uses the discount when `k & MOVE_DISC` (see `move_payments`).
    MoveDiscount { character: u8, location: u8 },
    /// A capped ready step (Python's `applied_ready_cap` selection): the active player picks the
    /// next character of `Trail::cap_pool` to ready.
    ReadyCap,
    /// Sing Together's singers are being chosen, one at a time (Python `s.singing`, engine.py
    /// `choose_singer` / `finish_singing`): `Choose(slot)` adds the singer in that slot and
    /// `Decline` finishes, the song sung by the singers chosen (`legal_singers`,
    /// `choose_singers`). Any group of ready characters whose total reaches the number may sing
    /// it, with no limit on how many (rules 8.12.1, 8.12.2).
    Singers,
    /// Rule 6.5.7: both Lilo - Bundled Up's prevention (`Choose(0)`) and a damage barrier
    /// (`Choose(1)`) could replace the damage `slot` was dealt; its player chooses which applies
    /// (damage_rules.py selection kind `damage_replacement`).
    Replacement { slot: u8 },
    /// An alternate Shift cost is being paid (rules 1.5.5, 1.5.5.2, 4.3.2.2, 4.3.2.4, 8.10.1;
    /// play_rules.py `playrule_shift_bottom_cost`). Maleficent & Diablo - Evil Incarnate, FOOLS!:
    /// "You may put 5 character cards from your discard on the bottom of your deck in any order to
    /// shift this character for free." `Choose(j)` puts discard card j on the bottom of the deck,
    /// under the cards put there before it; after the last of `left`, the card shifts `how` for
    /// free from where it is being played (4.3.2.1): `zone` and `index` as in `Move::PlayRule`
    /// (0 the hand, 1 the discard, 2 under the permission's item), through the permission `perm`.
    /// From the discard, `index` follows the card as the cards before it leave. `rule` is the
    /// index of the card's `play_rule` static (its `cm` and count). A play instruction that pays
    /// costs (lab_reveal.rs `pr_execute`: Kristoff's Lute, Dash Parr - Super Fast, Rapunzel & Flynn
    /// Rider - Unlikely Pair) starts it too, mid-effect, with no permission (`perm` 0x80 | `rule`)
    /// and zone 3 for the top of the deck (index 0); the effect goes on once the card is played.
    ShiftCost { zone: u8, index: u8, how: How, perm: u8, rule: u8, left: u8 },
    /// Where a Duo or Combo Shift onto two characters enters play, when its two bases were at
    /// different positions (one at a location and the other at none, or at two locations). Rules
    /// 8.10.8.3 and 8.10.8.4 put the card on top of both and are silent on the position; the
    /// official Takara Tomy card Q&A (updated 2026-09-02; 1.1.4;
    /// references/takara-tomy-shift-locations-2026-11-14.txt) rules it for Sulley & Boo - Scare
    /// Buddies: with one base at a location and one at none, its player chooses whether it enters
    /// at that location or at none; with the bases at two different locations, it enters at
    /// either; "this is not treated as a character moving to another location". 8.10.8.4 makes
    /// Combo Shift's two-base option the Duo Shift operation, so the same holds for every Duo and
    /// Combo Shift. The stack is already made in `slot` (`duo_onto`), at no location until the
    /// answer: it hasn't entered play, so it is at neither base's position yet, and whatever runs
    /// before the answer (the rest of a play instruction: lab_play_rule's steps after the play,
    /// run_lab's settle_keywords) sees it at no location, which is neutral. `Choose(p)` answers,
    /// `p` one of `at`: a location's slot, or 255 (EMPTY) for no location, whatever order the two
    /// bases are in. The position is set with no "moved" event and no move cost, then the
    /// character enters play (`duo_enter`): its entry rules, "when you play" abilities and
    /// "played" observers see it there. `covered`, `lim` and `paid` are what that entry needs:
    /// the two covered cards and their limit names (`Trail::covered_lim`), and the ink paid for
    /// the play (`Trail::paid`). The player who played it decides (`player`).
    /// `seq` is the stack's entry (`Perm::seq`): a card put into that place before the answer is
    /// another card (7.1.6) and takes no position.
    DuoAt { player: u8, slot: u8, seq: u16, at: [u8; 2], covered: [u16; 2], lim: [u16; 2], paid: u8 },
}

#[derive(Clone, Copy, Debug, Hash)]
struct Reduction {
    player: u8,
    amt: u8,
    kind: Kind,
    /// A lab card filter the paid-for card must match (0 = any) and whether only a shift gets
    /// the discount: Python `payment_modifiers` (engine.py) for a `payment_modifier` row.
    filt: u16,
    shift_only: bool,
    /// A printed name the paid-for card must have (0 = any): the `{'names': [name]}` filter of a
    /// `named_payment_modifier` row (cost_patterns.py `start_cost_pattern`, Merlin's Wand).
    name: u16,
}

impl Reduction {
    const fn empty() -> Self {
        Self { player: 0, amt: 0, kind: Kind::Any, filt: 0, shift_only: false, name: 0 }
    }
}

/// One permanent as the guest protocol shows it. Stats are the current values.
#[derive(Clone, Debug)]
pub struct SeenPermanent {
    pub uid: u32,
    pub card: u16,
    pub ready: bool,
    pub dry: bool,
    pub damage: u8,
    pub strength: i16,
    pub willpower: i16,
    pub lore: i16,
    pub location: Option<u32>,
    pub under: Vec<u16>,
    pub facedown: u8,
    pub no_quest: bool,
    pub no_challenge: bool,
    pub boosted: bool,
    /// Current keyword flags from the referee (Evasive, Ward, Bodyguard, …).
    pub keywords: u16,
    /// What this card cannot do right now. Absent on older referees.
    pub restricted: u8,
}

/// One seat, with hidden zones either listed (`hand`) or counted.
#[derive(Clone, Debug)]
pub struct SeenPlayer {
    pub lore: i16,
    pub ink: u8,
    pub ready_ink: u8,
    pub ink_drops: u8,
    pub inked_this_turn: u8,
    pub hand: Vec<u16>,
    pub hand_hidden: bool,
    pub hand_size: u8,
    pub deck_size: u8,
    pub discard: Vec<u16>,
    pub board: Vec<SeenPermanent>,
    pub public_top: Option<u16>,
}

#[derive(Clone, Debug)]
pub struct Game {
    pub db: Arc<CardDb>,
    rng: Rng,
    /// Lockstep harness only: per player, the cards our Python engine's random draw discarded in
    /// this segment, so a random discard here picks the same cards (see `random_discard`).
    pub random_hint: Option<Box<[Vec<u16>; 2]>>,
    /// Lockstep harness only: per player, cards our Python engine's shuffle in this segment put
    /// where the segment then used them (played from the top of the deck: Let's Get Dangerous,
    /// Prophetic Vision). A shuffle here brings the first one found to the top (`shuffle_deck`).
    pub shuffle_hint: Option<Box<[Vec<u16>; 2]>>,
    players: [Player; 2],
    slots: [Perm; MAX_SLOTS],
    occupied: [bool; MAX_SLOTS],
    turn: u16,
    active: u8,
    starting: u8,
    phase: Phase,
    mulligan_player: u8,
    pending: Pending,
    frame: Frame,
    bag: Spill<BagItem, MAX_BAG>,
    /// Rows of `bag` in use (`push_bag`). A u16, as a move names a waiting ability
    /// (`Move::Choose`): a u8 stopped the engine at the 256th, which a legal game can reach (D07).
    bag_len: u16,
    bag_player: u8,
    challenge: Option<Challenge>,
    limbo: [Limbo; LIMBO_N],
    limbo_n: u8,
    /// The discard serial (`disc_ser`) of each action in the Play zone, beside `limbo`: given as the
    /// action is played and announced with its play (`begin_action`), and kept by the card if it
    /// goes to the discard (`pop_limbo`), so an ability its play triggered still finds that one card
    /// there (rule 7.1.6: "Some abilities and effects may still refer to the card in its new zone";
    /// Python's card `instance`). Kept out of `Limbo` because serials aren't part of the position
    /// (`fingerprint`).
    play_ser: [u16; LIMBO_N],
    /// Rule 6.1.11 ("this card", "that character": one particular card, not another with its
    /// name): each card in a discard pile carries a serial, given as it enters the pile and kept
    /// while it stays there (`disc_append`, `disc_remove`), as Python's card instances are. Not
    /// part of the position (`fingerprint`): only abilities still resolving refer to it.
    disc_ser: [[u16; MAX_ZONE]; 2],
    ser_next: u16,
    /// This turn's pending "pay N ⬡ less for the next …" discounts (`push_reduction`), in the order
    /// made; `red_len` of them are in use (RED_N inline, then on the heap; a u16 as `ref_n`).
    reductions: Spill<Reduction, RED_N>,
    red_len: u16,
    outcome: Outcome,
    static_count: u8,
    /// How many cards in play carry a `printed_floor` rule (Elisa Maza - Transformed Gargoyle),
    /// recounted with `static_count`: with none, `stat_floor` has nothing to look for. Derived from
    /// the cards in play, so not part of the position.
    floor_count: u8,
    activations: [u8; MAX_SLOTS],
    inked: [u8; 2],
    initial: [u8; 2],
    end_queued: bool,
    effects_cleared: bool,
    choosing: bool,
    trail: Trail,
    /// This turn's history (Python `s.history`): every event of the turn, in order, for ordinals
    /// and history counts. Emptied as each turn starts.
    hist: Vec<Hist>,
    /// This turn's free moves (rule 6.1.10, loops; Python `s.free_moves`): each move whose total
    /// cost was 0, with the position it was made from (`loop_parts`). They decide which free moves
    /// are still offered (`free_move_refused`). Emptied as each turn starts.
    free_moves: Vec<FreeMove>,
    /// This turn's Duo and Combo Shift merges (8.10.8.3, 8.10.8.4): each second base's slot and
    /// entry (`Perm::seq`) and the stack's it joined (`absorb_slot_limits`). PROTECTIVE PRESENCE
    /// (Prince Charming - Protector of the Realm) reads a second base's "challenges" row as the stack
    /// through it (`merged_entry`), as Python's rows name the stack through `uid_aliases`; the other
    /// history readers don't yet (known issue D26 (2)). Emptied as each turn starts.
    merged: Vec<(u8, u16, u8, u16)>,
    /// Referee turn number. It advances on every player's turn, which is how
    /// lasting effects name their expiry (`until.turn`).
    clock: u16,
    ref_fx: Spill<RefFx, REF_N>,
    /// Rows of `ref_fx` in use (`add_referee_row`); a u16, so the 256th lasting effect in force
    /// no longer stops the engine (D07).
    ref_n: u16,
    pays: Spill<PayFix, PAY_N>,
    /// Ink drops the player chose to spend on the next payment (255: none chosen).
    drops_plan: u8,
    /// `drops_split` makes the move on a copy with `probe` set; `pay` records the cost there.
    probe: bool,
    probed: u8,
    /// This turn's permissions to play from another zone (`lab_play_permission`), in the order
    /// made. The rules set no limit on how many there are, and a legal turn makes more than 4 (four
    /// The Black Cauldrons and Remember Me, or a Cauldron readied and used again), so neither does
    /// this list; a move names one in 6 bits (`Move::PlayRule` `perm` 0x40 | row), 64 at most.
    play_perms: Vec<PlayPerm>,
    /// Set while a card is played through a permission whose cards "enter play exerted".
    force_exert: bool,
    /// Rows of `pays` in use this turn (`quote_payment`); a u16, as `ref_n` (D07).
    pay_n: u16,
    once_fx: [u16; ONCE_N],
    once_slot: [u8; ONCE_N],
    once_n: u8,
    /// What each player knows about the hidden cards (perfect memory; knowledge.rs,
    /// docs/KNOWLEDGE.md). No rule reads it: it is outside `Player` and `Perm`, so it is part of no
    /// position key, summary or hash, and it draws nothing from `rng`.
    know: Know,
    /// CardNet's bookkeeping (game/planner_cardnet.rs): the previous turn's history counts and the mulligans. No rule
    /// reads it, and like `know` it is part of no position key, summary or hash and draws nothing from `rng`.
    cardnet: planner_cardnet::CardnetBook,
    /// Opt-in public-information winning-turn verification; absent in ordinary games.
    winning_turn_audit: Option<planner_winning_turn::WinningTurnAudit>,
}

impl Game {
    pub fn begin(
        db: Arc<CardDb>,
        deck_a: &[u16],
        deck_b: &[u16],
        seed: u64,
        opening: Opening,
    ) -> Self {
        reset_lookup_depth();
        let mut rng = Rng::new(seed);
        let starting = if rng.coin() { 0 } else { 1 };
        let mut game = Self {
            db,
            rng,
            random_hint: None,
            shuffle_hint: None,
            players: [Player::new(), Player::new()],
            slots: [Perm::empty(); MAX_SLOTS],
            occupied: [false; MAX_SLOTS],
            turn: 1,
            active: starting,
            starting,
            phase: Phase::Mulligan,
            mulligan_player: starting,
            pending: Pending::None,
            frame: Frame::inactive(),
            bag: Spill::new(BagItem {
                slot: EMPTY,
                ability: 0,
                controller: 0,
                ctx_card: 0,
                ctx_player: 0,
                ev_card: u16::MAX,
                ev_ser: 0,
                ev_player: EMPTY,
                amount: 0,
                src_seq: u16::MAX,
                src_lim: 0,
                src_card: u16::MAX,
                ev_under: 0,
                own_exit: false,
                ev: EvFacts::NONE,
            }),
            bag_len: 0,
            bag_player: EMPTY,
            challenge: None,
            limbo: [Limbo { owner: 0, card: 0, bottom: false, next: 0, sang: 0, singers: 0, drop: false, ser: 0 }; LIMBO_N],
            limbo_n: 0,
            play_ser: [0; LIMBO_N],
            disc_ser: [[0; MAX_ZONE]; 2],
            ser_next: 0,
            reductions: Spill::new(Reduction::empty()),
            red_len: 0,
            outcome: Outcome::Ongoing,
            static_count: 0,
            floor_count: 0,
            activations: [0; MAX_SLOTS],
            inked: [0; 2],
            initial: [0; 2],
            end_queued: false,
            effects_cleared: false,
            choosing: false,
            trail: Trail::default(),
            hist: Vec::new(),
            free_moves: Vec::new(),
            merged: Vec::new(),
            clock: 1,
            ref_fx: Spill::new(RefFx::empty()),
            ref_n: 0,
            pays: Spill::new(PayFix::empty()),
            drops_plan: 255,
            probe: false,
            probed: 255,
            play_perms: Vec::new(),
            force_exert: false,
            pay_n: 0,
            once_fx: [0; ONCE_N],
            once_slot: [EMPTY; ONCE_N],
            once_n: 0,
            know: Know::new(),
            cardnet: planner_cardnet::CardnetBook::default(),
            winning_turn_audit: None,
        };
        game.load_deck(0, deck_a);
        game.load_deck(1, deck_b);
        game.draw_opening(0);
        game.draw_opening(1);
        if opening == Opening::Keep {
            game.phase = Phase::Ready;
            game.active = starting;
            game.advance();
        }
        game
    }

    /// Build a position from public information plus both decklists.
    ///
    /// Cards the viewer cannot see (both inkwells, both deck orders, the
    /// opponent's hand, facedown cards under a permanent) are dealt from the
    /// decklist remainder. `uid_to_slot` maps the referee's board ids onto
    /// our slot indexes so a later search move can be matched back.
    pub fn from_visible(
        db: Arc<CardDb>,
        you: u8,
        first_player: u8,
        active: u8,
        turn: u16,
        decklists: [Vec<u16>; 2],
        seats: [SeenPlayer; 2],
        seed: u64,
    ) -> Result<(Self, std::collections::HashMap<u32, u8>), String> {
        reset_lookup_depth();
        // A decklist longer than the zones hold would lose cards when the hidden zones are dealt
        // (D07, MAX_ZONE): refuse the position instead.
        if let Some(list) = decklists.iter().find(|list| list.len() > MAX_ZONE) {
            return Err(format!("a decklist of {} cards is longer than this engine's {MAX_ZONE}-card zones", list.len()));
        }
        // So would a pile under a permanent longer than MAX_UNDER: its faceup cards stopped the engine
        // in `push_under`, and a facedown count past the limit was cut short silently (D07). A legal
        // position never has one: a pile holds only its player's other cards (MAX_UNDER).
        for perm in seats.iter().flat_map(|seat| seat.board.iter()) {
            let pile = perm.under.len() + perm.facedown as usize;
            if pile > MAX_UNDER {
                return Err(format!(
                    "a pile of {pile} cards under one permanent ({} faceup, {} facedown) is longer than this engine's \
                     {MAX_UNDER}-card piles (MAX_UNDER)",
                    perm.under.len(),
                    perm.facedown
                ));
            }
        }
        let mut game = Self {
            db,
            rng: Rng::new(seed),
            random_hint: None,
            shuffle_hint: None,
            players: [Player::new(), Player::new()],
            slots: [Perm::empty(); MAX_SLOTS],
            occupied: [false; MAX_SLOTS],
            // `turn` here is the referee's number (every player's turn counts, as in `clock`); the
            // engine's `turn` counts rounds, as `begin` does: the starting player's first turn and
            // the other player's first turn are both round 1 ("your first turn" discounts read it).
            turn: turn.saturating_add(1) / 2,
            active,
            starting: first_player,
            phase: Phase::Main,
            mulligan_player: you,
            pending: Pending::None,
            frame: Frame::inactive(),
            bag: Spill::new(BagItem {
                slot: EMPTY,
                ability: 0,
                controller: 0,
                ctx_card: 0,
                ctx_player: 0,
                ev_card: u16::MAX,
                ev_ser: 0,
                ev_player: EMPTY,
                amount: 0,
                src_seq: u16::MAX,
                src_lim: 0,
                src_card: u16::MAX,
                ev_under: 0,
                own_exit: false,
                ev: EvFacts::NONE,
            }),
            bag_len: 0,
            bag_player: EMPTY,
            challenge: None,
            limbo: [Limbo { owner: 0, card: 0, bottom: false, next: 0, sang: 0, singers: 0, drop: false, ser: 0 }; LIMBO_N],
            limbo_n: 0,
            play_ser: [0; LIMBO_N],
            disc_ser: [[0; MAX_ZONE]; 2],
            ser_next: 0,
            reductions: Spill::new(Reduction::empty()),
            red_len: 0,
            outcome: Outcome::Ongoing,
            static_count: 0,
            floor_count: 0,
            activations: [0; MAX_SLOTS],
            inked: [seats[0].inked_this_turn, seats[1].inked_this_turn],
            initial: [decklists[0].len() as u8, decklists[1].len() as u8],
            end_queued: false,
            effects_cleared: false,
            choosing: false,
            trail: Trail::default(),
            hist: Vec::new(),
            free_moves: Vec::new(),
            merged: Vec::new(),
            clock: turn,
            ref_fx: Spill::new(RefFx::empty()),
            ref_n: 0,
            pays: Spill::new(PayFix::empty()),
            drops_plan: 255,
            probe: false,
            probed: 255,
            play_perms: Vec::new(),
            force_exert: false,
            pay_n: 0,
            once_fx: [0; ONCE_N],
            once_slot: [EMPTY; ONCE_N],
            once_n: 0,
            know: Know::new(),
            cardnet: planner_cardnet::CardnetBook::default(),
            winning_turn_audit: None,
        };
        let _ = you;
        let mut uid_to_slot = std::collections::HashMap::new();
        let mut facedown_at: Vec<(u8, u8)> = Vec::new();
        for seat in 0..2u8 {
            for perm in &seats[seat as usize].board {
                let Some(slot) = game.free_slot() else {
                    return Err("board is fuller than this engine allows".into());
                };
                game.place(slot, seat, perm.card, !perm.ready, !perm.dry);
                game.slots[slot].damage = perm.damage;
                game.slots[slot].cant_quest = if perm.no_quest { 1 } else { 0 };
                game.slots[slot].cant_challenge = if perm.no_challenge { 1 } else { 0 };
                game.slots[slot].boosted = if perm.boosted { 1 } else { 0 };
                game.slots[slot].ref_lock = perm.restricted;
                game.slots[slot].grant_turn |= perm.keywords;
                for card in &perm.under {
                    game.push_under(slot as u8, *card, false, Kn::BOTH);
                }
                if perm.facedown > 0 {
                    facedown_at.push((slot as u8, perm.facedown));
                }
                uid_to_slot.insert(perm.uid, slot as u8);
            }
        }
        for seat in 0..2u8 {
            for perm in &seats[seat as usize].board {
                let Some(&slot) = uid_to_slot.get(&perm.uid) else { continue };
                if let Some(loc) = perm.location {
                    if let Some(&loc_slot) = uid_to_slot.get(&loc) {
                        game.slots[slot as usize].at = loc_slot;
                    }
                }
            }
        }
        // Strength and willpower first: lore can depend on live strength (Donald Duck - Ruby
        // Champion's POWERFUL REWARD, Alice - Growing Girl, Elisa Maza - Intrepid Investigator).
        for seat in 0..2usize {
            for perm in &seats[seat].board {
                let Some(&slot) = uid_to_slot.get(&perm.uid) else { continue };
                let slot = slot as usize;
                let cur_s = game.strength_of(slot as u8);
                let cur_w = game.willpower_of(slot as u8);
                game.slots[slot].str_mod = clamp_mod(perm.strength - cur_s);
                game.slots[slot].wp_mod = clamp_mod(perm.willpower - cur_w);
            }
        }
        for seat in 0..2usize {
            for perm in &seats[seat].board {
                let Some(&slot) = uid_to_slot.get(&perm.uid) else { continue };
                let slot = slot as usize;
                let cur_l = game.lore_of(slot as u8);
                game.slots[slot].lore_mod = clamp_mod(perm.lore - cur_l);
            }
        }
        for seat in 0..2usize {
            let mut pool = decklists[seat].clone();
            let seat_u = seat as u8;
            let mut known: Vec<u16> = Vec::new();
            if !seats[seat].hand_hidden {
                known.extend(seats[seat].hand.iter().copied());
            }
            known.extend(seats[seat].discard.iter().copied());
            for perm in &seats[seat].board {
                known.push(perm.card);
                known.extend(perm.under.iter().copied());
            }
            for card in known {
                remove_one(&mut pool, card);
            }
            // A public top card (Roz - Always Watching: "Each opponent plays with the top card of
            // their deck faceup") is known (5.1.1.9): it is no hidden card to deal under a
            // permanent, into the inkwell or into a hidden hand, only the deck's top.
            let public_top = seats[seat].public_top;
            if let Some(top) = public_top {
                remove_one(&mut pool, top);
            }
            game.rng.shuffle(&mut pool);
            for (slot, n) in facedown_at.iter().copied() {
                if game.slots[slot as usize].owner != seat_u || game.slots[slot as usize].under_down != 0 {
                    continue;
                }
                // Every pile fits (checked above), so only running out of hidden cards ends this early.
                for _ in 0..n {
                    let Some(card) = pool.pop() else { break };
                    // Dealt for a loader with no history: nobody knows it (docs/KNOWLEDGE.md).
                    game.push_under(slot, card, true, Kn::NONE);
                }
            }
            let ink_n = seats[seat].ink.min(MAX_ZONE as u8) as usize;
            let mut ink_cards = Vec::with_capacity(ink_n);
            for _ in 0..ink_n {
                if let Some(card) = pool.pop() {
                    ink_cards.push(card);
                }
            }
            let mut hand = if seats[seat].hand_hidden {
                let mut h = Vec::new();
                for _ in 0..seats[seat].hand_size {
                    if let Some(card) = pool.pop() {
                        h.push(card);
                    }
                }
                h
            } else {
                seats[seat].hand.clone()
            };
            game.rng.shuffle(&mut pool);
            if let Some(top) = public_top {
                pool.push(top);
            }
            // Deck top is the last element.
            let p = &mut game.players[seat];
            let deck_n = pool.len().min(MAX_ZONE);
            for (i, card) in pool.into_iter().take(deck_n).enumerate() {
                p.deck[i] = card;
            }
            p.deck_len = deck_n as u8;
            let hand_n = hand.len().min(MAX_ZONE);
            hand.truncate(hand_n);
            for (i, card) in hand.into_iter().enumerate() {
                p.hand[i] = card;
            }
            p.hand_len = hand_n as u8;
            let disc_n = seats[seat].discard.len().min(MAX_ZONE);
            for (i, card) in seats[seat].discard.iter().take(disc_n).enumerate() {
                p.discard[i] = *card;
                game.ser_next += 1;
                game.disc_ser[seat][i] = game.ser_next;
            }
            p.discard_len = disc_n as u8;
            for (i, card) in ink_cards.iter().enumerate() {
                p.ink[i] = *card;
            }
            p.ink_len = ink_cards.len() as u8;
            let ready = seats[seat].ready_ink.min(p.ink_len);
            p.ink_exerted = p.ink_len - ready;
            p.ink_drops = seats[seat].ink_drops;
            p.lore = seats[seat].lore.max(0);
        }
        game.recount_statics();
        Ok((game, uid_to_slot))
    }

    pub fn outcome(&self) -> Outcome {
        self.outcome
    }

    pub fn active(&self) -> u8 {
        self.active
    }

    pub fn turn(&self) -> u16 {
        self.turn
    }

    pub fn lore(&self, player: u8) -> i16 {
        self.players[player as usize].lore
    }

    pub fn ink_total(&self, player: u8) -> u8 {
        self.players[player as usize].ink_len
    }

    pub fn ink_drops(&self, player: u8) -> u8 {
        self.players[player as usize].ink_drops
    }

    pub fn ink_ready(&self, player: u8) -> u8 {
        self.players[player as usize].ready_ink()
    }

    pub fn deck_len(&self, player: u8) -> u8 {
        self.players[player as usize].deck_len
    }

    pub fn hand_len(&self, player: u8) -> u8 {
        self.players[player as usize].hand_len
    }

    /// The card at `index` in a player's hand (zone 0) or discard (zone 1).
    pub fn zone_card(&self, player: u8, zone: u8, index: u8) -> Option<u16> {
        let p = &self.players[player as usize];
        match zone {
            0 => (index < p.hand_len).then(|| p.hand[index as usize]),
            1 => (index < p.discard_len).then(|| p.discard[index as usize]),
            _ => None,
        }
    }

    pub fn hand_card(&self, player: u8, index: u8) -> u16 {
        self.players[player as usize].hand[index as usize]
    }

    pub fn starting_player(&self) -> u8 {
        self.starting
    }

    pub fn seed_rng(&self) -> Rng {
        self.rng
    }

    /// A timed effect from the referee. `slot` `None` applies it to every character.
    /// `from_turn` 0 means it is not waiting to start. `while_slot` `None` means it
    /// is not tied to another card staying in play.
    pub fn add_referee_effect(
        &mut self,
        slot: Option<u8>,
        restrict: u8,
        keywords: u16,
        d_str: i8,
        d_wp: i8,
        d_lore: i8,
        active: bool,
        from_turn: u16,
        until_turn: u16,
        until_phase: u8,
        while_slot: Option<u8>,
    ) {
        self.add_referee_row(RefereeEffect {
            slot,
            restrict,
            keywords,
            d_str,
            d_wp,
            d_lore,
            active,
            from_turn,
            until_turn,
            until_phase,
            while_slot,
            ..RefereeEffect::default()
        });
    }

    /// The id of a classification by name (the position loader's timed `classifications`); 0 for
    /// none or one no card has.
    pub fn class_id(&self, name: &str) -> u16 {
        if name.is_empty() {
            return 0;
        }
        self.db.classes.get(name).unwrap_or(0)
    }

    /// `add_referee_effect` with every field, permissions and numeric keywords included.
    pub fn add_referee_row(&mut self, fx: RefereeEffect) {
        // An ended effect's row is reused, so lasting effects don't run out of rows.
        // No limit on lasting effects: past REF_N the table spills to the heap (it used to drop the
        // row, D07). Its count is a u16 (a u8 stopped the engine at the 256th live row), so only a
        // 65,536th row in force stops it, naming the limit.
        let i = match self.ref_fx[..self.ref_n as usize].iter().position(|fx| fx.on == 0) {
            Some(i) => i,
            None => {
                assert!(
                    self.ref_n < u16::MAX,
                    "lasting-effect table full: {} rows in force, the most this engine counts (ref_n is a u16; D07)",
                    self.ref_n
                );
                self.ref_n += 1;
                self.ref_n as usize - 1
            }
        };
        let target = fx.slot.unwrap_or(EMPTY);
        if fx.active && fx.restrict != 0 {
            self.clear_ref_lock(target, fx.restrict);
        }
        self.ref_fx.put(i, RefFx {
            on: 1,
            slot: target,
            restrict: fx.restrict,
            keywords: fx.keywords,
            d_str: fx.d_str,
            d_wp: fx.d_wp,
            d_lore: fx.d_lore,
            until_turn: fx.until_turn,
            until_phase: fx.until_phase,
            while_slot: fx.while_slot.unwrap_or(EMPTY),
            active: if fx.active { 1 } else { 0 },
            from_turn: fx.from_turn,
            permit: fx.permit,
            challenger: fx.challenger,
            resist: fx.resist,
            singer: fx.singer,
            class: fx.class,
            sing_bonus: fx.singing_bonus,
        });
    }

    /// Position loader: after every effect is installed, make this card's current strength,
    /// willpower, lore, Challenger and Resist what the referee shows. What the engine's own rules
    /// and the referee's timed effects don't explain is this turn's change (Python's permanent
    /// `modifiers` and `granted`), which ends with the turn as it does there.
    pub fn settle_loaded_stats(&mut self, slot: u8, strength: i16, willpower: i16, lore: i16, challenger: i16, resist: i16) {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return;
        }
        let s = slot as usize;
        let fix = |cur: i8, want: i16, now: i16| clamp_mod(cur as i16 + want - now);
        self.slots[s].str_mod = fix(self.slots[s].str_mod, strength, self.strength_of(slot));
        self.slots[s].wp_mod = fix(self.slots[s].wp_mod, willpower, self.willpower_of(slot));
        // Lore can depend on live strength (Donald Duck - Ruby Champion), so it is settled last.
        self.slots[s].lore_mod = fix(self.slots[s].lore_mod, lore, self.lore_of(slot));
        let ch = self.challenger_of(slot) as i16;
        self.slots[s].challenger_turn = fix(self.slots[s].challenger_turn, challenger, ch);
        let rs = self.resist_of(slot);
        self.slots[s].resist_turn = fix(self.slots[s].resist_turn, resist, rs);
    }

    /// Position loader: Singer N given this turn (Python `granted`), where it beats the rest. It
    /// is kept as a Singer granted this turn is (`singer_turn`, the number itself: `sing_value`
    /// takes the larger Singer), and rule 8.1.2 is applied to this card at once
    /// (`settle_keywords_in`), so already at the loaded position's first decision it has ceased
    /// to exist when the character also has a Singer of a longer duration (D13 item 3).
    /// `settle_loaded_singers` for one card.
    pub fn settle_loaded_singer(&mut self, slot: u8, singer: i16) {
        self.settle_loaded_singers(&[(slot, singer)]);
    }

    /// Position loader: `settle_loaded_singer` for every card of the position at once, each
    /// `(slot, Singer N)` the referee shows. The loader calls it once, last, after every effect is
    /// installed and every card's stats are settled (`settle_loaded_stats`). Rule 8.1.2 for one card
    /// can read the others: a "while" static that gives it Singer can have a condition on other cards
    /// (Mickey Mouse - Amber Champion's FRIENDLY CHORUS counts other characters), and a drop is
    /// permanent. Which of a "while" static's Singer and a timed one is the longer duration is open
    /// question B04 / OQ-3; both engines read the static as the longer (reading (A), provisional), so
    /// the timed grant ceases. The order here doesn't depend on that reading: whichever grant 8.1.2
    /// keeps, it is decided with every card loaded. So the numbers are compared with what the engine
    /// already gives each card, then all kept, and only then is 8.1.2 applied to each card that keeps
    /// one: no card is settled while another card's stats or Singer are still unloaded (D10). It used
    /// to settle each card before the next cards' stats were loaded, when their strength still counted
    /// their timed rows twice.
    pub fn settle_loaded_singers(&mut self, singers: &[(u8, i16)]) {
        let mut kept = Vec::with_capacity(singers.len());
        for &(slot, singer) in singers {
            if !self.occupied.get(slot as usize).copied().unwrap_or(false) || singer <= 0 {
                continue;
            }
            let card = &self.db.cards[self.slots[slot as usize].card as usize];
            let known = (card.kw.singer.max(0) as i16).max(self.lab_aura_amount(slot, 1 << 12)).max(self.ref_singer(slot));
            if singer > known {
                kept.push((slot, singer));
            }
        }
        for &(slot, singer) in &kept {
            self.slots[slot as usize].singer_turn = clamp_mod(singer);
        }
        for &(slot, _) in &kept {
            let s = slot as usize;
            self.settle_keywords_in(s..s + 1);
        }
    }

    /// Position loader: the card was played with an ink drop removed (engine.py
    /// `played_with_drop`, read by `source_played_with_drop`: Madam Mim, Moana - Curious Explorer).
    pub fn set_played_with_drop(&mut self, slot: u8, on: bool) {
        if self.occupied.get(slot as usize).copied().unwrap_or(false) {
            self.slots[slot as usize].played_drop = on as u8;
        }
    }

    /// Position loader: a limited ability of the card in `slot` fully resolved `uses` times this
    /// turn (engine.py `resolved_counts`, which counts only full resolutions: rules 6.1.1,
    /// 6.1.13.2). `index` is the ability's position in the card's program, as the referee's
    /// `used_this_turn` gives it. False when the card has no such limited ability.
    pub fn mark_loaded_ability(&mut self, slot: u8, index: u8, uses: u8) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) || uses == 0 {
            return false;
        }
        self.loaded_ability(slot, index, uses)
    }

    /// Position loader: a limited payment modifier of the card in `slot` (its static at `index`)
    /// was counted `uses` times this turn (engine.py `consume_static_payments`), or its optional
    /// move discount was (static_rules.py `consume_move_discounts`): both count in `pay_used`.
    pub fn mark_loaded_payment(&mut self, slot: u8, index: u8, uses: u8) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return false;
        }
        match self.slots[slot as usize].pay_used.get_mut(index as usize) {
            Some(used) => {
                *used = uses;
                true
            }
            None => false,
        }
    }

    /// Position loader: a damage barrier on the card in `slot` (Rapunzel - Ready for Adventure:
    /// "until the start of your next turn, the next time they would be dealt damage they take no
    /// damage instead"; damage_rules.py `damage_barrier`), the referee's `lasting_effects` row
    /// with `damage_barrier`. It ends at the start of referee turn `until_turn` (`until.turn`,
    /// Python `expires_turn`), which is this engine's `clock`. Several instances are one barrier
    /// lasting until the latest (6.5.8: one applying ends the rest).
    pub fn set_loaded_barrier(&mut self, slot: u8, until_turn: u16) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) || until_turn <= self.clock {
            return false;
        }
        let p = &mut self.slots[slot as usize];
        p.prevent = p.prevent.max(until_turn);
        true
    }

    /// Position loader: the card in `slot` used its first-damage prevention (its static at
    /// `index`; Lilo - Bundled Up: "the first time this character would take damage") `uses`
    /// times this turn, the referee's `used_this_turn` kind `damage_prevention` (Python
    /// `prevent_damage:…` in `resolved_counts`). False when that static is no such rule.
    pub fn mark_loaded_prevention(&mut self, slot: u8, index: u8, uses: u8) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) || uses == 0 {
            return false;
        }
        self.loaded_prevention(slot, index, uses)
    }

    /// Position loader: one of this turn's events (engine.py `s.history`), so conditions on what
    /// happened this turn hold as they do for the referee. Nothing triggers from it.
    pub fn load_history_event(&mut self, event: &str, player: u8, slot: Option<u8>, card: Option<u16>) -> bool {
        self.loaded_history(event, player.min(1), slot, card, None, None, false)
    }

    /// `load_history_event` with the event's location (`location`, the slot of the location its
    /// card was at) and its `by_owner` detail, which listeners' ordinals and history counts read
    /// ("the first time a Floodborn character moves here each turn"; "if you removed damage from a
    /// character this turn").
    pub fn load_history_event_at(&mut self, event: &str, player: u8, slot: Option<u8>, card: Option<u16>, at: Option<u8>, by: Option<u8>) -> bool {
        self.loaded_history(event, player.min(1), slot, card, at, by.map(|b| b.min(1)), false)
    }

    /// `load_history_event_at` for an event about the card now on top of the stack in `slot`
    /// (the loader knows no Shift covered it since): the row names that physical card
    /// (`Hist::name`), as a row this engine writes does. Rows `load_history_event_at` records keep
    /// an unknown name and are told apart by their marks (`Hist::top`, inferred from 'played'
    /// rows) and cards, as before.
    #[allow(clippy::too_many_arguments)]
    pub fn load_history_event_top(&mut self, event: &str, player: u8, slot: Option<u8>, card: Option<u16>, at: Option<u8>, by: Option<u8>) -> bool {
        self.loaded_history(event, player.min(1), slot, card, at, by.map(|b| b.min(1)), true)
    }

    /// Drop keyword bits that a timed effect owns, so they leave when it expires.
    pub fn revoke_grant(&mut self, slot: u8, bits: u16) {
        if self.occupied.get(slot as usize).copied().unwrap_or(false) {
            self.slots[slot as usize].grant_turn &= !bits;
        }
    }

    /// True cost of one current hand card, after the referee's discounts.
    pub fn quote_payment(&mut self, player: u8, hand: u8, card: u16, shift: bool, cost: u8) {
        // One quote per hand card and way to play it, and a hand has no maximum size (7.3.3): past
        // PAY_N the table spills to the heap (it used to drop the quote, D07). Its count is a u16 (a
        // u8 stopped the engine at the 256th quote in a turn), so only a 65,536th quote stops it,
        // naming the limit.
        assert!(self.pay_n < u16::MAX, "payment table full: {} quotes this turn, the most this engine counts (pay_n is a u16; D07)", self.pay_n);
        let i = self.pay_n as usize;
        self.pays.put(
            i,
            PayFix {
                on: 1,
                player,
                hand,
                card,
                shift: if shift { 1 } else { 0 },
                cost,
            },
        );
        self.pay_n += 1;
    }

    fn clear_ref_lock(&mut self, slot: u8, bits: u8) {
        if slot == EMPTY {
            for perm in &mut self.slots {
                perm.ref_lock &= !bits;
            }
        } else if self.occupied.get(slot as usize).copied().unwrap_or(false) {
            self.slots[slot as usize].ref_lock &= !bits;
        }
    }

    fn ref_live(&self, fx: &RefFx) -> bool {
        if fx.on == 0 || fx.active == 0 {
            return false;
        }
        fx.while_slot == EMPTY || self.occupied.get(fx.while_slot as usize).copied().unwrap_or(false)
    }

    fn ref_blocks(&self, slot: u8, bit: u8) -> bool {
        if self.occupied.get(slot as usize).copied().unwrap_or(false) && self.slots[slot as usize].ref_lock & bit != 0 {
            return true;
        }
        self.ref_fx[..self.ref_n as usize]
            .iter()
            .any(|fx| self.ref_live(fx) && fx.restrict & bit != 0 && (fx.slot == slot || fx.slot == EMPTY))
    }

    fn ref_permits(&self, slot: u8, bit: u8) -> bool {
        self.ref_fx[..self.ref_n as usize]
            .iter()
            .any(|fx| self.ref_live(fx) && fx.permit & bit != 0 && (fx.slot == slot || fx.slot == EMPTY))
    }

    /// Challenger (1), Resist (2), the largest Singer (3) or the singing bonuses (4, added up: 8.11.3)
    /// the referee's timed effects give.
    fn ref_amount(&self, slot: u8, which: u8) -> i16 {
        self.ref_fx[..self.ref_n as usize].iter().fold(0i16, |total, fx| {
            if !self.ref_live(fx) || (fx.slot != slot && fx.slot != EMPTY) {
                return total;
            }
            match which {
                1 => total + fx.challenger as i16,
                2 => total + fx.resist as i16,
                4 => total + fx.sing_bonus as i16,
                _ => total.max(fx.singer as i16),
            }
        })
    }

    fn ref_singer(&self, slot: u8) -> i16 {
        self.ref_amount(slot, 3)
    }

    /// A classification a live timed effect from the referee gives `slot` (`RefFx::class`).
    fn ref_has_class(&self, slot: u8, class: u16) -> bool {
        self.ref_fx[..self.ref_n as usize]
            .iter()
            .any(|fx| self.ref_live(fx) && fx.class == class && (fx.slot == slot || fx.slot == EMPTY))
    }

    fn ref_keywords(&self, slot: u8) -> u16 {
        self.ref_fx[..self.ref_n as usize].iter().fold(0u16, |bits, fx| {
            if self.ref_live(fx) && (fx.slot == slot || fx.slot == EMPTY) {
                bits | fx.keywords
            } else {
                bits
            }
        })
    }

    fn ref_delta(&self, slot: u8, which: u8) -> i16 {
        self.ref_fx[..self.ref_n as usize].iter().fold(0i16, |total, fx| {
            if !self.ref_live(fx) || (fx.slot != slot && fx.slot != EMPTY) {
                return total;
            }
            total + match which {
                1 => fx.d_str as i16,
                2 => fx.d_wp as i16,
                _ => fx.d_lore as i16,
            }
        })
    }

    fn quote(&self, player: u8, hand: u8, card: u16, shift: bool) -> Option<u8> {
        let flag = if shift { 1 } else { 0 };
        self.pays[..self.pay_n as usize].iter().find_map(|pay| {
            if pay.on != 0 && pay.player == player && pay.hand == hand && pay.card == card && pay.shift == flag {
                Some(pay.cost)
            } else {
                None
            }
        })
    }

    /// A referee row waiting for its turn (`from_turn`) starts applying; `expire_referee` with
    /// `UNTIL_START` does this too.
    ///
    /// The Ready step (3.2.1) starts them in two groups. `readying` (the turn change, before the
    /// cards ready): only the rows that last until this Ready step (`UNTIL_READY`). Such a row
    /// is a "can't ready at the start of their next turn" (Python `target_next_ready`, whose
    /// `active_phase` 'ready' makes it apply in the readying only, the guest row's `from_phase`
    /// "ready"); it ends with the step, so it exists only to hold while the cards ready (3.2.1.1).
    /// Not `readying` (`finish_ready_step`, after the readying): every other row, the "during
    /// their next turn" ones (Python `target_next_turn`), effects that apply "during your turn"
    /// and so start applying after the readying (3.2.1.2). Rules-derived (OQ-6, answer A).
    ///
    /// A row on one card gives it its keywords only from now on (6.1.13.1), so a keyword the card
    /// can't gain now is left out now (B03 reading (A), checked when the keyword is gained), as
    /// Python's `start_waiting_rows` does for the row a guest position loads (D15).
    fn start_referee(&mut self, readying: bool) {
        let clock = self.clock;
        let mut started = Vec::new();
        for (i, fx) in self.ref_fx[..self.ref_n as usize].iter_mut().enumerate() {
            if fx.on != 0
                && fx.active == 0
                && fx.from_turn != 0
                && clock >= fx.from_turn
                && (!readying || fx.until_phase == UNTIL_READY)
            {
                fx.active = 1;
                started.push(i);
            }
        }
        for i in started {
            let fx = self.ref_fx[i];
            let gives = fx.keywords != 0 || fx.challenger != 0 || fx.resist != 0 || fx.singer != 0;
            if fx.slot == EMPTY || !gives {
                continue;
            }
            let cannot = self.lab_cannot_gain(fx.slot);
            let row = &mut self.ref_fx[i];
            row.keywords &= !cannot;
            if cannot & (1 << 10) != 0 {
                row.challenger = 0;
            }
            if cannot & (1 << 11) != 0 {
                row.resist = 0;
            }
            if cannot & KW_SINGER_BIT != 0 {
                row.singer = 0;
            }
        }
    }

    fn expire_referee(&mut self, phase: u8) {
        let clock = self.clock;
        for fx in &mut self.ref_fx[..self.ref_n as usize] {
            if fx.on == 0 {
                continue;
            }
            if fx.active == 0 && fx.from_turn != 0 && clock >= fx.from_turn && phase == UNTIL_START {
                fx.active = 1;
            }
            if fx.until_turn != 0 && (clock > fx.until_turn || (clock == fx.until_turn && fx.until_phase == phase)) {
                fx.on = 0;
            }
        }
    }

    /// Player who must make the current decision. During an opponent's forced
    /// discard or banish, this is not the active player.
    pub fn to_move(&self) -> u8 {
        if self.outcome != Outcome::Ongoing {
            return self.active;
        }
        match self.pending {
            Pending::None => match self.phase {
                Phase::Mulligan => self.mulligan_player,
                _ => self.active,
            },
            Pending::Hand { player, .. } | Pending::Discard { player, .. } => player,
            Pending::Look => self.frame.lk_who,
            Pending::Drops { .. } | Pending::MoveDiscount { .. } => self.active,
            Pending::ReadyCap | Pending::Singers => self.active,
            // An alternate Shift cost (FOOLS!) is paid by the player playing the card (rules
            // 4.3.2.4, 1.5.5), so they choose its cards and their order. `frame.controller` here
            // is stale: the controller of whichever ability resolved last.
            Pending::ShiftCost { .. } => self.active,
            // The player who played the Duo or Combo Shift chooses where it enters (the Q&A:
            // "choose whether Sulley & Boo enters at that location or at no location").
            Pending::DuoAt { player, .. } => player,
            Pending::Replacement { slot } => self.slots[slot as usize].owner,
            // "Chosen opponent chooses one" (Python `choice_mode`: the selection's player is the
            // controller's opponent; rule 1.4.3, "unless otherwise specified").
            Pending::Branch if self.frame.branch_opp => 1 - self.frame.controller,
            Pending::Bag => {
                if self.bag_player == EMPTY {
                    self.active
                } else {
                    self.bag_player
                }
            }
            _ => self.frame.controller,
        }
    }

    pub fn legal(&self) -> MoveList {
        let mut out = MoveList::default();
        if self.outcome != Outcome::Ongoing {
            return out;
        }
        match self.pending {
            Pending::None => match self.phase {
                Phase::Mulligan => self.legal_mulligan(&mut out),
                Phase::Main => self.legal_main(&mut out),
                _ => {}
            },
            Pending::YesNo => {
                // A "pay N ⬡" step lists its own moves (`pay_moves`: each way to pay in full, then
                // not paying). Any other yes/no is yes or no, except an effect's "may" whose
                // payment can't be made, where only no is offered (`gate_payment_impossible`).
                if !self.pay_moves(&mut out) {
                    if !self.gate_payment_impossible() {
                        out.push(Move::Choose(1));
                    }
                    out.push(Move::Decline);
                }
            }
            Pending::Branch => {
                // Rule 6.1.5.2: a mode of a "choose one" that can't be chosen isn't offered.
                let open = if self.frame.branch_open == 0 { 3 } else { self.frame.branch_open };
                for k in 0..2u16 {
                    if open & (1 << k) != 0 {
                        out.push(Move::Choose(k));
                    }
                }
            }
            Pending::Bag => self.legal_bag(&mut out),
            Pending::Drops { lo, hi, .. } => {
                for k in 0..=(hi - lo) {
                    out.push(Move::Choose(k as u16));
                }
            }
            Pending::MoveDiscount { character, location } => {
                for k in self.move_payments(character, location) {
                    out.push(Move::Choose(k));
                }
            }
            Pending::Slots { filt, optional } => {
                if self.frame.pick_sel != 0 {
                    for s in self.lab_pick_targets(self.frame.pick_sel) {
                        out.push(Move::Choose(s as u16));
                    }
                } else {
                    self.push_slot_choices(filt, &mut out);
                }
                if optional || out.len == 0 {
                    out.push(Move::Decline);
                }
            }
            Pending::Hand { player, kind, optional, max_cost } => {
                self.push_hand_choices(player, kind, max_cost, &mut out);
                if optional || out.len == 0 {
                    out.push(Move::Decline);
                }
            }
            Pending::Discard { player, kind } => {
                self.push_discard_choices(player, kind, &mut out);
                if out.len == 0 {
                    out.push(Move::Decline);
                }
            }
            Pending::Reveal { kind, optional } => {
                self.push_reveal_choices(kind, &mut out);
                if optional || out.len == 0 {
                    out.push(Move::Decline);
                }
            }
            Pending::TopCard => {
                for i in 0..self.frame.revealed_len {
                    out.push(Move::Choose(i as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
            }
            Pending::Look => self.look_moves(&mut out),
            Pending::ReadyCap => {
                for s in 0..MAX_SLOTS {
                    if self.trail.cap_pool & !self.trail.cap_chosen & (1u64 << s) != 0 {
                        out.push(Move::Choose(s as u16));
                    }
                }
            }
            Pending::Singers => self.legal_singers(&mut out),
            Pending::Replacement { .. } => {
                out.push(Move::Choose(0));
                out.push(Move::Choose(1));
            }
            Pending::ShiftCost { .. } => {
                self.shift_cost_choices(&mut out);
                if out.len == 0 {
                    out.push(Move::Decline);
                }
            }
            // One move per position the Q&A allows: each base's original position, once.
            Pending::DuoAt { at, .. } => {
                for p in at {
                    out.push(Move::Choose(p as u16));
                }
            }
        }
        out
    }

    pub fn apply(&mut self, m: Move) {
        // CardNet's bookkeeping: the decision this move answers is the role of the picks it makes
        // (game/planner_cardnet.rs); no rule reads it.
        self.cardnet_move_start();
        self.apply_move(m);
        // A faceup top card (Roz) is seen by both players after every move (knowledge.rs); no
        // rule reads it.
        self.know_public_tops();
    }

    fn apply_move(&mut self, m: Move) {
        if self.outcome != Outcome::Ongoing {
            return;
        }
        match m {
            Move::Mulligan(mask) if self.phase == Phase::Mulligan && self.pending == Pending::None => {
                self.apply_mulligan(mask);
            }
            Move::Decline if self.pending == Pending::ReadyCap => return,
            Move::Decline if self.pending == Pending::Singers => self.choose_singers(None),
            Move::Choose(i) if self.pending == Pending::Singers => self.choose_singers(Some(i)),
            // No card left to pay with (rule 1.5.3: the cost can't be paid in full, so the card
            // isn't played). Never reached: FOOLS! is offered only with all its cards there.
            Move::Decline if matches!(self.pending, Pending::ShiftCost { .. }) => self.pending = Pending::None,
            Move::Choose(j) if matches!(self.pending, Pending::ShiftCost { .. }) => self.pay_shift_cost(j),
            // A position must be chosen: the character enters play at one (`Pending::DuoAt`).
            Move::Decline if matches!(self.pending, Pending::DuoAt { .. }) => return,
            Move::Choose(p) if matches!(self.pending, Pending::DuoAt { .. }) => self.choose_duo_at(p),
            Move::Decline => {
                self.frame.declined = true;
                self.frame.choice_ready = true;
                self.pending = Pending::None;
                self.choosing = false;
            }
            Move::Choose(i) if matches!(self.pending, Pending::Drops { .. }) => {
                let Pending::Drops { mv, lo, .. } = self.pending else { return };
                self.pending = Pending::None;
                self.drops_plan = lo.saturating_add(i as u8);
                self.apply_main(mv);
                self.drops_plan = 255;
            }
            Move::Choose(i) if matches!(self.pending, Pending::MoveDiscount { .. }) => {
                let Pending::MoveDiscount { character, location } = self.pending else { return };
                self.pending = Pending::None;
                self.drops_plan = (i & 0xff) as u8;
                self.do_move(character, location, i & MOVE_DISC != 0);
                self.drops_plan = 255;
            }
            Move::Choose(i) if self.pending == Pending::ReadyCap => self.pick_ready_cap(i),
            Move::Choose(i) if matches!(self.pending, Pending::Replacement { .. }) => {
                let Pending::Replacement { slot } = self.pending else { return };
                self.pending = Pending::None;
                self.resolve_replacement(slot, i);
            }
            Move::Choose(i) => {
                self.frame.choice = i;
                self.frame.choice_ready = true;
                self.frame.declined = false;
                if self.pending == Pending::Bag {
                    self.resolve_bag_choice(i);
                    self.advance();
                    return;
                }
                self.pending = Pending::None;
                self.choosing = false;
            }
            other if self.pending == Pending::None && self.phase == Phase::Main => {
                // static_rules.py `move_payment_options`: while the character's optional move
                // discount is open, the player chooses whether to use it along with the drops.
                if let Move::Relocate { character, location } = other {
                    if self.move_discount(character).is_some() {
                        self.pending = Pending::MoveDiscount { character, location };
                        return;
                    }
                }
                if let Some((lo, hi)) = self.drops_split(other) {
                    self.pending = Pending::Drops { mv: other, lo, hi };
                    return;
                }
                self.apply_main(other);
            }
            _ => return,
        }
        self.advance();
    }

    /// Rule 1.13.1.2: a player may remove any number of ink drops to pay toward a cost. When
    /// more than one split of drops and ready ink pays for a move, the player chooses it
    /// (engine.py `payments` lists each split as its own move); `Pending::Drops` asks. The cost
    /// is read by making the move on a copy.
    fn drops_split(&self, m: Move) -> Option<(u8, u8)> {
        let p = self.active;
        // Drops a variant Shift removes anyway are not for the payment.
        let drops = self.players[p as usize].ink_drops.saturating_sub(self.shift_drops_of(m));
        if drops == 0 || matches!(m, Move::EndTurn | Move::Ink(_) | Move::InkDiscard(_) | Move::Choose(_) | Move::Decline | Move::Mulligan(_)) {
            return None;
        }
        let mut probe = self.clone();
        probe.probe = true;
        // The probe only reads the cost; it keeps no memory of what it does.
        probe.know.on = false;
        probe.probed = 255;
        probe.apply_main(m);
        let cost = probe.probed;
        if cost == 255 || cost == 0 {
            return None;
        }
        let ready = self.players[p as usize].ready_ink();
        let (lo, hi) = (cost.saturating_sub(ready), cost.min(drops));
        (hi > lo).then_some((lo, hi))
    }

    /// The `required_drops` of a variant Shift move (shift_rules.py; a free play removes none).
    fn shift_drops_of(&self, m: Move) -> u8 {
        let card = match m {
            Move::Play { hand, how: How::Shift { .. } | How::Duo { .. } } => self.zone_card(self.active, 0, hand),
            Move::PlayRule { zone, index, how: How::Shift { .. } | How::Duo { .. }, perm, .. } if perm & 0x80 == 0 => {
                self.zone_card(self.active, zone, index)
            }
            _ => None,
        };
        card.map_or(0, |c| self.db.cards[c as usize].kw.shift_drops)
    }

    fn apply_main(&mut self, m: Move) {
        match m {
            Move::Ink(h) => self.do_ink(h),
            Move::InkDiscard(i) => self.do_ink_discard(i),
            Move::Play { hand, how } => self.do_play(hand, how, false),
            Move::Quest(s) => self.do_quest(s),
            Move::Challenge { attacker, defender } => self.do_challenge(attacker, defender),
            Move::Relocate { character, location } => self.do_move(character, location, false),
            Move::Activate { slot, ability } => self.do_activate(slot, ability),
            Move::Boost(s) => self.do_boost(s),
            Move::PlayRule { zone, index, how, perm, cost } => self.do_play_rule(zone, index, how, perm, cost),
            Move::EndTurn => {
                self.phase = Phase::End;
                self.end_queued = false;
                self.effects_cleared = false;
            }
            _ => {}
        }
    }

    fn advance(&mut self) {
        self.advance_inner();
        // A game won while an action resolves (its own lore, as with Do You Want to Build A
        // Snowman?) still finishes that action: Python puts the card into the discard after its
        // effect, then reports the winner.
        if self.outcome != Outcome::Ongoing && self.limbo_n > 0 {
            self.pop_limbo();
        }
    }

    fn advance_inner(&mut self) {
        let mut spins = 0;
        while self.outcome == Outcome::Ongoing && self.pending == Pending::None {
            spins += 1;
            if spins > 96 {
                self.outcome = Outcome::Draw;
                return;
            }
            if self.frame.active {
                self.run_frame();
                continue;
            }
            // Rule 6.5.7: a replacement choice the damage just dealt left owed (`replace_damage`):
            // challenge damage, or an effect's last operation; before anything else happens.
            if self.ask_replacement() {
                continue;
            }
            self.settle_limbo();
            self.settle_keywords();
            self.game_state_check();
            // engine.py `_check`: with the bag empty, no player is resolving from it any more
            // (`bag_owner = None`); the next bag starts with the active player (rule 7.7.4.2).
            if self.bag_len == 0 {
                self.bag_player = EMPTY;
            }
            if self.outcome != Outcome::Ongoing || self.pending != Pending::None || self.frame.active {
                continue;
            }
            // Rules 5.4.1.2 and 6.7.8.1 (engine.py `s.pending` and `advance_action_queue`): the
            // effect of an action in the Play zone resolves before any triggered ability in the bag.
            if self.start_limbo() {
                continue;
            }
            // Triggered abilities added during the Ready step "are added to the bag but don't yet
            // resolve" (3.2.1.4): the active player resolves them in the Set step, after its
            // 3.2.2.1 and 3.2.2.2 (3.2.2.3; `do_set`, then the `Phase::Set` arm below). So from
            // the turn change until the Set step has done those (`Phase::Ready`, then `Phase::Set`
            // until `do_set` runs) the bag waits. The end-of-step game state check above still
            // happens (1.8.1, 1.8.2). D21: "at the start of your turn" abilities are now added in
            // the Ready step, and its "readied" events can add more.
            if self.bag_len > 0 && !matches!(self.phase, Phase::Ready | Phase::Set) {
                self.step_bag();
                continue;
            }
            if let Some(ch) = self.challenge {
                if ch.stage == 0 {
                    self.challenge_damage();
                    continue;
                } else {
                    self.finish_challenge();
                    continue;
                }
            }
            match self.phase {
                Phase::Mulligan => return,
                Phase::Ready => {
                    // 3.2.1.1: the cards ready (a capped readying may wait for its player's
                    // choice; `pick_ready_cap` then finishes the step). With the readying done,
                    // the rest of the step (3.2.1.2-3.2.1.4, `finish_ready_step`) runs in the
                    // window `Phase::Set` marks before `do_set`, as after a capped readying, so
                    // "during your turn" effects apply from 3.2.1.2 on in both (D21).
                    let readied = self.do_ready();
                    self.phase = Phase::Set;
                    if readied {
                        self.finish_ready_step();
                    }
                }
                Phase::Set => {
                    self.do_set();
                    self.phase = Phase::Draw;
                    // Rule 3.2.2.2: the lore from locations "isn't a triggered ability and doesn't
                    // use the bag", so it is none of the occasions 1.8.1 lists for the game state
                    // check ("at the end of every step of the Start-of-Turn Phase, …, after every
                    // turn action is completed …, after all effects from an action or ability
                    // resolve, and when the turn ends"), and 1.8.5: "Conditions are met only when
                    // the game state check occurs." Still in the Set step, 3.2.2.3: "The active
                    // player resolves any triggered abilities in the bag that were added during the
                    // Set step or the Ready step." So the bag starts resolving with no check before
                    // it (the bag order, 7.7.4.2, then the first ability's own choices), and the
                    // first check after the lore is the one after the first of those abilities has
                    // resolved (6.7.5; 7.7.4.3: "After the effect has resolved and the game state
                    // check has completed, the bag checks …"). A player the lore took to 20 wins
                    // there (1.8.1.1), and the bag's other abilities never resolve. With the bag
                    // empty, the next pass makes the check at the end of the Set step.
                    if self.bag_len > 0 {
                        self.step_bag();
                    }
                }
                Phase::Draw => {
                    self.do_draw();
                    self.phase = Phase::Main;
                }
                Phase::Main => return,
                Phase::End => {
                    self.step_end();
                }
            }
        }
    }

    fn step_end(&mut self) {
        if !self.end_queued {
            self.note(EV_TURN_END, self.active, EMPTY);
            // Python's floating "At the end of your turn, banish them" triggers on `turn_end`
            // after the cards' own listeners, once.
            for s in 0..MAX_SLOTS {
                let eff = self.slots[s].end_banish;
                if self.occupied[s] && eff != 0 && self.slots[s].owner == self.active {
                    self.slots[s].end_banish = 0;
                    self.push_lab(self.active, s as u8, eff - 1);
                }
            }
            self.queue_end();
            self.end_queued = true;
            return;
        }
        if self.bag_len > 0 {
            return;
        }
        // Rule 3.4.1.1 resolves the end-of-turn triggers first; 3.4.1.2: "Second, effects that
        // would end at the end of the active player's turn end", the ones of "this turn" and of
        // "during their next turn" (engine.py `_advance_phases`: the 'triggers' stage, then
        // 'expiry'). Then a game state check (3.4.2, 1.8.1; engine.py `_check` after the expiry):
        // the return goes back to `advance_inner`, whose next pass checks before anything else,
        // so a character whose Willpower an ended effect raised can be banished now. Triggered
        // abilities this makes resolve before the turn passes (3.4.1.2).
        if !self.effects_cleared {
            self.expire_referee(UNTIL_END);
            self.clear_this_turn();
            self.effects_cleared = true;
            return;
        }
        let p = self.active as usize;
        if self.players[p].deck_len == 0 && self.outcome == Outcome::Ongoing {
            self.lose(self.active);
            return;
        }
        self.active = 1 - self.active;
        // engine.py `_finish_end`: `s.resolved_counts={}`, so a triggered ability's limit ("once
        // during your turn", Ares - God of War) counts per turn, not per game.
        self.trail.lim_n = 0;
        if self.active == self.starting {
            self.turn = self.turn.saturating_add(1);
            if self.turn > 100 {
                self.outcome = Outcome::Draw;
                return;
            }
        }
        // CardNet's bookkeeping (no rule reads it): the ending turn's history counts, before they are emptied.
        self.cardnet_close_turn(self.clock);
        self.clock = self.clock.saturating_add(1);
        // engine.py: `s.history=[]` and `s.free_moves=[]` as the turn starts.
        self.hist.clear();
        self.free_moves.clear();
        self.merged.clear();
        self.phase = Phase::Ready;
        // The Ready step (3.2.1). Of the referee's rows waiting for this turn, only "can't ready
        // at the start of their next turn" (a guest position's `target_next_ready`, a row lasting
        // until this Ready step) starts now: by its text it holds while the cards ready (Python
        // `active_phase` 'ready'). Rule 3.2.1.1 readies the cards first; the rows that apply
        // "during their next turn" start after that (3.2.1.2) and the rows that end at the start
        // of this turn end after it (3.2.1.3), both in `finish_ready_step`. Rules-derived from the
        // numbered procedure 3.2.1.1-3.2.1.4 (OQ-6, answer A; RULES-CHECK B36).
        self.start_referee(true);
        self.end_queued = false;
        self.effects_cleared = false;
    }

    fn load_deck(&mut self, player: u8, cards: &[u16]) {
        // A deck may have more than 60 cards (glossary "deck"); this engine's zones hold MAX_ZONE.
        // A longer deck stops the engine here instead of losing its extra cards (D07).
        assert!(
            cards.len() <= MAX_ZONE,
            "deck of {} cards: this engine plays decks of at most {MAX_ZONE} cards (MAX_ZONE)",
            cards.len()
        );
        let n = cards.len();
        let p = &mut self.players[player as usize];
        for (i, c) in cards.iter().take(n).enumerate() {
            p.deck[i] = *c;
        }
        p.deck_len = n as u8;
        self.initial[player as usize] = n as u8;
        self.rng.shuffle(&mut self.players[player as usize].deck[..n]);
        self.know_shuffle(player);
    }

    fn draw_opening(&mut self, player: u8) {
        let n = self.players[player as usize].deck_len.min(7);
        self.players[player as usize].opening = n;
        self.draw_n(player, n);
    }

    fn apply_mulligan(&mut self, mask: u8) {
        let p = self.mulligan_player;
        let mut removed = [0u16; 8];
        let mut n = 0;
        let hand_len = self.players[p as usize].hand_len;
        for i in (0..hand_len).rev() {
            if mask & (1 << i) != 0 {
                // 2.2.2.1: put on the bottom "without revealing them": only their owner knows.
                if let Some(card) = self.take_hand(p, i, Out::unseen(KNOW_DECK)) {
                    if n < removed.len() {
                        removed[n] = card;
                        n += 1;
                    }
                }
            }
        }
        for i in 0..n {
            self.put_bottom(p, removed[i], Kn::only(p));
        }
        // CardNet's bookkeeping (no rule reads it): how many cards `p` put back (public).
        self.cardnet_note_mulligan(p, n as u8);
        let target = self.players[p as usize].opening;
        while self.players[p as usize].hand_len < target {
            if !self.draw_one(p) {
                break;
            }
        }
        if n > 0 {
            let len = self.players[p as usize].deck_len as usize;
            self.rng.shuffle(&mut self.players[p as usize].deck[..len]);
            // 2.2.2.3: the deck is shuffled; the owner knows only that those cards are in it.
            self.know_shuffle(p);
        }
        if p == self.starting {
            self.mulligan_player = 1 - self.starting;
        } else {
            self.phase = Phase::Ready;
            self.active = self.starting;
        }
    }

    fn legal_mulligan(&self, out: &mut MoveList) {
        let n = self.players[self.mulligan_player as usize].hand_len.min(7);
        let total = 1u16 << n;
        for mask in 0..total {
            out.push(Move::Mulligan(mask as u8));
        }
    }

    fn legal_main(&self, out: &mut MoveList) {
        let p = self.active;
        self.legal_ink(p, out);
        self.legal_plays(p, out);
        self.legal_play_rules(p, out);
        self.legal_quests(p, out);
        self.legal_challenges(p, out);
        self.legal_moves(p, out);
        self.legal_activations(p, out);
        self.legal_boosts(p, out);
        if !self.must_act(p) {
            out.push(Move::EndTurn);
        }
    }

    fn legal_ink(&self, p: u8, out: &mut MoveList) {
        if self.inked[p as usize] >= self.ink_limit(p) {
            return;
        }
        let pl = &self.players[p as usize];
        // engine.py `legal_actions`: with an `ink_permission` for the discard, each card there
        // with the inkwell symbol may be inked instead (ink_rules.py `ink_from_discard_allowed`).
        if self.lab_ink_from_discard(p) {
            for i in 0..pl.discard_len {
                if self.db.cards[pl.discard[i as usize] as usize].inkable {
                    out.push(Move::InkDiscard(i));
                }
            }
        }
        let all_inkable = self.lab_hand_inkable(p);
        for i in 0..pl.hand_len {
            let card = &self.db.cards[pl.hand[i as usize] as usize];
            if card.inkable || all_inkable {
                out.push(Move::Ink(i));
            }
        }
    }

    fn aura_stat(&self, slot: u8, stat: Stat) -> i16 {
        if !recurse_enter() {
            return 0;
        }
        static_enter();
        let value = self.lab_aura_stat(slot, stat);
        static_leave();
        recurse_leave();
        value
    }

    /// (keywords gained, keywords lost, keywords statics can't give) from statics and timed
    /// effects in play (`lab_aura_flags`), complete for the keywords in `want` (see `flags_only`).
    fn aura_flags(&self, slot: u8, want: u16) -> (u16, u16, u16) {
        if !recurse_enter() {
            return (0, 0, 0);
        }
        static_enter();
        let value = self.lab_aura_flags(slot, want);
        static_leave();
        recurse_leave();
        value
    }

    fn ink_limit(&self, p: u8) -> u8 {
        // Rule 4.2.3.1: an "additional" card adjusts the once-per-turn limit while its effect applies
        // (a static in play, or this turn's allowance: `Trail::ink_extra`).
        1 + self.count_static(p, |fx| matches!(fx, StaticFx::ExtraInk)) + self.lab_ink_bonus(p) + self.trail.ink_extra[p as usize & 1]
    }

    fn legal_plays(&self, p: u8, out: &mut MoveList) {
        let pl = &self.players[p as usize];
        for i in 0..pl.hand_len {
            let idx = pl.hand[i as usize];
            // Python `rule_action_filter`: play, shift and sing of a card `rule_can_play` refuses.
            if !self.lab_can_play(p, idx) {
                continue;
            }
            let card = &self.db.cards[idx as usize];
            if self.name_locked(p, idx) {
                continue;
            }
            let reduced = self.quote(p, i, idx, false).unwrap_or_else(|| self.pay_cost(p, idx, card.cost, false));
            // A full board doesn't hide the play: the rules set no limit on permanents, and a play past
            // MAX_SLOTS stops the engine as the card enters play (`enter_fresh`), never silently (D07).
            if card.ctype != CType::Action && self.can_pay(p, reduced) {
                if card.enters_exerted {
                    out.push(Move::Play {
                        hand: i,
                        how: How::Cast { exerted: true },
                    });
                } else if card.may_enter_exerted {
                    out.push(Move::Play {
                        hand: i,
                        how: How::Cast { exerted: false },
                    });
                    out.push(Move::Play {
                        hand: i,
                        how: How::Cast { exerted: true },
                    });
                } else {
                    out.push(Move::Play {
                        hand: i,
                        how: How::Cast { exerted: false },
                    });
                }
            }
            if card.ctype != CType::Action {
                self.legal_shifts(p, i, idx, out);
            }
            if card.ctype == CType::Action && self.can_pay(p, reduced) {
                out.push(Move::Play {
                    hand: i,
                    how: How::Cast { exerted: false },
                });
            }
            if card.is_song || card.ctype == CType::Action && card.kw.sing_together >= 0 {
                self.legal_sings(p, i, idx, out);
            }
        }
    }

    /// The Shift `card_idx` has for player `p` right now, as (kind, cost, classification): its
    /// printed (or `shift_mode`) Shift, else the cheapest `shift_option` static whose condition
    /// holds (engine.py `shift_rule`). A gained Shift is the card's own text (1.2.1); it applies
    /// outside the Play zone, while the card is played from the hand (6.1.12), and an "If
    /// [Condition], [Effect]" one only while its condition is true (6.1.16.2). Anna - Soothing
    /// Sister, UNUSUAL TRANSFORMATION: "If a card left a player's discard this turn, this
    /// character gains Shift 0 ⬡." A static naming the card's own names is a Shift onto a
    /// character with the same name (8.10.1); one naming a classification is a [Classification]
    /// Shift (8.10.8.1).
    fn shift_of(&self, p: u8, card_idx: u16) -> (ShiftKind, u8, u16) {
        let kw = self.db.cards[card_idx as usize].kw;
        if kw.shift != ShiftKind::None {
            return (kw.shift, kw.shift_cost, kw.shift_class);
        }
        let mut best = (ShiftKind::None, u8::MAX, 0u16);
        let Some(lix) = self.lab_ix(card_idx) else { return (ShiftKind::None, 0, 0) };
        let lc = self.db.lab.cards[lix];
        for k in 0..lc.n_statics {
            let st = self.db.lab.statics[lc.statics as usize + k as usize];
            if st.kind != 15 || st.cond != 0 && !self.lab_pred(st.cond, p, EMPTY) {
                continue;
            }
            let own_names = st.cm != 0 && self.card_matches(st.cm, card_idx, false);
            let kind = if st.class_id != 0 {
                ShiftKind::Class
            } else if own_names {
                ShiftKind::Name
            } else {
                continue;
            };
            let cost = st.amount.clamp(0, 254) as u8;
            if cost < best.1 {
                best = (kind, cost, st.class_id);
            }
        }
        if best.0 == ShiftKind::None {
            (ShiftKind::None, 0, 0)
        } else {
            best
        }
    }

    fn legal_shifts(&self, p: u8, hand: u8, card_idx: u16, out: &mut MoveList) {
        let card = &self.db.cards[card_idx as usize];
        let (shift, shift_cost, shift_class) = self.shift_of(p, card_idx);
        if shift == ShiftKind::None {
            return;
        }
        // shift_rules.py `variant_shift_actions`: a variant Shift that removes ink drops is offered
        // only while they are there, and no payment may spend them (Baymax - Amped Up).
        let need = card.kw.shift_drops;
        if need > self.players[p as usize].ink_drops {
            return;
        }
        let cost = self.pay_cost(p, card_idx, shift_cost, true);
        let quoted = self.quote(p, hand, card_idx, true);
        if let Some(pay) = quoted {
            if !self.can_pay(p, pay.saturating_add(need)) {
                return;
            }
        } else if !self.can_pay(p, cost.saturating_add(need)) && !self.board_has_shift_discount(p) {
            return;
        }
        // Each base is priced on its own: engine.py `play_cost(…, onto)` less the base's
        // `shift_discount`.
        let affordable = |s: usize| quoted.is_some() || self.can_shift_onto(p, cost, need, s as u8);
        // One move per base and entry choice (engine.py `entry_options`). Onto an exerted base the
        // card enters exerted either way, so that base gets one move.
        let onto = |s: usize, out: &mut MoveList| {
            out.push(Move::Play {
                hand,
                how: How::Shift {
                    onto: s as u8,
                    exerted: false,
                },
            });
            if self.slots[s].exerted == 0 && card.may_enter_exerted {
                out.push(Move::Play {
                    hand,
                    how: How::Shift {
                        onto: s as u8,
                        exerted: true,
                    },
                });
            }
        };
        // Every variant is a Shift ability (8.10.8), and a base that takes any Shift takes every
        // variant: Morph - Little Imitator, ADVANCED MIMICRY: "You can shift any character on top
        // of this character. (This includes all Shift variants.)" (1.2.1). The Attack of the Vine
        // release notes (1.1.4): "regardless of what Shift variant it is, Morph is a legal choice
        // for them to shift on top of", Posey - Vampire Potato's Potato Shift included "even
        // though his name isn't the same and he isn't an item". The name arms reach him through
        // `name_match`; the Duo pairs through `duo_match`.
        let takes_any = |s: usize| self.lab_shift_base(s as u8, |_| false);
        match shift {
            ShiftKind::Name | ShiftKind::Temporary => {
                for s in self.controlled_slots(p) {
                    if affordable(s) && self.is_character(s as u8) && self.name_match(card, s as u8) {
                        onto(s, out);
                    }
                }
            }
            ShiftKind::Class | ShiftKind::TemporaryClass => {
                for s in self.controlled_slots(p) {
                    if affordable(s)
                        && self.is_character(s as u8)
                        && (self.slot_has_class(s as u8, shift_class) || takes_any(s))
                    {
                        onto(s, out);
                    }
                }
            }
            ShiftKind::Universal => {
                for s in self.controlled_slots(p) {
                    if affordable(s) && self.is_character(s as u8) {
                        onto(s, out);
                    }
                }
            }
            ShiftKind::Potato => {
                for s in self.controlled_slots(p) {
                    if affordable(s) && ((self.is_item(s as u8) && self.potato(s as u8)) || takes_any(s)) {
                        onto(s, out);
                    }
                }
            }
            ShiftKind::Duo | ShiftKind::Combo => {
                if shift == ShiftKind::Combo {
                    for s in self.controlled_slots(p) {
                        if affordable(s) && self.is_character(s as u8) && self.name_match(card, s as u8) {
                            onto(s, out);
                        }
                    }
                }
                let slots: Vec<usize> = self
                    .controlled_slots(p)
                    .filter(|s| self.occupied[*s] && self.is_character(*s as u8))
                    .collect();
                for a in &slots {
                    for b in &slots {
                        if a >= b || !self.duo_match(card, *a as u8, *b as u8) {
                            continue;
                        }
                        // Both bases' `shift_discount` (shift_rules.py `variant_shift_cost`).
                        let pay = cost
                            .saturating_sub(self.base_shift_discount(*a as u8))
                            .saturating_sub(self.base_shift_discount(*b as u8));
                        if quoted.is_some() || self.can_pay(p, pay.saturating_add(need)) {
                            out.push(Move::Play {
                                hand,
                                how: How::Duo { a: *a as u8, b: *b as u8 },
                            });
                        }
                    }
                }
            }
            ShiftKind::None => {}
        }
    }

    fn legal_sings(&self, p: u8, hand: u8, card_idx: u16, out: &mut MoveList) {
        let card = &self.db.cards[card_idx as usize];
        if !card.is_song && card.kw.sing_together < 0 {
            return;
        }
        let singers: Vec<u8> = self
            .controlled_slots(p)
            .filter(|s| self.can_sing(*s as u8))
            .map(|s| s as u8)
            .collect();
        if card.is_song {
            // engine.py `_legal_actions` `sing`: one singer whose singing value reaches the song's
            // cost and who may sing without Sing Together.
            for s in &singers {
                if self.sing_value(*s) >= card.cost && !self.lab_forbids(*s, LAB_NO_SING_ALONE) {
                    out.push(Move::Play {
                        hand,
                        how: How::Sing {
                            a: *s,
                            b: EMPTY,
                            c: EMPTY,
                        },
                    });
                }
            }
        }
        // `begin_singing`: offered once when all the ready singers together reach the number;
        // which of them sing is chosen next (`Pending::Singers`), so every group that reaches it
        // can sing, extra singers included.
        if card.kw.sing_together >= 0 {
            let need = card.kw.sing_together.max(0) as u16;
            let total: u16 = singers.iter().map(|s| self.sing_value(*s) as u16).sum();
            if total >= need {
                out.push(Move::Play { hand, how: How::Together });
            }
        }
    }

    /// The characters `p` may sing a song together with, in the order they entered play (Python
    /// `_singers`, in uid order): their ready characters that can sing (`can_sing`).
    fn together_singers(&self, p: u8) -> Vec<u8> {
        let mut singers: Vec<u8> = self.controlled_slots(p).filter(|s| self.can_sing(*s as u8)).map(|s| s as u8).collect();
        singers.sort_by_key(|s| self.slots[*s as usize].seq);
        singers
    }

    /// The song in `hand` is sung together by the group in `mask` (Python `finish_singing`, and a
    /// play instruction's Sing Together option, play_rules.py `_perform_instruction` with
    /// `together`): played for its alternate cost, as `do_play` plays a card.
    pub(crate) fn sing_group(&mut self, hand: u8, mask: u64) {
        self.trail.drops_spent = 0;
        self.sing_with(hand, mask, true);
        self.trail.drops_spent = 0;
        self.trail.paid = 255;
    }

    /// `Pending::Singers`'s moves (engine.py `_legal_actions` while `s.singing`). Sing Together
    /// lets "one or more" ready characters whose total meets or exceeds N sing the song (rules
    /// 8.12.1, 8.12.2), and no rule limits how many: every such group may sing it, extra singers
    /// included. The singers are chosen one at a time, as Python does: `Decline` finishes once
    /// those chosen reach the number (`finish_singing`), listed first; then `Choose(slot)` for each
    /// singer that entered play after the last one chosen, while the number can still be reached
    /// with it and the singers after it (`choose_singer`, in uid order). So each group is chosen
    /// one way, every step offers at most the singers and a finish, and every way ends in a
    /// finish. (Each group used to be one move, smallest groups first, cut off at 512: with ten or
    /// more singers the largest groups could never sing, D06.) When no singer can be chosen and the
    /// number isn't reached, `Decline` alone sings nothing; `begin_singing` is offered only when
    /// all of them together reach it, so this never happens.
    fn legal_singers(&self, out: &mut MoveList) {
        let need = self.trail.sing_need as u16;
        let chosen = self.trail.sing_chosen;
        let singers = self.together_singers(self.active);
        let value = |s: u8| self.sing_value(s) as u16;
        let total: u16 = singers.iter().filter(|s| chosen & (1u64 << **s) != 0).map(|s| value(*s)).sum();
        if chosen != 0 && total >= need {
            out.push(Move::Decline);
        }
        let next = singers.iter().rposition(|s| chosen & (1u64 << *s) != 0).map_or(0, |i| i + 1);
        let mut left: u16 = singers[next..].iter().map(|s| value(*s)).sum();
        for &s in &singers[next..] {
            if total + left >= need {
                out.push(Move::Choose(s as u16));
            }
            left -= value(s);
        }
        if out.len == 0 {
            out.push(Move::Decline);
        }
    }

    /// Python `begin_singing`: the song stays where it is while its singers are chosen, one at a
    /// time (`Pending::Singers`): in the hand at `index` (`zone` 0, Sing Together as a free move),
    /// or where a play instruction offers it (`zone` and `index` of its `PlayOpt`: 1 the hand,
    /// 2 the discard, 4 the top of the deck; `pr_execute`), played from there once they are chosen.
    fn begin_singing(&mut self, zone: u8, index: u8) {
        let p = self.active;
        let card = match zone {
            0 | 1 => self.zone_card(p, 0, index),
            2 => self.zone_card(p, 1, index),
            _ => self.play_rule_card(p, 3, index, 0),
        };
        let Some(card_idx) = card.filter(|c| (*c as usize) < self.db.cards.len()) else { return };
        let need = self.db.cards[card_idx as usize].kw.sing_together;
        if need < 0 {
            return;
        }
        self.trail.sing_zone = zone;
        self.trail.sing_hand = index;
        self.trail.sing_need = need.max(0) as u8;
        self.trail.sing_chosen = 0;
        self.pending = Pending::Singers;
        self.choosing = true;
    }

    /// A move at `Pending::Singers` (`legal_singers`), any other move doing nothing. `Choose(slot)`
    /// adds that singer (Python `choose_singer`). `Decline` finishes (`finish_singing`): the song is
    /// played as Sing Together by the singers chosen, its "Whenever this character sings a song"
    /// triggers added for each of them in the order they entered play (rule 8.12.3, `sing_with`),
    /// from the hand or, through a play instruction, from where it waited (`pr_execute`).
    fn choose_singers(&mut self, k: Option<u16>) {
        let mut offered = MoveList::default();
        self.legal_singers(&mut offered);
        if !offered.as_slice().contains(&k.map_or(Move::Decline, Move::Choose)) {
            return;
        }
        if let Some(slot) = k {
            self.trail.sing_chosen |= 1u64 << slot;
            return;
        }
        let mask = std::mem::take(&mut self.trail.sing_chosen);
        self.pending = Pending::None;
        self.choosing = false;
        let total: u16 = self.together_singers(self.active).iter().filter(|s| mask & (1u64 << **s) != 0).map(|s| self.sing_value(*s) as u16).sum();
        if mask == 0 || total < self.trail.sing_need as u16 {
            return;
        }
        let (zone, index) = (self.trail.sing_zone, self.trail.sing_hand);
        if zone == 0 {
            self.sing_group(index, mask);
        } else {
            self.pr_execute(PlayOpt { zone, index, how: How::Together, drops: 255, singers: mask, cost: 255 }, self.active, false);
        }
    }

    fn legal_quests(&self, p: u8, out: &mut MoveList) {
        if self.opp_locks_quests(p) {
            return;
        }
        for s in self.controlled_slots(p) {
            if self.can_quest(s as u8) {
                out.push(Move::Quest(s as u8));
            }
        }
    }

    fn legal_challenges(&self, p: u8, out: &mut MoveList) {
        for s in self.controlled_slots(p) {
            if !self.can_challenge(s as u8) {
                continue;
            }
            for d in self.challenge_targets(s as u8) {
                out.push(Move::Challenge {
                    attacker: s as u8,
                    defender: d,
                });
            }
        }
    }

    fn legal_moves(&self, p: u8, out: &mut MoveList) {
        // This position's `loop_parts`, worked out only if a free move needs them (`free_move_refused`).
        let mut here = None;
        for c in self.controlled_slots(p) {
            if !self.is_character(c as u8) || self.move_restricted(c as u8) {
                continue;
            }
            // static_rules.py `move_payment_options`: a move is offered when it can be paid in full
            // or less the character's open optional discount.
            let discount = self.move_discount(c as u8).map_or(0, |(amount, _)| amount);
            for loc in self.controlled_slots(p) {
                if loc == c || !self.is_location(loc as u8) {
                    continue;
                }
                if self.slots[c].at == loc as u8 {
                    continue;
                }
                let full = self.lab_move_cost(p, c as u8, loc as u8);
                if !self.can_pay(p, full.saturating_sub(discount)) {
                    continue;
                }
                // Rule 6.1.10 (loops): free moves can go around between locations without end, and
                // after a loop's passes "a new action must be taken" (`free_move_refused`).
                if full == 0 && self.free_move_refused(&mut here, c as u8, loc as u8) {
                    continue;
                }
                out.push(Move::Relocate {
                    character: c as u8,
                    location: loc as u8,
                });
            }
        }
    }

    /// Rule 6.1.10 (loops): whether the free move of the character in `character` to the location
    /// in `location` was already made this turn from this position (`free_moves`). Made again, it
    /// would begin the second pass of a loop that has already gone around once, and after a loop's
    /// passes "a new action must be taken": the same move from the same position is not new. `here`
    /// holds this position's `loop_parts` once worked out, which is only when a recorded free move
    /// is this move with the characters placed as they are now (`at_part`, cheap to work out).
    fn free_move_refused(&self, here: &mut Option<(u64, u64)>, character: u8, location: u8) -> bool {
        if self.free_moves.is_empty() {
            return false;
        }
        let at = self.at_part();
        let same = |f: &FreeMove| f.at == at && f.character == character && f.location == location;
        if !self.free_moves.iter().any(same) {
            return false;
        }
        let (base, _) = *here.get_or_insert_with(|| self.loop_parts());
        self.free_moves.iter().any(|f| f.base == base && same(f))
    }

    fn legal_activations(&self, p: u8, out: &mut MoveList) {
        // An activated ability can be used as often as its cost can be paid (4.4.1, 4.4.3); a "once"
        // limit is its own text (6.1.13.2). A card's 9th activation in a turn used to be refused
        // (D07). Every non-⟳ Core cost spends ink, cards, or the card itself, so a turn still ends.
        for s in self.controlled_slots(p) {
            let card = &self.db.cards[self.slots[s].card as usize];
            for a in 0..card.ability_len {
                let ab = card.abilities[a as usize];
                if ab.trigger != Trigger::Activated || ab.len == 0 {
                    continue;
                }
                if matches!(ab.cost, Cost::Exert | Cost::ExertInk(_)) && !self.can_exert_for_cost(s as u8) {
                    continue;
                }
                let ink = match ab.cost {
                    Cost::Ink(n) | Cost::ExertInk(n) | Cost::BanishSelfInk(n) => n,
                    _ => 0,
                };
                if !self.can_pay(p, ink) {
                    continue;
                }
                if matches!(ab.cost, Cost::None) {
                    continue;
                }
                out.push(Move::Activate {
                    slot: s as u8,
                    ability: a,
                });
            }
            if self.flags(s as u8) & KW_RECKLESS != 0
                && self.can_exert_for_cost(s as u8)
                && self.team_has_static(p, |fx| matches!(fx, StaticFx::RecklessExertForLore))
            {
                out.push(Move::Activate { slot: s as u8, ability: 250 });
            }
            self.lab_acts(s as u8, out);
        }
    }

    /// Boost N ⬡ (8.4.1): "Once during your turn, you may pay N ⬡ to put the top card of your deck
    /// facedown under this card." Paying N ⬡ is its cost (6.1.5), so Boost is offered whenever the ink
    /// can be paid in full (1.5.3), an empty deck included (RULES-DECISIONS §15); `boosted` marks a
    /// Boost that has fully resolved this turn (`do_boost`).
    fn legal_boosts(&self, p: u8, out: &mut MoveList) {
        for s in self.controlled_slots(p) {
            let card = &self.db.cards[self.slots[s].card as usize];
            // No rule limits the cards under a card (8.4.1): Boost isn't refused on a big pile (D07).
            if card.kw.boost >= 0 && self.slots[s].boosted == 0 {
                let cost = card.kw.boost.max(0) as u8;
                if self.can_pay(p, cost) {
                    out.push(Move::Boost(s as u8));
                }
            }
        }
    }

    fn must_act(&self, p: u8) -> bool {
        for s in self.controlled_slots(p) {
            let flags = self.flags(s as u8);
            if flags & KW_RECKLESS != 0 && self.can_challenge(s as u8) && self.challenge_targets(s as u8).next().is_some()
            {
                return true;
            }
            if flags & KW_ADVENTUROUS != 0 && self.can_quest(s as u8) {
                return true;
            }
        }
        false
    }

    fn challenge_targets(&self, attacker: u8) -> impl Iterator<Item = u8> + '_ {
        let flags_a = self.flags(attacker);
        // Python: `permitted(s,b,'challenge_ready')`, from a continuous static too (Maximus - Relentless Stallion).
        let can_ready = self.static_any_on(attacker, |fx| matches!(fx, StaticFx::CanChallengeReady))
            || self.lab_permits(attacker, LAB_MAY_CHALLENGE_READY);
        let opp = 1 - self.slots[attacker as usize].owner;
        let bodyguards: Vec<u8> = self
            .controlled_slots(opp)
            .map(|s| s as u8)
            // 8.3.3: any Bodyguard the attacker could choose, so a ready one too when it may
            // challenge ready characters (Python's guards are drawn from the eligible targets).
            .filter(|s| {
                self.is_character(*s)
                    && self.flags(*s) & KW_BODYGUARD != 0
                    && self.can_be_challenged(attacker, *s, can_ready, flags_a)
            })
            .collect();
        let chars: Vec<u8> = if bodyguards.is_empty() {
            self.controlled_slots(opp)
                .map(|s| s as u8)
                .filter(|s| self.is_character(*s) && self.can_be_challenged(attacker, *s, can_ready, flags_a))
                .collect()
        } else {
            bodyguards
        };
        let locs: Vec<u8> = self
            .controlled_slots(opp)
            .map(|s| s as u8)
            .filter(|s| self.is_location(*s) && self.location_challengeable(attacker, *s, flags_a))
            .collect();
        let mut out: Vec<u8> = chars.into_iter().chain(locs).collect();
        // Python `rule_action_filter` then drops what a `challenge_cost_limit` forbids (Club Door).
        out.retain(|d| !self.lab_cost_limited(attacker, *d));
        out.into_iter()
    }

    fn can_be_challenged(&self, attacker: u8, defender: u8, can_ready: bool, flags_a: u16) -> bool {
        // A ready character only with a permission, or a `challenge_ready_filter` rule it matches
        // (Python `rule_challenge_ready`: Darkwing Duck - Cool Under Pressure, Villains).
        if self.slots[defender as usize].exerted == 0 && !can_ready && !self.lab_rule_challenge_ready(attacker, defender) {
            return false;
        }
        if self.lab_forbids(defender, LAB_NO_BE_CHALLENGED) || self.ref_blocks(defender, RESTRICT_BE_CHALLENGED) {
            return false;
        }
        if self.static_any_on(defender, |fx| matches!(fx, StaticFx::CantBeChallengedWhileItem))
            && self.controls_item(self.slots[defender as usize].owner)
        {
            return false;
        }
        let fd = self.flags(defender);
        if fd & KW_EVASIVE != 0 && flags_a & KW_EVASIVE == 0 && flags_a & KW_ALERT == 0 {
            return false;
        }
        let _ = attacker;
        true
    }

    fn location_challengeable(&self, _attacker: u8, defender: u8, flags_a: u16) -> bool {
        // engine.py `legal_actions`: a location is a challenge target only if nothing says it
        // `restricted(s,t,'be_challenged')` (Winterspell: "Chosen location of yours can't be
        // challenged until the start of your next turn"; rule 4.6.8 keeps the normal rules).
        if self.lab_forbids(defender, LAB_NO_BE_CHALLENGED) || self.ref_blocks(defender, RESTRICT_BE_CHALLENGED) {
            return false;
        }
        let fd = self.flags(defender);
        if fd & KW_EVASIVE != 0 && flags_a & KW_EVASIVE == 0 && flags_a & KW_ALERT == 0 {
            return false;
        }
        true
    }

    /// Python `restricted(s,b,'move')` (durations.py): a continuous or rule restriction ("This
    /// character can't move to locations", Max Goof - Rockin' Teen) or an applied one.
    fn move_restricted(&self, slot: u8) -> bool {
        self.lab_forbids(slot, LAB_NO_MOVE) || self.ref_blocks(slot, RESTRICT_MOVE)
    }

    fn can_quest(&self, slot: u8) -> bool {
        if !self.occupied[slot as usize] || !self.is_character(slot) {
            return false;
        }
        if self.slots[slot as usize].exerted != 0 {
            return false;
        }
        // A drying character quests only with a permission (Python: `b.dry or permitted(s,b,'quest_drying')`).
        if self.slots[slot as usize].drying != 0 && !self.lab_permits(slot, LAB_MAY_QUEST_DRYING) {
            return false;
        }
        if self.slots[slot as usize].cant_quest != 0
            || self.lab_forbids(slot, LAB_NO_QUEST)
            || self.ref_blocks(slot, RESTRICT_QUEST)
        {
            return false;
        }
        let flags = self.flags(slot);
        if flags & KW_RECKLESS != 0 {
            return false;
        }
        if self.static_any_on(slot, |fx| matches!(fx, StaticFx::CantChallenge)) {
            // adventurous is a keyword; cant challenge doesn't block quest
        }
        if self.opp_locks_quests(self.slots[slot as usize].owner) {
            return false;
        }
        // "Can't quest unless you pay N" (rule 4.5.1.2): the quest is offered only while the cost
        // can be paid (engine.py lists one quest per `turn_action_payments`, none when it can't).
        self.can_pay(self.slots[slot as usize].owner, self.lab_action_tax(slot, LAB_NO_QUEST))
    }

    fn can_challenge(&self, slot: u8) -> bool {
        if !self.occupied[slot as usize] || !self.is_character(slot) {
            return false;
        }
        if self.slots[slot as usize].exerted != 0
            || self.slots[slot as usize].cant_challenge != 0
            || self.lab_forbids(slot, LAB_NO_CHALLENGE)
            || self.ref_blocks(slot, RESTRICT_CHALLENGE)
        {
            return false;
        }
        let flags = self.flags(slot);
        if flags & KW_ADVENTUROUS != 0 {
            return false;
        }
        if self.static_any_on(slot, |fx| matches!(fx, StaticFx::CantChallenge)) {
            return false;
        }
        if self.slots[slot as usize].drying != 0 && flags & KW_RUSH == 0 {
            return false;
        }
        if self.lab_one_challenger_blocks(slot) {
            return false;
        }
        // "Can't challenge unless you pay N" (rule 4.6.4.3), as for quests above.
        self.can_pay(self.slots[slot as usize].owner, self.lab_action_tax(slot, LAB_NO_CHALLENGE))
    }

    fn can_exert_for_cost(&self, slot: u8) -> bool {
        if !self.occupied[slot as usize] || self.slots[slot as usize].exerted != 0 {
            return false;
        }
        // Drying blocks characters only. Items and locations can exert the turn they enter.
        self.is_item(slot) || self.is_location(slot) || self.slots[slot as usize].drying == 0
    }

    /// Python `_singers`: a ready, dry character that may exert to sing (with Sing Together too;
    /// singing alone is checked by the `sing` move).
    fn can_sing(&self, slot: u8) -> bool {
        self.can_exert_for_cost(slot)
            && self.is_character(slot)
            && self.flags(slot) & KW_VOICELESS == 0
            && !self.lab_forbids(slot, LAB_NO_SING)
            && !self.ref_blocks(slot, RESTRICT_SING)
            && !self.static_any_on(slot, |fx| matches!(fx, StaticFx::Voiceless))
    }

    fn opp_locks_quests(&self, player: u8) -> bool {
        let opp = 1 - player;
        self.controlled_slots(opp).any(|s| {
            self.slots[s].exerted != 0
                && self.static_any_on(s as u8, |fx| matches!(fx, StaticFx::OppCantQuestWhileExerted))
        })
    }

    fn do_ink(&mut self, hand: u8) {
        let p = self.active;
        if self.inked[p as usize] >= self.ink_limit(p) {
            return;
        }
        // 4.2.1.1-4.2.1.3: the player chooses and reveals the card, then puts that revealed card
        // into their inkwell, so both players know it is there.
        let Some(card) = self.take_hand(p, hand, Out::PUBLIC) else { return };
        if !self.db.cards[card as usize].inkable && !self.lab_hand_inkable(p) {
            self.push_hand(p, card, Kn::BOTH);
            return;
        }
        self.push_ink(p, card, false, Kn::BOTH);
        self.inked[p as usize] = self.inked[p as usize].saturating_add(1);
        self.note(EV_INKWELL, p, EMPTY);
    }

    /// ink_rules.py `perform_ink` from the discard: the card enters the inkwell (`_put_inkwell`
    /// announces it leaving the discard, then entering the inkwell) and is the turn's ink.
    fn do_ink_discard(&mut self, index: u8) {
        let p = self.active;
        if self.inked[p as usize] >= self.ink_limit(p) || !self.lab_ink_from_discard(p) {
            return;
        }
        let Some(card) = self.zone_card(p, 1, index) else { return };
        if !self.db.cards[card as usize].inkable {
            return;
        }
        self.disc_remove(p, index as usize);
        // From the discard, a public zone.
        self.push_ink(p, card, false, Kn::BOTH);
        self.inked[p as usize] = self.inked[p as usize].saturating_add(1);
        let saved = self.trail.ev_card;
        self.trail.ev_card = card;
        self.note(EV_DISCARD_LEFT, p, EMPTY);
        self.trail.ev_card = saved;
        self.note(EV_INKWELL, p, EMPTY);
    }

    fn do_play(&mut self, hand: u8, how: How, free: bool) {
        self.trail.drops_spent = 0;
        self.do_play_inner(hand, how, free);
        self.trail.drops_spent = 0;
        self.trail.paid = 255;
    }

    fn do_play_inner(&mut self, hand: u8, how: How, free: bool) {
        let p = self.active;
        let Some(card_idx) = self.players[p as usize].hand.get(hand as usize).copied() else {
            return;
        };
        if card_idx as usize >= self.db.cards.len() {
            return;
        }
        let (ctype, printed) = {
            let c = &self.db.cards[card_idx as usize];
            (c.ctype, c.cost)
        };
        // The Shift cost paid "instead of their ink cost" (8.10.1), a gained one included
        // (`shift_of`).
        let shift_cost = self.shift_of(p, card_idx).1;
        // shift_rules.py `perform_variant_shift`: the drops a variant Shift removes go with its
        // cost; a free play pays neither.
        let need = if free { 0 } else { self.db.cards[card_idx as usize].kw.shift_drops };
        match how {
            How::Cast { exerted } => {
                let cost = if free {
                    0
                } else {
                    self.quote(p, hand, card_idx, false).unwrap_or_else(|| self.pay_cost(p, card_idx, printed, false))
                };
                if !self.can_pay(p, cost) {
                    return;
                }
                self.pay(p, cost);
                self.trail.paid = cost.min(254);
                // Played: public as it leaves the hand.
                let Some((card, ser)) = self.take_hand_ser(p, hand, Out::PUBLIC) else { return };
                self.consume_reductions(p, card, false);
                if ctype == CType::Action {
                    self.begin_action(p, card, ser, false);
                } else {
                    self.enter_fresh(p, card, exerted);
                }
            }
            How::Shift { onto, exerted } => {
                let cost = if free {
                    0
                } else {
                    self.quote(p, hand, card_idx, true)
                        .unwrap_or_else(|| self.pay_cost(p, card_idx, shift_cost, true).saturating_sub(self.base_shift_discount(onto)))
                };
                if !self.can_pay_with_drops(p, cost, need) || !self.occupied[onto as usize] {
                    return;
                }
                self.pay_with_drops(p, cost, need);
                self.trail.paid = cost.min(254);
                let Some(card) = self.take_hand(p, hand, Out::PUBLIC) else { return };
                self.consume_reductions(p, card, true);
                self.shift_onto(p, card, onto, exerted, false);
            }
            How::Duo { a, b } => {
                // Both bases' `shift_discount` (shift_rules.py `variant_shift_cost`).
                let cost = if free {
                    0
                } else {
                    self.pay_cost(p, card_idx, shift_cost, true)
                        .saturating_sub(self.base_shift_discount(a))
                        .saturating_sub(self.base_shift_discount(b))
                };
                if !self.can_pay_with_drops(p, cost, need) {
                    return;
                }
                self.pay_with_drops(p, cost, need);
                self.trail.paid = cost.min(254);
                let Some(card) = self.take_hand(p, hand, Out::PUBLIC) else { return };
                self.consume_reductions(p, card, true);
                self.duo_onto(p, card, a, b);
            }
            How::Sing { a, b, c } => {
                let mut mask = 0u64;
                for s in [a, b, c] {
                    if s != EMPTY {
                        mask |= 1u64 << s;
                    }
                }
                self.sing_with(hand, mask, b != EMPTY || c != EMPTY);
            }
            How::SingAll => {
                let mask = self
                    .controlled_slots(p)
                    .filter(|s| self.can_sing(*s as u8))
                    .fold(0u64, |m, s| m | 1u64 << s);
                self.sing_with(hand, mask, true);
            }
            How::Together => self.begin_singing(0, hand),
        }
    }

    /// The song in `hand` is sung by the characters in `mask` (engine.py `sing` and
    /// `finish_singing`): the whole group exerts before any of its events, each singer is noted
    /// as exerted and as singing, and the action resolves knowing who sang it.
    fn sing_with(&mut self, hand: u8, mask: u64, together: bool) {
        let p = self.active;
        let Some(card_idx) = self.players[p as usize].hand.get(hand as usize).copied() else {
            return;
        };
        if hand >= self.players[p as usize].hand_len || card_idx as usize >= self.db.cards.len() {
            return;
        }
        let def = &self.db.cards[card_idx as usize];
        if !def.is_song && def.kw.sing_together < 0 {
            return;
        }
        let Some((card, ser)) = self.take_hand_ser(p, hand, Out::PUBLIC) else { return };
        // Singing is an alternate cost (rule 1.5.5.1), and a "next action" payment modifier
        // applies to the next action played even for an alternate cost (4.3.6), so the song uses
        // it up (engine.py `step` consumes `payment_modifiers` for 'sing' and 'finish_singing').
        self.consume_reductions(p, card, false);
        let mut singers: Vec<u8> = (0..MAX_SLOTS as u8).filter(|s| mask & (1u64 << s) != 0 && self.occupied[*s as usize]).collect();
        singers.sort_by_key(|s| self.slots[*s as usize].seq);
        self.trail.paid = 0;
        self.trail.together = together as u8;
        for &s in &singers {
            self.slots[s as usize].exerted = 1;
        }
        for &s in &singers {
            self.note(EV_EXERTED, p, s);
            self.note(EV_SUNG, p, s);
            self.queue_trigger(s, Trigger::OnSing, 0, p);
        }
        self.trail.singers = singers.iter().fold(0u64, |m, s| m | 1u64 << s);
        self.begin_action(p, card, ser, true);
        self.trail.together = 0;
    }

    fn enter_fresh(&mut self, player: u8, card: u16, exerted_choice: bool) {
        // The rules set no limit on the permanents in play; this engine holds MAX_SLOTS. A card that
        // would enter play past it stops the engine: it used to go to the discard instead (D07).
        let Some(slot) = self.free_slot() else {
            panic!(
                "permanent table full: {MAX_SLOTS} cards already in play, so {} can't enter play (MAX_SLOTS)",
                self.db.cards[card as usize].full_name
            );
        };
        let kind = self.db.cards[card as usize].ctype;
        let def = &self.db.cards[card as usize];
        let exerted = def.forced_exerted
            || def.enters_exerted
            || self.force_exert
            || (exerted_choice && def.may_enter_exerted);
        let drying = kind == CType::Character;
        self.place(slot, player, card, exerted, drying);
        self.apply_entry(slot as u8);
        self.queue_trigger(slot as u8, Trigger::OnPlay, 0, player);
        self.note(EV_PLAYED, player, slot as u8);
        self.trail.entry_choice = exerted_choice as u8;
        self.queue_native(slot as u8, TR_PLAYED);
        self.trail.entry_choice = 0;
        match kind {
            CType::Character => self.ping(player, Trigger::OnPlayCharacter),
            CType::Item => self.ping(player, Trigger::OnPlayItem),
            _ => {}
        }
    }

    fn shift_onto(&mut self, player: u8, card: u16, onto: u8, exerted_choice: bool, temporary: bool) {
        // No rule limits the cards under a card (8.10.1, 5.1.1.7): a Shift onto any stack puts the
        // card on top (the pile can't outgrow MAX_UNDER, see there). It used to be paid and the card
        // discarded onto a 16-card stack (D07).
        if !self.occupied[onto as usize] {
            self.push_discard(player, card);
            return;
        }
        let under_card = self.slots[onto as usize].card;
        let under_lim = self.lim_id(onto);
        let was_exerted = self.slots[onto as usize].exerted != 0;
        let was_drying = if self.is_character(onto) {
            self.slots[onto as usize].drying != 0
        } else {
            self.slots[onto as usize].played_this_turn != 0
        };
        // shift_rules.py `cover_shift_bases`: the covered card goes first in the pile (faceup),
        // followed by the pile it had (rules 8.10.1, 5.1.1.9).
        let mut pile = vec![(under_card, false)];
        pile.extend(self.under_entries(onto));
        // Each Temporary card's own delayed return goes with it (8.10.8.5): the covered card's
        // becomes the pile's first, and the pile's move down one place with their cards.
        let marks = (self.slots[onto as usize].temp_under << 1) | (self.slots[onto as usize].temp_shift != 0) as u64;
        self.set_under(onto, &pile);
        // The pile's facedown cards move down one place with it (knowledge.rs; no rule reads it).
        self.know_pile_shift(onto, 1);
        self.slots[onto as usize].temp_under = marks;
        let def = &self.db.cards[card as usize];
        let force = def.forced_exerted || def.enters_exerted || self.force_exert || (exerted_choice && def.may_enter_exerted);
        self.slots[onto as usize].card = card;
        // A new card instance on top: its payment limits are its own (the key names the instance),
        // and so are its uses of limited abilities: it doesn't gain the text of the card under it
        // (8.10.5, 5.1.1.6), whose uses stay that card's (6.1.13.2; `cover_slot_limits`).
        self.slots[onto as usize].pay_used = [0; 2];
        self.slots[onto as usize].drying = if was_drying { 1 } else { 0 };
        self.slots[onto as usize].exerted = if was_exerted || force { 1 } else { 0 };
        self.slots[onto as usize].played_drop = (self.trail.paid != 255 && self.trail.drops_spent > 0) as u8;
        // Only a Temporary Shift play creates a delayed return, for this card (8.10.8.5). Shift and
        // its other variants create none (8.10.1, 8.10.8): a covered Temporary card keeps its own.
        self.slots[onto as usize].temp_shift =
            (temporary || matches!(def.kw.shift, ShiftKind::Temporary | ShiftKind::TemporaryClass)) as u8;
        self.cover_slot_limits(onto);
        self.recount_statics();
        self.apply_entry(onto);
        self.queue_trigger(onto, Trigger::OnPlay, 0, player);
        self.trail.shifted = 1;
        self.trail.covered = under_card;
        self.trail.covered_lim = [under_lim, 0];
        self.note(EV_PLAYED, player, onto);
        self.trail.covered = u16::MAX;
        self.trail.covered_lim = [0; 2];
        self.trail.entry_choice = exerted_choice as u8;
        self.queue_native(onto, TR_PLAYED);
        self.trail.entry_choice = 0;
        self.trail.shifted = 0;
    }

    fn duo_onto(&mut self, player: u8, card: u16, a: u8, b: u8) {
        if !self.occupied[a as usize] || !self.occupied[b as usize] {
            self.push_discard(player, card);
            return;
        }
        // Where the two bases are before the stack is made: the shifted character enters play at
        // one of these positions, its player's choice when they differ (`Pending::DuoAt`).
        let mut at = [self.slots[a as usize].at, self.slots[b as usize].at];
        let drying = self.slots[a as usize].drying != 0 || self.slots[b as usize].drying != 0;
        // Onto a ready and an exerted character it is exerted (8.10.4.2); a permission whose
        // cards "enter play exerted" exerts it over two ready ones (8.10.3; `play_from_zone`).
        let exerted = self.slots[a as usize].exerted != 0 || self.slots[b as usize].exerted != 0 || self.force_exert;
        let covered = (self.slots[a as usize].card, self.slots[b as usize].card);
        let covered_lim = [self.lim_id(a), self.lim_id(b)];
        // Both piles and both covered cards go under the Duo Shift card (8.10.8.3) whatever their
        // size: they are all its player's own cards, so they fit (MAX_UNDER). A Duo Shift onto piles
        // totalling more than 16 used to be paid and the card discarded (D07).
        // Rule 8.10.6: "A shifted character retains whatever damage is on the character or
        // characters it's put on top of" (shift_rules.py `cover_shift_bases`: the sum).
        let damage = if a != b {
            self.slots[a as usize].damage.saturating_add(self.slots[b as usize].damage)
        } else {
            self.slots[a as usize].damage
        };
        self.absorb_stack(a, b);
        self.slots[a as usize].damage = damage;
        self.slots[a as usize].card = card;
        self.slots[a as usize].drying = if drying { 1 } else { 0 };
        self.slots[a as usize].exerted = if exerted { 1 } else { 0 };
        self.slots[a as usize].played_drop = (self.trail.paid != 255 && self.trail.drops_spent > 0) as u8;
        // A new card on top: its own payment limits and its own Boost, neither used yet. "Once
        // during your turn" (Boost, 8.4.1) checks whether that ability has resolved (6.1.13.2),
        // and the shifted character "doesn't gain the text" of the characters under it (8.10.5),
        // so the first base's uses aren't its own (as `shift_onto` resets `pay_used`; Python's
        // `cover_shift_bases`: `anchor.boosted=False`, payment keys per card instance). They
        // were kept from the first base (D20; no Core Duo or Combo card has Boost or a limited
        // payment modifier, so only a later card's would read them).
        self.slots[a as usize].pay_used = [0; 2];
        self.slots[a as usize].boosted = 0;
        self.recount_statics();
        let covered = [covered.0, covered.1];
        // The official Takara Tomy Q&A (1.1.4): onto bases at different positions, its player
        // chooses which of the two it enters at, before its entry and its "played" observers. No
        // location is listed first, then the locations by slot (shift_rules.py
        // `shift_location_options`). Until the answer the stack is at no location: it enters play
        // by being put on top of its bases (4.3.3.1), at the chosen position, and isn't at either
        // one before that. What runs before the answer must not see it at a position it may not
        // take: a play instruction settles keywords after its play op (run_lab; Metamorphosis),
        // and a "while here" keyword of the first base's location (The Beanstalk - Onward and
        // Upward, THE DISTANT REACHES) used to make a timed one carried from the second base cease
        // to exist there (8.1.2), for good, even when the stack then entered at the other position.
        // No location is neutral: no card gives a keyword only to a character that isn't at a
        // location, or keeps one at a location from gaining it, so whatever a settle drops here it
        // would drop at either position too.
        if at[0] != at[1] {
            at.sort_unstable_by_key(|&p| (p != EMPTY, p));
            self.slots[a as usize].at = EMPTY;
            self.pending = Pending::DuoAt { player, slot: a, seq: self.slots[a as usize].seq, at, covered, lim: covered_lim, paid: self.trail.paid };
            return;
        }
        self.duo_enter(player, a, covered, covered_lim);
    }

    /// The Duo or Combo Shift stacked in `a` by `duo_onto`, at its position, enters play (rules
    /// 8.10.8.3-8.10.8.4). shift_rules.py `perform_variant_shift`: entry rules, "when you play"
    /// abilities, and the "played" event (shifted), which both covered cards observe
    /// (`cover_shift_bases`): `covered` and their limit names `covered_lim`.
    fn duo_enter(&mut self, player: u8, a: u8, covered: [u16; 2], covered_lim: [u16; 2]) {
        self.apply_entry(a);
        self.queue_trigger(a, Trigger::OnPlay, 0, player);
        self.trail.shifted = 1;
        self.trail.covered = covered[0];
        self.trail.covered2 = covered[1];
        self.trail.covered_lim = covered_lim;
        self.note(EV_PLAYED, player, a);
        self.trail.covered = u16::MAX;
        self.trail.covered2 = u16::MAX;
        self.trail.covered_lim = [0; 2];
        self.queue_native(a, TR_PLAYED);
        self.trail.shifted = 0;
    }

    /// `Pending::DuoAt`'s answer `Choose(p)`: the stack enters play at position `p`, one of its
    /// bases' original positions (a location's slot, or EMPTY for none). It is put there, not
    /// moved: the Q&A's "this is not treated as a character moving to another location", so no
    /// "moved" event and no move cost (`do_move` makes both). Any other answer changes nothing.
    /// The entry is made as the play made it: by the player who played the card (`pr_execute`
    /// plays as the instruction's player), with the ink paid for it, which "whenever you pay N or
    /// less to play" listeners read (`Trail::paid`).
    fn choose_duo_at(&mut self, p: u16) {
        let Pending::DuoAt { player, slot, seq, at, covered, lim, paid } = self.pending else { return };
        let Ok(pos) = u8::try_from(p) else { return };
        if !at.contains(&pos) {
            return;
        }
        self.pending = Pending::None;
        // Never reached: what runs between `duo_onto` and this answer removes no character from
        // play. From the hand, nothing runs (`advance_inner` stops on a pending decision). In a
        // play instruction, the rest of the instruction's op runs first (lab_play_rule's steps
        // after the play, which no instruction that can shift onto two bases uses) and then
        // run_lab's settle_keywords, which only ends keyword grants; then `run_lab` stops on the
        // decision. A stack no longer in play has no position to take and nothing to enter play;
        // the decision ends rather than refusing every answer, which would leave a driver
        // answering forever.
        // The stack is the card that entered that place for this play (`seq`): a card put into the
        // same place after it left is another card (7.1.6), which neither takes the position nor
        // enters play here; checking only that the place was occupied gave it both (D20).
        if !self.occupied[slot as usize] || self.slots[slot as usize].seq != seq {
            return;
        }
        self.slots[slot as usize].at = pos;
        let saved = (self.active, self.trail.paid);
        self.active = player;
        self.trail.paid = paid;
        self.duo_enter(player, slot, covered, lim);
        self.active = saved.0;
        self.trail.paid = saved.1;
    }

    /// shift_rules.py `cover_shift_bases` for a Duo or Combo Shift onto `dest` and `src`: the new
    /// pile under `dest` is each covered card (faceup) followed by its own pile, `dest`'s first
    /// (rule 8.10.8.3: "Stack the two cards under the Duo Shift card"). `src` is emptied. The
    /// caller puts the shifting card on top of `dest`.
    fn absorb_stack(&mut self, dest: u8, src: u8) {
        let mut pile = vec![(self.slots[dest as usize].card, false)];
        pile.extend(self.under_entries(dest));
        // The facts on `dest`'s facedown cards move down one place with its pile, and `src`'s go with
        // its pile below (knowledge.rs; no rule reads them).
        self.know_pile_shift(dest, 1);
        // Each Temporary card's own delayed return goes with it into the new pile, at its card's
        // place (8.10.8.5; a covered Temporary card still returns, 1.1.4).
        let mut marks = (self.slots[dest as usize].temp_under << 1) | (self.slots[dest as usize].temp_shift != 0) as u64;
        if dest != src && self.occupied[src as usize] {
            let at = pile.len() as u32;
            marks |= ((self.slots[src as usize].temp_shift != 0) as u64) << at;
            marks |= self.slots[src as usize].temp_under << (at + 1);
            pile.push((self.slots[src as usize].card, false));
            pile.extend(self.under_entries(src));
            // Rules 8.10.5 and 8.10.8: the abilities the absorbed character gained stay with the
            // stack (while `src` is still in play, so its grants are still its own).
            self.move_grants(src, dest);
            // shift_rules.py `cover_shift_bases` remembers every covered card (`_remember_departure`).
            self.note_departed(src);
            // Rule 8.10.5: the other effects that apply to it go with the stack too (once its
            // last-known state is noted).
            self.absorb_effects(dest, src);
            // Its pile went under `dest`, after `dest`'s whole pile, so none of its cards is one of
            // `dest`'s covered cards (`lim_cov`: those are the pile's first cards, the ones a
            // Temporary return can uncover, `uncover_slot_limits`). The second base keeps its
            // name, and its uses, for its abilities still waiting to resolve and its "played"
            // listeners (`duo_onto`, `BagItem::src_lim`). An ability waiting for one of its cards
            // ("them") or with one of them as its source ("this character") follows it to `dest`,
            // as for the first base, and that card is kept by name at its place in the merged pile
            // (`absorb_slot_limits`, `Trail::lim_abs`; D23 (a) and unit second_base_follow,
            // interim reading (a) of B26).
            self.absorb_slot_limits(dest, src, at as usize - 1);
            self.pile_limits_leave_all(src);
            self.know_pile_move(src, dest, at as usize + 1);
            self.vacate(src);
        }
        let owner = self.slots[dest as usize].owner;
        // Every card fits: `push_under` stops the engine rather than drop one (MAX_UNDER, D07), so
        // `set_under` returns no card to spill.
        for c in self.set_under(dest, &pile) {
            self.push_discard(owner, c);
        }
        let len = self.slots[dest as usize].under_len as u32;
        self.slots[dest as usize].temp_under = if len >= 64 { marks } else { marks & ((1u64 << len) - 1) };
        // The caller puts the Duo or Combo Shift card on top: a Shift that creates no delayed
        // return (8.10.8.3, 8.10.8.4).
        self.slots[dest as usize].temp_shift = 0;
        // That card is a new card: none of its limited abilities has resolved (6.1.13.2, 8.10.5),
        // whatever either base used. `dest`'s first base is the pile's first covered card and
        // keeps its name and uses (`cover_slot_limits`); the second base keeps its own name.
        self.cover_slot_limits(dest);
    }

    /// Rule 8.10.5: a shifted character "does keep any effects that apply to that character when
    /// the shifted character enters play", for a Duo or Combo Shift each of the two (8.10.8.3,
    /// 8.10.8.4). shift_rules.py `cover_shift_bases` sums the bases' modifiers, merges their
    /// grants and restrictions, and points the second base's timed rows at the first
    /// (`uid_aliases`, read through `resolve_uid`). So `src`'s modifiers, timed keywords and
    /// numbers, classifications, restrictions, permissions, end-of-turn banish and damage barrier
    /// move to `dest`, and its auras and referee rows now name `dest`. Its damage is summed by
    /// `duo_onto` (rule 8.10.6); the abilities it gained by `move_grants`. They used to stay on
    /// the emptied slot, lost. So did this turn's singing bonus and the floating abilities tied to
    /// it (D02 parts 2 and 3). The referee's restrictions on it that no timed row owns
    /// (`Perm::ref_lock`, a loaded position's `restricted`) stay behind. Every timed effect's
    /// restriction is its referee row (`clear_ref_lock`), and those move with the rows below; what
    /// is left comes from card text and static abilities. The shifted character "doesn't gain the
    /// text of the character it's put on top of" (8.10.5; Boo - In Disguise's YOU'RE SAFE NOW), and
    /// another card's static ability applies to it only if it qualifies, as the engine's own
    /// statics decide (a location's, when it enters at the other base's position).
    fn absorb_effects(&mut self, dest: u8, src: u8) {
        let s = self.slots[src as usize];
        let dest_seq = self.slots[dest as usize].seq;
        let d = &mut self.slots[dest as usize];
        d.str_mod = d.str_mod.saturating_add(s.str_mod);
        d.wp_mod = d.wp_mod.saturating_add(s.wp_mod);
        d.lore_mod = d.lore_mod.saturating_add(s.lore_mod);
        for i in 0..2 {
            d.str_long[i] = d.str_long[i].saturating_add(s.str_long[i]);
            d.wp_long[i] = d.wp_long[i].saturating_add(s.wp_long[i]);
            d.lore_long[i] = d.lore_long[i].saturating_add(s.lore_long[i]);
            d.resist_long[i] = d.resist_long[i].saturating_add(s.resist_long[i]);
            d.challenger_long[i] = d.challenger_long[i].saturating_add(s.challenger_long[i]);
            d.grant_long[i] |= s.grant_long[i];
            for &c in s.class_long[i].iter().filter(|c| **c != 0) {
                if !d.class_long[i].contains(&c) {
                    if let Some(free) = d.class_long[i].iter_mut().find(|x| **x == 0) {
                        *free = c;
                    }
                }
            }
        }
        for &c in s.class_turn.iter().filter(|c| **c != 0) {
            if !d.class_turn.contains(&c) {
                if let Some(free) = d.class_turn.iter_mut().find(|x| **x == 0) {
                    *free = c;
                }
            }
        }
        d.grant_turn |= s.grant_turn;
        d.grant_next |= s.grant_next;
        // engine.py `keywords`: Challenger and Resist add up; Singer is the larger.
        d.challenger_turn = d.challenger_turn.saturating_add(s.challenger_turn);
        d.challenger_next = d.challenger_next.saturating_add(s.challenger_next);
        d.resist_turn = d.resist_turn.saturating_add(s.resist_turn);
        d.singer_turn = d.singer_turn.max(s.singer_turn);
        // Ancestral Guitar, FROM THE HEART: "Chosen character gains Singer and counts as having +2
        // cost to sing songs this turn." Kept like any effect on the base (8.10.5), and each such
        // effect counts (8.11.3; static_rules.py sums the `singing_bonus` rows `uid_aliases` point
        // at the stack). It used to stay on the emptied slot, lost.
        d.sing_bonus_turn = d.sing_bonus_turn.saturating_add(s.sing_bonus_turn);
        d.cant_quest |= s.cant_quest;
        d.cant_quest_next |= s.cant_quest_next;
        d.cant_ready |= s.cant_ready;
        d.cant_challenge |= s.cant_challenge;
        d.may_challenge_ready |= s.may_challenge_ready;
        if d.end_banish == 0 {
            d.end_banish = s.end_banish;
        }
        // A damage barrier is kept to the clock it ends at, the later one (as `prevent.max`).
        d.prevent = d.prevent.max(s.prevent);
        for a in self.trail.timed.iter_mut() {
            if a.slot == src {
                a.slot = dest;
            }
        }
        for r in self.ref_fx[..self.ref_n as usize].iter_mut() {
            if r.on != 0 && r.slot == src {
                r.slot = dest;
            }
        }
        // A floating triggered ability tied to the base (6.2.7.1; "they", "that character":
        // Medallion Weights' "Whenever they challenge another character this turn, you may draw a
        // card", Next Stop, Olympus' "The next time they challenge a character this turn, gain 1
        // lore") is an effect on that character, which the shifted character keeps (8.10.5): it is
        // now tied to the stack (Python resolves its `fixed_uid` through `uid_aliases`). Tied to
        // the emptied slot, it ended there (`float_live`).
        for f in self.trail.floats.iter_mut() {
            if f.bound == src && f.bound_seq == s.seq {
                f.bound = dest;
                f.bound_seq = dest_seq;
            }
        }
    }

    /// Put `card` last in the pile under `slot` (Python `b.under.append(...)`): facedown for
    /// Boost and put-under cards (8.4.1), faceup otherwise. Always true: no rule limits a pile, and
    /// a pile holds at most its player's other cards (`MAX_UNDER`), so a full pile can't happen in a
    /// legal game; one that did would stop the engine here rather than drop or refuse the card (D07).
    /// A facedown card is remembered there by the viewers in `kn`, who knew it as it went under
    /// (knowledge.rs, `know_under_in`); a faceup one is public.
    pub(crate) fn push_under(&mut self, slot: u8, card: u16, facedown: bool, kn: Kn) -> bool {
        let ok = self.pile_push(slot, card, facedown);
        if ok && facedown {
            let i = self.slots[slot as usize].under_len as usize - 1;
            self.know_under_in(slot, i, card, kn);
        }
        ok
    }

    /// `push_under` of the pile alone (`set_under` lays out a pile whose cards are already there).
    fn pile_push(&mut self, slot: u8, card: u16, facedown: bool) -> bool {
        let p = &mut self.slots[slot as usize];
        let n = p.under_len as usize;
        assert!(
            n < MAX_UNDER,
            "pile table full: {n} cards already under slot {slot}, more than one player's {MAX_ZONE}-card deck holds (MAX_UNDER)"
        );
        p.under[n] = card;
        if facedown {
            p.under_down |= 1u64 << n;
        } else {
            p.under_down &= !(1u64 << n);
        }
        p.under_len += 1;
        true
    }

    /// The pile under `slot` in order, as (card, facedown).
    pub(crate) fn under_entries(&self, slot: u8) -> Vec<(u16, bool)> {
        let p = &self.slots[slot as usize];
        (0..p.under_len as usize).map(|i| (p.under[i], p.under_down & (1u64 << i) != 0)).collect()
    }

    /// Make `entries` the pile under `slot`; returns the cards that didn't fit. The cards are already
    /// in the pile or move between piles: the caller keeps the facts on them in place
    /// (`know_pile_shift`, `know_pile_move`, `know_pile_take`).
    pub(crate) fn set_under(&mut self, slot: u8, entries: &[(u16, bool)]) -> Vec<u16> {
        self.slots[slot as usize].under_len = 0;
        self.slots[slot as usize].under_down = 0;
        let mut spill = Vec::new();
        for &(card, down) in entries {
            if !self.pile_push(slot, card, down) {
                spill.push(card);
            }
        }
        spill
    }

    /// Take the `i`-th card out of the pile under `slot`. The cards after it keep their Temporary
    /// Shift marks (`Perm::temp_under`); the taken card's mark leaves with it: its delayed return
    /// finds it no more (8.10.8.5, 7.1.6).
    /// A card a Shift covered is no longer one of the place's covered cards
    /// (`pile_card_limits_leave`); its uses of limited abilities stay its own (7.1.6).
    /// `out`: how a facedown card is seen as it leaves (knowledge.rs, `know_under_out`); the third
    /// value says who knows which card it is (a faceup card is public).
    pub(crate) fn remove_under(&mut self, slot: u8, i: usize, out: Out) -> Option<(u16, bool, Kn)> {
        let p = &self.slots[slot as usize];
        if i >= p.under_len as usize {
            return None;
        }
        let kn = if p.under_down & (1u64 << i) != 0 { self.know_under_out(slot, i, out) } else { Kn::BOTH };
        let (card, down) = self.lift_under(slot, i)?;
        self.pile_card_limits_leave(slot, i);
        Some((card, down, kn))
    }

    /// `remove_under` of the pile alone: the cards and their Temporary Shift marks, and the facts on
    /// the cards after it (knowledge.rs).
    fn lift_under(&mut self, slot: u8, i: usize) -> Option<(u16, bool)> {
        let mut pile = self.under_entries(slot);
        if i >= pile.len() {
            return None;
        }
        let taken = pile.remove(i);
        let marks = self.slots[slot as usize].temp_under;
        self.set_under(slot, &pile);
        self.slots[slot as usize].temp_under = (marks & ((1u64 << i) - 1)) | ((marks >> (i + 1)) << i);
        self.know_pile_take(slot, i);
        Some(taken)
    }

    /// Empty the pile under `slot`; its cards, in order (their Temporary Shift marks end with it,
    /// and none of its cards is a covered card any more, `pile_limits_leave_all`). The caller said
    /// who saw each facedown card go (`know_under_out`); otherwise they are forgotten
    /// (`know_pile_clear`).
    pub(crate) fn take_all_under(&mut self, slot: u8) -> Vec<u16> {
        self.know_pile_clear(slot);
        let cards = self.under_entries(slot).into_iter().map(|(c, _)| c).collect();
        self.slots[slot as usize].under_len = 0;
        self.slots[slot as usize].under_down = 0;
        self.slots[slot as usize].temp_under = 0;
        self.pile_limits_leave_all(slot);
        cards
    }

    /// `sung`: played by singing it (Python `sang_this_song`, true only for the play kinds `sing`
    /// and `finish_singing`); paid and free plays are not, and have no `song_singers`. `ser`: the
    /// discard serial the card had when it left a discard pile for the hand it is played from
    /// (`Player::hand_ser`), 0 for none: the same physical card's earlier trips to the discard
    /// this turn aren't "other" cards for its effect (rule 6.1.6; `Limbo::ser`).
    fn begin_action(&mut self, player: u8, card: u16, ser: u16, sung: bool) {
        self.trail.sang = sung as u8;
        if !sung {
            self.trail.singers = 0;
        }
        let song = self.db.cards[card as usize].is_song;
        // Rules 4.3.3.2 and 6.7.1.2: the action enters the Play zone, and leaves it for the discard
        // once its effect has resolved. One played while another effect resolves (an action's or an
        // ability's) waits in the Play zone behind it (6.7.8, 6.7.8.1; engine.py `action_queue`); the
        // earlier action stays in play until its own effect is done.
        // The queue holds LIMBO_N actions (D07). It grows only while effects play actions (6.7.8,
        // 6.7.8.1: an action played while an effect resolves waits behind it, and leaves once its
        // own effect is done). While each effect plays at most one action, as every Core effect
        // does (Prophetic Vision), it never holds more than 2. Effects that play several actions
        // could need more; the engine stops here, naming the limit, rather than lose an action.
        assert!(
            (self.limbo_n as usize) < LIMBO_N,
            "action queue full: {} actions already wait in the Play zone, the most this engine holds (LIMBO_N = {LIMBO_N}; \
             Core needs 2, D07)",
            self.limbo_n
        );
        // engine.py: the action's context `played_with_drop`, as `Perm::played_drop` is for a card
        // that stays in play (`place`).
        let drop = self.trail.paid != 255 && self.trail.drops_spent > 0;
        // The serial the card keeps if it goes to the discard (`play_ser`), announced with its play
        // so that the abilities the play triggers refer to this one card (Jukebox, ON REPEAT: "if it
        // has the same name as another card in your discard", rule 6.1.6).
        let play_ser = self.new_serial();
        self.limbo[self.limbo_n as usize] =
            Limbo { owner: player, card, bottom: false, next: 0, sang: self.trail.sang, singers: self.trail.singers, drop, ser };
        self.play_ser[self.limbo_n as usize] = play_ser;
        self.limbo_n += 1;
        let saved_ser = self.trail.ev_ser;
        self.trail.ev_card = card;
        self.trail.ev_ser = play_ser;
        self.note(EV_PLAYED, player, EMPTY);
        self.trail.ev_card = u16::MAX;
        self.trail.ev_ser = saved_ser;
        let def = &self.db.cards[card as usize];
        if let Some(ab) = (0..def.ability_len).find(|i| def.abilities[*i as usize].trigger == Trigger::Spell && def.abilities[*i as usize].len > 0)
        {
            let ab = def.abilities[ab as usize];
            // Only a card our catalog doesn't run has a native effect (`lab_ix` u16::MAX; every
            // Core card has a lab program, which keeps only native Support), and it starts here
            // at once. Played while another effect resolves, it would replace that effect's
            // frame: the rest of the resolving effect would be lost and this one's first step
            // skipped (it drew nothing, D19). The paths that play an action then: an
            // instruction's play (`pr_execute`, as Lady Tremaine - Sinister Socialite's
            // EXPEDIENT SCHEMES from the discard), a revealed card played for free (`rv_play`),
            // and a Sing Together song whose singers are chosen while the instruction's frame
            // waits (`choose_singers` -> `pr_execute`). FOOLS! plays only characters, which never
            // come here. The rules have it wait in the Play zone behind the resolving effect
            // (6.7.8, 6.7.8.1), which `start_limbo` does for lab effects only, so the engine
            // stops here.
            assert!(
                !self.frame.active,
                "begin_action: {} has no lab program (outside the Core catalog) and was played while another effect resolves; \
                 its native effect can't wait in the Play zone (6.7.8), so it would replace the resolving effect (D19)",
                def.full_name
            );
            self.start_frame(player, EMPTY, ab.ip, ab.ip + ab.len, true);
        }
        if song {
            self.ping(player, Trigger::OnPlaySong);
            self.note(EV_SUNG, player, EMPTY);
        }
        // The effect itself doesn't enter the bag (5.4.1.2, 7.7.2): `start_limbo` resolves it.
    }

    fn do_quest(&mut self, slot: u8) {
        if !self.can_quest(slot) {
            return;
        }
        let owner = self.slots[slot as usize].owner;
        // Rule 4.5.1.2: costs to quest are paid before the character exerts (engine.py quest:
        // spend_turn_action_tax, then _exert).
        let tax = self.lab_action_tax(slot, LAB_NO_QUEST);
        if tax > 0 {
            self.pay(owner, tax);
        }
        self.slots[slot as usize].exerted = 1;
        let lore = self.lore_of(slot).max(0) as i16;
        self.gain_lore(owner, lore);
        self.note(EV_EXERTED, owner, slot);
        self.note(EV_QUESTED, owner, slot);
        self.queue_trigger(slot, Trigger::OnQuest, 0, owner);
        // Support granted by card text or an effect (Nick Wilde - Providing Backup) works like
        // printed Support (Python counts every Support the character has).
        if self.flags(slot) & KW_SUPPORT != 0 && !self.has_native_support(slot) {
            self.push_bag(BagItem {
                slot,
                ability: 182,
                controller: owner,
                ctx_card: 0,
                ctx_player: 0,
                ev_card: u16::MAX,
                ev_ser: 0,
                ev_player: EMPTY,
                amount: 0,
                src_seq: u16::MAX,
                src_lim: 0,
                src_card: u16::MAX,
                ev_under: 0,
                own_exit: false,
                ev: EvFacts::NONE,
            });
        }
        self.ping(owner, Trigger::OnAllyQuest);
    }

    fn do_challenge(&mut self, attacker: u8, defender: u8) {
        if !self.can_challenge(attacker) || !self.occupied[defender as usize] {
            return;
        }
        // Rule 4.6.4.3: costs to challenge are paid before the challenger exerts (engine.py
        // challenge: spend_turn_action_tax first).
        let tax = self.lab_action_tax(attacker, LAB_NO_CHALLENGE);
        if tax > 0 {
            self.pay(self.slots[attacker as usize].owner, tax);
        }
        self.expire_referee(UNTIL_CHALLENGE);
        // Rules 4.6.4.4-4.6.4.5: the challenger exerts, then the challenge occurs and "while
        // challenging" effects (Challenger, 8.5.1) start to apply (engine.py `challenge`: `_exert`
        // before `s.challenge` is set).
        let owner_a = self.slots[attacker as usize].owner;
        self.slots[attacker as usize].exerted = 1;
        self.note(EV_EXERTED, owner_a, attacker);
        self.challenge = Some(Challenge {
            attacker,
            defender,
            stage: 0,
            hit: 0,
            seq: [self.slots[defender as usize].seq, self.slots[attacker as usize].seq],
        });
        self.note(EV_CHALLENGES, owner_a, attacker);
        self.queue_trigger(attacker, Trigger::OnChallenge, 0, owner_a);
        if self.occupied[defender as usize] {
            let owner_d = self.slots[defender as usize].owner;
            self.note(EV_CHALLENGED, owner_d, defender);
            self.queue_trigger(defender, Trigger::OnChallenged, 0, owner_d);
        }
    }

    fn challenge_damage(&mut self) {
        let Some(ch) = self.challenge else { return };
        if !self.in_the_challenge(ch.attacker) || !self.in_the_challenge(ch.defender) {
            // Rule 4.6.9: a character removed from the challenge ends it; its "while challenging"
            // and "this challenge" effects end too (engine.py: `s.challenge=None`,
            // `expire_timed(s,'challenge')`).
            self.finish_challenge();
            return;
        }
        // Rules 4.6.6.1 and 1.9.4: each character's base damage (`challenge_base`), less the
        // other's Resist (8.8.1).
        let atk = self.challenge_base(ch.attacker);
        let def = if self.is_location(ch.defender) {
            0
        } else {
            self.challenge_base(ch.defender)
        };
        // engine.py `_challenge_damage`: the damage each is dealt before modifiers (`dealt_amount`:
        // whether it is dealt at all, which a "would be dealt damage" replacement reads), and the
        // total after them (1.9.4.2-1.9.4.3), what it would take.
        let mut dealt_def = atk.max(0) as u8;
        let mut dealt_atk = def.max(0) as u8;
        let mut to_def = (atk - self.resist_of(ch.defender)).max(0) as u8;
        let mut to_atk = (def - self.resist_of(ch.attacker)).max(0) as u8;
        // A character that can't be dealt damage is dealt none (Hercules - Mighty Leader
        // challenging: "… unless he's being challenged"). So is one that "takes no damage from
        // challenges" (Mulan - Standing Her Ground, Beast - Snowfield Troublemaker, Rafiki -
        // Mystical Fighter): rule 4.6.9 example C, Rafiki "won't be dealt any damage". Nothing is
        // dealt, so no "damage_dealt" is announced and no "would be dealt damage" replacement
        // applies (6.5.3).
        if self.lab_forbids(ch.defender, LAB_NO_DAMAGE) || self.no_challenge_damage(ch.defender) {
            to_def = 0;
            dealt_def = 0;
        }
        if self.lab_forbids(ch.attacker, LAB_NO_DAMAGE) || self.no_challenge_damage(ch.attacker) {
            to_atk = 0;
            dealt_atk = 0;
        }
        // damage_rules.py `start_damage_batch`: the replacements (`replace_damage`) are applied to
        // the active player's character first, then both counters are placed together.
        let mut order = [(ch.defender, to_def, dealt_def), (ch.attacker, to_atk, dealt_atk)];
        if self.slots[ch.attacker as usize].owner == self.active {
            order.swap(0, 1);
        }
        let mut taken = [0u8; 2];
        // No damage event happened for the row: a replacement effect took its place (the damage
        // barrier, Lilo - Bundled Up's; 6.5.4), or the card is dealt none at all (Pushing
        // Boundaries). Then it isn't dealt either (damage_rules.py `_continue_damage_batch`,
        // `replaced`).
        let mut replaced = [false; 2];
        for (k, (slot, amount, dealt)) in order.into_iter().enumerate() {
            // Locations deal no damage (4.6.8.3): the challenger is dealt nothing then.
            let counts = slot == ch.defender || !self.is_location(ch.defender);
            if !counts {
                continue;
            }
            match self.replace_damage(slot, amount, dealt) {
                Some(t) => taken[k] = t,
                None => replaced[k] = true,
            }
        }
        for (k, (slot, _, _)) in order.into_iter().enumerate() {
            if taken[k] > 0 {
                self.slots[slot as usize].damage = self.slots[slot as usize].damage.saturating_add(taken[k]);
            }
        }
        // damage_rules.py `_continue_damage_batch`: both counters are placed, then each row is
        // announced, the defender's first: "damage_dealt" when damage was dealt (none when a
        // replacement replaced it, rule 6.5.4, or when the character is dealt none), then "damage"
        // when the card took some. A combatant whose damage Resist reduces to 0 still deals damage
        // (rule 1.9.5), so the test is the base damage (1.9.4.1, its ¤); the amount it dealt is the
        // total after the damage modifiers (1.9.4.2-1.9.4.3, 4.6.6.1-4.6.6.2: the counters placed
        // equal the damage dealt; 8.8.1: Resist "modifies the amount of damage dealt"), before any
        // replacement: Mulan - Elite Archer's "the same amount of damage". engine.py
        // `_challenge_damage` gives each row the other combatant as `by_uid`, origin "challenge"
        // and source type Character (Wasabi - Called into Battle, Mulan listen to it).
        let row = |slot: u8| order.iter().position(|(s, _, _)| *s == slot).unwrap_or(0);
        let rows = [(ch.defender, ch.attacker, dealt_def, to_def), (ch.attacker, ch.defender, dealt_atk, to_atk)];
        for (slot, by, dealt, total) in rows {
            let k = row(slot);
            if dealt > 0 && !replaced[k] {
                self.note_challenge_dealt(slot, by, total);
            }
            if taken[k] > 0 {
                self.note_damaged(slot);
            }
        }
        if let Some(c) = self.challenge.as_mut() {
            c.stage = 1;
            // damage_rules.py `_continue_damage_batch`: only a card that took challenge damage
            // (more than 0) is banished by the other character (rule 1.8.1.4).
            c.hit = (taken[row(ch.defender)] > 0) as u8 | ((taken[row(ch.attacker)] > 0) as u8) << 1;
        }
    }

    /// Rule 1.9.4.1: the base damage a character deals in a challenge is its ¤ in the challenge,
    /// Challenger included while it is challenging (8.5.1, `strength_of`), a negative ¤ dealing 0
    /// (4.6.6.1). A `challenge_damage_stat` rule of its player replaces that stat (6.5.1; Dale -
    /// Ready for His Shot SPIKE SUIT: "During challenges, your characters deal damage with their ⛉
    /// instead of their ¤."): damage_rules.py `challenge_base_damage`.
    fn challenge_base(&self, slot: u8) -> i16 {
        let value = match self.lab_challenge_stat(slot) {
            Some(STAT_WILLPOWER) => self.willpower_of(slot),
            Some(STAT_LORE) => self.lore_of(slot),
            _ => self.strength_of(slot),
        };
        value.max(0)
    }

    /// "Takes no damage from challenges" (`challenge_damage`, durations.py `restricted`): a
    /// continuous or rule restriction, or a timed one (Beast - Snowfield Troublemaker: "he takes no
    /// damage from the challenge"). Rule 4.6.9 example C: such a character "won't be dealt any
    /// damage" in the Challenge Damage step (`challenge_damage`).
    fn no_challenge_damage(&self, slot: u8) -> bool {
        self.lab_forbids(slot, LAB_NO_CHALLENGE_DAMAGE) || self.ref_blocks(slot, RESTRICT_CHALLENGE_DAMAGE)
    }

    /// damage_rules.py `_damage_immunity`: the challenger is dealt no damage of any kind while it
    /// has "takes no damage while challenging" (Pushing Boundaries; rule 4.6.9 example C reads
    /// "takes no damage" as "won't be dealt any damage").
    fn damage_immune(&self, slot: u8) -> bool {
        self.is_challenger(slot)
            && (self.lab_forbids(slot, LAB_NO_DAMAGE_CHALLENGING) || self.ref_blocks(slot, RESTRICT_DAMAGE_CHALLENGING))
    }

    /// One damage event on `slot` with its replacement effects (rule 6.5; damage_rules.py
    /// `damage_replacement_options` and `_apply_damage_replacement`): `amount` is what it would take
    /// after modifiers, `dealt` what it is dealt before them (0 for damage put or moved, 1.9.2).
    /// Returns what it takes, or `None` when no damage event happens, so nothing is announced:
    /// a replacement took the event's place (6.5.4), or the card is dealt none at all.
    /// * The challenger with "takes no damage while challenging" is dealt none (`damage_immune`):
    ///   no replacement applies to it either (6.5.3).
    /// * Lilo - Bundled Up's "the first time this character would take damage, she takes no damage
    ///   instead" applies only to damage she would take (1.9.3, 1.9.5), dealt, put or moved.
    /// * A damage barrier (Rapunzel - Ready for Adventure: "the next time they would be dealt damage
    ///   they take no damage instead") applies to damage dealt, even when modifiers leave none to
    ///   take (1.9.5); applying one instance ends the others (6.5.8).
    /// * When both can apply, the card's player chooses which one does (rule 6.5.7.2). The card
    ///   takes no damage from this event either way, and the event uses up both, whichever is
    ///   chosen (`resolve_replacement`, KNOWN-ISSUES B01). The choice (`Pending::Replacement`) is
    ///   asked as soon as the operation or challenge damage step that dealt it is done, before
    ///   anything else happens (`owe_replacement`), so the card's next damage event, even from the
    ///   same effect (Windstorm's second sentence), meets neither.
    fn replace_damage(&mut self, slot: u8, amount: u8, dealt: u8) -> Option<u8> {
        if !self.occupied[slot as usize] {
            return Some(0);
        }
        if self.damage_immune(slot) {
            return None;
        }
        let barrier = dealt > 0 && self.slots[slot as usize].prevent != 0;
        let first = amount > 0 && self.first_damage_rule(slot).is_some();
        if barrier && first {
            self.owe_replacement(slot);
            return None;
        }
        if barrier {
            self.slots[slot as usize].prevent = 0;
            return None;
        }
        if first && self.first_damage_prevented(slot) {
            return None;
        }
        Some(amount)
    }

    fn finish_challenge(&mut self) {
        // Rule 4.6.7: "while challenging" and "this challenge" effects end with the challenge.
        self.expire_timed(4);
        self.expire_referee(UNTIL_CHALLENGE);
        self.challenge = None;
    }

    /// `discount`: the character's optional move discount is used (`Pending::MoveDiscount`).
    fn do_move(&mut self, character: u8, location: u8, discount: bool) {
        if !self.occupied[character as usize] || !self.occupied[location as usize] {
            return;
        }
        let owner = self.slots[character as usize].owner;
        if self.slots[location as usize].owner != owner || self.slots[character as usize].at == location {
            return;
        }
        if self.move_restricted(character) {
            return;
        }
        let used = if discount { self.move_discount(character) } else { None };
        if discount && used.is_none() {
            return;
        }
        let cost = self.lab_move_cost(owner, character, location).saturating_sub(used.map_or(0, |(amount, _)| amount));
        if !self.can_pay(owner, cost) {
            return;
        }
        // Rule 6.1.10 (loops): a free move is noted with the position it is made from, before the
        // move changes it (`legal_moves`, `free_move_refused`).
        if cost == 0 && used.is_none() {
            let (base, at) = self.loop_parts();
            self.free_moves.push(FreeMove { base, at, character, location });
        }
        self.pay(owner, cost);
        // static_rules.py `consume_move_discounts`: the discount counts against its limit this turn.
        if let Some((_, index)) = used {
            if let Some(n) = self.slots[character as usize].pay_used.get_mut(index as usize) {
                *n = n.saturating_add(1);
            }
        }
        self.slots[character as usize].at = location;
        self.note(EV_MOVED, owner, character);
    }

    fn do_activate(&mut self, slot: u8, ability: u8) {
        // No limit on uses while the cost can be paid (4.4; `legal_activations`): a 9th use in a turn
        // used to be refused (D07).
        if !self.occupied[slot as usize] {
            return;
        }
        if ability == 250 {
            if self.can_exert_for_cost(slot) {
                self.slots[slot as usize].exerted = 1;
                self.note(EV_EXERTED, self.slots[slot as usize].owner, slot);
                self.activations[slot as usize] = self.activations[slot as usize].saturating_add(1);
                self.gain_lore(self.slots[slot as usize].owner, 1);
            }
            return;
        }
        // Every code `lab_acts` lists (`LAB_ACT_BASE` + i, i < `ACT_MAX`): this used to stop at
        // 180, so the 21st usable ability of a card was offered and then did nothing (1.7.2).
        if (LAB_ACT_BASE..LAB_ACT_BASE + ACT_MAX as u8).contains(&ability) {
            let list = self.act_effects(slot);
            let Some(ei) = list.get((ability - LAB_ACT_BASE) as usize).copied() else {
                return;
            };
            let eff = self.db.lab.effects[ei as usize];
            let owner = self.slots[slot as usize].owner;
            if eff.cost_exert != 0 {
                if !self.can_exert_for_cost(slot) {
                    return;
                }
                self.slots[slot as usize].exerted = 1;
                self.note(EV_EXERTED, owner, slot);
            }
            if !self.can_pay(owner, eff.cost_ink) {
                return;
            }
            self.pay(owner, eff.cost_ink);
            if eff.cost_extra == 1 {
                self.banish(slot);
            }
            // "Deal 1 damage to this character — …" (Shere Khan - Fierce and Furious) is part of
            // the cost, paid before the ability resolves (4.4.3.4, 4.4.4): Python `pay_extra_costs`
            // deals it with the usual damage modifiers (1.9.4; Resist, 1.9.5) and replacements.
            if eff.cost_extra == 4 {
                let saved = self.frame.controller;
                self.frame.controller = owner;
                self.lab_hurt(slot, eff.cost_amt, false);
                self.frame.controller = saved;
                // No kill credit (1.8.1.4) for this damage: it is paid before the ability is
                // activated (4.4.3.4, 4.4.4), with no frame running (`note_hurt_by`). Whether a
                // cost's damage is "from a character's ability" is an open question the text
                // doesn't decide (D13 residuals review); no Core game can read it (6.1.6, 6.3.2).
            }
            // A limited activated ability ("Once during your turn, …") is used up only when it has
            // fully resolved (rules 6.1.1, 6.1.13.2): `finish_lim_use`, not here.
            self.activations[slot as usize] = self.activations[slot as usize].saturating_add(1);
            self.begin_lab(owner, slot, ei);
            // A costless "Once during your turn, you may [A] …" ability is used by choosing to do
            // [A] (8.4.1): the "may" (or "you may pay N ⬡") isn't asked again, and `act_effects`
            // offers the ability only when [A] can be done. Declining after using it would change
            // nothing and leave it unused (6.1.1, 6.1.13.2), the same as not using it.
            if self.costless_activation(eff) && self.frame.active {
                if self.frame.gate == 1 {
                    self.frame.gate = 0;
                    self.pending = Pending::None;
                    self.choosing = false;
                }
                self.frame.act_yes = self.db.lab.ops.get(eff.ops as usize).is_some_and(|op| op.kind == OpKind::Pay);
            }
            // "Choose and discard a card — …": the discard is a cost, chosen before the ability
            // resolves (Jasmine - Fearless Princess). It used to be required but never paid.
            if eff.cost_extra == 2 && self.frame.active {
                self.frame.lk_stage = ACT_DISCARD;
                self.frame.lk_who = owner;
                self.frame.lk_player = owner;
                self.pending = Pending::Look;
                self.choosing = true;
            }
            // "Reveal 2 cards with the same name in your hand — …" (Merlin's Wand): Python
            // `pay_extra_costs` binds the name the two cards share (`revealed_name`), which the
            // player chooses when their hand holds pairs of more than one name.
            if eff.cost_extra == 6 && self.frame.active {
                let names = self.reveal_pair_names(owner);
                if let [name] = names[..] {
                    self.frame.revealed_name = name;
                } else {
                    self.frame.lk_stage = ACT_REVEAL;
                    self.frame.lk_who = owner;
                    self.frame.lk_player = owner;
                    self.pending = Pending::Look;
                    self.choosing = true;
                }
            }
            // "Banish chosen character of yours — …" (Lonely Grave, The Claw, Upgraded Chem
            // Purse): Python `pay_extra_costs` banishes the chosen card before the ability
            // resolves. An ability that will do nothing still has its cost paid.
            if eff.cost_extra == 5 {
                if !self.frame.active {
                    self.frame = Frame::inactive();
                    self.cardnet_frame_start();
                    self.frame.active = true;
                    self.frame.lab = true;
                    self.frame.controller = owner;
                    self.frame.source = slot;
                }
                self.frame.lk_stage = ACT_BANISH;
                self.frame.lk_who = owner;
                self.frame.lk_player = owner;
                self.frame.cost_chosen = eff.cost_chosen;
                self.frame.slot_pool = self.cost_banish_pool(slot, eff);
                self.pending = Pending::Look;
                self.choosing = true;
            }
            return;
        }
        let card_idx = self.slots[slot as usize].card;
        let card = &self.db.cards[card_idx as usize];
        if ability >= card.ability_len {
            return;
        }
        let ab = card.abilities[ability as usize];
        if ab.trigger != Trigger::Activated {
            return;
        }
        let owner = self.slots[slot as usize].owner;
        let ink = match ab.cost {
            Cost::Ink(n) | Cost::ExertInk(n) | Cost::BanishSelfInk(n) => n,
            _ => 0,
        };
        if !self.can_pay(owner, ink) {
            return;
        }
        if matches!(ab.cost, Cost::Exert | Cost::ExertInk(_)) {
            if !self.can_exert_for_cost(slot) {
                return;
            }
            self.slots[slot as usize].exerted = 1;
        }
        self.pay(owner, ink);
        self.activations[slot as usize] = self.activations[slot as usize].saturating_add(1);
        let banish = matches!(ab.cost, Cost::BanishSelf | Cost::BanishSelfInk(_));
        if banish {
            self.start_frame(owner, slot, ab.ip, ab.ip + ab.len, false);
            // Banish after the effect starts so the frame still knows the source.
            // The cost is paid by banishing immediately once the frame is queued;
            // effects that need the item in play are rare for banish-costs.
            self.banish(slot);
        } else {
            self.start_frame(owner, slot, ab.ip, ab.ip + ab.len, false);
        }
    }

    fn do_boost(&mut self, slot: u8) {
        if !self.occupied[slot as usize] || self.slots[slot as usize].boosted != 0 {
            return;
        }
        let owner = self.slots[slot as usize].owner;
        let cost = self.db.cards[self.slots[slot as usize].card as usize].kw.boost.max(0) as u8;
        if !self.can_pay(owner, cost) {
            return;
        }
        // Once the cost is paid the ability is activated and resolves (4.4.4); each paid Boost is a
        // use of it (Donald Duck - Fred Honeywell's SPIRIT OF GIVING listens for EV_BOOST).
        self.pay(owner, cost);
        self.note(EV_BOOST, owner, slot);
        // Boost: "put the top card of your deck facedown under this card" (8.4.1). Only then has it
        // fully resolved and used its once (6.1.13.2). With an empty deck nothing goes under (1.2.3):
        // the effect didn't happen, so Boost isn't fully resolved (6.1.1) and may be paid again this
        // turn (RULES-DECISIONS §15).
        // Nobody looks at it (8.4.2): whoever knew the top card (a faceup top, an earlier look)
        // remembers it under this card, and nobody else learns it (knowledge.rs).
        if let Some((card, kn)) = self.pop_deck(owner, Out::unseen(KNOW_UNDER)) {
            self.push_under(slot, card, true, kn);
            self.slots[slot as usize].boosted = 1;
            self.note(EV_UNDER, owner, slot);
        }
    }

    /// The readying of the Ready step (3.2.1.1): the active player readies their cards, as in
    /// engine.py `_finish_end` / `ready_batch`. Returns whether the readying is done; false while
    /// a capped readying waits for its player's choice (`pick_ready_cap` then finishes it and the
    /// step). The rest of the step, 3.2.1.2 to 3.2.1.4, is `finish_ready_step`, which the caller
    /// runs once the readying is done (`advance_inner`, `test_ready_step`).
    ///
    /// Each card the readying readies is a "readied" event, noted once every card has readied
    /// (`note_readied`), as Python's `ready_batch` emits them: triggered abilities that occur
    /// during the Ready step are added to the bag and wait for the Set step (3.2.1.4, 3.2.2.3;
    /// D21). No Core card listens to "readied".
    fn do_ready(&mut self) -> bool {
        self.clear_once(self.active);
        let p = self.active as usize;
        self.inked[p] = 0;
        self.players[p].ink_exerted = 0;
        // Python `begin_capped_ready` (applied_rules.py): under a `next_ready_cap` row for this
        // ready step, the exerted characters that could ready wait in a pool, and only `cap` of
        // them, chosen by their player, ready with the rest.
        let capped = self.trail.ready_cap_at[p] == self.clock;
        let cap = self.trail.ready_cap[p];
        if self.trail.ready_cap_at[p] <= self.clock {
            self.trail.ready_cap_at[p] = 0;
        }
        let mut pool = 0u64;
        // The cards this readying readies (exerted ones that become ready; Python `ready_batch`'s
        // `changed`), for their "readied" events.
        let mut readied = 0u64;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            if self.slots[s].owner as usize != p {
                continue;
            }
            let hand = self.players[p].hand_len;
            // STONE BY DAY, unless the character lost it (Angela - Night Warrior): `cant_ready_by_hand`.
            let lock = self.lab_forbids(s as u8, LAB_NO_READY)
                || self.ref_blocks(s as u8, RESTRICT_READY)
                || self.cant_ready_by_hand(s as u8, hand);
            if self.slots[s].cant_ready != 0 || lock {
                self.slots[s].cant_ready = 0;
            } else if capped && self.slots[s].exerted != 0 && self.is_character(s as u8) {
                pool |= 1u64 << s;
            } else {
                if self.slots[s].exerted != 0 {
                    readied |= 1u64 << s;
                }
                self.slots[s].exerted = 0;
            }
        }
        if pool.count_ones() <= cap as u32 {
            // No more of them than the cap: every one is chosen (all exerted, so all readied).
            self.ready_pool(pool);
            readied |= pool;
        } else if cap > 0 {
            self.trail.cap_pool = pool;
            self.trail.cap_chosen = 0;
            self.trail.cap_left = cap;
            // Their events wait for the chosen ones: the readying is one action (3.2.1.1).
            self.trail.cap_readied = readied;
            self.pending = Pending::ReadyCap;
            self.choosing = true;
            // The step ends once the capped characters are chosen (`pick_ready_cap`).
            return false;
        }
        self.note_readied(readied);
        true
    }

    /// "Readied" for each card in `readied` (a slot mask) that the Ready step's readying readied
    /// (Python `ready_batch`: one event per card, after all of them have readied). Noted while the
    /// readying is still under way, so "during your turn" effects haven't started (3.2.1.1 before
    /// 3.2.1.2: `Phase::Ready`, or `Pending::ReadyCap` in a capped readying). A triggered
    /// ability they add waits in the bag for the Set step (3.2.1.4, 3.2.2.3; `advance_inner`).
    fn note_readied(&mut self, readied: u64) {
        for s in 0..MAX_SLOTS {
            if readied & (1u64 << s) != 0 && self.occupied[s] {
                self.note(EV_READIED, self.slots[s].owner, s as u8);
            }
        }
    }

    /// engine.py `finish_ready_step`, after the cards readied (3.2.1.1). Effects that apply
    /// "during your turn" start applying (3.2.1.2): "during their next turn" ones on the active
    /// player's characters, the aura rows and the referee's rows waiting for this turn (only
    /// the referee's "can't ready at the start of their next turn" rows started before the
    /// readying, `step_end`; rules-derived, OQ-6 answer A).
    /// Then effects that end at "the start of your turn" or "the start of your next turn" end
    /// (3.2.1.3): the active player's "until the start of your next turn" changes and keywords,
    /// the referee's rows to the start of this turn, a damage barrier "until the start of your next
    /// turn", and the rows "until the ready step" (Python `target_next_ready`: "can't ready at the
    /// start of their next turn", which still held while the cards readied). Then the triggered
    /// abilities that happen "at the start of your turn" are added to the bag (3.2.1.4), where
    /// they wait for the Set step (`advance_inner`; 3.2.2.3). Then the game state check at the end
    /// of the step (1.8.1; Python `_check`): `advance_inner` makes it before the Set step.
    ///
    /// The readying is done, so "during your turn" effects apply throughout (3.2.1.2 comes
    /// first): it runs in the window `Phase::Set` marks between the readying and the Set step,
    /// after an uncapped readying (`advance_inner`) as after a capped one (`pick_ready_cap`).
    /// It used to run in `Phase::Ready` after an uncapped readying, where
    /// `your_turn_effects_apply` was false, and in `Phase::Set` after a capped one (D21).
    ///
    /// A keyword a "during their next turn" grant gives is gained as that grant starts applying,
    /// so "can't gain" is checked then (6.1.13.1; B03 reading (A), checked when the keyword is
    /// gained, kept; D15): the native `grant_next` and `challenger_next`, the aura rows
    /// (`push_aura_row`) and the referee's rows (`start_referee`).
    fn finish_ready_step(&mut self) {
        let p = self.active as usize;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.slots[s].owner as usize != p {
                continue;
            }
            if self.slots[s].cant_quest_next != 0 {
                self.slots[s].cant_quest_next = 0;
                self.slots[s].cant_quest = 1;
            }
            if self.slots[s].grant_next != 0 || self.slots[s].challenger_next != 0 {
                let cannot = self.lab_cannot_gain(s as u8);
                let slot = &mut self.slots[s];
                slot.grant_turn |= slot.grant_next & !cannot;
                slot.grant_next = 0;
                if cannot & (1 << 10) == 0 {
                    slot.challenger_turn = slot.challenger_turn.saturating_add(slot.challenger_next);
                }
                slot.challenger_next = 0;
            }
        }
        // So do the aura rows waiting for this turn (rule 6.1.13.1; Python `timed_for`: a row's
        // `active_turn` has come and the readying is done, `turn_effects_active`), each without
        // the keywords its card can't gain now (all checked before any of them starts).
        let clock = self.clock;
        let starting: Vec<(usize, u16)> = (0..self.trail.timed.len())
            .filter(|&i| self.trail.timed[i].start != 0 && self.trail.timed[i].start <= clock)
            .map(|i| (i, self.lab_cannot_gain(self.trail.timed[i].slot)))
            .collect();
        for (i, cannot) in starting {
            let a = &mut self.trail.timed[i];
            a.start = 0;
            a.kw &= !cannot;
        }
        // And the referee's rows waiting for this turn ("during their next turn"): they start
        // only now, after the readying (3.2.1.2), so one that restricts readying didn't stop it.
        self.start_referee(false);
        self.expire_referee(UNTIL_START);
        self.expire_timed(2);
        // A damage barrier lasts "until the start of your next turn" (damage_rules.py:
        // expires_phase "start", which `finish_ready_step` expires after the readying).
        for s in 0..MAX_SLOTS {
            if self.slots[s].prevent != 0 && self.slots[s].prevent <= self.clock {
                self.slots[s].prevent = 0;
            }
        }
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            self.slots[s].str_long[p] = 0;
            self.slots[s].wp_long[p] = 0;
            self.slots[s].lore_long[p] = 0;
            self.slots[s].resist_long[p] = 0;
            self.slots[s].challenger_long[p] = 0;
            self.slots[s].grant_long[p] = 0;
            self.slots[s].class_long[p] = [0; 2];
        }
        self.expire_referee(UNTIL_READY);
        // 3.2.1.4: the triggered abilities that happen "at the start of your turn" are added to
        // the bag now, in the Ready step, after the effects that end at the start of the turn have
        // ended (Python `finish_ready_step` emits `turn_start` here). They don't resolve yet:
        // `advance_inner` holds the bag until the Set step has done 3.2.2.1 and 3.2.2.2. Once per
        // turn, not once per card in play (it used to be noted for every permanent). They were
        // added at the start of the Set step, after the end-of-step game state check (D21).
        let active = self.active;
        self.note(EV_TURN_START, active, EMPTY);
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && self.slots[s].owner == active {
                self.queue_trigger(s as u8, Trigger::StartTurn, 0, active);
            }
        }
    }

    /// Whether effects that apply "during your turn" apply now. In the Ready step they start
    /// applying only once the active player has readied their cards (3.2.1.1, then 3.2.1.2;
    /// rules-derived, OQ-6 answer A), as in engine.py (`during_turn` is off in the 'ready'
    /// stage, `turn_effects_active`): not from the turn change (`step_end`) until `do_ready` has
    /// readied (`Phase::Ready`), nor while a capped readying waits for its player's choice or
    /// readies the chosen ones (`Pending::ReadyCap`, Marshmallow - Cranky Climber's ICY BLAST).
    /// The rest of the Ready step, `finish_ready_step`, runs in `Phase::Set` after either kind
    /// of readying, so they apply there (D21). "During an opponent's turn" is not changed here
    /// (3.2.1.2 names only "during your turn"; that question is B18).
    fn your_turn_effects_apply(&self) -> bool {
        self.phase != Phase::Ready && self.pending != Pending::ReadyCap
    }

    /// Python `resume_applied` for `applied_ready_cap`: one more character of the pool is chosen;
    /// once the cap is reached, the chosen ones ready, every card the readying readied is noted
    /// "readied" (with the readying still under way, `Pending::ReadyCap`), and the rest of the
    /// Ready step follows (`finish_ready_step`), then Set.
    fn pick_ready_cap(&mut self, slot: u16) {
        let bit = 1u64 << (slot as u32 % 64);
        if self.trail.cap_pool & !self.trail.cap_chosen & bit == 0 {
            return;
        }
        self.trail.cap_chosen |= bit;
        self.trail.cap_left = self.trail.cap_left.saturating_sub(1);
        if self.trail.cap_left == 0 {
            let chosen = self.trail.cap_chosen;
            let others = self.trail.cap_readied;
            self.trail.cap_pool = 0;
            self.trail.cap_chosen = 0;
            self.trail.cap_readied = 0;
            self.ready_pool(chosen);
            self.note_readied(others | chosen);
            self.pending = Pending::None;
            self.choosing = false;
            self.finish_ready_step();
        }
    }

    fn ready_pool(&mut self, pool: u64) {
        for s in 0..MAX_SLOTS {
            if pool & (1u64 << s) != 0 && self.occupied[s] {
                self.slots[s].exerted = 0;
            }
        }
    }

    /// The Set step's 3.2.2.1 (characters stop drying) and 3.2.2.2 (lore from locations). The
    /// "at the start of your turn" abilities were added in the Ready step (`finish_ready_step`,
    /// 3.2.1.4); the bag resolves after this (3.2.2.3, `advance_inner`).
    fn do_set(&mut self) {
        let p = self.active;
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && self.slots[s].owner == p {
                self.slots[s].drying = 0;
                self.slots[s].played_this_turn = 0;
                if self.is_location(s as u8) {
                    let lore = self.lore_of(s as u8).max(0);
                    self.gain_lore(p, lore as i16);
                }
            }
        }
    }

    fn do_draw(&mut self) {
        if !(self.turn == 1 && self.active == self.starting) {
            self.draw_one(self.active);
        }
    }

    fn clear_this_turn(&mut self) {
        // Turn permissions to play from another zone end with the turn.
        self.play_perms.clear();
        // The referee's prices (`quote_payment`) were this turn's, after this turn's discounts.
        self.pay_n = 0;
        self.expire_timed(1);
        self.expire_timed(3);
        // Temporary triggered abilities "this turn" end with the turn (Python `expire_floating`;
        // rule 6.2.7.1: once the duration expires, the floating triggered ability ceases to exist).
        self.trail.floats.retain(|f| f.this_turn == 0);
        // So do triggered abilities gained "this turn" (durations.py `expire_timed`).
        self.end_grants();
        // This turn's pending discounts end with it (6.1.13.4), and so does any heap their table
        // spilled to, so later copies of the game copy none (D07).
        self.red_len = 0;
        self.reductions = Spill::new(Reduction::empty());
        // "The next character you play this turn …" rows end with the turn (Python `expire_timed`
        // 'end'; rule 6.1.13.4).
        for e in self.trail.entry.iter_mut() {
            e.on = 0;
        }
        // So does "this turn, you may ink an additional card" (ink_rules.py: an `ink_allowance` row
        // expires at the end of the turn; rule 4.2.3.1).
        self.trail.ink_extra = [0; 2];
        self.activations = [0; MAX_SLOTS];
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            self.slots[s].str_mod = 0;
            self.slots[s].wp_mod = 0;
            self.slots[s].lore_mod = 0;
            self.slots[s].grant_turn = 0;
            self.slots[s].class_turn = [0; 2];
            self.slots[s].challenger_turn = 0;
            self.slots[s].resist_turn = 0;
            self.slots[s].singer_turn = 0;
            self.slots[s].sing_bonus_turn = 0;
            self.slots[s].cant_quest = 0;
            self.slots[s].cant_challenge = 0;
            self.slots[s].may_challenge_ready = 0;
            self.slots[s].once_used = 0;
            self.slots[s].pay_used = [0; 2];
            self.slots[s].boosted = 0;
        }
    }

    fn queue_end(&mut self) {
        let p = self.active;
        let slots: Vec<u8> = (0..MAX_SLOTS).map(|s| s as u8).filter(|s| self.occupied[*s as usize]).collect();
        for s in slots {
            if self.slots[s as usize].owner != p {
                continue;
            }
            // Rules 8.10.8.5, 6.2.7.2, 3.4.1.1: every delayed return still waiting in this stack is
            // added to the bag, one per Temporary Shift play, each naming its own card: the top
            // card's, then each covered one's (the ruling, 1.1.4). The active player orders them
            // with their other triggered abilities (7.7.4.2). Each is about that physical card,
            // named as it is for its limited uses (`ev_ser`: `Trail::lim_top`, or the name a Shift
            // covered it with, `Trail::lim_cov`), which no other copy of it has; 0 for a card no
            // Shift covered here (`resolve_bag_index`; A46).
            let perm = self.slots[s as usize];
            let mut cards: Vec<(u16, u16)> = Vec::new();
            if perm.temp_shift != 0 {
                cards.push((perm.card, self.lim_id(s)));
            }
            cards.extend(
                (0..perm.under_len as usize)
                    .filter(|&i| (perm.temp_under >> i) & 1 != 0)
                    .map(|i| (perm.under[i], self.pile_lim(s, i))),
            );
            for (card, name) in cards {
                self.push_bag(BagItem {
                    slot: s,
                    ability: 253,
                    controller: p,
                    ctx_card: card,
                    ctx_player: p,
                    ev_card: u16::MAX,
                    ev_ser: name,
                    ev_player: EMPTY,
                    amount: 0,
                    src_seq: u16::MAX,
                    src_lim: 0,
                    src_card: u16::MAX,
                    ev_under: 0,
                    own_exit: false,
                    ev: EvFacts::NONE,
                });
            }
            self.queue_trigger(s, Trigger::EndTurn, 0, p);
        }
    }

    fn game_state_check(&mut self) {
        // Rule 1.8.1: the game checks "after every turn action is completed …, after all effects
        // from an action or ability resolve, and when the turn ends", every time, as engine.py
        // `_check` does. Damage is not the only way to meet 1.8.1.4: a character's ⛉ drops when
        // it moves away from a location's "+1 ⛉ while here" (Example B), or when any other
        // condition that raised a character's or location's ⛉ stops holding. This used to run only
        // after damage, a shift or 20 lore, so such a character or location stayed in play.
        // `advance_inner` runs `settle_keywords` (rule 8.1.2) just before every check, as engine.py
        // `_check` starts with durations.py `settle_keywords`.
        if self.outcome != Outcome::Ongoing {
            return;
        }
        // engine.py `_check` pops the challenge's `damage_pending` once: only the first batch of
        // the check after the Challenge Damage step is banished by the challenge (1.8.1.4). A card
        // that dies at a later check (Flounder, rule 1.8.3 example B) took no challenge damage.
        let mut hit = 0;
        let mut pair = (EMPTY, EMPTY);
        if let Some(c) = self.challenge.as_mut() {
            if c.stage == 1 {
                hit = c.hit;
                pair = (c.attacker, c.defender);
            }
            c.hit = 0;
        }
        // Rule 1.8.1.4, second clause: a card banished "as a result of taking damage from a
        // character's ability since the last game state check is considered banished by that
        // character" (`note_hurt_by`). Read once, as `hit` is: a card banished by a later check of
        // this one (1.8.3) took no damage since the check before it. Only that character, while it
        // is still the card that dealt the damage, is credited (rule 7.1.6: a card that left play is
        // a new card).
        let mut credit = [EMPTY; MAX_SLOTS];
        for s in 0..MAX_SLOTS {
            let by = self.slots[s].hurt_by;
            if by == EMPTY {
                continue;
            }
            if self.occupied[s] && self.occupied[by as usize] && self.slots[by as usize].seq == self.slots[s].hurt_by_seq {
                credit[s] = by;
            }
            self.slots[s].hurt_by = EMPTY;
            self.slots[s].hurt_by_seq = 0;
        }
        for _ in 0..4 {
            let mut dying = [EMPTY; MAX_SLOTS];
            let mut n = 0;
            for s in 0..MAX_SLOTS {
                if !self.occupied[s] {
                    continue;
                }
                if !self.is_character(s as u8) && !self.is_location(s as u8) {
                    continue;
                }
                let wp = self.willpower_of(s as u8);
                if self.slots[s].damage as i16 >= wp {
                    dying[n] = s as u8;
                    n += 1;
                }
            }
            if n == 0 {
                break;
            }
            // Rule 1.8.1.4: a combatant banished by the other's challenge damage is banished by
            // that character (batch_rules.py `remove_batch(attribution=…)`), and a card banished by
            // a character's ability's damage by that character (`credit`, `remove_batch(credit=…)`).
            let (attacker, defender) = pair;
            let mut killers = [EMPTY; MAX_SLOTS];
            for (k, &s) in killers.iter_mut().zip(&dying[..n]) {
                if s == defender && hit & 1 != 0 {
                    *k = attacker;
                } else if s == attacker && hit & 2 != 0 {
                    *k = defender;
                } else {
                    *k = credit[s as usize];
                }
            }
            hit = 0;
            credit = [EMPTY; MAX_SLOTS];
            // Every card this check banishes leaves play together (rule 7.4.3; batch_rules.py
            // `remove_batch`), the two players' cards too. Rule 1.8.4: "If multiple conditions are
            // met by a player during a game state check, a single game state check occurs and all
            // results occur simultaneously. If multiple conditions are met by multiple players
            // during a game state check, a single game state check occurs and each player's results
            // occur in turn order." Whether that second sentence puts the active player's
            // banishments before the other player's is open (RULES-CHECK B17): the 1.8.1.4
            // condition is stated of "a character or location", which the rules' examples say
            // meets it (1.8.3, examples A and B). Both engines keep one batch; the players' lore
            // wins go in turn order (`check_lore_win`, engine.py `_check`).
            self.banish_together(&dying[..n], &killers[..n]);
        }
        self.check_lore_win();
    }

    fn check_lore_win(&mut self) {
        if self.outcome != Outcome::Ongoing {
            return;
        }
        if self.players[self.active as usize].lore >= LORE_TO_WIN {
            self.win(self.active);
        } else if self.players[(1 - self.active) as usize].lore >= LORE_TO_WIN {
            self.win(1 - self.active);
        }
    }

    fn gain_lore(&mut self, player: u8, amount: i16) {
        if self.outcome != Outcome::Ongoing {
            return;
        }
        let lore = &mut self.players[player as usize].lore;
        // 20 lore wins at the next game state check (1.8.1.1, engine.py `_check`), not in the
        // middle of the ability that gained it (1.8.5): Elinor - Renowned Diplomat still draws.
        *lore = (*lore + amount).max(0);
    }

    fn win(&mut self, player: u8) {
        if self.outcome == Outcome::Ongoing {
            self.outcome = Outcome::Win(player);
        }
    }

    fn lose(&mut self, player: u8) {
        if self.outcome == Outcome::Ongoing {
            self.outcome = Outcome::Win(1 - player);
        }
    }

    fn banish(&mut self, slot: u8) {
        self.banish_together(&[slot], &[]);
    }

    /// Whether `slot` holds the challenging character, or the character or location being
    /// challenged, of the challenge in progress. Rule 4.6.2: only these two "are considered to be
    /// in the challenge"; the glossary ("challenging/challenged character"): both "are considered
    /// 'in a challenge' for the duration of the challenge", which goes on until the bag is empty
    /// after the Challenge Damage step (4.6.7), or, once one of them is removed from it, until the
    /// remaining triggered abilities have resolved (4.6.9).
    fn in_the_challenge(&self, slot: u8) -> bool {
        let Some(c) = self.challenge else { return false };
        if slot == EMPTY || !self.occupied[slot as usize] {
            return false;
        }
        let seq = self.slots[slot as usize].seq;
        slot == c.defender && seq == c.seq[0] || slot == c.attacker && seq == c.seq[1]
    }

    /// Whether `slot` holds the challenging character of the challenge in progress (4.6.1), still
    /// in it (`in_the_challenge`): "while challenging" (Challenger, 8.5.1) applies to it.
    fn is_challenger(&self, slot: u8) -> bool {
        self.challenge.map_or(false, |c| c.attacker == slot) && self.in_the_challenge(slot)
    }

    /// Whether `slot` holds the character or location being challenged, still in the challenge
    /// (`in_the_challenge`).
    fn is_challenged(&self, slot: u8) -> bool {
        self.challenge.map_or(false, |c| c.defender == slot) && self.in_the_challenge(slot)
    }

    /// Banish cards that leave play together (batch_rules.py `remove_batch`): every card one game
    /// state check banishes, every card a "banish all" effect banishes, or a single card. Rule
    /// 7.4.3: the triggered abilities of cards leaving play "see" the other cards leaving with
    /// them, so every departure is announced while all of them are still in play, and they are
    /// removed after. `killers[i]` is the character that banished `slots[i]` (rule 1.8.1.4): the
    /// other combatant whose challenge damage did, or the character whose ability's damage did;
    /// a missing entry or EMPTY means none.
    fn banish_together(&mut self, slots: &[u8], killers: &[u8]) {
        // `remove_batch` reads every card's route first (`banish_destination`), and whether it is
        // in the challenge, before any of them leaves. A card is in the batch once.
        let mut seen = [false; MAX_SLOTS];
        let mut leaving = [(EMPTY, EMPTY, false, false); MAX_SLOTS];
        let mut n = 0;
        for (i, &slot) in slots.iter().enumerate() {
            if slot == EMPTY || !self.occupied[slot as usize] || std::mem::replace(&mut seen[slot as usize], true) {
                continue;
            }
            let in_challenge = self.in_the_challenge(slot);
            // "Whenever this character banishes another character in a challenge": the card
            // banished is "in a challenge" (4.6.2 and the glossary: one of the two characters in
            // the current challenge, for its duration; 4.6.9, example B), the character banished
            // it (1.8.1.4), and it isn't that character ("another", 6.1.6, the Mulan - Imperial
            // Soldier example). The other combatant's challenge damage always meets this; a
            // character's ability's damage meets it when that character is in the challenge too.
            // A banisher outside the challenge (the active player's Fergus - Outpost Builder
            // damaging the challenger) gets no such credit: the text doesn't say whether the
            // banisher must be in the challenge, and this keeps the engines' behaviour there.
            let killer = killers.get(i).copied().unwrap_or(EMPTY);
            let killer = if killer != EMPTY && killer != slot && in_challenge && self.in_the_challenge(killer) { killer } else { EMPTY };
            leaving[n] = (slot, killer, self.banish_goes_to_ink(slot), in_challenge);
            n += 1;
        }
        let leaving = &leaving[..n];
        // engine.py `_remember_departure`: each departing card's last-known information (6.7.7)
        // and the state it had, the pile under it included, are captured before any of them
        // leaves, so The Frozen Vine - Monstrous Plant sees an exerted character banished with it.
        for &(slot, ..) in leaving {
            self.note_departed(slot);
        }
        // The abilities this departure triggers are put in the bag from here on (`ev_ser` below).
        let bag_mark = self.bag_len as usize;
        for &(slot, killer, to_ink, in_challenge) in leaving {
            let owner = self.slots[slot as usize].owner;
            let card = self.slots[slot as usize].card;
            self.note(EV_LEAVES, owner, slot);
            if to_ink {
                // Rule 6.5.4: a banishment replaced by the inkwell (Mickey Mouse & Minnie Mouse -
                // Adventuring Duo) never happens, so nothing that would trigger on it does; the
                // card still leaves play (7.4.1), and the modified event, the cards entering the
                // inkwell, is announced below.
                self.queue_native(slot, TR_LEAVES);
                self.queue_trigger_filtered(slot, |t| t == Trigger::OnLeave);
                continue;
            }
            self.note(EV_BANISHED, owner, slot);
            // Rule 4.6.9, example B: a character in the challenge banished by an ability while the
            // challenge goes on is banished in a challenge too (Marshmallow - Persistent Guardian,
            // banished by Cheshire Cat - Not All There's LOSE SOMETHING?): whatever banishes it.
            if in_challenge {
                self.note(EV_BANISHED_IN, owner, slot);
            }
            // The killer "banishes another character in a challenge" (1.8.1.4) even when it
            // leaves in the same check (7.4.3; Scar - Created by the Vine, VICTOR'S REWARD).
            let killer = if killer != EMPTY && self.occupied[killer as usize] { killer } else { EMPTY };
            if killer != EMPTY {
                self.note(EV_BANISH_IN, self.slots[killer as usize].owner, killer);
            }
            self.queue_native(slot, TR_LEAVES);
            let was_defender = in_challenge && self.challenge.map_or(false, |c| c.defender == slot);
            self.queue_banish(slot, in_challenge, killer, was_defender, card, owner);
        }
        // `remove_batch`: every card leaves the board, then each goes to its zone with the cards
        // under it.
        let mut gone = [Perm::empty(); MAX_SLOTS];
        // Who knows each card of each stack where it goes (knowledge.rs; no rule reads it): into the
        // inkwell a facedown card is followed only by whoever knew it (7.5.4); into the discard it is
        // faceup, so both see it (7.6.2).
        let mut kns: Vec<Vec<(u16, bool, Kn)>> = Vec::with_capacity(leaving.len());
        for &(slot, _, to_ink, _) in leaving {
            kns.push(self.know_stack_out(slot, if to_ink { Out::unseen(KNOW_INK) } else { Out::PUBLIC }, false));
        }
        for (k, &(slot, ..)) in leaving.iter().enumerate() {
            gone[k] = self.slots[slot as usize];
            self.vacate(slot);
        }
        // Rules 5.1.1.7 and 8.10.7: the cards in a stack "move to the same zone as the top card"
        // and gain its state there (into the inkwell facedown and exerted, like the Duo).
        let mut inked = [(0u8, 0u8); MAX_SLOTS];
        for (k, &(slot, _, to_ink, _)) in leaving.iter().enumerate() {
            let p = gone[k];
            let before = self.players[p.owner as usize].ink_len;
            // One pile: Shift bases, Boost and put-under cards alike (Python `[b.card] + b.under`).
            for (j, &c) in std::iter::once(&p.card).chain(p.under[..p.under_len as usize].iter()).enumerate() {
                if to_ink {
                    // Faceup cards were public; a facedown one only whoever knew it as it went under
                    // follows (8.4.2).
                    self.push_ink(p.owner, c, true, kns[k][j].2);
                    continue;
                }
                // Rules 6.1.11, 6.1.11.1 and 7.1.6: the card that left play is the card now in the
                // discard, and only it. Its serial is "this card" for its own abilities and "the
                // cards that were under them" for its pile (`Snap::ser`, `Snap::under_ser`; the
                // snapshot `note_departed` just took is this card's), and "that card" for the
                // abilities its departure triggered.
                let ser = self.push_discard_ser(p.owner, c);
                let snap = &mut self.trail.snap[slot as usize];
                if snap.seq == p.seq {
                    if j == 0 {
                        snap.ser = ser;
                    } else {
                        snap.under_ser[j - 1] = ser;
                    }
                }
                if j == 0 {
                    for item in self.bag[bag_mark..self.bag_len as usize].iter_mut() {
                        if item.ability == 181 && item.ctx_player == slot && item.ev.subj_seq == p.seq && item.ev_card == p.card {
                            item.ev_ser = ser;
                        }
                    }
                }
            }
            inked[k] = (p.owner, self.players[p.owner as usize].ink_len.saturating_sub(before));
        }
        // `remove_batch` -> `_notify_inkwell`: one "inkwell_entered" per card, after every card
        // has moved (6.5.4: the modified event may trigger abilities, as Chief Tui - Weaving a
        // Tale's AND THEN...).
        for &(owner, entered) in &inked[..n] {
            for _ in 0..entered {
                self.note(EV_INKWELL, owner, EMPTY);
            }
        }
    }

    /// `in_challenge`: banished while in the challenge (rule 4.6.2; 4.6.9, example B). `killer`:
    /// the other character in the challenge that banished it (rule 1.8.1.4: its challenge damage
    /// or its ability's damage; `banish_together`), or EMPTY.
    fn queue_banish(&mut self, slot: u8, in_challenge: bool, killer: u8, was_defender: bool, card: u16, owner: u8) {
        self.queue_trigger_filtered(slot, |t| match t {
            Trigger::OnBanish => true,
            Trigger::OnBanishInChallenge => in_challenge,
            Trigger::OnChallengedAndBanished => in_challenge && was_defender,
            Trigger::OnLeave => true,
            _ => false,
        });
        if !in_challenge {
            return;
        }
        for other in 0..MAX_SLOTS as u8 {
            if other == slot || !self.occupied[other as usize] {
                continue;
            }
            if self.slots[other as usize].owner == owner {
                self.queue_trigger(other, Trigger::OnYourOtherBanishedInChallenge, card, owner);
            }
            // "During your turn, whenever this character banishes another character in a
            // challenge": the killer only (1.8.1.4), not a combatant banished by an ability of a
            // card that isn't the other combatant.
            if other == killer && self.active == self.slots[other as usize].owner {
                self.queue_trigger(other, Trigger::OnBanishOther, card, self.slots[other as usize].owner);
            }
        }
    }

    fn queue_trigger(&mut self, slot: u8, trigger: Trigger, ctx_card: u16, ctx_player: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        let card_idx = self.slots[slot as usize].card;
        let owner = self.slots[slot as usize].owner;
        let ability_len = self.db.cards[card_idx as usize].ability_len;
        let mut hits = [0u8; 4];
        let mut n = 0u8;
        for i in 0..ability_len {
            let ab = self.db.cards[card_idx as usize].abilities[i as usize];
            if self.db.cards[card_idx as usize].lab_ix != u16::MAX {
                let support = ab.len == 1 && self.db.program.get(ab.ip as usize) == Some(&Instr::Support);
                if !support {
                    continue;
                }
            }
            if ab.trigger == trigger && ab.len > 0 && n < 4 {
                let bit = 1u8 << i;
                if ab.once && self.slots[slot as usize].once_used & bit != 0 {
                    continue;
                }
                if ab.once {
                    self.slots[slot as usize].once_used |= bit;
                }
                hits[n as usize] = i;
                n += 1;
            }
        }
        for i in 0..n {
            self.push_bag(BagItem {
                slot,
                ability: hits[i as usize],
                controller: owner,
                ctx_card,
                ctx_player,
                ev_card: u16::MAX,
                ev_ser: 0,
                ev_player: EMPTY,
                amount: 0,
                src_seq: u16::MAX,
                src_lim: 0,
                src_card: card_idx,
                ev_under: 0,
                own_exit: false,
                ev: EvFacts::NONE,
            });
        }
    }

    fn ping(&mut self, owner: u8, trigger: Trigger) {
        let slots: Vec<u8> = self.controlled_slots(owner).map(|s| s as u8).collect();
        for slot in slots {
            self.queue_trigger(slot, trigger, 0, owner);
        }
    }

    fn queue_trigger_filtered(&mut self, slot: u8, pred: impl Fn(Trigger) -> bool) {
        if !self.occupied[slot as usize] {
            return;
        }
        let card_idx = self.slots[slot as usize].card;
        let owner = self.slots[slot as usize].owner;
        let ability_len = self.db.cards[card_idx as usize].ability_len;
        let mut hits = [0u8; 4];
        let mut n = 0u8;
        for i in 0..ability_len {
            let ab = self.db.cards[card_idx as usize].abilities[i as usize];
            if ab.len > 0 && pred(ab.trigger) && n < 4 {
                hits[n as usize] = i;
                n += 1;
            }
        }
        for i in 0..n {
            self.push_bag(BagItem {
                slot,
                ability: hits[i as usize],
                controller: owner,
                ctx_card: card_idx,
                ctx_player: owner,
                ev_card: u16::MAX,
                ev_ser: 0,
                ev_player: EMPTY,
                amount: 0,
                src_seq: u16::MAX,
                src_lim: 0,
                src_card: card_idx,
                ev_under: 0,
                own_exit: false,
                ev: EvFacts::NONE,
            });
        }
    }

    fn push_bag(&mut self, mut item: BagItem) {
        // Every triggered ability whose condition is met goes into the bag (6.2.3), however many: the
        // bag spills to the heap past MAX_BAG (a 33rd used to be dropped, D07). Its count is a u16,
        // as a move names a waiting ability (`Move::Choose`); a u8 stopped the engine at the 256th,
        // which Core decks of two inks each (1.10.1.1) reach: Raging Storm ("Banish all
        // characters.") with four each of David Xanatos - Charismatic Leader, Babyhead - Leader of
        // Sid's Toys, The Headless Horseman - Terror of Sleepy Hollow and Mickey Mouse - True Friend
        // in play (Amber/Ruby), against four each of Donald Duck - Fred Honeywell, Belle - Snowfield
        // Strategist, Baloo - Laid-Back Bear and Big Nose - Lovesick Poet (Emerald/Sapphire), puts
        // 312 abilities in the bag (7.4.3: they "see" the cards leaving with their source). Only a
        // 65,536th waiting ability stops it, naming the limit.
        assert!(
            self.bag_len < u16::MAX,
            "bag full: {} triggered abilities already waiting, the most a move can name (bag_len and Move::Choose are u16; D07)",
            self.bag_len
        );
        if item.src_seq == u16::MAX && item.slot != EMPTY && (item.slot as usize) < MAX_SLOTS && self.occupied[item.slot as usize] {
            item.src_seq = self.slots[item.slot as usize].seq;
        }
        // The card the ability is of, by its name for limited uses (`Trail::lim_top`): the card on
        // top of its place, or the covered card whose listener is being queued (`Trail::push_lim`).
        // Its limit checks and counts that card's uses when it resolves (6.1.13.2), not those of a
        // card shifted onto it in the meantime (8.10.5, 5.1.1.6).
        if item.src_lim == 0 && item.slot != EMPTY && (item.slot as usize) < MAX_SLOTS {
            item.src_lim = if self.trail.push_lim != 0 { self.trail.push_lim } else { self.trail.lim_top[item.slot as usize] };
        }
        self.bag.put(self.bag_len as usize, item);
        self.bag_len += 1;
    }

    fn step_bag(&mut self) {
        if self.bag_len == 0 {
            self.bag_player = EMPTY;
            return;
        }
        if self.bag_player == EMPTY {
            self.bag_player = if self.count_bag(self.active) > 0 {
                self.active
            } else {
                1 - self.active
            };
        }
        let n = self.count_bag(self.bag_player);
        if n == 0 {
            let other = 1 - self.bag_player;
            self.bag_player = if self.count_bag(other) > 0 { other } else { EMPTY };
            return;
        }
        if n == 1 {
            if let Some(idx) = self.find_bag(self.bag_player) {
                self.resolve_bag_index(idx as u16);
            }
            return;
        }
        self.pending = Pending::Bag;
    }

    fn count_bag(&self, player: u8) -> u16 {
        // As wide as `bag_len`: a u8 count would wrap past 255 waiting abilities (256 read as 0).
        self.bag[..self.bag_len as usize]
            .iter()
            .filter(|b| b.controller == player)
            .count() as u16
    }

    fn find_bag(&self, player: u8) -> Option<usize> {
        self.bag[..self.bag_len as usize].iter().position(|b| b.controller == player)
    }

    fn legal_bag(&self, out: &mut MoveList) {
        let player = if self.bag_player == EMPTY { self.active } else { self.bag_player };
        for (i, item) in self.bag[..self.bag_len as usize].iter().enumerate() {
            if item.controller == player {
                out.push(Move::Choose(i as u16));
            }
        }
    }

    fn resolve_bag_choice(&mut self, choice: u16) {
        self.pending = Pending::None;
        self.resolve_bag_index(choice);
    }

    fn resolve_bag_index(&mut self, index: u16) {
        let index = index as usize;
        if index >= self.bag_len as usize {
            return;
        }
        let item = self.bag[index];
        for i in index..(self.bag_len as usize - 1) {
            self.bag[i] = self.bag[i + 1];
        }
        self.bag_len -= 1;
        self.bag_player = item.controller;
        if item.ability == 255 {
            if self.occupied[item.slot as usize] && self.slots[item.slot as usize].card == item.ctx_card {
                self.banish(item.slot);
            }
            return;
        }
        if item.ability == 253 {
            // Temporary Shift's delayed triggered ability is controlled by the player whose turn
            // put it in the bag (8.10.8.5): `self.frame` belongs to whatever resolved last. It is
            // about its own card (`ctx_card`) in the stack it was put in the bag for (`src_seq`).
            // Copies of one card in a stack each have their own (6.2.7.2), and the player picks
            // which resolves (7.7.4.2), so which copy returns: the one `queue_end` named
            // (`ev_ser`), wherever it is in the stack by then, on top or covered by a Shift since
            // (it returns from the middle: the official Attack of the Vine ruling, 1.1.4). It used
            // to take the first copy every time, so a covered copy's return could never resolve
            // before the top copy's (A46). A card no Shift covered here has no name (a second
            // base of a Duo or Combo Shift, `absorb_stack`): `queue_end` puts a stack's returns in
            // the bag in their cards' order, and a return takes only its own card out, so this one
            // is for the copy with as many unnamed ones of its card before it in the bag (`rank`).
            let rank = if item.ev_ser != 0 {
                0
            } else {
                self.bag[..index]
                    .iter()
                    .filter(|b| {
                        b.ability == 253 && b.slot == item.slot && b.src_seq == item.src_seq && b.ctx_card == item.ctx_card && b.ev_ser == 0
                    })
                    .count()
            };
            self.resolve_temp_shift(item.slot, item.controller, item.ctx_card, item.src_seq, item.ev_ser, rank);
            return;
        }
        if item.ability == 181 {
            // The ability's "if" is checked as it resolves (6.2.4) and may be about its event's
            // card (Jukebox, Spyglass Hat, Ariel - Collector of Oddities: "the item you played",
            // "it"), so `begin_lab_from` checks it with the event's card, that card's serial (which
            // card in the discard is "it", 6.1.6) and subject.
            self.frame.ev_card = item.ev_card;
            self.frame.ev_ser = item.ev_ser;
            self.frame.subject = item.ctx_player;
            self.begin_lab_from(item.controller, item.slot, item.ctx_card, item.src_seq, item.src_lim, item.own_exit, item.ev_under);
            self.frame.ev_card = item.ev_card;
            self.frame.ev_ser = item.ev_ser;
            self.frame.subject = item.ctx_player;
            self.frame.ev_player = item.ev_player;
            self.frame.ev_amount = item.amount;
            // An ability that a removal of damage triggers ("Whenever you remove damage from one
            // of your characters") counts "each 1 damage removed" from that removal: the "healed"
            // event's amount, the counters it took off (rules 1.9.2.3, 6.1.8; Isabela Madrigal -
            // Caring Cultivator; resolution.py `_execute`). A removal the ability makes itself
            // replaces it (`frame.removed`). Only a "healed" or a "damage_dealt" event carries an
            // amount, so a listener of "healed" that doesn't also listen to dealt damage was
            // triggered by a removal.
            let listen = self.db.lab.effects.get(item.ctx_card as usize).map_or(0, |e| e.listen.bits);
            if listen & (1 << EV_HEALED) != 0 && listen & (1 << EV_DAMAGE) == 0 {
                self.frame.removed = item.amount;
            }
            // "That location" is the one the trigger named (6.1.11), as recorded when the ability
            // was added to the bag (`ev_facts`), and kept up to date by `remember_location`.
            self.frame.ev = item.ev;
            return;
        }
        if item.ability == 182 {
            let ip = self.db.support_ip;
            self.start_frame(item.controller, item.slot, ip, ip + 1, false);
            // Support's "this character" is the supporter that quested (`push_bag` recorded its
            // `Perm::seq`), not whatever card is in that place when Support resolves (`support`).
            self.frame.src_seq = item.src_seq;
            return;
        }
        if item.ability == 254 {
            self.pull_discard(item.ctx_player, item.ctx_card);
            return;
        }
        // A native ability (`queue_trigger`; in Core only printed Support, rule 8.13.1) runs the
        // program of the card it is printed on (`src_card`), as it was put in the bag. A triggered
        // ability in the bag still resolves after its card left play (only Vanish says otherwise,
        // 8.14.2), and reads that card's last-known characteristics (6.7.7, `source_stat` with
        // `Frame::src_seq`). The card in the slot by then is not its card: a card put there after
        // it left play is a new card with its own abilities (7.1.6), and a card shifted onto it
        // doesn't gain its text (5.1.1.6, 8.10.5). The program used to come from the card in the
        // slot, or from `ctx_card` (0 for a quest) once the slot was empty, so a supporter's
        // Support ran another card's ability or none (D16).
        assert!(
            item.src_card != u16::MAX,
            "resolve_bag_index: native bag item {} of slot {} names no card (`BagItem::src_card`); only `queue_trigger` makes them",
            item.ability,
            item.slot
        );
        let card_idx = item.src_card;
        if card_idx as usize >= self.db.cards.len() {
            return;
        }
        let card = &self.db.cards[card_idx as usize];
        if item.ability >= card.ability_len {
            return;
        }
        let ab = card.abilities[item.ability as usize];
        if ab.len == 0 {
            return;
        }
        self.frame.sel[0] = item.slot;
        self.frame.sel_len = 1;
        // Stash ctx card in revealed[0] owner field via revealed buffer's first unused... use choice as ctx? 
        // Store ctx on the frame by overloading revealed when not looking.
        self.frame.revealed[0] = item.ctx_card;
        self.frame.revealed_owner = item.ctx_player;
        self.start_frame(item.controller, item.slot, ab.ip, ab.ip + ab.len, false);
        self.frame.revealed[0] = item.ctx_card;
        self.frame.revealed_owner = item.ctx_player;
        // Printed Support, like granted Support above, knows its supporter by `Perm::seq`, and so
        // does every ability of this path: its "this character" (`F_SELF`) and "other" (`F_OTHER`)
        // are the card that was in `item.slot` when it was put in the bag (`push_bag`), not a card
        // put into that slot later (7.1.6; `with_slot`, `slot_ok`).
        self.frame.src_seq = item.src_seq;
    }

    /// Temporary Shift's delayed triggered ability for `card`, put in the bag for the stack in
    /// `slot` (`seq`, its `Perm::seq` then) and controlled by `controller` (8.10.8.5): "At the end
    /// of your turn, if this card is in play, remove all damage from it and return only that card
    /// to your hand." Each Temporary Shift play created its own (6.2.7.2), for that card only, which
    /// is marked where it is: on top (`Perm::temp_shift`) or covered in the pile
    /// (`Perm::temp_under`). A covered card still returns, from the middle or the bottom of the
    /// stack, and the damage removed is the top character's (official Attack of the Vine ruling,
    /// 1.1.4). If the card has left the stack since, it is a new card (7.1.6) and its mark went with
    /// it: the ability does nothing (6.1.11.1).
    ///
    /// `name` says which copy of `card` it is: that physical card's name for its limited uses
    /// (`Trail::lim_top`, `Trail::lim_cov`) when `queue_end` put the ability in the bag. A copy
    /// no Shift covered here has none (0): it is then the `rank`-th unnamed copy of `card` with a
    /// return waiting, counted from the top, the top card first, then the pile in order
    /// (`queue_end`'s order; `resolve_bag_index`).
    fn resolve_temp_shift(&mut self, slot: u8, controller: u8, card: u16, seq: u16, name: u16, rank: usize) {
        if !self.occupied[slot as usize] || (seq != u16::MAX && self.slots[slot as usize].seq != seq) {
            return;
        }
        let perm = self.slots[slot as usize];
        // Where the card is: on top, or covered with its return waiting (None is the top). A copy
        // without a return of its own is never taken (6.1.11.1), nor another copy of the card;
        // with none left, the card has left the stack.
        let top = (perm.temp_shift != 0 && perm.card == card).then(|| (None, self.lim_id(slot)));
        let pile = (0..perm.under_len as usize)
            .filter(|&i| (perm.temp_under >> i) & 1 != 0 && perm.under[i] == card)
            .map(|i| (Some(i), self.pile_lim(slot, i)));
        let Some((covered, _)) = top.into_iter().chain(pile).filter(|&(_, n)| n == name).nth(rank) else {
            return;
        };
        let owner = perm.owner;
        let damage = perm.damage;
        self.slots[slot as usize].damage = 0;
        // Removing that damage is a removal (1.9.2.3) by the ability's controller from one of
        // their characters, announced with its amount while the card is still in play
        // (shift_rules.py `resolve_temporary_return`): "Whenever you remove damage from one of
        // your characters" abilities trigger (Grand Pabbie - Oldest and Wisest; Isabela Madrigal
        // - Caring Cultivator gains 1 lore for each 1 removed).
        if damage > 0 {
            self.note_removed(controller, slot, damage);
        }
        if let Some(i) = covered {
            // A covered card isn't in play (5.1.1.8), so it doesn't leave play: only that card
            // leaves the pile, with its mark (`remove_under`), and the top character stays
            // (shift_rules.py `resolve_temporary_return` pops it from `b.under`).
            // A covered card is faceup (a Shift base, 5.1.1.9): both players see it return. A
            // facedown one would be seen by its owner only, as it reaches their hand (7.3.2).
            let kn = self.remove_under(slot, i, Out::seen_by(Kn::only(owner), KNOW_HAND)).map_or(Kn::BOTH, |(_, _, kn)| kn);
            self.push_hand(owner, card, kn);
            return;
        }
        self.slots[slot as usize].temp_shift = 0;
        // The top card returns to its player's hand: it leaves play (7.4.1, 7.4.3; shift_rules.py
        // `resolve_temporary_return` removes the damage, then `_remember_departure` and queues its
        // "leaves" abilities), even when the card under it stays in play.
        self.announce_leave(slot);
        // shift_rules.py `resolve_temporary_return`: only the top card returns; the first card of
        // the pile, the covered one, is the top card again when it is faceup (8.10.8.5), with its
        // own delayed return if it has one waiting.
        if self.slots[slot as usize].under_len > 0 && self.slots[slot as usize].under_down & 1 == 0 {
            let mark = (self.slots[slot as usize].temp_under & 1) as u8;
            if let Some((next, _)) = self.lift_under(slot, 0) {
                self.slots[slot as usize].card = next;
                self.slots[slot as usize].temp_shift = mark;
                // The returning card becomes a new card (7.1.6); the card under it, on top again,
                // takes back its own name and uses (6.1.13.2; `uncover_slot_limits`).
                self.uncover_slot_limits(slot);
            }
            self.recount_statics();
        } else {
            // The first card of the pile is facedown (or there is no pile). Only the Temporary
            // card changes zones (8.10.8.5 "return only that card"): the pile's cards stay in the
            // Play zone (5.1.1.5), each faceup or facedown as it was (5.1.1.9, 5.1.1.10), and none
            // of them is in play any more, as a facedown card never is (5.1.1.10) and the cards
            // under it are under a card (5.1.1.8). They didn't change zones, so none is a new card
            // (7.1.6). The slot empties; they wait in their owner's `Player::play_rest`
            // (shift_rules.py `resolve_temporary_return` puts them in `s.limbo`, zone "play").
            // This used to empty the slot with the pile in it, so its cards were in no zone (A48).
            let rest = self.under_entries(slot);
            // The facts on its facedown cards stay with them (knowledge.rs; no rule reads them).
            let first = self.players[owner as usize].play_rest_len as usize;
            self.know_pile_to_rest(slot, owner, first);
            let p = &mut self.players[owner as usize];
            for (under, down) in rest {
                let n = p.play_rest_len as usize;
                // Never reached: they are this player's own cards, at most MAX_ZONE (D07).
                assert!(n < MAX_ZONE, "Play zone table full: {n} cards already left there by player {owner} (MAX_ZONE)");
                p.play_rest[n] = under;
                if down {
                    p.play_rest_down |= 1u64 << n;
                } else {
                    p.play_rest_down &= !(1u64 << n);
                }
                p.play_rest_len += 1;
            }
            self.vacate(slot);
        }
        // The Temporary card was on top, faceup: both players see it return.
        self.push_hand(owner, card, Kn::BOTH);
    }

    fn start_frame(&mut self, controller: u8, source: u8, ip: u16, end: u16, action: bool) {
        if self.winning_turn_foreign_controller(controller) {
            self.winning_turn_block();
            return;
        }
        if end <= ip || ip as usize >= self.db.program.len() {
            return;
        }
        let ctx_card = self.frame.revealed[0];
        let ctx_player = self.frame.revealed_owner;
        self.frame = Frame::inactive();
        // CardNet's bookkeeping: a new ability has picked nothing yet; no rule reads it.
        self.cardnet_frame_start();
        self.frame.active = true;
        self.frame.ip = ip;
        self.frame.end = end;
        self.frame.controller = controller;
        self.frame.source = source;
        self.frame.resolving_action = action;
        self.frame.revealed[0] = ctx_card;
        self.frame.revealed_owner = ctx_player;
    }

    fn run_frame(&mut self) {
        if self.frame.lab {
            self.run_lab();
            return;
        }
        let mut steps = 0;
        while self.frame.active && self.pending == Pending::None && self.outcome == Outcome::Ongoing {
            // Rule 6.5.7: as in `run_lab`, an owed replacement choice comes before the next step.
            if self.ask_replacement() {
                break;
            }
            // An effect resolves in full (1.7.2; an action's effect, 6.7.1.2): this used to end the
            // effect silently after 48 steps (D07). A program of this path only jumps forward (the
            // compiler emits `Optional` and `If` skips, never `Goto` or `ChooseBranch`), and an
            // instruction repeats (`Flow::Stay`) only after taking a choice, then asks for the
            // next one, which ends this call: a call runs each instruction of its frame at most
            // once, plus that repeat and the step that asks. Core cards run only Support here (one
            // instruction, 8.13.1). A program still going after `LAB_STEPS_MAX` steps loops (a
            // hand-made backward `Goto`), and the engine stops on it, as `run_lab` does.
            steps += 1;
            assert!(
                steps <= LAB_STEPS_MAX,
                "run_frame: an effect ran {LAB_STEPS_MAX} steps without a choice (a looping program?); effects must fully resolve (1.7.2)"
            );
            if self.frame.ip >= self.frame.end || self.frame.ip as usize >= self.db.program.len() {
                self.frame.active = false;
                break;
            }
            let instr = self.db.program[self.frame.ip as usize];
            match self.step(instr) {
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
    }

    fn step(&mut self, instr: Instr) -> Flow {
        if !self.winning_turn_instr_allowed(instr) {
            self.winning_turn_block();
            return Flow::Cont;
        }
        match instr {
            Instr::Draw(who, n) => {
                for p in self.who_players(who) {
                    self.draw_n(p, n);
                }
                Flow::Cont
            }
            Instr::GainLore(who, n) => {
                for p in self.who_players(who) {
                    self.gain_lore(p, n as i16);
                }
                Flow::Cont
            }
            Instr::DealChosen(amount, filt) => self.with_slot(filt, false, |game, slot| {
                game.damage(slot, amount);
                game.note_vanish(slot);
            }),
            Instr::DealEach(amount, filt) => {
                let slots = self.matching_slots(filt);
                for s in slots {
                    self.damage(s, amount);
                }
                Flow::Cont
            }
            Instr::BanishChosen(filt) => self.with_slot(filt, false, |game, slot| {
                game.note_vanish(slot);
                game.banish(slot);
            }),
            Instr::BanishEach(filt) => {
                // They leave play together (rule 7.4.3).
                let slots = self.matching_slots(filt);
                self.banish_together(&slots, &[]);
                Flow::Cont
            }
            Instr::ExertChosen(filt) => self.with_slot(filt, false, |game, slot| {
                game.slots[slot as usize].exerted = 1;
                game.frame_push_sel(slot);
                game.note_vanish(slot);
            }),
            Instr::ExertUpTo(n, filt) => self.pick_up_to(n, filt, true),
            Instr::ReadyChosen(filt) => self.with_slot(filt, false, |game, slot| {
                game.slots[slot as usize].exerted = 0;
                game.frame_push_sel(slot);
            }),
            Instr::ReadyEach(filt) => {
                for s in self.matching_slots(filt) {
                    self.slots[s as usize].exerted = 0;
                    self.frame_push_sel(s);
                }
                Flow::Cont
            }
            Instr::HealChosen(n, filt) => self.with_slot(filt, true, |game, slot| {
                let d = game.slots[slot as usize].damage;
                let heal = n.min(d);
                game.slots[slot as usize].damage = d - heal;
            }),
            Instr::HealEach(n, filt) => {
                for s in self.matching_slots(filt) {
                    let d = self.slots[s as usize].damage;
                    self.slots[s as usize].damage = d.saturating_sub(n);
                }
                Flow::Cont
            }
            Instr::BuffChosen(stat, amt, dur, filt) => self.with_slot(filt, false, |game, slot| {
                game.apply_buff(slot, stat, amt, dur);
            }),
            Instr::BuffEach(stat, amt, dur, filt) => {
                let slots = self.matching_slots(filt);
                for s in slots {
                    self.apply_buff(s, stat, amt, dur);
                }
                Flow::Cont
            }
            Instr::GrantChosen(grant, dur, filt) => self.with_slot(filt, false, |game, slot| {
                game.apply_grant(slot, grant, dur);
            }),
            Instr::BounceChosen(filt) => self.with_slot(filt, false, |game, slot| {
                game.note_vanish(slot);
                game.bounce(slot);
            }),
            Instr::InkwellChosen(filt, exerted) => self.with_slot(filt, false, |game, slot| {
                game.note_vanish(slot);
                game.announce_leave(slot);
                game.to_inkwell(slot, exerted);
            }),
            Instr::InkwellSelf(exerted) => {
                if self.occupied.get(self.frame.source as usize).copied().unwrap_or(false) {
                    self.announce_leave(self.frame.source);
                    self.to_inkwell(self.frame.source, exerted);
                } else if self.frame.revealed[0] != 0 {
                    // Engine-only path (no Core card runs it): nobody is credited with the card.
                    self.push_ink(self.frame.controller, self.frame.revealed[0], exerted, Kn::NONE);
                    self.frame.revealed[0] = 0;
                }
                Flow::Cont
            }
            Instr::TopInkwell { exerted } => {
                // Facedown from the top of the deck (7.5.6): only a player who knew that card follows it.
                if let Some((card, kn)) = self.pop_deck(self.frame.controller, Out::unseen(KNOW_INK)) {
                    self.push_ink(self.frame.controller, card, exerted, kn);
                }
                Flow::Cont
            }
            Instr::InkHandAny => {
                if !self.frame.choice_ready {
                    self.pending = Pending::Hand {
                        player: self.frame.controller,
                        kind: Kind::Any,
                        optional: false,
                        max_cost: 255,
                    };
                    self.choosing = true;
                    return Flow::Wait;
                }
                if !self.frame.declined {
                    // By an effect, not revealed (4.2.3.2, 7.5.6): only its owner sees which card.
                    if let Some(card) = self.take_hand(self.frame.controller, self.frame.choice as u8, Out::unseen(KNOW_INK)) {
                        self.push_ink(self.frame.controller, card, false, Kn::only(self.frame.controller));
                    }
                }
                Flow::Cont
            }
            Instr::DiscardChosen(who, n) => {
                let player = match who {
                    Who::Opponent => 1 - self.frame.controller,
                    _ => self.frame.controller,
                };
                self.discard_n(player, n)
            }
            Instr::DiscardHandDraw(n) => {
                let first = self.frame.controller;
                for p in [first, 1 - first] {
                    while self.players[p as usize].hand_len > 0 {
                        self.discard_from_hand(p, self.players[p as usize].hand_len - 1);
                    }
                    self.draw_n(p, n);
                }
                Flow::Cont
            }
            Instr::LookReveal { n, kind } => self.look(n, LookMode::Reveal(kind)),
            Instr::LookPickHand { n } => self.look(n, LookMode::PickHand),
            Instr::ChooseTop { n } => self.look(n, LookMode::Top),
            Instr::ReturnDiscard(kind) => {
                if !self.frame.choice_ready {
                    self.pending = Pending::Discard {
                        player: self.frame.controller,
                        kind,
                    };
                    self.choosing = true;
                    return Flow::Wait;
                }
                if !self.frame.declined {
                    self.take_discard_index(self.frame.controller, self.frame.choice as u8);
                }
                Flow::Cont
            }
            Instr::NextDiscount { amt, kind } => {
                self.push_reduction(Reduction { player: self.frame.controller, amt, kind, filt: 0, shift_only: false, name: 0 });
                Flow::Cont
            }
            Instr::PlayFree { max_cost } => {
                if !self.frame.choice_ready {
                    self.pending = Pending::Hand {
                        player: self.frame.controller,
                        kind: Kind::Character,
                        optional: true,
                        max_cost,
                    };
                    self.choosing = true;
                    return Flow::Wait;
                }
                if !self.frame.declined {
                    let hand = self.frame.choice as u8;
                    let saved_active = self.active;
                    self.active = self.frame.controller;
                    self.do_play(hand, How::Cast { exerted: false }, true);
                    self.active = saved_active;
                }
                Flow::Cont
            }
            Instr::MarkCantQuest => {
                self.mark_sel(|p| p.cant_quest = 1);
                Flow::Cont
            }
            Instr::MarkCantReady => {
                self.mark_sel(|p| p.cant_ready = 1);
                Flow::Cont
            }
            Instr::MarkCantQuestNext => {
                self.mark_sel(|p| p.cant_quest_next = 1);
                Flow::Cont
            }
            Instr::DamageYoursThenOther { n } => self.damage_chain(n),
            Instr::Support => self.support(),
            Instr::BanishSelfOrBounceAnother => self.banish_or_bounce(),
            Instr::Optional { else_ip } => {
                if !self.frame.choice_ready {
                    self.pending = Pending::YesNo;
                    self.choosing = true;
                    return Flow::Wait;
                }
                if self.frame.declined {
                    Flow::Jump(else_ip)
                } else {
                    Flow::Cont
                }
            }
            Instr::If { cond, else_ip } => {
                if self.cond(cond) {
                    Flow::Cont
                } else {
                    Flow::Jump(else_ip)
                }
            }
            Instr::ChooseBranch { else_ip } => {
                if !self.frame.choice_ready {
                    self.pending = Pending::Branch;
                    self.choosing = true;
                    return Flow::Wait;
                }
                if self.frame.choice == 0 {
                    Flow::Cont
                } else {
                    Flow::Jump(else_ip)
                }
            }
            Instr::Goto(ip) => Flow::Jump(ip),
            Instr::GainDrops(n) => {
                self.players[self.frame.controller as usize].ink_drops =
                    self.players[self.frame.controller as usize].ink_drops.saturating_add(n);
                Flow::Cont
            }
            Instr::Mill(n) => {
                for _ in 0..n {
                    if let Some((card, _)) = self.pop_deck(self.frame.controller, Out::PUBLIC) {
                        self.push_discard(self.frame.controller, card);
                    }
                }
                Flow::Cont
            }
            // Damage put on a card is not dealt (1.9.2.2; the glossary's "damage counter": no Resist,
            // no modification of damage dealt), but the card still takes it (1.9.3), so the
            // replacements of damage it would take apply (6.5: Lilo - Bundled Up) and it is
            // announced as taken, as the lab's put damage (`lab_hurt_ex` with `put`) does. These
            // legacy instructions used to add the counters bare (D13 item 6).
            Instr::PutDamageChosen(amount, filt) => self.with_slot(filt, false, |game, slot| {
                game.lab_deal_calculated(slot, 0, amount, false);
                game.note_vanish(slot);
            }),
            Instr::PutDamageEach(amount, filt) => {
                for s in self.matching_slots(filt) {
                    self.lab_deal_calculated(s, 0, amount, false);
                }
                Flow::Cont
            }
            Instr::BanishSelf => {
                if self.occupied.get(self.frame.source as usize).copied().unwrap_or(false) {
                    self.banish(self.frame.source);
                }
                Flow::Cont
            }
            Instr::ExertAllInk => {
                let p = &mut self.players[self.frame.controller as usize];
                p.ink_exerted = p.ink_len;
                Flow::Cont
            }
            Instr::BottomChosen(filt) => self.with_slot(filt, false, |game, slot| {
                game.to_deck_bottom(slot);
            }),
            Instr::RevealKeep { kind } => {
                let owner = self.frame.controller;
                // Revealed (6.1.14.1): both players see it wherever it goes.
                if let Some((card, kn)) = self.pop_deck(owner, Out::PUBLIC) {
                    if self.db.cards[card as usize].kind_matches(kind) {
                        self.push_hand(owner, card, kn);
                    } else {
                        self.put_bottom(owner, card, kn);
                    }
                }
                Flow::Cont
            }
            Instr::LookTopRestBottom { n } => self.look_top_rest_bottom(n),
            Instr::OpponentExerts => {
                let mut filt = Filt::opposing_chars();
                filt.flags |= F_READY;
                self.with_slot(filt, false, |game, slot| {
                    game.slots[slot as usize].exerted = 1;
                })
            }
            Instr::OpponentDiscards => {
                self.discard_n(1 - self.frame.controller, 1)
            }
            Instr::MarkCantChallenge => {
                self.mark_sel(|p| p.cant_challenge = 1);
                Flow::Cont
            }
        }
    }

    fn look_top_rest_bottom(&mut self, n: u8) -> Flow {
        if self.frame.revealed_len == 0 && !self.frame.choice_ready {
            let owner = self.frame.controller;
            let mut got = 0;
            // Engine-only look (no Core card runs it; `Frame::revealed`): its cards are not
            // followed (knowledge.rs, `KNOW_GONE`), and they leave the top together.
            self.know_together(owner, |g| {
                for _ in 0..n {
                    if let Some((card, _)) = g.pop_deck(owner, Out::unseen(KNOW_GONE)) {
                        if got < 8 {
                            g.frame.revealed[got] = card;
                            got += 1;
                        }
                    }
                }
            });
            self.frame.revealed_len = got as u8;
            self.frame.revealed_owner = owner;
            if got == 0 {
                return Flow::Cont;
            }
        }
        if !self.frame.choice_ready {
            self.pending = Pending::TopCard;
            self.choosing = true;
            return Flow::Wait;
        }
        let owner = self.frame.revealed_owner;
        let i = (self.frame.choice as usize).min(self.frame.revealed_len.saturating_sub(1) as usize);
        let chosen = self.frame.revealed[i];
        for k in 0..self.frame.revealed_len {
            let card = self.frame.revealed[k as usize];
            if k as usize != i {
                self.put_bottom(owner, card, Kn::NONE);
            }
        }
        self.put_top(owner, chosen, Kn::NONE);
        self.frame.revealed_len = 0;
        Flow::Cont
    }

    fn to_deck_bottom(&mut self, slot: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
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

    fn with_slot(&mut self, filt: Filt, optional: bool, apply: impl FnOnce(&mut Self, u8)) -> Flow {
        if filt.flags & F_SELF != 0 {
            // "This character" is the ability's own card while it is still in play (`live_src`,
            // the frame's `src_seq`): a card put into its slot after it left play is another card
            // (7.1.6), and the effect has nothing to act on.
            let slot = self.frame.source;
            if self.live_src(slot) {
                apply(self, slot);
            }
            return Flow::Cont;
        }
        if !self.frame.choice_ready {
            self.pending = Pending::Slots { filt, optional };
            self.choosing = true;
            return Flow::Wait;
        }
        if !self.frame.declined {
            if let Some(slot) = self.nth_match(filt, self.frame.choice) {
                apply(self, slot);
            }
        }
        Flow::Cont
    }

    fn pick_up_to(&mut self, n: u8, filt: Filt, exert: bool) -> Flow {
        if self.frame.multi == 0 {
            self.frame.multi = 1;
            self.frame.picks_left = n;
            self.frame.sel_len = 0;
        }
        if self.frame.picks_left == 0 {
            self.frame.multi = 0;
            return Flow::Cont;
        }
        if !self.frame.choice_ready {
            self.pending = Pending::Slots { filt, optional: true };
            self.choosing = true;
            return Flow::Wait;
        }
        if self.frame.declined {
            self.frame.multi = 0;
            return Flow::Cont;
        }
        if let Some(slot) = self.nth_match_excluding(filt, self.frame.choice) {
            if exert {
                self.slots[slot as usize].exerted = 1;
            }
            self.frame_push_sel(slot);
            self.frame.picks_left = self.frame.picks_left.saturating_sub(1);
        } else {
            self.frame.multi = 0;
            return Flow::Cont;
        }
        if self.frame.picks_left == 0 {
            self.frame.multi = 0;
            Flow::Cont
        } else {
            Flow::Stay
        }
    }

    fn discard_n(&mut self, player: u8, n: u8) -> Flow {
        if self.frame.multi == 0 {
            self.frame.multi = 2;
            self.frame.picks_left = n;
            // engine.py `discard_choice`: `discarded_cards` is the cards of this discard.
            self.frame.disc_n = 0;
        }
        if self.frame.picks_left == 0 || self.players[player as usize].hand_len == 0 {
            // No card discarded (an empty hand, or a computed 0): the effect didn't happen (6.1.1).
            if self.frame.picks_left > 0 || n == 0 {
                self.frame.lim_unres = true;
            }
            self.frame.multi = 0;
            return Flow::Cont;
        }
        if !self.frame.choice_ready {
            self.pending = Pending::Hand {
                player,
                kind: Kind::Any,
                optional: false,
                max_cost: 255,
            };
            self.choosing = true;
            return Flow::Wait;
        }
        if !self.frame.declined {
            if let Some((card, ser)) = self.discard_from_hand(player, self.frame.choice as u8) {
                // Every card is counted; the serials of the first `disc_ser.len()` are kept, and
                // "discarded this way" stops the engine if it is asked after more (`discarded_this_way`).
                // A fifth used to be left out silently (D07).
                if let Some(slot) = self.frame.disc_ser.get_mut(self.frame.disc_n as usize) {
                    *slot = ser;
                }
                self.frame.disc_n = self.frame.disc_n.saturating_add(1);
                self.note_discarded(player, card, ser);
            }
        }
        self.frame.picks_left = self.frame.picks_left.saturating_sub(1);
        // Fewer cards than the text says because the hand ran out: as much as possible (1.2.3).
        if self.frame.picks_left == 0 || self.players[player as usize].hand_len == 0 {
            self.frame.multi = 0;
            Flow::Cont
        } else {
            Flow::Stay
        }
    }

    /// The discard serials of the cards this ability's last discard choice put into a discard
    /// (`discard_n`; Python `discarded_cards`), for "discarded this way" (`BOUND_DISCARDED`,
    /// `pr_exact_ok`). The frame keeps the first `Frame::disc_ser.len()`: a discard of more cards
    /// stops the engine here, naming the limit, rather than answer for only some of them (D07). No
    /// Core card asks after more than one (Tiana - Party Hostess's IDEAL VENUE discards 1); a
    /// discard of more is fine as long as nothing asks.
    fn discarded_this_way(&self) -> &[u16] {
        let n = self.frame.disc_n as usize;
        assert!(
            n <= self.frame.disc_ser.len(),
            "\"discarded this way\" after a discard of {n} cards: the effect frame keeps the first {} (Frame::disc_ser; D07)",
            self.frame.disc_ser.len()
        );
        &self.frame.disc_ser[..n]
    }

    fn look(&mut self, n: u8, mode: LookMode) -> Flow {
        if self.frame.revealed_len == 0 && !self.frame.choice_ready && self.frame.multi == 0 {
            let owner = self.frame.controller;
            let mut got = 0;
            // Engine-only look (no Core card runs it; `Frame::revealed`): its cards are not
            // followed (knowledge.rs, `KNOW_GONE`), and they leave the top together.
            self.know_together(owner, |g| {
                for _ in 0..n {
                    if let Some((card, _)) = g.pop_deck(owner, Out::unseen(KNOW_GONE)) {
                        if got < 8 {
                            g.frame.revealed[got] = card;
                            got += 1;
                        } else {
                            g.put_bottom(owner, card, Kn::NONE);
                        }
                    }
                }
            });
            self.frame.revealed_len = got as u8;
            self.frame.revealed_owner = owner;
            if got == 0 {
                return Flow::Cont;
            }
        }
        match mode {
            LookMode::Reveal(kind) => {
                let any = (0..self.frame.revealed_len).any(|i| {
                    self.db.cards[self.frame.revealed[i as usize] as usize].kind_matches(kind)
                });
                if !any {
                    self.revealed_to_bottom();
                    return Flow::Cont;
                }
                if !self.frame.choice_ready {
                    self.pending = Pending::Reveal { kind, optional: true };
                    self.choosing = true;
                    return Flow::Wait;
                }
                if self.frame.declined {
                    self.revealed_to_bottom();
                } else {
                    let i = self.frame.choice as usize;
                    if i < self.frame.revealed_len as usize {
                        let card = self.frame.revealed[i];
                        if self.db.cards[card as usize].kind_matches(kind) {
                            self.push_hand(self.frame.revealed_owner, card, Kn::only(self.frame.revealed_owner));
                            self.frame.revealed[i] = EMPTY as u16;
                        }
                    }
                    self.revealed_to_bottom();
                }
                Flow::Cont
            }
            LookMode::PickHand => {
                if !self.frame.choice_ready {
                    self.pending = Pending::TopCard;
                    self.choosing = true;
                    return Flow::Wait;
                }
                let i = (self.frame.choice as usize).min(self.frame.revealed_len as usize - 1);
                let card = self.frame.revealed[i];
                self.push_hand(self.frame.revealed_owner, card, Kn::only(self.frame.revealed_owner));
                self.frame.revealed[i] = EMPTY as u16;
                self.revealed_to_bottom();
                Flow::Cont
            }
            LookMode::Top => {
                if !self.frame.choice_ready {
                    self.pending = Pending::TopCard;
                    self.choosing = true;
                    return Flow::Wait;
                }
                let i = self.frame.choice as usize;
                let owner = self.frame.revealed_owner;
                let chosen = if i < self.frame.revealed_len as usize {
                    self.frame.revealed[i]
                } else {
                    0
                };
                let revealed = self.frame.revealed;
                let nreveal = self.frame.revealed_len;
                // Back on top together (knowledge.rs, `know_together`).
                self.know_together(owner, |g| {
                    for k in 0..nreveal {
                        if k as usize != i {
                            g.put_top(owner, revealed[k as usize], Kn::NONE);
                        }
                    }
                    if i < nreveal as usize {
                        g.put_top(owner, chosen, Kn::NONE);
                    }
                });
                self.frame.revealed_len = 0;
                Flow::Cont
            }
        }
    }

    fn damage_chain(&mut self, n: u8) -> Flow {
        if self.frame.multi == 0 {
            if !self.frame.choice_ready {
                self.pending = Pending::Slots {
                    filt: Filt::your_chars(),
                    optional: false,
                };
                self.choosing = true;
                return Flow::Wait;
            }
            if let Some(slot) = self.nth_match(Filt::your_chars(), self.frame.choice) {
                self.damage(slot, n);
                self.frame_push_sel(slot);
            }
            self.frame.multi = 3;
            self.clear_choice();
            return Flow::Stay;
        }
        if !self.frame.choice_ready {
            let mut f = Filt::chars();
            f.flags |= F_OTHER;
            self.pending = Pending::Slots { filt: f, optional: false };
            self.choosing = true;
            return Flow::Wait;
        }
        let mut f = Filt::chars();
        f.flags |= F_OTHER;
        if let Some(slot) = self.nth_match_excluding(f, self.frame.choice) {
            self.damage(slot, n);
            self.note_vanish(slot);
        }
        self.frame.multi = 0;
        Flow::Cont
    }

    fn support(&mut self) -> Flow {
        // Support's "another chosen character" is a choice (Python: an op with the selector
        // `another_character`, `targets(required=True)`): an opposing character its opponents
        // must choose if able is the only choice while it is a legal one (John Smith - Undaunted
        // Protector, 6.7.3).
        if !self.frame.choice_ready {
            let mut f = Filt::chars();
            f.flags |= F_OTHER | F_REQUIRED;
            self.pending = Pending::Slots { filt: f, optional: true };
            self.choosing = true;
            return Flow::Wait;
        }
        if !self.frame.declined {
            let mut f = Filt::chars();
            f.flags |= F_OTHER | F_REQUIRED;
            if let Some(slot) = self.nth_match(f, self.frame.choice) {
                // Python runs Support as an op with a selector: the character is chosen
                // (`record_chosen`; Flynn Rider - High-Climbing Rogue sees an opponent's Support),
                // then "support_chosen" is announced, its player the character's owner and
                // `by_owner` the Support's (Rapunzel - Ready for Adventure: "Whenever one of your
                // characters is chosen for Support"). The pick is a choice: Support's text says
                // "another chosen character" (8.13.1), so it goes through `note_pick` with an op
                // whose text chooses (no `F_NO_CHOICE`) and no "this character" selector.
                let controller = self.frame.controller;
                self.note_pick(crate::lab::LabOp::default(), 0, controller, slot);
                if self.occupied[slot as usize] {
                    let detail = EvDetail { by: controller, ..NO_DETAIL };
                    self.note_with(EV_SUPPORT, self.slots[slot as usize].owner, slot, detail);
                }
                // 8.13.1, "add this character's ¤": the supporter's ¤ while it is in play; once it
                // has left play (another of its quest abilities resolved first, 7.7.4.2), its last
                // known ¤ from before it left (6.7.7, the departure snapshot). A card that took its
                // place is a different card (7.1.6) whose ¤ is never read (`source_stat`, with
                // `Frame::src_seq` set by `resolve_bag_index`). It used to add 0 once the place
                // was empty, or the new card's ¤.
                let bonus = self.source_stat(self.frame.source, 1).max(0) as i8;
                if self.occupied[slot as usize] {
                    self.slots[slot as usize].str_mod = self.slots[slot as usize].str_mod.saturating_add(bonus);
                }
            }
        }
        Flow::Cont
    }

    fn banish_or_bounce(&mut self) -> Flow {
        if self.frame.multi == 0 {
            if !self.frame.choice_ready {
                self.pending = Pending::Branch;
                self.choosing = true;
                return Flow::Wait;
            }
            if self.frame.choice == 0 {
                if self.occupied.get(self.frame.source as usize).copied().unwrap_or(false) {
                    self.banish(self.frame.source);
                }
                return Flow::Cont;
            }
            self.frame.multi = 4;
            self.clear_choice();
            return Flow::Stay;
        }
        if !self.frame.choice_ready {
            let mut f = Filt::your_chars();
            f.flags |= F_OTHER;
            self.pending = Pending::Slots { filt: f, optional: false };
            self.choosing = true;
            return Flow::Wait;
        }
        let mut f = Filt::your_chars();
        f.flags |= F_OTHER;
        if let Some(slot) = self.nth_match(f, self.frame.choice) {
            self.bounce(slot);
        }
        self.frame.multi = 0;
        Flow::Cont
    }

    fn cond(&self, cond: Cond) -> bool {
        let p = self.frame.controller;
        let source = self.frame.source;
        match cond {
            Cond::OtherCharsAtLeast(n) => {
                self.controlled_slots(p)
                    .filter(|s| self.is_character(*s as u8) && *s as u8 != source)
                    .count()
                    >= n as usize
            }
            Cond::InkwellAtLeast(n) => self.players[p as usize].ink_len >= n,
            Cond::HandAtLeast(n) => self.players[p as usize].hand_len >= n,
            Cond::NoDamageOnSource => {
                self.occupied.get(source as usize).copied().unwrap_or(false) && self.slots[source as usize].damage == 0
            }
            Cond::DamageAtLeast(n) => {
                self.occupied.get(source as usize).copied().unwrap_or(false) && self.slots[source as usize].damage >= n
            }
            Cond::SourceAtLocation => {
                self.occupied.get(source as usize).copied().unwrap_or(false) && self.slots[source as usize].at != EMPTY
            }
            Cond::ControllerHasItem => self.controls_item(p),
            Cond::NamedCharInPlay(name) => (0..MAX_SLOTS).any(|s| {
                self.occupied[s]
                    && self.is_character(s as u8)
                    && self.db.cards[self.slots[s].card as usize].has_name(name)
            }),
            Cond::FirstTurnAndNotStarting => self.turn == 1 && p != self.starting,
            Cond::OpponentHasMoreCards => {
                self.players[(1 - p) as usize].hand_len > self.players[p as usize].hand_len
            }
        }
    }

    fn who_players(&self, who: Who) -> Vec<u8> {
        match who {
            Who::Controller => vec![self.frame.controller],
            Who::Opponent => vec![1 - self.frame.controller],
            Who::Each => vec![self.frame.controller, 1 - self.frame.controller],
        }
    }

    fn damage(&mut self, slot: u8, amount: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        // damage_rules.py `ability_damage_rows`: dealt damage to a character that can't be dealt
        // damage is 0 (Chief Bogo - Calling the Shots, during your turn).
        if self.lab_forbids(slot, LAB_NO_DAMAGE) {
            return;
        }
        let resist = self.resist_of(slot).max(0) as u8;
        // Its replacements (Lilo - Bundled Up, a damage barrier) apply as to any dealt damage.
        let taken = self.replace_damage(slot, amount.saturating_sub(resist), amount).unwrap_or(0);
        if taken == 0 {
            return;
        }
        self.slots[slot as usize].damage = self.slots[slot as usize].damage.saturating_add(taken);
        // Rule 1.8.1.4, second clause, as for the lab's damage (`lab_deal_calculated`): the card
        // took this damage from the resolving ability, a character's when its source is one
        // (D13 item 1's residual on this native path; no Core card runs it).
        self.note_hurt_by(slot);
        self.note_damaged(slot);
    }

    /// Python's "damage" event for a card that just took damage counters (events.py `_emit`):
    /// its player is the card's owner, so "an opposing character took damage this turn" (Marie -
    /// Caught in the Act, `pr_history_count`) counts it, from a challenge or an ability alike.
    fn note_damaged(&mut self, slot: u8) {
        if self.occupied[slot as usize] {
            self.note(EV_DAMAGED, self.slots[slot as usize].owner, slot);
        }
    }

    fn note_vanish(&mut self, slot: u8) {
        if !self.frame.resolving_action || !self.occupied[slot as usize] {
            return;
        }
        if self.slots[slot as usize].owner == self.frame.controller {
            return;
        }
        if self.flags(slot) & KW_VANISH == 0 {
            return;
        }
        self.push_bag(BagItem {
            slot,
            ability: 255,
            controller: self.slots[slot as usize].owner,
            ctx_card: self.slots[slot as usize].card,
            ctx_player: self.slots[slot as usize].owner,
            ev_card: u16::MAX,
            ev_ser: 0,
            ev_player: EMPTY,
            amount: 0,
            src_seq: u16::MAX,
            src_lim: 0,
            src_card: u16::MAX,
            ev_under: 0,
            own_exit: false,
            ev: EvFacts::NONE,
        });
    }

    fn apply_buff(&mut self, slot: u8, stat: Stat, amt: i8, dur: Dur) {
        if !self.occupied[slot as usize] {
            return;
        }
        let caster = self.frame.controller as usize;
        match (stat, dur) {
            (Stat::Strength, Dur::ThisTurn) => {
                self.slots[slot as usize].str_mod = self.slots[slot as usize].str_mod.saturating_add(amt)
            }
            (Stat::Willpower, Dur::ThisTurn) => {
                self.slots[slot as usize].wp_mod = self.slots[slot as usize].wp_mod.saturating_add(amt)
            }
            (Stat::Lore, Dur::ThisTurn) => {
                self.slots[slot as usize].lore_mod = self.slots[slot as usize].lore_mod.saturating_add(amt)
            }
            (Stat::Strength, Dur::UntilYourNextStart) => {
                self.slots[slot as usize].str_long[caster] =
                    self.slots[slot as usize].str_long[caster].saturating_add(amt)
            }
            (Stat::Willpower, Dur::UntilYourNextStart) => {
                self.slots[slot as usize].wp_long[caster] =
                    self.slots[slot as usize].wp_long[caster].saturating_add(amt)
            }
            (Stat::Lore, Dur::UntilYourNextStart) => {
                self.slots[slot as usize].lore_long[caster] =
                    self.slots[slot as usize].lore_long[caster].saturating_add(amt)
            }
            (stat, Dur::TheirNextTurn) => {
                // "During their next turn" applies only within the target's player's next turn
                // (rule 6.1.13.1), from its Ready step's 3.2.1.2 to its end (3.4.1.2): a timed row
                // that waits for that turn, as a lab grant's (`push_aura_row`). It was kept in
                // `str_long`/`wp_long`/`lore_long[owner]`, which applied at once and ended at that
                // turn's Ready step, the reverse of the period (D15). No card reaches it: no card
                // text gives a stat change "during their next turn".
                let owner = self.slots[slot as usize].owner;
                let code = match stat {
                    Stat::Strength => 1,
                    Stat::Willpower => 2,
                    Stat::Lore => 3,
                };
                self.push_aura_row(slot, code, amt, 0, 0, 3, owner);
            }
        }
    }

    fn apply_grant(&mut self, slot: u8, grant: KwGrant, dur: Dur) {
        if !self.occupied[slot as usize] {
            return;
        }
        let bit = match grant {
            KwGrant::Rush => KW_RUSH,
            KwGrant::Evasive => KW_EVASIVE,
            KwGrant::Ward => KW_WARD,
            KwGrant::Bodyguard => KW_BODYGUARD,
            KwGrant::Support => KW_SUPPORT,
            KwGrant::Reckless => KW_RECKLESS,
            KwGrant::Alert => KW_ALERT,
            KwGrant::Adventurous => KW_ADVENTUROUS,
            KwGrant::Challenger(n) => {
                match dur {
                    Dur::ThisTurn => {
                        self.slots[slot as usize].challenger_turn =
                            self.slots[slot as usize].challenger_turn.saturating_add(n)
                    }
                    Dur::TheirNextTurn => {
                        self.slots[slot as usize].challenger_next =
                            self.slots[slot as usize].challenger_next.saturating_add(n)
                    }
                    Dur::UntilYourNextStart => {
                        self.slots[slot as usize].challenger_turn =
                            self.slots[slot as usize].challenger_turn.saturating_add(n)
                    }
                }
                return;
            }
            KwGrant::Resist(n) => {
                match dur {
                    Dur::ThisTurn => {
                        self.slots[slot as usize].resist_turn =
                            self.slots[slot as usize].resist_turn.saturating_add(n)
                    }
                    Dur::UntilYourNextStart => {
                        let c = self.frame.controller as usize;
                        self.slots[slot as usize].resist_long[c] =
                            self.slots[slot as usize].resist_long[c].saturating_add(n)
                    }
                    Dur::TheirNextTurn => {
                        // Within the target's player's next turn only (6.1.13.1; D15): a timed
                        // row waiting for that turn (`push_aura_row`), which `resist_of` reads
                        // once it applies (`lab_aura_sum`). `resist_long[owner]` applied at once
                        // and ended at that turn's Ready step. No card text reaches it.
                        let o = self.slots[slot as usize].owner;
                        self.push_aura_row(slot, 0, 0, 1 << 11, n, 3, o);
                    }
                }
                return;
            }
            KwGrant::Singer(n) => {
                // No native program has a numbered Singer grant (compile.rs refuses the text, D13
                // item 4). "This turn" is kept as a lab grant keeps it (`grant_kw`): the number in
                // `singer_turn`, which `sing_value` reads as the Singer and `settle_keywords` ends
                // when the character has a longer Singer (8.1.2). A longer duration has no store
                // for the number, so it stops (D13 item 3).
                assert!(
                    matches!(dur, Dur::ThisTurn),
                    "D13 item 3: a numbered Singer lasting past this turn (8.11.1, 8.1.2) has no store for its number"
                );
                self.slots[slot as usize].singer_turn = self.slots[slot as usize].singer_turn.max(n);
                return;
            }
        };
        match dur {
            Dur::ThisTurn => self.slots[slot as usize].grant_turn |= bit,
            Dur::UntilYourNextStart => {
                self.slots[slot as usize].grant_long[self.frame.controller as usize] |= bit
            }
            Dur::TheirNextTurn => self.slots[slot as usize].grant_next |= bit,
        }
        if bit & KW_BODYGUARD != 0 {
            // granted bodyguard doesn't change enter state
        }
    }

    /// Rules 7.4.1, 7.4.3: a card that leaves play for any zone (hand, deck, inkwell or discard)
    /// first triggers its "leaves play" abilities (batch_rules.py `remove_batch`: `_queue(...,
    /// 'leaves')` and the "leaves" event for every destination). B20: a return to the hand used
    /// to trigger nothing (Olaf - Helping Hand, Mickey Mouse - Snowboard Ace). Its last-known
    /// information is remembered first (6.7.7, `note_departed`; `remove_batch` calls
    /// `_remember_departure` before it queues anything), so every way out of play that announces
    /// the card also remembers it, and cards that leave together are all remembered and announced
    /// before any of them moves. The movers below (`bounce_quiet`, `vacate`, `to_inkwell`, …)
    /// then only move the cards.
    fn announce_leave(&mut self, slot: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        self.note_departed(slot);
        let owner = self.slots[slot as usize].owner;
        self.note(EV_LEAVES, owner, slot);
        self.queue_native(slot, TR_LEAVES);
    }

    /// Return a card in play, with every card under it, to its player's hand (it leaves play).
    fn bounce(&mut self, slot: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        self.announce_leave(slot);
        self.bounce_quiet(slot);
    }

    /// batch_rules.py `remove_batch` to the hand: the cards leave play together, each remembered
    /// and announced, its "leaves play" abilities triggered, before any of them moves (7.4.3), then
    /// each goes with the cards under it to its player's hand.
    fn bounce_batch(&mut self, slots: &[u8]) {
        let slots: Vec<u8> = slots.iter().copied().filter(|s| *s != EMPTY && self.occupied[*s as usize]).collect();
        for &s in &slots {
            self.announce_leave(s);
        }
        for &s in &slots {
            self.bounce_quiet(s);
        }
    }

    /// `bounce` without the announcement (`announce_leave` did it, and remembered the card).
    fn bounce_quiet(&mut self, slot: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        let owner = self.slots[slot as usize].owner;
        // The top card and the faceup cards under it are public; a facedown card (8.4.2) is seen
        // by its owner as it reaches their hand (7.3.2), and followed by whoever knew it
        // (knowledge.rs, `know_stack_out`).
        for (c, _, kn) in self.know_stack_out(slot, Out::seen_by(Kn::only(owner), KNOW_HAND), false) {
            self.push_hand(owner, c, kn);
        }
        self.vacate(slot);
    }

    /// Move a card in play, with every card under it, into its player's inkwell. The caller has
    /// announced it (`announce_leave`, which also remembers it; `ink_batch` does so for every card
    /// of the batch before any moves, 7.4.3).
    fn to_inkwell(&mut self, slot: u8, exerted: bool) {
        if !self.occupied[slot as usize] {
            return;
        }
        let owner = self.slots[slot as usize].owner;
        // Every card under the top card, Boost cards too, goes to the same zone (glossary "in a
        // stack"; batch_rules.py `remove_batch` moves all of `b.under`). Faceup cards were public;
        // nobody looks at a facedown one (8.4.2, 7.5.4): only whoever knew it follows it
        // (knowledge.rs, `know_stack_out`).
        let cards = self.know_stack_out(slot, Out::unseen(KNOW_INK), false);
        self.vacate(slot);
        for (c, _, kn) in cards {
            self.push_ink(owner, c, exerted, kn);
        }
    }

    /// The cards of the stack in `slot` (its top card, then its pile) with each card's facedown mark
    /// (the top card is faceup), for who can follow each card of a stack that leaves play
    /// (knowledge.rs, `know_stack_out`).
    fn stack_faces(&self, slot: u8) -> Vec<(u16, bool)> {
        let mut v = vec![(self.slots[slot as usize].card, false)];
        v.extend(self.under_entries(slot));
        v
    }

    fn pull_discard(&mut self, player: u8, card: u16) {
        let p = &self.players[player as usize];
        if let Some(pos) = p.discard[..p.discard_len as usize].iter().rposition(|c| *c == card) {
            self.take_discard_index(player, pos as u8);
        }
    }

    fn take_discard_index(&mut self, player: u8, index: u8) {
        let Some((card, ser)) = self.disc_remove(player, index as usize) else { return };
        if self.players[player as usize].hand_len as usize >= MAX_ZONE {
            self.disc_append(player, card, ser);
            return;
        }
        // From the discard, a public zone (7.6.2): both players know the card.
        let at = self.players[player as usize].hand_len as usize;
        self.know_hand_in(player, at, card, Kn::BOTH);
        let p = &mut self.players[player as usize];
        // The card keeps naming its trip to the discard (`Player::hand_ser`).
        p.hand[p.hand_len as usize] = card;
        p.hand_ser[p.hand_len as usize] = ser;
        p.hand_len += 1;
    }

    /// A new discard serial (`disc_ser`), never 0.
    fn new_serial(&mut self) -> u16 {
        self.ser_next = if self.ser_next == u16::MAX { 1 } else { self.ser_next + 1 };
        self.ser_next
    }

    /// Put `card` on top of a player's discard pile with serial `ser`, announcing nothing; false
    /// when the pile is full.
    fn disc_append(&mut self, player: u8, card: u16, ser: u16) -> bool {
        let p = &mut self.players[player as usize];
        let n = p.discard_len as usize;
        // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
        if n >= MAX_ZONE {
            return false;
        }
        p.discard[n] = card;
        p.discard_len += 1;
        self.disc_ser[player as usize][n] = ser;
        true
    }

    /// Take the card at `i` out of a player's discard pile, announcing nothing: its card and
    /// serial.
    pub(crate) fn disc_remove(&mut self, player: u8, i: usize) -> Option<(u16, u16)> {
        let p = &mut self.players[player as usize];
        let n = p.discard_len as usize;
        if i >= n {
            return None;
        }
        let card = p.discard[i];
        let ser = self.disc_ser[player as usize][i];
        p.discard.copy_within(i + 1..n, i);
        self.disc_ser[player as usize].copy_within(i + 1..n, i);
        p.discard_len -= 1;
        Some((card, ser))
    }

    /// The serial of the card at `i` in a player's discard pile (0 when there is none).
    pub(crate) fn disc_ser_at(&self, player: u8, i: usize) -> u16 {
        if i < self.players[player as usize].discard_len as usize {
            self.disc_ser[player as usize][i]
        } else {
            0
        }
    }

    /// A whole discard pile set from outside (`set_zone_cards`: the lockstep harness copies the
    /// other engine's pile after a random step). A card that stays keeps its serial (the first
    /// unclaimed old card with its id; copies are alike), so the abilities still waiting to resolve
    /// find the one card they name (6.1.11.1; Jukebox's "it", 6.1.6); any other card gets a new
    /// serial. Every card used to get a new one, which lost those cards.
    fn disc_replace(&mut self, player: u8, cards: &[u16]) {
        let seat = player as usize;
        let old: Vec<(u16, u16)> =
            (0..self.players[seat].discard_len as usize).map(|i| (self.players[seat].discard[i], self.disc_ser[seat][i])).collect();
        let mut claimed = vec![false; old.len()];
        let d = cards.len().min(MAX_ZONE);
        for (i, &card) in cards[..d].iter().enumerate() {
            let ser = match (0..old.len()).find(|&j| !claimed[j] && old[j].0 == card) {
                Some(j) => {
                    claimed[j] = true;
                    old[j].1
                }
                None => self.new_serial(),
            };
            self.players[seat].discard[i] = card;
            self.disc_ser[seat][i] = ser;
        }
        self.players[seat].discard_len = d as u8;
    }

    fn frame_push_sel(&mut self, slot: u8) {
        if self.frame.sel_len < 8 {
            self.frame.sel[self.frame.sel_len as usize] = slot;
            self.frame.sel_len += 1;
            self.cardnet_note_pick(slot);
        }
    }

    fn mark_sel(&mut self, f: impl Fn(&mut Perm)) {
        let n = self.frame.sel_len;
        for i in 0..n {
            let s = self.frame.sel[i as usize];
            if self.occupied.get(s as usize).copied().unwrap_or(false) {
                f(&mut self.slots[s as usize]);
            }
        }
    }

    fn clear_choice(&mut self) {
        self.frame.choice_ready = false;
        self.frame.declined = false;
        self.frame.choice = 0;
    }

    fn matching_slots(&self, filt: Filt) -> Vec<u8> {
        let mut v = Vec::new();
        for s in 0..MAX_SLOTS {
            if self.slot_ok(s as u8, filt) && !self.sel_has(s as u8) {
                v.push(s as u8);
            }
        }
        // During multi-pick, exclude already selected. slot_ok doesn't know.
        if self.frame.multi != 0 {
            v.retain(|s| !self.sel_has(*s));
        }
        v
    }

    fn sel_has(&self, slot: u8) -> bool {
        self.frame.sel[..self.frame.sel_len as usize].contains(&slot)
    }

    fn nth_match(&self, filt: Filt, n: u16) -> Option<u8> {
        self.matching_raw(filt).into_iter().nth(n as usize)
    }

    fn nth_match_excluding(&self, filt: Filt, n: u16) -> Option<u8> {
        self.matching_raw(filt)
            .into_iter()
            .filter(|s| !self.sel_has(*s))
            .nth(n as usize)
    }

    fn matching_raw(&self, filt: Filt) -> Vec<u8> {
        let pool: Vec<u8> = (0..MAX_SLOTS)
            .map(|s| s as u8)
            .filter(|s| self.slot_ok(*s, filt))
            .collect();
        if filt.flags & F_REQUIRED != 0 {
            return self.filter_required(pool, self.frame.controller);
        }
        pool
    }

    fn slot_ok(&self, slot: u8, filt: Filt) -> bool {
        if !self.occupied.get(slot as usize).copied().unwrap_or(false) {
            return false;
        }
        // "This character" is the ability's own card, not a card put into its slot after it left
        // play (7.1.6; `live_src`, as for F_OTHER below).
        if filt.flags & F_SELF != 0 && (slot != self.frame.source || !self.live_src(slot)) {
            return false;
        }
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let type_ok = match card.ctype {
            CType::Character => filt.types & TYPE_CHAR != 0,
            CType::Item => filt.types & TYPE_ITEM != 0,
            CType::Location => filt.types & TYPE_LOC != 0,
            CType::Action => false,
        };
        if !type_ok {
            return false;
        }
        if filt.side == SIDE_YOURS && perm.owner != self.frame.controller {
            return false;
        }
        if filt.side == SIDE_OPP && perm.owner == self.frame.controller {
            return false;
        }
        // "Another"/"other" leaves out the card the ability comes from (6.1.6): a card that took
        // its place after it left play is a different card (7.1.6) and can be chosen (`live_src`
        // tells them apart where the frame knows its source's `Perm::seq`: Support).
        if filt.flags & F_OTHER != 0 && slot == self.frame.source && self.live_src(slot) {
            return false;
        }
        if filt.flags & F_DAMAGED != 0 && perm.damage == 0 {
            return false;
        }
        if filt.flags & F_EXERTED != 0 && perm.exerted == 0 {
            return false;
        }
        if filt.flags & F_READY != 0 && perm.exerted != 0 {
            return false;
        }
        if filt.class_id != 0 && !self.slot_has_class(slot, filt.class_id) {
            return false;
        }
        if card.cost > filt.max_cost {
            return false;
        }
        if filt.min_str >= 0 && self.strength_of(slot) < filt.min_str as i16 {
            return false;
        }
        if self.frame.active && perm.owner != self.frame.controller && self.flags(slot) & KW_WARD != 0 {
            return false;
        }
        true
    }

    fn push_slot_choices(&self, filt: Filt, out: &mut MoveList) {
        for (i, _) in self
            .matching_raw(filt)
            .into_iter()
            .filter(|s| self.frame.multi == 0 || !self.sel_has(*s))
            .enumerate()
        {
            out.push(Move::Choose(i as u16));
        }
    }

    fn push_hand_choices(&self, player: u8, kind: Kind, max_cost: u8, out: &mut MoveList) {
        let pl = &self.players[player as usize];
        for i in 0..pl.hand_len {
            let card = &self.db.cards[pl.hand[i as usize] as usize];
            if card.kind_matches(kind) && (max_cost == 255 || card.cost <= max_cost) {
                out.push(Move::Choose(i as u16));
            }
        }
    }

    fn push_discard_choices(&self, player: u8, kind: Kind, out: &mut MoveList) {
        let pl = &self.players[player as usize];
        for i in 0..pl.discard_len {
            let card = &self.db.cards[pl.discard[i as usize] as usize];
            if card.kind_matches(kind) || kind == Kind::Any {
                out.push(Move::Choose(i as u16));
            }
        }
    }

    fn push_reveal_choices(&self, kind: Kind, out: &mut MoveList) {
        for i in 0..self.frame.revealed_len {
            let card = self.frame.revealed[i as usize];
            if self.db.cards[card as usize].kind_matches(kind) {
                out.push(Move::Choose(i as u16));
            }
        }
    }

    fn revealed_to_bottom(&mut self) {
        let owner = self.frame.revealed_owner;
        let n = self.frame.revealed_len;
        for i in 0..n {
            let card = self.frame.revealed[i as usize];
            if card != EMPTY as u16 {
                // Engine-only look (`Frame::revealed`): not followed.
                self.put_bottom(owner, card, Kn::NONE);
            }
        }
        self.frame.revealed_len = 0;
    }

    fn settle_limbo(&mut self) {
        // engine.py: an action goes to the discard once its own effect has resolved
        // (`resolving_card`), so the card is not in the discard while that effect counts it.
        if self.frame.active || self.limbo_n == 0 {
            return;
        }
        let first = self.limbo[0];
        if (first.next as usize) < self.action_effects(first.card).len() {
            return;
        }
        self.pop_limbo();
    }

    /// The card's own effects (lab trigger "action"), in order.
    fn action_effects(&self, card: u16) -> Vec<u16> {
        let Some(lix) = self.lab_ix(card) else { return Vec::new() };
        let lab_card = self.db.lab.cards[lix];
        (0..lab_card.n_effects as u16)
            .map(|i| lab_card.effects + i)
            .filter(|ei| self.db.lab.effects[*ei as usize].trigger == TR_ACTION)
            .collect()
    }

    /// Start the next effect of the action whose turn it is to resolve (engine.py moves an
    /// action's effects to `s.pending`, then `resolve_action` runs them in order before the bag).
    fn start_limbo(&mut self) -> bool {
        if self.limbo_n == 0 || self.frame.active {
            return false;
        }
        let first = self.limbo[0];
        let effects = self.action_effects(first.card);
        let Some(&ei) = effects.get(first.next as usize) else { return false };
        self.limbo[0].next += 1;
        self.trail.sang = first.sang;
        self.trail.singers = first.singers;
        self.begin_lab(first.owner, EMPTY, ei);
        self.frame.ev_card = u16::MAX;
        self.frame.subject = EMPTY;
        true
    }

    /// The action whose effect has resolved leaves the Play zone: to its owner's discard, or to
    /// the bottom of their deck when the instruction that played it says so ("instead of into
    /// your discard", a replacement effect, rule 6.5; play_rules.py `route_play_cleanup`).
    fn pop_limbo(&mut self) {
        if self.limbo_n == 0 {
            return;
        }
        let first = self.limbo[0];
        let play_ser = self.play_ser[0];
        for i in 1..self.limbo_n as usize {
            self.limbo[i - 1] = self.limbo[i];
            self.play_ser[i - 1] = self.play_ser[i];
        }
        self.limbo_n -= 1;
        if first.bottom {
            // From the Play zone, a public zone: both players know where it went.
            self.put_bottom(first.owner, first.card, Kn::BOTH);
        } else {
            // The card keeps the serial its play was announced with (`play_ser`), and the same
            // physical card's trip continues its earlier ones this turn (rule 6.1.6).
            let dser = self.push_discard_as(first.owner, first.card, play_ser);
            self.link_trip(dser, first.ser);
        }
    }

    fn place(&mut self, slot: usize, player: u8, card: u16, exerted: bool, drying: bool) {
        let mut perm = Perm::empty();
        perm.card = card;
        perm.owner = player;
        perm.exerted = if exerted { 1 } else { 0 };
        perm.drying = if drying { 1 } else { 0 };
        perm.played_this_turn = 1;
        // A card entering as it is played remembers whether drops paid for it.
        perm.played_drop = (self.trail.paid != 255 && self.trail.drops_spent > 0) as u8;
        perm.seq = self.trail.next_seq;
        self.trail.next_seq = self.trail.next_seq.wrapping_add(1);
        self.slots[slot] = perm;
        self.forget_slot_limits(slot as u8);
        // A new card in this slot is neither the old target nor the old source: effects on the
        // old card, or lasting while it stayed in play, are over.
        for fx in self.ref_fx[..self.ref_n as usize].iter_mut() {
            if fx.slot == slot as u8 || fx.while_slot == slot as u8 {
                fx.on = 0;
            }
        }
        // The same for timed effects kept as auras (Python's rows name the old card's `uid`).
        self.trail.timed.retain(|a| a.slot != slot as u8);
        // Nor is it a card the resolving ability already selected (`Frame::chosen`, rule 6.1.6),
        // nor its triggering event's card (`ref: event_subject`, `exclude_event_subject`): Python
        // compares card identities (uids), and a card that leaves play and enters again is new.
        if slot < MAX_SLOTS {
            self.frame.chosen &= !(1u64 << slot);
            if self.frame.subject == slot as u8 {
                self.frame.subject = EMPTY;
            }
        }
        self.occupied[slot] = true;
        self.recount_statics();
    }

    /// Python `Engine.apply_entry` (engine.py): "this character enters play with N damage", and
    /// another player's "opposing characters … enter play with N damage" (Lady Tremaine -
    /// Scornful Snob). Entering exerted is handled where the card is placed.
    ///
    /// The counters go on as the card is played, before it is put into play (6.7.9), when it is no
    /// character yet (5.3.1): no damage event (`note_damaged`; Marie - Caught in the Act doesn't
    /// count it) and no kill credit (1.8.1.4, `credit_hurt`). Whether entering with damage is
    /// "taking damage" (1.9.3) is an open question the text doesn't decide (D13 residuals review).
    fn apply_entry(&mut self, slot: u8) {
        if !self.occupied[slot as usize] {
            return;
        }
        let card = self.slots[slot as usize].card;
        let target_owner = self.slots[slot as usize].owner;
        let mut damage = 0u8;
        if let Some(lix) = self.lab_ix(card) {
            let lc = self.db.lab.cards[lix];
            for k in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + k as usize];
                if st.kind == 3 && st.optional == 0 && st.scope == 0 {
                    damage = damage.saturating_add(st.damage);
                }
            }
        }
        for src in 0..MAX_SLOTS {
            if !self.occupied[src] || self.slots[src].owner == target_owner {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[src].card) else { continue };
            let lc = self.db.lab.cards[lix];
            for k in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + k as usize];
                if st.kind != 3 || st.scope != 2 {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, self.slots[src].owner, src as u8) {
                    continue;
                }
                if self.card_matches(st.cm, card, false) {
                    damage = damage.saturating_add(st.damage);
                }
            }
        }
        if damage > 0 {
            self.slots[slot as usize].damage = self.slots[slot as usize].damage.saturating_add(damage);
        }
        // Then the pending "next character you play this turn" rows (Powhatan's Staff): rule
        // 6.7.9 applies the card's own entry effects first, then other effects.
        self.use_entry_rows(slot);
    }

    fn has_native_support(&self, slot: u8) -> bool {
        let def = &self.db.cards[self.slots[slot as usize].card as usize];
        (0..def.ability_len).any(|i| {
            let ab = def.abilities[i as usize];
            ab.trigger == Trigger::OnQuest && self.db.program.get(ab.ip as usize) == Some(&Instr::Support)
        })
    }

    fn free_slot(&self) -> Option<usize> {
        self.occupied.iter().position(|o| !*o)
    }

    /// Take the card in `slot` out of play without moving its cards anywhere (the caller does) and
    /// without announcing it (`announce_leave` does, and remembers its last-known information). The
    /// slot is free for another card; characters at a location that leaves stay in play at no
    /// location (5.6.6); the statics in play are recounted; an owed replacement choice for it is
    /// dropped (`ask_replacement`), and so are the names kept for cards a Duo or Combo Shift's
    /// second base brought into its pile (`Trail::lim_abs`). Every way a card leaves play goes
    /// through here. A combatant that
    /// leaves play is out of the challenge (rule 4.6.9): `in_the_challenge` compares `Perm::seq`, so
    /// a card later put into the same slot is neither the challenger nor the one challenged.
    fn vacate(&mut self, slot: u8) {
        // The facts on its pile go with it (knowledge.rs; no rule reads them).
        self.know_pile_clear(slot);
        for i in 0..MAX_SLOTS {
            if self.occupied[i] && self.slots[i].at == slot {
                self.slots[i].at = EMPTY;
            }
        }
        self.occupied[slot as usize] = false;
        self.slots[slot as usize] = Perm::empty();
        self.trail.repl_owed &= !(1u64 << slot);
        // The cards a Duo or Combo Shift's second base brought there left play with the stack.
        self.abs_leave_slot(slot);
        self.recount_statics();
    }

    fn recount_statics(&mut self) {
        self.static_count = self
            .occupied
            .iter()
            .enumerate()
            .filter(|(i, o)| **o && self.db.cards[self.slots[*i].card as usize].static_len > 0)
            .count() as u8;
        self.floor_count = (0..MAX_SLOTS).filter(|&s| self.occupied[s] && self.has_floor_rule(self.slots[s].card)).count() as u8;
    }

    /// The card carries a `printed_floor` rule (RULE_PRINTED_FLOOR, rule 6.6.4).
    fn has_floor_rule(&self, card: u16) -> bool {
        let Some(lix) = self.lab_ix(card) else { return false };
        let lab_card = &self.db.lab.cards[lix];
        (0..lab_card.n_statics).any(|i| {
            let st = &self.db.lab.statics[lab_card.statics as usize + i as usize];
            st.kind == 8 && st.rule == RULE_PRINTED_FLOOR
        })
    }

    fn draw_n(&mut self, player: u8, n: u8) {
        for _ in 0..n {
            if !self.draw_one(player) {
                break;
            }
        }
    }

    /// Draw (1.12.1): the top card goes to its owner's hand. The owner sees it (7.3.2); the
    /// opponent knows it only if they knew the top card (a faceup top, an earlier look or reveal).
    fn draw_one(&mut self, player: u8) -> bool {
            self.winning_turn_draw_scope(true);
            let top = self.pop_deck(player, Out::seen_by(Kn::only(player), KNOW_HAND));
            self.winning_turn_draw_scope(false);
            if let Some((card, kn)) = top {
                self.winning_turn_note_draw(player);
                self.push_hand(player, card, kn);
                self.note(EV_DRAW, player, EMPTY);
                true
            } else {
                false
            }
    }

    /// Take the top card of a player's deck: the card, and who knows which card it is (`out`: how it
    /// is seen as it leaves; knowledge.rs).
    fn pop_deck(&mut self, player: u8, out: Out) -> Option<(u16, Kn)> {
        if !self.winning_turn_deck_pop_allowed() {
            self.winning_turn_block();
            return None;
        }
        let n = self.players[player as usize].deck_len as usize;
        if n == 0 {
            return None;
        }
        let kn = self.know_deck_out(player, n - 1, out);
        let p = &mut self.players[player as usize];
        p.deck_len -= 1;
        Some((p.deck[p.deck_len as usize], kn))
    }

    /// Put `card` on the bottom of a player's deck; the viewers in `kn` know it is there.
    fn put_bottom(&mut self, player: u8, card: u16, kn: Kn) {
        // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
        if self.players[player as usize].deck_len as usize >= MAX_ZONE {
            return;
        }
        self.know_deck_in(player, 0, card, kn);
        let p = &mut self.players[player as usize];
        for i in (0..p.deck_len as usize).rev() {
            p.deck[i + 1] = p.deck[i];
        }
        p.deck[0] = card;
        p.deck_len += 1;
    }

    /// Put `card` on top of a player's deck; the viewers in `kn` know it is there.
    fn put_top(&mut self, player: u8, card: u16, kn: Kn) {
        let n = self.players[player as usize].deck_len as usize;
        if n >= MAX_ZONE {
            return;
        }
        self.know_deck_in(player, n, card, kn);
        let p = &mut self.players[player as usize];
        p.deck[p.deck_len as usize] = card;
        p.deck_len += 1;
    }

    /// Put `card` into a player's hand; the opponent remembers it there when in `kn` (its owner
    /// always sees it).
    fn push_hand(&mut self, player: u8, card: u16, kn: Kn) {
        self.push_hand_ser(player, card, 0, kn);
    }

    /// `push_hand` for a card that left a discard pile with serial `ser` (`Player::hand_ser`; 0 for
    /// none). With the hand full the card goes to the discard, a trip that continues `ser`'s.
    fn push_hand_ser(&mut self, player: u8, card: u16, ser: u16, kn: Kn) {
        // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
        if (self.players[player as usize].hand_len as usize) < MAX_ZONE {
            self.know_hand_in(player, self.players[player as usize].hand_len as usize, card, kn);
            let p = &mut self.players[player as usize];
            p.hand[p.hand_len as usize] = card;
            p.hand_ser[p.hand_len as usize] = ser;
            p.hand_len += 1;
        } else {
            let dser = self.push_discard_ser(player, card);
            self.link_trip(dser, ser);
        }
    }

    /// Take the card at `index` out of a player's hand, seen as `out` says (knowledge.rs: a played,
    /// discarded or revealed card is `Out::PUBLIC`; one put into a deck or an inkwell unrevealed is
    /// seen by its owner only).
    fn take_hand(&mut self, player: u8, index: u8, out: Out) -> Option<u16> {
        self.take_hand_ser(player, index, out).map(|(card, _)| card)
    }

    /// `take_hand`, with the card's `Player::hand_ser`. The rest of the hand keeps its order.
    fn take_hand_ser(&mut self, player: u8, index: u8, out: Out) -> Option<(u16, u16)> {
        if index >= self.players[player as usize].hand_len {
            return None;
        }
        let card = self.players[player as usize].hand[index as usize];
        self.know_hand_out(player, index as usize, card, out);
        let p = &mut self.players[player as usize];
        let ser = p.hand_ser[index as usize];
        let n = p.hand_len as usize;
        p.hand.copy_within(index as usize + 1..n, index as usize);
        p.hand_ser.copy_within(index as usize + 1..n, index as usize);
        p.hand_ser[n - 1] = 0;
        p.hand_len -= 1;
        Some((card, ser))
    }

    /// The card at `index` in `player`'s hand is put into their discard pile (announced as
    /// `push_discard_ser` does): its card and new discard serial. A card that came from the
    /// discard continues its earlier trips (`link_trip`, rule 6.1.6).
    fn discard_from_hand(&mut self, player: u8, index: u8) -> Option<(u16, u16)> {
        // A discarded card is public (7.6.2) as it leaves the hand.
        let (card, ser) = self.take_hand_ser(player, index, Out::PUBLIC)?;
        let dser = self.push_discard_ser(player, card);
        self.link_trip(dser, ser);
        Some((card, dser))
    }

    fn push_discard(&mut self, player: u8, card: u16) {
        self.push_discard_ser(player, card);
    }

    /// `push_discard`, giving the card's new discard serial (0 when the pile was full).
    pub(crate) fn push_discard_ser(&mut self, player: u8, card: u16) -> u16 {
        let ser = self.new_serial();
        self.push_discard_as(player, card, ser)
    }

    /// `push_discard_ser` with the serial the card is to carry in the discard (an action leaving the
    /// Play zone keeps the one its play was announced with, `play_ser`); 0 when the pile was full.
    fn push_discard_as(&mut self, player: u8, card: u16, ser: u16) -> u16 {
        let ser = if self.disc_append(player, card, ser) { ser } else { 0 };
        // Python `_to_discard` announces every card that enters a discard, from any zone (Lyle
        // Tiberius Rourke counts them: "if 2 or more cards were put into your discard this turn").
        // Its origin zone is the one `discard_batch` set, if any.
        let saved = (self.trail.ev_card, self.trail.ev_ser);
        (self.trail.ev_card, self.trail.ev_ser) = (card, ser);
        self.note(EV_DISCARD_ENTERED, player, EMPTY);
        (self.trail.ev_card, self.trail.ev_ser) = saved;
        ser
    }

    /// Python `_to_discard(s, player, cards, origin_zone)` (engine.py): `cards` enter `player`'s
    /// discard together from zone `origin` (`zone_of` code); each is announced
    /// ("discard_entered"), then the batch ("cards_discard_entered"), both with that origin.
    /// Mamá Coco - Visiting the Park: "Whenever you put 1 or more cards into your discard from
    /// your deck" sees one batch, however many cards, and no card from another zone.
    /// Cards put into a discard by `push_discard` alone have no recorded origin and no batch event:
    /// no card listens to a batch from another zone.
    fn discard_batch(&mut self, player: u8, cards: &[u16], origin: u8) {
        if cards.is_empty() {
            return;
        }
        let detail = EvDetail { origin, ..NO_DETAIL };
        let saved = std::mem::replace(&mut self.trail.detail, detail);
        for &card in cards {
            self.push_discard(player, card);
        }
        self.trail.detail = saved;
        self.note_with(EV_DISCARD_BATCH, player, EMPTY, detail);
    }

    /// Put `card` into a player's inkwell; the viewers in `kn` remember it there (knowledge.rs).
    fn push_ink(&mut self, player: u8, card: u16, exerted: bool, kn: Kn) {
        // ink_rules.py `_put_inkwell`: a card that would enter ready enters exerted while an
        // `ink_entry` rule says so (`ink_enters_exerted`).
        let exerted = exerted || self.lab_ink_enters_exerted(player);
        if (self.players[player as usize].ink_len as usize) >= MAX_ZONE {
            self.push_discard(player, card);
            return;
        }
        self.know_ink_in(player, self.players[player as usize].ink_len as usize, card, kn);
        let p = &mut self.players[player as usize];
        p.ink[p.ink_len as usize] = card;
        p.ink_len += 1;
        if exerted {
            p.ink_exerted = p.ink_exerted.saturating_add(1).min(p.ink_len);
        }
    }

    /// Take the card at `index` out of a player's inkwell, seen as `out` says (knowledge.rs; nobody
    /// may look at an inkwell, its owner included, 7.5.4). The exerted ink can't exceed the cards
    /// left.
    fn take_ink(&mut self, player: u8, index: usize, out: Out) -> Option<u16> {
        if index >= self.players[player as usize].ink_len as usize {
            return None;
        }
        let card = self.players[player as usize].ink[index];
        self.know_ink_out(player, index, card, out);
        let p = &mut self.players[player as usize];
        for j in index..p.ink_len as usize - 1 {
            p.ink[j] = p.ink[j + 1];
        }
        p.ink_len -= 1;
        p.ink_exerted = p.ink_exerted.min(p.ink_len);
        Some(card)
    }

    fn can_pay(&self, player: u8, cost: u8) -> bool {
        let p = &self.players[player as usize];
        p.ready_ink() as u16 + p.ink_drops as u16 >= cost as u16
    }

    /// engine.py `payments`: the ways `player` can pay `cost` ⬡ in full, as the least and most
    /// ink drops that can go toward it, the rest being ready ink exerted (rules 1.5.3, 1.13.1.2,
    /// 4.3.2.4, 4.4.3.4: drops, ready ink or any mix, as the player chooses). None when it can't
    /// be paid in full.
    fn drop_range(&self, player: u8, cost: u8) -> Option<(u8, u8)> {
        let p = &self.players[player as usize];
        let lo = cost.saturating_sub(p.ready_ink());
        let hi = cost.min(p.ink_drops);
        (lo <= hi).then_some((lo, hi))
    }

    fn pay(&mut self, player: u8, cost: u8) {
        if self.probe && self.probed == 255 {
            self.probed = cost;
        }
        // The drops chosen for this payment (`Pending::Drops`); otherwise drops go first, which is
        // the only split whenever no choice was offered.
        let plan = std::mem::replace(&mut self.drops_plan, 255);
        let p = &mut self.players[player as usize];
        let drops = if plan != 255 { plan.min(p.ink_drops).min(cost) } else { p.ink_drops.min(cost) };
        p.ink_drops -= drops;
        let rest = cost - drops;
        p.ink_exerted = p.ink_exerted.saturating_add(rest).min(p.ink_len);
        self.trail.drops_spent = drops;
        // events.py `_spend`: one "drop_removed" for each drop (Madam Mim - Resourceful Trickster).
        for _ in 0..drops {
            self.note(EV_DROP, player, EMPTY);
        }
    }

    /// A cost paid with ink (or optional drops) while `need` other drops are removed with it.
    fn can_pay_with_drops(&self, player: u8, cost: u8, need: u8) -> bool {
        self.players[player as usize].ink_drops >= need && self.can_pay(player, cost.saturating_add(need))
    }

    /// shift_rules.py `perform_variant_shift`: `required_drops` leave with the cost, which may
    /// not spend them; each removed drop is a "drop_removed" and the card counts as played with
    /// a drop.
    fn pay_with_drops(&mut self, player: u8, cost: u8, need: u8) {
        self.players[player as usize].ink_drops -= need;
        self.pay(player, cost);
        for _ in 0..need {
            self.note(EV_DROP, player, EMPTY);
        }
        self.trail.drops_spent = self.trail.drops_spent.saturating_add(need);
    }

    fn pay_cost(&self, player: u8, card_idx: u16, base: u8, shift: bool) -> u8 {
        base.saturating_sub(self.reduction_for(player, card_idx, shift))
            .saturating_sub(self.lab_pay_off(player, card_idx))
    }

    /// Python `payment_modifiers` (engine.py): a "next card" discount applies only to a card its
    /// filter matches, and a `shift_only` one only to a shift (Mrs. Incredible - Created by the
    /// Vine's discount is not for the next item played), and a named one only to a card with that
    /// printed name (`card_matches` on `names`).
    fn reduction_fits(&self, r: &Reduction, player: u8, card_idx: u16, shift: bool) -> bool {
        r.player == player
            && (shift || !r.shift_only)
            && self.lab_pay_match(r.filt, card_idx)
            && (r.name == 0 || self.printed_names(card_idx).contains(&r.name))
    }

    fn reduction_for(&self, player: u8, card_idx: u16, shift: bool) -> u8 {
        let card = &self.db.cards[card_idx as usize];
        let mut total = 0u8;
        for r in &self.reductions[..self.red_len as usize] {
            if self.reduction_fits(r, player, card_idx, shift)
                && (card.kind_matches(r.kind) || (r.kind == Kind::Action && card.is_song))
            {
                total = total.saturating_add(r.amt);
            }
        }
        for s in self.controlled_slots(player) {
            let src = &self.db.cards[self.slots[s].card as usize];
            for i in 0..src.static_len {
                total = total.saturating_add(match src.statics[i as usize] {
                    StaticFx::DiscountClass(n, class) if card.has_class(class) => n,
                    StaticFx::DiscountNamed(n, name) if card.has_name(name) => n,
                    _ => 0,
                });
            }
        }
        for i in 0..card.static_len {
            total = total.saturating_add(match card.statics[i as usize] {
                StaticFx::DiscountSelfIfNamed(n, name) if self.name_in_play(name) => n,
                StaticFx::DiscountSelfFirstTurn(n)
                    if self.turn == 1 && player != self.starting =>
                {
                    n
                }
                _ => 0,
            });
        }
        total
    }

    fn consume_reductions(&mut self, player: u8, card_idx: u16, shift: bool) {
        self.consume_static_payments(player, card_idx);
        let card_kind_song = self.db.cards[card_idx as usize].is_song;
        let ctype = self.db.cards[card_idx as usize].ctype;
        // Every pending discount the card takes is used up (4.3.6: it applies to the next card it
        // fits); the others stay, in order, compacted in place (a fixed 8-row copy used to be made).
        let mut n = 0usize;
        for i in 0..self.red_len as usize {
            let r = self.reductions[i];
            let matches = self.reduction_fits(&r, player, card_idx, shift)
                && (self.db.cards[card_idx as usize].kind_matches(r.kind)
                    || (r.kind == Kind::Action && card_kind_song)
                    || (r.kind == Kind::Character && ctype == CType::Character));
            if matches {
                continue;
            }
            self.reductions[n] = r;
            n += 1;
        }
        self.red_len = n as u16;
    }

    /// A pending "you pay N ⬡ less for the next …" discount (Python keeps them in `s.timed`, with no
    /// limit). The rules set none (4.3.2.3, 4.3.6): past RED_N the table spills to the heap (a 9th
    /// used to be dropped, D07), and only a 65,536th pending discount stops the engine, naming the
    /// limit.
    fn push_reduction(&mut self, r: Reduction) {
        assert!(
            self.red_len < u16::MAX,
            "discount table full: {} discounts pending, the most this engine counts (red_len is a u16; D07)",
            self.red_len
        );
        self.reductions.put(self.red_len as usize, r);
        self.red_len += 1;
    }

    fn name_in_play(&self, name: u16) -> bool {
        (0..MAX_SLOTS).any(|s| {
            self.occupied[s]
                && self.is_character(s as u8)
                && self.db.cards[self.slots[s].card as usize].has_name(name)
        })
    }

    fn strength_of(&self, slot: u8) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let mut s = card.strength as i16 + perm.str_mod as i16;
        s += perm.str_long[0] as i16 + perm.str_long[1] as i16;
        if self.static_count > 0 {
            s += self.static_stat(slot, Stat::Strength);
        }
        s += self.aura_stat(slot, Stat::Strength);
        s += self.ref_delta(slot, 1);
        // Rule 8.5.1: Challenger +N is "+N ¤ while this character is challenging", for everything
        // that reads its ¤ from the moment the challenge occurs (4.6.4.5) until it ends (4.6.7);
        // never while being challenged (8.5.2). engine.py `stat`.
        if self.is_challenger(slot) {
            s += self.challenger_of(slot) as i16;
        }
        // Challenger is one of the modifiers, so a `printed_floor` rule applies after it (6.6.4).
        self.stat_floor(slot, Stat::Strength, s)
    }

    /// Rule 6.6.4: "If an effect says a characteristic 'can't be reduced below' a specified value,
    /// that characteristic's value can't be less than the specified value after modifiers to
    /// determine that characteristic's value have been applied." The last step of `strength_of`,
    /// `willpower_of` and `lore_of` (engine.py `stat`, then static_rules.py `rule_stat`). A static
    /// rule, so its scope and condition read the cards in play as they are (`static_enter`, as
    /// `aura_stat`).
    fn stat_floor(&self, slot: u8, stat: Stat, value: i16) -> i16 {
        if self.floor_count == 0 || !self.occupied[slot as usize] || !recurse_enter() {
            return value;
        }
        let code = match stat {
            Stat::Strength => STAT_STRENGTH,
            Stat::Willpower => STAT_WILLPOWER,
            Stat::Lore => STAT_LORE,
        };
        static_enter();
        let floored = self.lab_stat_floor(slot, code, value);
        static_leave();
        recurse_leave();
        floored
    }

    fn willpower_of(&self, slot: u8) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let mut w = card.willpower as i16 + perm.wp_mod as i16;
        w += perm.wp_long[0] as i16 + perm.wp_long[1] as i16;
        if self.static_count > 0 {
            w += self.static_stat(slot, Stat::Willpower);
        }
        w += self.aura_stat(slot, Stat::Willpower);
        w += self.ref_delta(slot, 2);
        self.stat_floor(slot, Stat::Willpower, w)
    }

    fn lore_of(&self, slot: u8) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let mut l = card.lore as i16 + perm.lore_mod as i16;
        l += perm.lore_long[0] as i16 + perm.lore_long[1] as i16;
        if self.static_count > 0 {
            l += self.static_stat(slot, Stat::Lore);
        }
        l += self.aura_stat(slot, Stat::Lore);
        l += self.ref_delta(slot, 3);
        self.stat_floor(slot, Stat::Lore, l)
    }

    fn challenger_of(&self, slot: u8) -> i8 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let card = &self.db.cards[self.slots[slot as usize].card as usize];
        // engine.py `keywords`: Challenger adds up over printed, granted and continuous rules
        // (Pete - Created by the Vine: "Your Floodborn characters gain Challenger +1", Pete too).
        let aura = (self.lab_aura_sum(slot, 1 << 10) + self.ref_amount(slot, 1)).clamp(-128, 127) as i8;
        let perm = &self.slots[slot as usize];
        let long = perm.challenger_long[0].saturating_add(perm.challenger_long[1]);
        card.kw.challenger.saturating_add(perm.challenger_turn).saturating_add(long).saturating_add(aura)
    }

    fn resist_of(&self, slot: u8) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let mut r = card.kw.resist as i16 + perm.resist_turn as i16;
        r += perm.resist_long[0] as i16 + perm.resist_long[1] as i16;
        r += self.lab_aura_sum(slot, 1 << 11);
        r += self.ref_amount(slot, 2);
        for i in 0..card.static_len {
            match card.statics[i as usize] {
                StaticFx::ResistWhileNoDamage(n) if perm.damage == 0 => r += n as i16,
                StaticFx::ResistWhileUnder(n) if perm.under_len > 0 => r += n as i16,
                _ => {}
            }
        }
        r
    }

    fn flags(&self, slot: u8) -> u16 {
        self.flags_only(slot, 0x03ff)
    }

    /// `flags`, complete for the keywords in `want` only: a static ability that neither grants
    /// nor takes away one of them is not tested at all. engine.py `keywords(s,b,only=K)` does the
    /// same: `_continuous(keyword=K)` skips every rule whose `keywords` lack K before testing its
    /// scope and filter. A character has a keyword that is printed on it or that an ability gives
    /// it, unless one takes it away (8.1.1, 6.4.1), so a rule giving only Evasive never decides
    /// whether a character has Rush. The "with Rush" in Peter Pan's Shadow - Not Sewn On's TIPTOE
    /// ("Your other characters with Rush gain Evasive") is tested here (`slot_has_kw`).
    /// Computing every keyword for it re-tested each TIPTOE in play inside each other's filter:
    /// with two Shadows that doubled at every one of the 32 levels `recurse_enter` allows, and
    /// corpus-r2/c02160 and c09263 never finished.
    fn flags_only(&self, slot: u8, want: u16) -> u16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        // Not `grant_next`: a keyword gained "during their next turn" applies only within that
        // turn (rule 6.1.13.1), and `finish_ready_step` moves it into `grant_turn` as it starts.
        let mut f = card.kw.flags | perm.grant_turn | perm.grant_long[0] | perm.grant_long[1];
        let (gained, lost, cannot) = self.aura_flags(slot, want);
        if self.static_count > 0 {
            f |= self.static_flags(slot) & !cannot;
        }
        f |= gained;
        f |= self.ref_keywords(slot);
        f & !lost
    }

    fn static_stat(&self, slot: u8, stat: Stat) -> i16 {
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let mut total = 0i16;
        for i in 0..card.static_len {
            total += match card.statics[i as usize] {
                StaticFx::StatAdd(st, n) if st == stat => n as i16,
                StaticFx::StatPerHand(st, n) if st == stat => {
                    n as i16 * self.players[perm.owner as usize].hand_len as i16
                }
                StaticFx::StatPerUnder(st, n) if st == stat => {
                    n as i16 * perm.under_len as i16
                }
                StaticFx::StatPerOtherClass(st, n, class) if st == stat => {
                    let count = self
                        .controlled_slots(perm.owner)
                        .filter(|s| {
                            *s as u8 != slot
                                && self.is_character(*s as u8)
                                && self.slot_has_class(*s as u8, class)
                        })
                        .count() as i16;
                    n as i16 * count
                }
                StaticFx::StatWhileNoDamage(st, n) if st == stat && perm.damage == 0 => n as i16,
                StaticFx::StatWhileDamageAtLeast(st, n, d) if st == stat && perm.damage >= d => n as i16,
                StaticFx::StatWhileInkwell(st, n, d)
                    if st == stat && self.players[perm.owner as usize].ink_len >= d =>
                {
                    n as i16
                }
                StaticFx::StatWhileAtLocation(st, n) if st == stat && perm.at != EMPTY => n as i16,
                StaticFx::StatWhileUnder(st, n)
                    if st == stat && perm.under_len > 0 =>
                {
                    n as i16
                }
                StaticFx::StatWhileTeamHasUnder(st, n)
                    if st == stat && self.team_has_under(perm.owner) =>
                {
                    n as i16
                }
                _ => 0,
            };
        }
        if perm.at != EMPTY && self.occupied.get(perm.at as usize).copied().unwrap_or(false) {
            let loc = &self.db.cards[self.slots[perm.at as usize].card as usize];
            for i in 0..loc.static_len {
                if let StaticFx::HereStat(st, n) = loc.statics[i as usize] {
                    if st == stat {
                        total += n as i16;
                    }
                }
            }
        }
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || s as u8 == slot {
                continue;
            }
            if self.slots[s].owner != perm.owner {
                continue;
            }
            let other = &self.db.cards[self.slots[s].card as usize];
            for i in 0..other.static_len {
                if let StaticFx::GrantYourClass(grant, class) = other.statics[i as usize] {
                    if self.slot_has_class(slot, class) {
                        total += match (grant, stat) {
                            (KwGrant::Challenger(n), Stat::Strength) => n as i16,
                            (KwGrant::Resist(n), Stat::Willpower) => n as i16,
                            (KwGrant::Singer(n), Stat::Lore) => n as i16,
                            _ => 0,
                        };
                    }
                }
            }
        }
        total
    }

    fn static_flags(&self, slot: u8) -> u16 {
        let (f, during) = self.static_flag_parts(slot);
        f | during
    }

    /// `static_flags` split as `settle_keywords` needs it (rule 8.1.2): the keywords from statics
    /// without a duration, and those from "during your turn" statics (rule 6.1.13.1).
    fn static_flag_parts(&self, slot: u8) -> (u16, u16) {
        let perm = self.slots[slot as usize];
        let card = &self.db.cards[perm.card as usize];
        let mut f = 0u16;
        let mut during = 0u16;
        // "During your turn" (3.2.1.2: not while the Ready step readies, `your_turn_effects_apply`).
        let on_turn = self.active == perm.owner && self.your_turn_effects_apply();
        for i in 0..card.static_len {
            match card.statics[i as usize] {
                StaticFx::Voiceless => f |= KW_VOICELESS,
                StaticFx::EvasiveOnYourTurn if on_turn => during |= KW_EVASIVE,
                StaticFx::EvasiveWhileUnder if perm.under_len > 0 => f |= KW_EVASIVE,
                StaticFx::WardWhileUnder if perm.under_len > 0 => f |= KW_WARD,
                StaticFx::WardWhileTeamHasUnder if self.team_has_under(perm.owner) => f |= KW_WARD,
                StaticFx::GrantWhileAnotherChar(KwGrant::Evasive)
                    if self.controlled_slots(perm.owner).any(|s| s as u8 != slot && self.is_character(s as u8)) =>
                {
                    f |= KW_EVASIVE
                }
                _ => {}
            }
        }
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || s as u8 == slot || self.slots[s].owner != perm.owner {
                continue;
            }
            let other = &self.db.cards[self.slots[s].card as usize];
            for i in 0..other.static_len {
                match other.statics[i as usize] {
                    StaticFx::GrantOthers(KwGrant::Ward) => f |= KW_WARD,
                    StaticFx::GrantOthers(KwGrant::Evasive) => f |= KW_EVASIVE,
                    StaticFx::GrantOthers(KwGrant::Rush) => f |= KW_RUSH,
                    StaticFx::GrantClassEvasiveOnYourTurn(class) if on_turn && self.slot_has_class(slot, class) => {
                        during |= KW_EVASIVE
                    }
                    _ => {}
                }
            }
        }
        (f, during)
    }

    fn static_any_on(&self, slot: u8, pred: impl Fn(StaticFx) -> bool) -> bool {
        if !self.occupied[slot as usize] {
            return false;
        }
        let card = &self.db.cards[self.slots[slot as usize].card as usize];
        (0..card.static_len).any(|i| pred(card.statics[i as usize]))
    }

    fn team_has_under(&self, player: u8) -> bool {
        self.controlled_slots(player)
            .any(|s| self.slots[s].under_len > 0)
    }

    fn team_has_static(&self, player: u8, pred: impl Fn(StaticFx) -> bool) -> bool {
        self.controlled_slots(player).any(|s| {
            let card = &self.db.cards[self.slots[s].card as usize];
            (0..card.static_len).any(|i| pred(card.statics[i as usize]))
        })
    }

    fn count_static(&self, player: u8, pred: impl Fn(StaticFx) -> bool) -> u8 {
        let mut n = 0u8;
        for s in self.controlled_slots(player) {
            let card = &self.db.cards[self.slots[s].card as usize];
            if (0..card.static_len).any(|i| pred(card.statics[i as usize])) {
                n = n.saturating_add(1);
            }
        }
        n
    }

    /// What this character counts as when singing: the larger of its cost and its Singer value,
    /// where Singer may be printed, granted by card text in play, or granted this turn. Matches the
    /// Python engine's `singing_value`, which Sing Together also sums. Before Nov 17 granted Singer was
    /// ignored and a Singer below the cost replaced the cost.
    ///
    /// "Counts as having +N cost to sing songs" adds N to that, Singer's number included (8.11.3 and
    /// its Ursula - Vanessa at Atlantica - Concert Hall example: Singer 4 + 2 = 6): the rules in play
    /// (`lab_singing_bonus`) and this turn's applied bonuses (Ancestral Guitar), as static_rules.py
    /// `rule_singing_value` adds them to `max(cost, Singer)`. Before Nov 18 both were ignored.
    fn sing_value(&self, slot: u8) -> u8 {
        let card = &self.db.cards[self.slots[slot as usize].card as usize];
        let printed = card.kw.singer.max(0) as i16;
        let granted = self.lab_aura_amount(slot, 1 << 12).max(self.ref_singer(slot));
        // Singer has no "+N" (8.1.2): a Singer N granted this turn (`singer_turn`) is a Singer
        // number, not an addition to another one. It used to be added (D13 item 3).
        let singer = printed.max(granted).max(self.slots[slot as usize].singer_turn as i16);
        let bonus = self.lab_singing_bonus(slot) + self.slots[slot as usize].sing_bonus_turn as i16 + self.ref_amount(slot, 4);
        ((card.cost as i16).max(singer) + bonus).clamp(0, 255) as u8
    }


    fn is_character(&self, slot: u8) -> bool {
        self.occupied[slot as usize]
            && self.db.cards[self.slots[slot as usize].card as usize].ctype == CType::Character
    }

    fn is_location(&self, slot: u8) -> bool {
        self.occupied[slot as usize]
            && self.db.cards[self.slots[slot as usize].card as usize].ctype == CType::Location
    }

    fn is_item(&self, slot: u8) -> bool {
        self.occupied[slot as usize]
            && self.db.cards[self.slots[slot as usize].card as usize].ctype == CType::Item
    }

    fn controls_item(&self, player: u8) -> bool {
        self.controlled_slots(player).any(|s| self.is_item(s as u8))
    }

    fn controlled_slots(&self, player: u8) -> impl Iterator<Item = usize> + '_ {
        self.occupied
            .iter()
            .enumerate()
            .filter(move |(i, o)| **o && self.slots[*i].owner == player)
            .map(|(i, _)| i)
    }

    fn name_match(&self, card: &crate::card::CardDef, slot: u8) -> bool {
        self.shares_name(card, slot) || self.lab_shift_alias(card, slot)
    }

    /// The card in `slot` shares a printed name with `card` (cost_patterns.py `printed_names`:
    /// the full name and each name of a dual card, without Shift aliases).
    fn shares_name(&self, card: &crate::card::CardDef, slot: u8) -> bool {
        let other = &self.db.cards[self.slots[slot as usize].card as usize];
        other.has_name(card.name) || (0..card.name_len).any(|i| other.has_name(card.name_ids[i as usize]))
    }

    /// Duo Shift (8.10.8.3) and Combo Shift's two-base option (8.10.8.4): two characters that
    /// each match one of the card's two names. A base matches a name it has, or one a rule row
    /// lets it stand for (`lab_shift_base`; shift_rules.py `variant_shift_bases` asks
    /// `shift_base_matches` name by name): Morph - Little Imitator (ADVANCED MIMICRY: "You can
    /// shift any character on top of this character. (This includes all Shift variants.)") is a
    /// legal choice for either name. The Attack of the Vine release notes (1.1.4): "Morph can only
    /// count as one of the characters for Duo Shift, which has a two-character requirement to use
    /// it. While you can shift onto Morph and another character with Duo Shift, Morph himself
    /// still only counts as one character." So the two bases are always two characters: Morph
    /// and a character with the other name, or two Morphs, each a legal choice by his own
    /// ability, but never one Morph alone.
    fn duo_match(&self, card: &crate::card::CardDef, a: u8, b: u8) -> bool {
        if card.name_len < 2 || a == b {
            return false;
        }
        let n0 = card.name_ids[0];
        let n1 = card.name_ids[1];
        let fits = |s: u8, n: u16| {
            self.db.cards[self.slots[s as usize].card as usize].has_name(n) || self.lab_shift_base(s, |x| x == n)
        };
        (fits(a, n0) && fits(b, n1)) || (fits(a, n1) && fits(b, n0))
    }

    fn potato(&self, slot: u8) -> bool {
        let id = self.db.names.get("potato").unwrap_or(0);
        id != 0 && self.db.cards[self.slots[slot as usize].card as usize].has_name(id)
    }

    pub fn rng_mut(&mut self) -> &mut Rng {
        &mut self.rng
    }
}

#[derive(Clone, Copy)]
enum Flow {
    Cont,
    Jump(u16),
    Stay,
    Wait,
}

#[derive(Clone, Copy)]
enum LookMode {
    Reveal(Kind),
    PickHand,
    Top,
}

impl Game {
    /// Place a permanent directly. Used by rules tests.
    pub fn test_spawn(&mut self, player: u8, card: u16, exerted: bool, drying: bool) -> Option<u8> {
        let slot = self.free_slot()?;
        self.place(slot, player, card, exerted, drying);
        self.slots[slot].played_this_turn = if drying { 1 } else { 0 };
        self.initial[player as usize] = self.initial[player as usize].saturating_add(1);
        Some(slot as u8)
    }

    pub fn test_main(&mut self, player: u8) {
        self.active = player;
        self.phase = Phase::Main;
        self.pending = Pending::None;
        self.frame = Frame::inactive();
        self.cardnet_frame_start();
        self.bag_len = 0;
        self.challenge = None;
        self.outcome = Outcome::Ongoing;
        self.end_queued = false;
        self.effects_cleared = false;
    }

    pub fn test_ink(&mut self, player: u8, ready: u8) {
        let n = ready.min(MAX_ZONE as u8);
        let p = &mut self.players[player as usize];
        for i in 0..n {
            p.ink[i as usize] = 0;
        }
        p.ink_len = n;
        p.ink_exerted = 0;
        self.initial[player as usize] = self.initial[player as usize].saturating_add(n);
        // A test helper rewrote the zones: what either player knew of them is dropped.
        self.know_forget(player);
    }

    pub fn test_drops(&mut self, player: u8, drops: u8) {
        self.players[player as usize].ink_drops = drops;
    }

    pub fn test_lore(&mut self, player: u8, lore: i16) {
        self.players[player as usize].lore = lore;
    }

    pub fn test_hand(&mut self, player: u8, card: u16) {
        // A card dealt by a test: its owner knows it, the opponent doesn't.
        self.push_hand(player, card, Kn::only(player));
        self.initial[player as usize] = self.initial[player as usize].saturating_add(1);
    }

    /// Start from an exact opening, for checking this engine against the Python engine move by
    /// move (`lockstep` binary, `planner/lockstep.py`): both decks top card first, both hands after
    /// any mulligan, and the starting player. The game then begins as `begin` does.
    pub fn from_setup(db: Arc<CardDb>, decks_top_first: [&[u16]; 2], hands: [&[u16]; 2], starting: u8) -> Self {
        Self::from_setup_opening(db, decks_top_first, hands, starting, Opening::Keep)
    }

    /// `from_setup`, with the opening step to take. `Opening::Keep` is `from_setup`: both players
    /// keep these hands. With `Opening::Mulligan` the game stops on the starting player's mulligan
    /// decision (2.2.2), and these hands are the opening hands. A player who puts cards back draws
    /// up to their hand's size from the top of their deck, then shuffles (2.2.2.1-2.2.2.3).
    pub fn from_setup_opening(db: Arc<CardDb>, decks_top_first: [&[u16]; 2], hands: [&[u16]; 2], starting: u8, opening: Opening) -> Self {
        let all = |seat: usize| -> Vec<u16> {
            let mut v = hands[seat].to_vec();
            v.extend_from_slice(decks_top_first[seat]);
            v
        };
        let (a, b) = (all(0), all(1));
        let mut game = Game::begin(db, &a, &b, 0, Opening::Mulligan);
        for seat in 0..2usize {
            game.set_zone_cards(seat as u8, decks_top_first[seat], hands[seat], None);
        }
        game.starting = starting;
        game.active = starting;
        game.mulligan_player = starting;
        match opening {
            Opening::Keep => {
                game.phase = Phase::Ready;
                game.advance();
            }
            Opening::Mulligan => {
                for seat in 0..2usize {
                    // What `apply_mulligan` draws back up to: this opening hand's size.
                    game.players[seat].opening = hands[seat].len().min(MAX_ZONE) as u8;
                }
            }
        }
        game
    }

    /// Replace a player's deck (top card first), hand and, if given, discard pile. Used after a
    /// random step (a shuffle, a random discard), where the two engines' random choices differ.
    pub fn set_zone_cards(&mut self, seat: u8, deck_top_first: &[u16], hand: &[u16], discard: Option<&[u16]>) {
        // Zones hold MAX_ZONE cards (a player owns at most that many, see MAX_ZONE): a longer zone
        // stops the engine instead of being cut short (D07).
        for (zone, len) in [("deck", deck_top_first.len()), ("hand", hand.len()), ("discard", discard.map_or(0, |d| d.len()))] {
            assert!(len <= MAX_ZONE, "{zone} of {len} cards: this engine's zones hold at most {MAX_ZONE} cards (MAX_ZONE)");
        }
        let p = &mut self.players[seat as usize];
        let n = deck_top_first.len().min(MAX_ZONE);
        for (i, card) in deck_top_first.iter().take(n).rev().enumerate() {
            p.deck[i] = *card; // the top of the deck is the last element
        }
        p.deck_len = n as u8;
        let h = hand.len().min(MAX_ZONE);
        // A card that stays keeps its `hand_ser`: the first unclaimed old card with its id.
        let old: Vec<(u16, u16)> = (0..p.hand_len as usize).map(|i| (p.hand[i], p.hand_ser[i])).collect();
        let mut claimed = vec![false; old.len()];
        p.hand_ser = [0; MAX_ZONE];
        for (i, card) in hand[..h].iter().enumerate() {
            if let Some(j) = (0..old.len()).find(|&j| !claimed[j] && old[j].0 == *card) {
                claimed[j] = true;
                p.hand_ser[i] = old[j].1;
            }
        }
        p.hand[..h].copy_from_slice(&hand[..h]);
        p.hand_len = h as u8;
        if let Some(discard) = discard {
            self.disc_replace(seat, discard);
        }
        // The deck order and hand came from outside, not from following the cards: the deck's
        // facts become floats and what no longer fits is forgotten (knowledge.rs).
        self.know_reconcile(seat);
    }

    /// The position as both engines describe it for move-by-move comparison. Same fields and order
    /// as `summary` in planner/lockstep.py: `turn` counts every player's turn (the Python engine's
    /// numbering); permanents are described without ids and sorted, so slot numbers don't matter.
    pub fn summary(&self) -> serde_json::Value {
        let name = |c: u16| self.db.cards.get(c as usize).map(|d| d.full_name.clone()).unwrap_or_default();
        let players: Vec<serde_json::Value> = (0..2usize)
            .map(|seat| {
                let p = &self.players[seat];
                // Hand, discard and inkwell order carry no rules meaning, so they are compared sorted;
                // the deck is compared in order (top card first) because draws depend on it.
                let sorted = |cards: &[u16]| -> Vec<String> {
                    let mut v: Vec<String> = cards.iter().map(|c| name(*c)).collect();
                    v.sort();
                    v
                };
                let inkwell = sorted(&p.ink[..p.ink_len as usize]);
                let hand = sorted(&p.hand[..p.hand_len as usize]);
                let discard = sorted(&p.discard[..p.discard_len as usize]);
                let mut board: Vec<String> = (0..MAX_SLOTS)
                    .filter(|s| self.occupied[*s] && self.slots[*s].owner as usize == seat)
                    .map(|s| {
                        let b = &self.slots[s];
                        let at = if b.at != EMPTY && self.occupied[b.at as usize] {
                            name(self.slots[b.at as usize].card)
                        } else {
                            "-".to_string()
                        };
                        format!(
                            "{}|{}|{}|dmg{}|at:{}|under{}|s{}w{}l{}",
                            name(b.card),
                            if b.exerted == 0 { "R" } else { "X" },
                            // Only characters dry (rules 5.1.1.11-5.1.1.12, 4.4.2); items and locations act at once.
                            if self.db.cards[b.card as usize].ctype != CType::Character {
                                "-"
                            } else if b.drying == 0 {
                                "dry"
                            } else {
                                "new"
                            },
                            b.damage,
                            at,
                            b.under_len as u16,
                            self.strength_of(s as u8).max(0),
                            self.willpower_of(s as u8).max(0),
                            self.lore_of(s as u8).max(0)
                        )
                    })
                    .collect();
                board.sort();
                serde_json::json!({
                    "lore": p.lore,
                    "ink": p.ink_len,
                    "ready_ink": p.ready_ink(),
                    "drops": p.ink_drops,
                    "inked": self.inked[seat],
                    "hand": hand,
                    "deck": p.deck[..p.deck_len as usize].iter().rev().map(|c| name(*c)).collect::<Vec<_>>(),
                    "discard": discard,
                    "inkwell": inkwell,
                    "board": board,
                })
            })
            .collect();
        let winner = match self.outcome {
            Outcome::Win(w) => serde_json::json!(w),
            _ => serde_json::Value::Null,
        };
        serde_json::json!({"turn": self.clock, "active": self.active, "winner": winner, "players": players})
    }

    /// True when the active player may make a free main-phase move (nothing pending), or the game
    /// is over. The lockstep comparison checks the two engines at these points only.
    pub fn is_settled(&self) -> bool {
        self.outcome != Outcome::Ongoing || (matches!(self.pending, Pending::None) && self.phase == Phase::Main)
    }

    /// The card in play that `m` picks when the pending decision is a single target on the board
    /// (Python's `vm_choose target:…`); the comparison program ranks look-alike positions by it.
    pub fn picked_card(&self, m: Move) -> Option<u16> {
        match (self.pending, m) {
            (Pending::Slots { .. }, Move::Choose(i)) => self.card_in(i.min(255) as u8),
            _ => None,
        }
    }

    /// The card in play in `slot`, if any (lockstep diagnostics).
    pub fn card_in(&self, slot: u8) -> Option<u16> {
        if (slot as usize) < MAX_SLOTS && self.occupied[slot as usize] {
            Some(self.slots[slot as usize].card)
        } else {
            None
        }
    }

    /// A fingerprint of the whole position (not the card database), to tell apart two positions
    /// with the same summary. Turn permissions and play restrictions count: The Black Cauldron's
    /// two abilities can leave the same summary, only one of them a permission.
    pub fn fingerprint(&self) -> u64 {
        let mut text = self.position_text();
        // This turn's free moves decide which free moves are still offered (rule 6.1.10,
        // `free_move_refused`). Only when there are any, so every other position keeps its key.
        if !self.free_moves.is_empty() {
            let mut moves = self.free_moves.clone();
            moves.sort_unstable();
            text.push_str(&format!("fm{moves:?}"));
        }
        fnv64(&text)
    }

    /// Rule 6.1.10 (loops): the position a free move is made from, for `free_moves`, as two parts:
    /// the position without where the characters are (`base`), and where they are (`at_part`), which
    /// is cheap to work out, so `free_move_refused` works out `base` only for a likely repeat.
    ///
    /// It is the fingerprint's position less what no Core program reads once a move is over: this
    /// turn's "moved" and "chosen" history rows (they are read only as each happens, by triggered
    /// abilities; of the rows read later, by history counts and ordinals, a move adds only "moved",
    /// read by Vine Entrance - Ominous Passageway's first-time ordinal, and its move cost is 1, so
    /// no free move goes there), the discard trips of cards in a hand (`trip_key`), and which hidden
    /// card is where: hands, decks, inkwells and facedown cards under permanents count only by
    /// number. A search copy re-deals those cards (view.rs `determinize`, the planner's
    /// `search_redeal_with`) and must offer the moves the game offers; in Core no move or move
    /// trigger changes hidden cards without a change everyone sees (a draw changes a hand's size, a
    /// discard the discard pile). The players and slots are hashed rather than written out:
    /// written out, the key cost some 60 times a quest.
    fn loop_parts(&self) -> (u64, u64) {
        use std::hash::{Hash, Hasher};
        let mut h = KeyHasher(0);
        for p in &self.players {
            Player { deck: [0; MAX_ZONE], hand: [0; MAX_ZONE], hand_ser: [0; MAX_ZONE], ink: [0; MAX_ZONE], ..*p }.hash(&mut h);
        }
        for perm in &self.slots {
            let mut q = Perm { at: 0, ..*perm };
            for i in 0..(q.under_len as usize).min(MAX_UNDER).min(64) {
                if q.under_down & (1 << i) != 0 {
                    q.under[i] = 0;
                }
            }
            q.hash(&mut h);
        }
        self.occupied.hash(&mut h);
        h.write(self.position_rest(false).as_bytes());
        (h.finish(), self.at_part())
    }

    /// Where the characters in play are, for `loop_parts`: a sum of one term per slot in play
    /// (`at_mix`).
    fn at_part(&self) -> u64 {
        (0..MAX_SLOTS).filter(|&s| self.occupied[s]).fold(0u64, |a, s| a.wrapping_add(at_mix(s as u8, self.slots[s].at)))
    }

    /// The text `fingerprint` hashes.
    fn position_text(&self) -> String {
        format!("{:?}{:?}{:?}{}", self.key_players(), self.slots, self.occupied, self.position_rest(true))
    }

    /// Both players as the position keys read them: discard serials only name cards (what they
    /// tell, a card's own trips to the discard this turn, rule 6.1.6, is `trip_key`).
    fn key_players(&self) -> [Player; 2] {
        self.players.map(|p| Player { hand_ser: [0; MAX_ZONE], ..p })
    }

    /// `position_text` after the players, the slots and `occupied`; for `loop_parts` (`all` false)
    /// without this turn's "moved" and "chosen" history rows and without `trip_key`.
    fn position_rest(&self, all: bool) -> String {
        // `trail_key`: lasting effects the summary doesn't show (Gaston - Frightful Bully's "chosen
        // opposing character can't challenge" on one character or another are two positions).
        let forbid: Vec<_> = self.trail.forbid.iter().filter(|r| r.until > self.clock).collect();
        let limbo: Vec<Limbo> = self.limbo[..self.limbo_n as usize].iter().map(|l| Limbo { ser: 0, ..*l }).collect();
        format!(
            "{:?}{:?}{:?}{:?}{:?}{:?}{:?}{}{}{:?}{:?}{}",
            &self.ref_fx[..self.ref_n as usize],
            &self.reductions[..self.red_len as usize],
            &self.once_fx[..self.once_n as usize],
            &self.once_slot[..self.once_n as usize],
            self.activations,
            self.inked,
            limbo,
            self.clock,
            self.trail_key(all),
            &self.play_perms,
            forbid,
            if all { self.trip_key() } else { String::new() }
        ) + &self.merged_key()
    }

    /// This turn's Duo and Combo Shift merges for the position keys (`merged`): they decide which
    /// character a "challenges" row names for PROTECTIVE PRESENCE (`merged_entry`). Only when there
    /// are any, so every other position keeps its key.
    fn merged_key(&self) -> String {
        if self.merged.is_empty() {
            return String::new();
        }
        let mut m = self.merged.clone();
        m.sort_unstable();
        format!("mg{m:?}")
    }

    /// Test helper: put a card on top of a player's discard pile (counted like `test_hand`).
    pub fn test_discard(&mut self, player: u8, card: u16) {
        let ser = self.new_serial();
        if self.disc_append(player, card, ser) {
            self.initial[player as usize] = self.initial[player as usize].saturating_add(1);
        }
    }

    /// Test helper: the engine's own effect code changes a stat of the card in `slot`
    /// (`apply_buff`, as a native program's `BuffChosen` does), resolved by `controller`.
    pub fn test_native_buff(&mut self, controller: u8, slot: u8, stat: Stat, amt: i8, dur: Dur) {
        let saved = self.frame.controller;
        self.frame.controller = controller;
        self.apply_buff(slot, stat, amt, dur);
        self.frame.controller = saved;
    }

    /// Test helper: the engine's own effect code grants the card in `slot` a keyword
    /// (`apply_grant`, as a native program's `GrantChosen` does), resolved by `controller`.
    pub fn test_native_grant(&mut self, controller: u8, slot: u8, grant: KwGrant, dur: Dur) {
        let saved = self.frame.controller;
        self.frame.controller = controller;
        self.apply_grant(slot, grant, dur);
        self.frame.controller = saved;
    }

    /// Test helper: a timed row "during their next turn" giving the card in `slot` the keywords
    /// `kw` (`KW_*` bits), as a lab grant with that duration makes it (`push_aura_row`).
    pub fn test_next_turn_aura(&mut self, slot: u8, kw: u16) {
        let owner = self.slots[slot as usize].owner;
        self.push_aura_row(slot, 0, 0, kw, 0, 3, owner);
    }

    /// Test helper: the Ready step's work on the current position (the readying, and unless a
    /// capped readying waits for its choice, the rest of the step), leaving the phase as it is.
    pub fn test_ready_step(&mut self) {
        if self.do_ready() {
            self.finish_ready_step();
        }
    }

    /// Test helper: move the whole hand to the bottom of the deck, so card counts stay the same.
    pub fn test_empty_hand(&mut self, player: u8) {
        let p = &mut self.players[player as usize];
        while p.hand_len > 0 && (p.deck_len as usize) < MAX_ZONE {
            p.hand_len -= 1;
            p.hand_ser[p.hand_len as usize] = 0;
            let card = p.hand[p.hand_len as usize];
            p.deck.copy_within(0..p.deck_len as usize, 1);
            p.deck[0] = card;
            p.deck_len += 1;
        }
        // A test helper rewrote the zones: what either player knew of them is dropped.
        self.know_forget(player);
    }

    /// Test helper: the cards in `player`'s Play zone that aren't in play and aren't in any pile
    /// (`Player::play_rest`), in order, as (card, facedown).
    pub fn test_play_rest(&self, player: u8) -> Vec<(u16, bool)> {
        let p = &self.players[player as usize];
        (0..p.play_rest_len as usize).map(|i| (p.play_rest[i], p.play_rest_down & (1u64 << i) != 0)).collect()
    }

    /// Test helper: the name of the card on top of `slot` for its limited uses (`Trail::lim_top`).
    /// Each card put into a place or shifted on top gets its own, and a covered card takes its own
    /// back when it is the top card again, so two copies of one card in a stack have different
    /// names: a test can tell which copy is on top.
    pub fn test_top_name(&self, slot: u8) -> u16 {
        self.lim_id(slot)
    }

    /// Test helper: whether the card in `slot` can't quest, and whether it can't challenge, because
    /// of a restriction or an effect on it (what `can_quest` / `can_challenge` check besides its
    /// state): "they can't quest or challenge for the rest of this turn".
    pub fn test_cant_quest_or_challenge(&self, slot: u8) -> (bool, bool) {
        let s = &self.slots[slot as usize];
        (
            s.cant_quest != 0 || self.lab_forbids(slot, LAB_NO_QUEST) || self.ref_blocks(slot, RESTRICT_QUEST),
            s.cant_challenge != 0 || self.lab_forbids(slot, LAB_NO_CHALLENGE) || self.ref_blocks(slot, RESTRICT_CHALLENGE),
        )
    }

    /// Test helper: put the top `n` cards of the owner's deck facedown under `slot`, as Boost does.
    pub fn test_put_under(&mut self, slot: u8, n: u8) {
        let owner = self.slots[slot as usize].owner as usize;
        for _ in 0..n {
            if self.players[owner].deck_len == 0 || self.slots[slot as usize].under_len as usize >= MAX_UNDER {
                break;
            }
            self.players[owner].deck_len -= 1;
            let card = self.players[owner].deck[self.players[owner].deck_len as usize];
            self.push_under(slot, card, true, Kn::NONE);
        }
        // A test helper rewrote the zones: what either player knew of them is dropped.
        self.know_forget(owner as u8);
    }

    pub fn test_ready(&mut self, slot: u8) {
        if self.occupied[slot as usize] {
            self.slots[slot as usize].exerted = 0;
            self.slots[slot as usize].drying = 0;
        }
    }

    pub fn test_evasive(&self, slot: u8) -> bool {
        self.flags(slot) & crate::effect::KW_EVASIVE != 0
    }

    pub fn test_ward(&self, slot: u8) -> bool {
        self.flags(slot) & crate::effect::KW_WARD != 0
    }

    pub fn test_damage(&mut self, slot: u8, damage: u8) {
        if self.occupied[slot as usize] {
            self.slots[slot as usize].damage = damage;
        }
    }

    /// Test helper: banish the card in `slot` now (its "leaves play" and "banished" events fire),
    /// for example while triggered abilities wait in the bag.
    pub fn test_banish(&mut self, slot: u8) {
        self.banish(slot);
    }

    /// Test helper: `player` shifts `card` onto the stack in `slot` now, as a Shift play during a
    /// resolution does (Rapunzel & Flynn Rider - Unlikely Pair's FRESH START, Syndrome - Out for
    /// Revenge's GOT ME MONOLOGUING!): its "played" event is noted and its abilities trigger. No
    /// cost is paid and no name is checked.
    pub fn test_shift_onto(&mut self, player: u8, card: u16, slot: u8) {
        self.shift_onto(player, card, slot, false, false);
    }

    /// Test helper: the top card of the stack in `slot`, a Temporary Shift card, returns to its
    /// player's hand now (its delayed ability resolving, 8.10.8.5), without ending the turn.
    pub fn test_temporary_return_now(&mut self, slot: u8) {
        let p = self.slots[slot as usize];
        self.resolve_temp_shift(slot, p.owner, p.card, p.seq, self.lim_id(slot), 0);
    }

    pub fn test_exerted(&self, slot: u8) -> bool {
        self.occupied[slot as usize] && self.slots[slot as usize].exerted != 0
    }

    pub fn test_drying(&self, slot: u8) -> bool {
        self.occupied[slot as usize] && self.slots[slot as usize].drying != 0
    }

    pub fn test_damage_of(&self, slot: u8) -> u8 {
        if self.occupied[slot as usize] {
            self.slots[slot as usize].damage
        } else {
            0
        }
    }

    pub fn test_in_play(&self, slot: u8) -> bool {
        self.occupied[slot as usize]
    }

    /// Test helper: the character whose ability put damage on the card in `slot` since the last
    /// game state check (rule 1.8.1.4, second clause; `Perm::hurt_by`), or None.
    pub fn test_hurt_by(&self, slot: u8) -> Option<u8> {
        let p = &self.slots[slot as usize];
        (self.occupied[slot as usize] && p.hurt_by != EMPTY).then_some(p.hurt_by)
    }

    /// The cards recorded as "chosen" this turn (Python history `chosen` rows), as (slot, card).
    pub fn test_chosen_this_turn(&self) -> Vec<(u8, u16)> {
        self.turn_hist().filter(|h| h.ev == crate::lab::EV_CHOSEN).map(|h| (h.slot, h.card)).collect()
    }

    /// The cards that left a discard this turn, one entry per "discard_left" event (player, card;
    /// card 0 when the row names none).
    pub fn test_discard_left_this_turn(&self) -> Vec<(u8, u16)> {
        self.turn_hist().filter(|h| h.ev == crate::lab::EV_DISCARD_LEFT).map(|h| (h.player, h.card)).collect()
    }

    /// The cards dealt damage this turn, one entry per "damage_dealt" event (slot, card).
    pub fn test_dealt_this_turn(&self) -> Vec<(u8, u16)> {
        self.turn_hist().filter(|h| h.ev == crate::lab::EV_DAMAGE).map(|h| (h.slot, h.card)).collect()
    }

    /// The slots recorded as "readied" this turn (Python history `readied` rows).
    pub fn test_readied_this_turn(&self) -> Vec<u8> {
        self.turn_hist().filter(|h| h.ev == crate::lab::EV_READIED).map(|h| h.slot).collect()
    }

    /// The lab abilities (indexes into `CardDb::lab.effects`) of the card in `slot` that can be
    /// used now, in the order `legal` lists them: `Move::Activate { ability: 160 + i }` is the
    /// i-th. Used by rules tests to tell which of a card's abilities is offered.
    pub fn test_usable_lab_abilities(&self, slot: u8) -> Vec<u16> {
        self.act_effects(slot)
    }

    /// Test helper: how many triggered abilities wait in the bag, both players' together.
    pub fn test_bag_len(&self) -> usize {
        self.bag_len as usize
    }

    pub fn test_card_at(&self, slot: u8) -> Option<u16> {
        if self.occupied[slot as usize] {
            Some(self.slots[slot as usize].card)
        } else {
            None
        }
    }

    pub fn test_strength(&self, slot: u8) -> i16 {
        self.strength_of(slot)
    }

    pub fn test_resist(&self, slot: u8) -> i16 {
        self.resist_of(slot)
    }

    pub fn test_discard_len(&self, player: u8) -> u8 {
        self.players[player as usize].discard_len
    }

    pub fn owner_of(&self, slot: u8) -> u8 {
        if self.occupied[slot as usize] {
            self.slots[slot as usize].owner
        } else {
            255
        }
    }

    pub fn test_at(&self, slot: u8) -> u8 {
        if self.occupied[slot as usize] {
            self.slots[slot as usize].at
        } else {
            EMPTY
        }
    }

    /// Test helper: whether the card in `slot` has the named classification now, printed or
    /// gained (`slot_has_class`).
    pub fn test_has_class(&self, slot: u8, name: &str) -> bool {
        let class = self.class_id(name);
        class != 0 && self.slot_has_class(slot, class)
    }

    pub fn audit(&self) -> Result<(), String> {
        for p in 0..2 {
            let mut n = 0usize;
            let pl = &self.players[p];
            n += pl.deck_len as usize + pl.hand_len as usize + pl.discard_len as usize + pl.ink_len as usize;
            // Cards left in the Play zone, not in play (`Player::play_rest`).
            n += pl.play_rest_len as usize;
            if pl.ink_exerted > pl.ink_len {
                return Err(format!("player {p} exerted ink exceeds inkwell"));
            }
            if pl.lore < 0 {
                return Err(format!("player {p} negative lore"));
            }
            for s in 0..MAX_SLOTS {
                if !self.occupied[s] || self.slots[s].owner != p as u8 {
                    continue;
                }
                n += 1;
                n += self.slots[s].under_len as usize;
                if self.slots[s].at != EMPTY {
                    let at = self.slots[s].at as usize;
                    if at >= MAX_SLOTS || !self.occupied[at] || !self.is_location(self.slots[s].at) {
                        return Err(format!("slot {s} points at missing location"));
                    }
                }
            }
            n += self.limbo[..self.limbo_n as usize].iter().filter(|l| l.owner == p as u8).count();
            if self.frame.revealed_owner == p as u8 {
                n += self.frame.revealed_len as usize;
            }
            if n != self.initial[p] as usize {
                return Err(format!(
                    "player {p} card count {n}, started with {}",
                    self.initial[p]
                ));
            }
        }
        Ok(())
    }

    pub(crate) fn player_hidden_pool(&self, player: u8, include_hand: bool) -> (Vec<u16>, u8, u8, u8) {
        let pl = &self.players[player as usize];
        let mut pool = Vec::new();
        pool.extend_from_slice(&pl.deck[..pl.deck_len as usize]);
        pool.extend_from_slice(&pl.ink[..pl.ink_len as usize]);
        if include_hand {
            pool.extend_from_slice(&pl.hand[..pl.hand_len as usize]);
        }
        (pool, pl.hand_len, pl.ink_len, pl.deck_len)
    }

    pub(crate) fn refill_hidden(&mut self, player: u8, pool: &[u16], include_hand: bool, hand_n: u8, ink_n: u8) {
        let mut i = 0;
        let p = &mut self.players[player as usize];
        if include_hand {
            // Other cards: none of them is known to be one that left a discard pile.
            p.hand_ser = [0; MAX_ZONE];
            for h in 0..hand_n as usize {
                p.hand[h] = pool[i];
                i += 1;
            }
            p.hand_len = hand_n;
        }
        for k in 0..ink_n as usize {
            p.ink[k] = pool[i];
            i += 1;
        }
        p.ink_len = ink_n;
        let deck_n = pool.len() - i;
        for d in 0..deck_n {
            p.deck[d] = pool[i];
            i += 1;
        }
        p.deck_len = deck_n as u8;
    }
}

fn clamp_mod(delta: i16) -> i8 {
    delta.clamp(i8::MIN as i16, i8::MAX as i16) as i8
}

fn remove_one(pool: &mut Vec<u16>, card: u16) {
    if let Some(i) = pool.iter().position(|c| *c == card) {
        pool.swap_remove(i);
    }
}

include!("lab_exec.rs");
include!("lab_reveal.rs");
include!("knowledge.rs");

/// One slot's term of `Game::at_part`: a splitmix64 of the slot and where its character is.
fn at_mix(slot: u8, at: u8) -> u64 {
    let mut z = ((slot as u64) << 8 | at as u64).wrapping_add(0x9e3779b97f4a7c15);
    z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
    z ^ (z >> 31)
}

/// FNV-1a over the text's bytes (`Game::fingerprint`).
fn fnv64(text: &str) -> u64 {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in text.bytes() {
        h ^= b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    h
}

/// `Game::loop_parts`'s hasher: eight bytes at a time, each mixed in by a rotate, an xor and a multiply
/// (the Fx hash's step), then a final mix.
struct KeyHasher(u64);

impl std::hash::Hasher for KeyHasher {
    fn write(&mut self, bytes: &[u8]) {
        let mut chunks = bytes.chunks_exact(8);
        for c in &mut chunks {
            self.add(u64::from_le_bytes(c.try_into().unwrap()));
        }
        let rest = chunks.remainder();
        if !rest.is_empty() {
            let mut b = [0u8; 8];
            b[..rest.len()].copy_from_slice(rest);
            self.add(u64::from_le_bytes(b) ^ ((rest.len() as u64) << 56));
        }
    }

    fn finish(&self) -> u64 {
        let mut x = self.0;
        x ^= x >> 33;
        x = x.wrapping_mul(0xff51afd7ed558ccd);
        x ^= x >> 33;
        x
    }
}

impl KeyHasher {
    fn add(&mut self, w: u64) {
        self.0 = (self.0.rotate_left(5) ^ w).wrapping_mul(0x517cc1b727220a95);
    }
}

// Read-only accessors for the planner crate (crates/planner, PARITY.md checkpoint 4). They live
// in child modules so they can read the game's private fields; they must never change a rule or
// the state.
pub mod planner_choice;
mod planner_encode;
pub use planner_encode::ENCODE_STATUS_BITS;
mod planner_preview;
pub use planner_preview::{
    PREVIEW_FIELDS, PREVIEW_NAMES, PUBLIC_COUNTS, PV_BANISHED_ME, PV_BANISHED_OPP, PV_CHARS_ME, PV_CHARS_OPP, PV_CHOICE_ME,
    PV_CHOICE_OPP, PV_DAMAGE_ME, PV_DAMAGE_OPP, PV_DECK_ME, PV_EXERTED_ME, PV_EXERTED_OPP, PV_HAND_ME, PV_HAND_OPP,
    PV_INKWELL_ME, PV_INK_READY_ME, PV_LORE_ME, PV_LORE_OPP, PV_LOST, PV_OTHERS_ME, PV_OTHERS_OPP, PV_TURN_ENDS, PV_WON,
};
mod planner_search;
mod planner_usage;
mod planner_cardnet;
mod planner_effects;
pub use planner_effects::{CardnetPublicEffect, CardnetEffectBinding, cardnet_effect_vocabulary};
mod planner_winning_turn;
pub use planner_cardnet::{
    CardnetPending, CardnetPick, CardnetMoveV6, CARDNET_HIST_KINDS, CARDNET_HIST_NAMES, CARDNET_NO_POSITION, CARDNET_RULES, CARDNET_RULE_NAMES, CARDNET_STEP_NAMES,
};
mod scenario_read;
