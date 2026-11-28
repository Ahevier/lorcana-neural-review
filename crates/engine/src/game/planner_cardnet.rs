//! Read-only accessors for crates/planner's CardNet observation (crates/planner/src/cardnet/obs.rs, docs/CARDNET.md 2),
//! and CardNet's bookkeeping. Nothing here may change a rule or the state the rules read: every accessor takes `&self`
//! and only reads; the bookkeeping (`CardnetBook`) is state no rule reads, written by two calls in game.rs.
//!
//! - `cardnet_step`: the turn step (rules 3.1-3.4; the opening's mulligan, 2.2.2).
//! - `cardnet_history`, `cardnet_last_history`: this turn's history (`Game::hist`, the rows the ordinals and history
//!   counts read) and the previous turn's (bookkeeping), counted per side and event kind (`CARDNET_HIST_NAMES`);
//!   `cardnet_mulligans`: the cards each player put back (bookkeeping).
//! - `cardnet_turn_rules`: a player's pending "you pay N less for the next …" discounts, this turn's permissions to
//!   play from another zone, pending "the next character you play …" rows, play restrictions and inks left
//!   (`CARDNET_RULE_NAMES`).
//! - `cardnet_at`, `cardnet_under_faceup`: the location a character is at; the public cards under a permanent.
//! - `cardnet_known`: every fact and float of a viewer's knowledge record (perfect memory, docs/KNOWLEDGE.md), a
//!   facedown card under a permanent with that permanent's slot.
//! - `cardnet_inkwell`, `cardnet_facedown`: the real cards of an inkwell and of a player's facedown cards. These are
//!   hidden cards: the observation reads them only into the pools a player can work out by elimination from a
//!   decklist (all of a player's hidden cards together, less what the viewer's record names), never one by one.
//! - `cardnet_bag`, `cardnet_resolving`, `cardnet_picked`: the triggered abilities waiting in the bag, the ability the
//!   current decision resolves (`CardnetPending`, with the keyword whose ability it is), and what that ability has
//!   picked so far, in the order picked, each with the decision bucket it was picked in (`CardnetPick`; the order is
//!   bookkeeping, `CardnetBook::picks`). All public.
//! - `cardnet_exposures`: `exposures_if_exerted`'s numbers for less work.
#[allow(unused_imports)]
use super::*;

/// `Game::cardnet_history`'s event kinds, in order. Each counts this turn's history rows of one kind by the player the
/// row names (its `player`, the "event player"):
///
/// | kind | rows |
/// |---|---|
/// | played_character, played_action, played_song, played_item, played_location | "played", by the type of the card played (a song is an action, so it counts as both; a Shift play counts as played) |
/// | quested | "quested" |
/// | challenged | "challenges": the challenging character's player |
/// | banished | "banished": the banished card's player |
/// | discard_entered | "discard_entered": cards put into that player's discard, from any zone |
/// | drew | "draw", one per card drawn (on the first turn the engine's history also holds the opening hands' and the mulligans' draws) |
/// | inked | "inkwell_entered": cards put into that player's inkwell, as the turn's ink or by an effect |
/// | healed | "healed": the card damage was removed from, by its player |
/// | damaged | "damage_dealt": one per card dealt damage, by that card's player |
/// | moved | "moved": a character moved to a location |
/// | sang | "sung" with a singer: each character that exerted to sing a song |
/// | shifted | "played" of a card put on top of a stack (Shift, Duo and Combo Shift) |
/// | boosted | "boost_used" |
/// | exerted | "exerted" |
/// | readied | "readied" |
/// | left_play_not_banished | "leaves" rows less "banished" rows: cards that left play otherwise than banished (returned to a hand, put into a deck or an inkwell; the history doesn't record where) |
/// | under_put | "under_put": a card put under one of that player's permanents |
/// | discarded | "discarded": cards discarded from that player's hand |
/// | discard_left | "discard_left": cards that left that player's discard |
pub const CARDNET_HIST_NAMES: [&str; CARDNET_HIST_KINDS] = [
    "played_character",
    "played_action",
    "played_song",
    "played_item",
    "played_location",
    "quested",
    "challenged",
    "banished",
    "discard_entered",
    "drew",
    "inked",
    "healed",
    "damaged",
    "moved",
    "sang",
    "shifted",
    "boosted",
    "exerted",
    "readied",
    "left_play_not_banished",
    "under_put",
    "discarded",
    "discard_left",
];
pub const CARDNET_HIST_KINDS: usize = 23;

/// `Game::cardnet_turn_rules`' readings for one player, in order:
///
/// | reading | what |
/// |---|---|
/// | next_character, next_action, next_song, next_item, next_location | the pending "you pay N ⬡ less for the next …" discounts of that player's this turn (`push_reduction`; rules 4.3.6, 6.1.13.4): the most ⬡ they take together off one of that player's cards of that kind played normally (a song is an action, so it is in both), each discount applying as a payment applies it (`reduction_for`: its card filter, name and kind) |
/// | next_shift | the same for one of that player's characters with Shift, played with Shift (a discount for a Shift only counts here) |
/// | play_from_discard, play_from_under | that player's permissions this turn to play cards from their discard, and from under an item (`play_perms`) |
/// | next_entry | that player's pending "the next character you play this turn enters play …" rows (Powhatan's Staff) |
/// | play_forbidden | play restrictions in force on that player ("can't play actions until the start of your next turn": the other player's rows) |
/// | inks_left | cards that player may still put into their inkwell this turn (4.2.3.1), on their own turn; 0 on the other's |
///
/// "That player's cards" are all of them, wherever they are (hand, deck, discard, inkwell, in play, under a card, in the
/// Play zone): the decklist, which its player knows and the other player knows by the open-decklist assumption, so the
/// readings never depend on where a hidden card is.
pub const CARDNET_RULE_NAMES: [&str; CARDNET_RULES] = [
    "next_character",
    "next_action",
    "next_song",
    "next_item",
    "next_location",
    "next_shift",
    "play_from_discard",
    "play_from_under",
    "next_entry",
    "play_forbidden",
    "inks_left",
];
pub const CARDNET_RULES: usize = 11;

/// `Game::cardnet_step`'s steps, by number.
pub const CARDNET_STEP_NAMES: [&str; 6] = ["mulligan", "ready", "set", "draw", "main", "end"];

/// A deck position nobody knows (`Game::cardnet_known`).
pub const CARDNET_NO_POSITION: u8 = u8::MAX;

/// A triggered ability waiting in the bag, or the ability the current decision resolves (`Game::cardnet_bag`,
/// `Game::cardnet_resolving`), as the engine records it. All public: both players see the bag and the abilities
/// resolving, and an event's card is a card in play or in a public zone (`event_card`: the card in the event's slot,
/// or a card played, discarded or leaving a discard).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct CardnetPending {
    /// The ability's source card: the card whose ability it is, in play while it is still that card, else as it left
    /// play (planner_choice.rs `ChoiceCx::bag_card` and `choice_source` read it so); for an action's own effect the
    /// action; for a delayed return the card it returns. None when unknown.
    pub card: Option<u16>,
    /// The program the ability runs (an index of `LabCatalog::effects`), None for the engine's own abilities.
    pub effect: Option<u16>,
    /// Which of `card`'s own abilities it is, in the catalog's order: the card's program's effects in order, then its
    /// statics (`LabCard::effects` .. + `n_effects`, then its statics; data/executable.min.json's `effects` then
    /// `statics`, in the order `LabCatalog::parse` keeps them, which is the card token table's `abilities` order). None
    /// when the effect isn't one of that card's own: an ability another card granted or spawned, Support, a Temporary
    /// Shift return, the engine's own abilities.
    pub ability: Option<u8>,
    pub controller: u8,
    /// The source permanent's slot, while it is still that card in play.
    pub source: Option<u8>,
    /// The card the triggering event concerns (the character played, the one banished, the card discarded), if any.
    pub subject: Option<u16>,
    /// That card's slot, while it is still that card in play.
    pub subject_slot: Option<u8>,
    /// The keyword whose ability it is, as our catalog names keywords (`LabCatalog`'s `KW_NAMES`): "Support" for
    /// Support (printed or granted, 8.13.1), "Shift" for a Temporary Shift's delayed return (8.10.8.5: Temporary
    /// Shift "represents a Shift ability that creates a delayed triggered ability"; `ability` is then that card's
    /// Temporary Shift among its statics). None for any other ability.
    pub keyword: Option<&'static str>,
}

/// One pick of the ability the current decision resolves (`Game::cardnet_picked`).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct CardnetPick {
    /// Its place in the order the ability picked them: 0 for its first pick.
    pub order: u8,
    /// The decision bucket in force when it was picked (`Game::choice_context`, the move codes' context): the
    /// decision the pick answered ("deal damage to", "move damage from" and "to" are different buckets or orders).
    pub role: u8,
    /// The picked card: in play, or the card that left that place since (`Trail::gone`); for a card a zone instruction
    /// picks from a hand or a discard (`ZT_PICK`), that card.
    pub card: u16,
    /// Its slot while it is still that card in play (None for a card of a hand or a discard).
    pub slot: Option<u8>,
}

/// One pick as the bookkeeping holds it (`CardnetBook::picks`): a permanent (its slot and its `Perm::seq` then), or a
/// card of a hand or a discard a zone instruction picked (`zone`: its index in that zone and the card), with the bucket
/// in force when it was made.
#[derive(Clone, Copy, Debug, Default)]
struct PickRow {
    slot: u8,
    role: u8,
    seq: u16,
    zone: bool,
}

/// CardNet's bookkeeping (approved by Alex, Nov 23, 2026): the previous turn's history counts, the mulligans, and the
/// order of the resolving ability's picks with the decision each answered, which the rules keep nowhere (they keep
/// the picks as a set, `Frame::chosen`). No rule reads it. As `Game::know` is, it is a field of `Game`, not of
/// `Player` or `Perm`, so it is in no `summary`, `fingerprint`, `loop_parts`, `position_rest`, key or hash, and it
/// draws nothing from the RNG. tests/cardnet_book.rs plays games with it cleared after every move and checks they are
/// the same games.
#[derive(Clone, Copy, Debug)]
pub(super) struct CardnetBook {
    /// The turn before this one: its history counts, by seat and kind (`CARDNET_HIST_NAMES`).
    last: [[u16; CARDNET_HIST_KINDS]; 2],
    /// The cards each seat put back in its mulligan (2.2.2.1: the opponent sees how many).
    mulligans: [u8; 2],
    /// The picks of the ability resolving, in the order made (`cardnet_note_pick`); emptied as each ability starts
    /// (`cardnet_frame_start`).
    picks: [PickRow; MAX_SLOTS],
    n_picks: u8,
    /// The decision bucket in force as the move being applied began (`cardnet_move_start`): the role of the picks
    /// that move makes.
    role: u8,
}

impl Default for CardnetBook {
    fn default() -> Self {
        CardnetBook { last: [[0; CARDNET_HIST_KINDS]; 2], mulligans: [0; 2], picks: [PickRow::default(); MAX_SLOTS], n_picks: 0, role: 0 }
    }
}

// `CARDNET_HIST_NAMES` positions.
const H_PLAYED_CHARACTER: usize = 0;
const H_PLAYED_ACTION: usize = 1;
const H_PLAYED_SONG: usize = 2;
const H_PLAYED_ITEM: usize = 3;
const H_PLAYED_LOCATION: usize = 4;
const H_QUESTED: usize = 5;
const H_CHALLENGED: usize = 6;
const H_BANISHED: usize = 7;
const H_DISCARD_ENTERED: usize = 8;
const H_DREW: usize = 9;
const H_INKED: usize = 10;
const H_HEALED: usize = 11;
const H_DAMAGED: usize = 12;
const H_MOVED: usize = 13;
const H_SANG: usize = 14;
const H_SHIFTED: usize = 15;
const H_BOOSTED: usize = 16;
const H_EXERTED: usize = 17;
const H_READIED: usize = 18;
const H_LEFT_NOT_BANISHED: usize = 19;
const H_UNDER_PUT: usize = 20;
const H_DISCARDED: usize = 21;
const H_DISCARD_LEFT: usize = 22;
const _: () = assert!(H_DISCARD_LEFT + 1 == CARDNET_HIST_KINDS);

// `CARDNET_RULE_NAMES` positions.
const R_NEXT_CHARACTER: usize = 0;
const R_NEXT_ACTION: usize = 1;
const R_NEXT_SONG: usize = 2;
const R_NEXT_ITEM: usize = 3;
const R_NEXT_LOCATION: usize = 4;
const R_NEXT_SHIFT: usize = 5;
const R_PLAY_FROM_DISCARD: usize = 6;
const R_PLAY_FROM_UNDER: usize = 7;
const R_NEXT_ENTRY: usize = 8;
const R_PLAY_FORBIDDEN: usize = 9;
const R_INKS_LEFT: usize = 10;
const _: () = assert!(R_INKS_LEFT + 1 == CARDNET_RULES);

impl Game {
    /// The step the game is in, as `CARDNET_STEP_NAMES` numbers it: 0 the opening's mulligans (2.2.2), then the
    /// Beginning phase's Ready, Set and Draw steps (3.2.1-3.2.3), the Main phase (3.3) and the End of turn phase (3.4).
    pub fn cardnet_step(&self) -> u8 {
        match self.phase {
            Phase::Mulligan => 0,
            Phase::Ready => 1,
            Phase::Set => 2,
            Phase::Draw => 3,
            Phase::Main => 4,
            Phase::End => 5,
        }
    }

    /// This turn's history counted by kind (`CARDNET_HIST_NAMES`, which says which rows each kind counts), for each
    /// side: `out[0]` the rows naming `me`, `out[1]` the rows naming the other player. Every row is public: it is an
    /// event both players saw (nothing here reads a hidden card; the "played" rows' cards were played).
    pub fn cardnet_history(&self, me: u8, out: &mut [[u16; CARDNET_HIST_KINDS]; 2]) {
        let by_seat = self.cardnet_count(self.clock);
        let me = (me & 1) as usize;
        *out = [by_seat[me], by_seat[1 - me]];
    }

    /// The previous turn's history counts (the bookkeeping, `CardnetBook`), as `cardnet_history` counts this turn's:
    /// `out[0]` `me`'s, `out[1]` the other player's; zeros on the game's first turn.
    pub fn cardnet_last_history(&self, me: u8, out: &mut [[u16; CARDNET_HIST_KINDS]; 2]) {
        let me = (me & 1) as usize;
        *out = [self.cardnet.last[me], self.cardnet.last[1 - me]];
    }

    /// The cards each seat put back in its mulligan (the bookkeeping, `CardnetBook`), by seat; 0 for a seat that kept.
    pub fn cardnet_mulligans(&self) -> [u8; 2] {
        self.cardnet.mulligans
    }

    /// Bookkeeping, as turn `ended` ends and before its history is emptied (`advance`): its counts become the previous
    /// turn's.
    pub(super) fn cardnet_close_turn(&mut self, ended: u16) {
        self.cardnet.last = self.cardnet_count(ended);
    }

    /// Bookkeeping, from the mulligan (`apply_mulligan`): `player` put `n` cards back.
    pub(super) fn cardnet_note_mulligan(&mut self, player: u8, n: u8) {
        self.cardnet.mulligans[(player & 1) as usize] = n;
    }

    /// Bookkeeping, as a move is applied (`apply`): the decision it answers, which is the role of the picks it makes.
    pub(super) fn cardnet_move_start(&mut self) {
        self.cardnet.role = self.choice_context();
    }

    /// Bookkeeping, as an ability starts resolving (every `Frame` that starts: `start_frame`, a lab ability, an
    /// activated ability's cost): it has picked nothing yet.
    pub(super) fn cardnet_frame_start(&mut self) {
        self.cardnet.n_picks = 0;
    }

    /// Bookkeeping, as the ability resolving picks the permanent in `slot` (it joins `Frame::chosen` or `Frame::sel`):
    /// its place in the order and the decision it answered (`cardnet_move_start`). The same card picked again keeps
    /// its first place; a new card in that slot is a new pick (7.1.6).
    pub(super) fn cardnet_note_pick(&mut self, slot: u8) {
        let s = slot as usize;
        if s >= MAX_SLOTS || !self.occupied[s] {
            return;
        }
        let seq = self.slots[s].seq;
        let b = &mut self.cardnet;
        let n = b.n_picks as usize;
        if b.picks[..n].iter().any(|r| !r.zone && r.slot == slot && r.seq == seq) {
            return;
        }
        let mut k = 0usize;
        for i in 0..n {
            if b.picks[i].zone || b.picks[i].slot != slot {
                b.picks[k] = b.picks[i];
                k += 1;
            }
        }
        if k < MAX_SLOTS {
            b.picks[k] = PickRow { slot, role: b.role, seq, zone: false };
            k += 1;
        }
        b.n_picks = k as u8;
    }

    /// Bookkeeping, as a zone instruction picks the card at `index` of the hand or discard it takes from (`ZT_PICK`,
    /// which keeps those indices in `Frame::sel`): its place in the order and the decision it answered.
    pub(super) fn cardnet_note_zone_pick(&mut self, index: u8) {
        let Some(spec) = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)) else { return };
        let Some(&card) = self.zt_zone(&spec, self.frame.lk_player).get(index as usize) else { return };
        let b = &mut self.cardnet;
        let n = b.n_picks as usize;
        if b.picks[..n].iter().any(|r| r.zone && r.slot == index) || n >= MAX_SLOTS {
            return;
        }
        b.picks[n] = PickRow { slot: index, role: b.role, seq: card, zone: true };
        b.n_picks += 1;
    }

    /// Test helper: forget the bookkeeping (the previous turn's counts, the mulligans, the picks' order), leaving the
    /// rest as it is.
    pub fn test_clear_cardnet_book(&mut self) {
        self.cardnet = CardnetBook::default();
    }

    /// The history rows of turn `clock` (`Hist::turn`) counted by kind, by seat.
    fn cardnet_count(&self, clock: u16) -> [[u16; CARDNET_HIST_KINDS]; 2] {
        let mut out = [[0u16; CARDNET_HIST_KINDS]; 2];
        let mut left = [0u16; 2];
        let mut banished = [0u16; 2];
        for h in self.hist.iter().filter(|h| h.turn == clock && h.player <= 1) {
            let seat = h.player as usize;
            let o = &mut out[seat];
            let mut add = |k: usize| o[k] = o[k].saturating_add(1);
            match h.ev {
                EV_PLAYED => {
                    if let Some(card) = self.db.cards.get(h.card as usize) {
                        match card.ctype {
                            CType::Character => add(H_PLAYED_CHARACTER),
                            CType::Action => add(H_PLAYED_ACTION),
                            CType::Item => add(H_PLAYED_ITEM),
                            CType::Location => add(H_PLAYED_LOCATION),
                        }
                        if card.is_song {
                            add(H_PLAYED_SONG);
                        }
                    }
                    // A card put on top of a stack is the only "played" row with a mark (`Hist::top`, `push_hist`).
                    if h.top > 0 {
                        add(H_SHIFTED);
                    }
                }
                EV_QUESTED => add(H_QUESTED),
                EV_CHALLENGES => add(H_CHALLENGED),
                EV_BANISHED => {
                    add(H_BANISHED);
                    banished[seat] = banished[seat].saturating_add(1);
                }
                EV_DISCARD_ENTERED => add(H_DISCARD_ENTERED),
                EV_DRAW => add(H_DREW),
                EV_INKWELL => add(H_INKED),
                EV_HEALED => add(H_HEALED),
                EV_DAMAGE => add(H_DAMAGED),
                EV_MOVED => add(H_MOVED),
                EV_SUNG if h.slot != EMPTY => add(H_SANG),
                EV_BOOST => add(H_BOOSTED),
                EV_EXERTED => add(H_EXERTED),
                EV_READIED => add(H_READIED),
                EV_LEAVES => left[seat] = left[seat].saturating_add(1),
                EV_UNDER => add(H_UNDER_PUT),
                EV_DISCARDED => add(H_DISCARDED),
                EV_DISCARD_LEFT => add(H_DISCARD_LEFT),
                _ => {}
            }
        }
        for seat in 0..2 {
            out[seat][H_LEFT_NOT_BANISHED] = left[seat].saturating_sub(banished[seat]);
        }
        out
    }

    /// `seat`'s pending discounts and this turn's play permissions and restrictions (`CARDNET_RULE_NAMES`, in that
    /// order). All public: each is an effect both players saw resolve.
    pub fn cardnet_turn_rules(&self, seat: u8) -> [u16; CARDNET_RULES] {
        let seat = seat & 1;
        let mut out = [0u16; CARDNET_RULES];
        if self.reductions[..self.red_len as usize].iter().any(|r| r.player == seat) {
            let mut cards = self.cardnet_cards_of(seat);
            cards.sort_unstable();
            cards.dedup();
            for &c in &cards {
                let def = &self.db.cards[c as usize];
                // `reduction_for`'s pending part: every discount of `seat`'s the card takes, played this way.
                let total = |shift: bool| -> u16 {
                    self.reductions[..self.red_len as usize]
                        .iter()
                        .filter(|r| {
                            self.reduction_fits(r, seat, c, shift) && (def.kind_matches(r.kind) || (r.kind == Kind::Action && def.is_song))
                        })
                        .fold(0u16, |t, r| t.saturating_add(u16::from(r.amt)))
                };
                let plain = total(false);
                let k = match def.ctype {
                    CType::Character => R_NEXT_CHARACTER,
                    CType::Action => R_NEXT_ACTION,
                    CType::Item => R_NEXT_ITEM,
                    CType::Location => R_NEXT_LOCATION,
                };
                out[k] = out[k].max(plain);
                if def.is_song {
                    out[R_NEXT_SONG] = out[R_NEXT_SONG].max(plain);
                }
                if def.ctype == CType::Character && def.kw.shift != ShiftKind::None {
                    out[R_NEXT_SHIFT] = out[R_NEXT_SHIFT].max(total(true));
                }
            }
        }
        for p in self.play_perms.iter().filter(|p| p.owner == seat) {
            match p.zone {
                2 => out[R_PLAY_FROM_DISCARD] = out[R_PLAY_FROM_DISCARD].saturating_add(1),
                3 => out[R_PLAY_FROM_UNDER] = out[R_PLAY_FROM_UNDER].saturating_add(1),
                _ => {}
            }
        }
        let clock = self.clock;
        out[R_NEXT_ENTRY] = self.trail.entry.iter().filter(|e| e.on != 0 && e.turn == clock && e.owner == seat).count() as u16;
        out[R_PLAY_FORBIDDEN] = self.trail.forbid.iter().filter(|r| r.until > clock && r.owner != seat).count() as u16;
        if self.active == seat {
            out[R_INKS_LEFT] = u16::from(self.ink_limit(seat).saturating_sub(self.inked[seat as usize]));
        }
        out
    }

    /// Every card of `seat`'s, wherever it is: hand, deck, discard, inkwell, each permanent of theirs and the cards
    /// under it, their Play zone's other cards (`play_rest`, the actions resolving). Its decklist, as a multiset.
    fn cardnet_cards_of(&self, seat: u8) -> Vec<u16> {
        let p = &self.players[seat as usize];
        let mut v = Vec::with_capacity(MAX_ZONE);
        v.extend_from_slice(&p.hand[..p.hand_len as usize]);
        v.extend_from_slice(&p.deck[..p.deck_len as usize]);
        v.extend_from_slice(&p.discard[..p.discard_len as usize]);
        v.extend_from_slice(&p.ink[..p.ink_len as usize]);
        v.extend_from_slice(&p.play_rest[..p.play_rest_len as usize]);
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && self.slots[s].owner == seat {
                v.push(self.slots[s].card);
                v.extend_from_slice(&self.slots[s].under[..self.slots[s].under_len as usize]);
            }
        }
        v.extend(self.limbo[..self.limbo_n as usize].iter().filter(|l| l.owner == seat).map(|l| l.card));
        v
    }

    /// `exposures_if_exerted` (planner_encode.rs) with the same readings and results, made cheaper without changing
    /// any: of `encode_status` it reads only the two bits that function tests (bit 3 "can't be challenged" of the
    /// character, bit 2 "can't challenge" of each opposing character, by the same tests), and of each challenge preview
    /// (`preview_on_copy`) only what the counts need: the attacker's half is read only when the character would be
    /// banished. For each character in `slots`: (opposing characters whose challenge would banish it if it were exerted
    /// now, how many of those would survive that challenge). tests/cardnet_obs.rs checks it against
    /// `exposures_if_exerted` on random games.
    pub fn cardnet_exposures(&self, slots: &[u8], out: &mut Vec<(u8, u8)>) {
        out.clear();
        if slots.is_empty() {
            return;
        }
        // Without characters on both sides every exposure is (0, 0) (nobody could challenge): no copy needed.
        let has = |p: u8| (0..MAX_SLOTS).any(|s| self.occupied[s] && self.slots[s].owner == p && self.is_character(s as u8));
        if !(has(0) && has(1)) {
            out.extend(slots.iter().map(|_| (0u8, 0u8)));
            return;
        }
        let mut g = self.clone();
        for &slot in slots {
            let v = slot as usize;
            if v >= MAX_SLOTS || !g.occupied[v] || !g.is_character(slot) || g.cardnet_cant_be_challenged(slot) {
                out.push((0, 0));
                continue;
            }
            let me = g.slots[v].owner;
            let evasive = g.flags(slot) & KW_EVASIVE != 0;
            let saved = g.slots[v].exerted;
            g.slots[v].exerted = 1;
            let (mut n, mut free) = (0u8, 0u8);
            for c in 0..MAX_SLOTS as u8 {
                let cu = c as usize;
                if !g.occupied[cu] || g.slots[cu].owner == me || !g.is_character(c) || g.cardnet_cant_challenge(c) {
                    continue;
                }
                if evasive && g.flags(c) & (KW_EVASIVE | KW_ALERT) == 0 {
                    continue;
                }
                if let Some(attacker_banished) = g.cardnet_banishes(c, slot) {
                    n = n.saturating_add(1);
                    if !attacker_banished {
                        free = free.saturating_add(1);
                    }
                }
            }
            g.slots[v].exerted = saved;
            out.push((n, free));
        }
    }

    /// `encode_status` bit 2 alone (can't challenge now), by the same tests.
    fn cardnet_cant_challenge(&self, slot: u8) -> bool {
        self.slots[slot as usize].cant_challenge != 0 || self.lab_forbids(slot, LAB_NO_CHALLENGE) || self.ref_blocks(slot, RESTRICT_CHALLENGE)
    }

    /// `encode_status` bit 3 alone (can't be challenged), by the same tests.
    fn cardnet_cant_be_challenged(&self, slot: u8) -> bool {
        self.lab_forbids(slot, LAB_NO_BE_CHALLENGED) || self.ref_blocks(slot, RESTRICT_BE_CHALLENGED)
    }

    /// `preview_on_copy` (planner_encode.rs) of `attacker` challenging `defender` on this copy, by the same readings:
    /// None when the challenge wouldn't banish the defender, else whether it would banish the attacker. The copy is put
    /// back as it was.
    fn cardnet_banishes(&mut self, attacker: u8, defender: u8) -> Option<bool> {
        let (a, d) = (attacker as usize, defender as usize);
        if a >= MAX_SLOTS || d >= MAX_SLOTS || a == d || !self.occupied[a] || !self.occupied[d] {
            return None;
        }
        let saved = (self.challenge, self.slots[a].exerted);
        self.slots[a].exerted = 1;
        self.challenge = Some(Challenge { attacker, defender, stage: 0, hit: 0, seq: [self.slots[d].seq, self.slots[a].seq] });
        let location = self.is_location(defender);
        let atk = self.challenge_base(attacker);
        let mut to_def = (atk - self.resist_of(defender)).max(0);
        if self.lab_forbids(defender, LAB_NO_DAMAGE) || self.no_challenge_damage(defender) {
            to_def = 0;
        }
        let def_banished = to_def > 0 && self.slots[d].damage as i16 + to_def >= self.willpower_of(defender);
        let result = def_banished.then(|| {
            let def = if location { 0 } else { self.challenge_base(defender) };
            let mut to_atk = if location { 0 } else { (def - self.resist_of(attacker)).max(0) };
            if self.lab_forbids(attacker, LAB_NO_DAMAGE) || self.no_challenge_damage(attacker) {
                to_atk = 0;
            }
            to_atk > 0 && self.slots[a].damage as i16 + to_atk >= self.willpower_of(attacker)
        });
        (self.challenge, self.slots[a].exerted) = saved;
        result
    }

    /// The slot of the location the permanent in `slot` is at, if it is at one (`Perm::at`, read as `encode_perm`
    /// reads it).
    pub fn cardnet_at(&self, slot: u8) -> Option<u8> {
        let s = slot as usize;
        if s >= MAX_SLOTS || !self.occupied[s] {
            return None;
        }
        let at = self.slots[s].at;
        (at != EMPTY && self.occupied.get(at as usize).copied().unwrap_or(false)).then_some(at)
    }

    /// Everything `viewer` knows or remembers of either player's hidden cards: every fact and float of its knowledge
    /// record (perfect memory, docs/KNOWLEDGE.md), each given to `f(owner, card, zones, position, slot)`. A fact is
    /// one zone (`KNOW_DECK`, `KNOW_HAND`, `KNOW_INK`, `KNOW_UNDER`, `KNOW_REST`), a deck fact with its position from
    /// the top (0 = the next card drawn), every other `CARDNET_NO_POSITION` (a hand's or an inkwell's order tells a
    /// viewer nothing, the careful-opponent rule); a facedown card under a permanent comes with that permanent's slot
    /// (`slot`, else None); a float is the zones its card may be in, no position. Per owner (seat 0, then 1): the deck
    /// facts from the top, the hand facts (never on the viewer's own hand, which it holds), the inkwell facts, the
    /// facts under permanents (slot by slot, in pile order), the facts in the Play zone out of play, then the floats.
    /// Read from the record alone, never from where the cards are: it holds what `viewer` saw. Nothing when tracking
    /// is off (a search copy must carry the viewer's knowledge: `redeal_known_tracked`).
    pub fn cardnet_known(&self, viewer: u8, mut f: impl FnMut(u8, u16, u8, u8, Option<u8>)) {
        if !self.know.on {
            return;
        }
        let Some(kd) = self.know.data.as_deref() else { return };
        let v = viewer & 1;
        for p in 0..2u8 {
            let pl = &self.players[p as usize];
            let n = (pl.deck_len as usize).min(MAX_ZONE);
            for t in 0..n {
                let c = kd.fact(KNOW_DECK, v, p, n - 1 - t);
                if c != NO_CARD {
                    f(p, c, KNOW_DECK, t as u8, None);
                }
            }
            if p != v {
                for i in 0..(pl.hand_len as usize).min(MAX_ZONE) {
                    let c = kd.fact(KNOW_HAND, v, p, i);
                    if c != NO_CARD {
                        f(p, c, KNOW_HAND, CARDNET_NO_POSITION, None);
                    }
                }
            }
            for i in 0..(pl.ink_len as usize).min(MAX_ZONE) {
                let c = kd.fact(KNOW_INK, v, p, i);
                if c != NO_CARD {
                    f(p, c, KNOW_INK, CARDNET_NO_POSITION, None);
                }
            }
            for (slot, _, c) in self.know_under_facts(v, p) {
                f(p, c, KNOW_UNDER, CARDNET_NO_POSITION, Some(slot));
            }
            for (_, c) in self.know_rest_facts(v, p) {
                f(p, c, KNOW_REST, CARDNET_NO_POSITION, None);
            }
            for r in kd.rows_of(v, p) {
                f(p, r.card, r.mask & KNOW_ZONES, CARDNET_NO_POSITION, None);
            }
        }
    }

    /// The faceup cards under the permanent in `slot` (a Shift's base and its pile, cards put under faceup; 5.1.1.9),
    /// in pile order, each given to `f`. Public cards; the facedown ones are only counted (`encode_under`).
    pub fn cardnet_under_faceup(&self, slot: u8, mut f: impl FnMut(u16)) {
        let s = slot as usize;
        if s >= MAX_SLOTS || !self.occupied[s] {
            return;
        }
        let p = &self.slots[s];
        for i in 0..(p.under_len as usize).min(64) {
            if p.under_down & (1u64 << i) == 0 {
                f(p.under[i]);
            }
        }
    }

    /// The cards of `seat`'s inkwell, as the engine holds them. Hidden cards (see the module notes).
    pub fn cardnet_inkwell(&self, seat: u8) -> &[u16] {
        let p = &self.players[(seat & 1) as usize];
        &p.ink[..p.ink_len as usize]
    }

    /// Each of `owner`'s facedown cards, as the engine holds them: under that player's permanents (Boost, put-under
    /// cards; 8.4.1, 5.1.1.10), slot by slot in pile order, then the facedown cards left in their Play zone
    /// (`Player::play_rest`). Hidden cards (see the module notes); their number is public (`encode_under`).
    pub fn cardnet_facedown(&self, owner: u8, mut f: impl FnMut(u16)) {
        let owner = owner & 1;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.slots[s].owner != owner {
                continue;
            }
            let p = &self.slots[s];
            for i in 0..(p.under_len as usize).min(64) {
                if p.under_down & (1u64 << i) != 0 {
                    f(p.under[i]);
                }
            }
        }
        let pl = &self.players[owner as usize];
        for i in 0..(pl.play_rest_len as usize).min(64) {
            if pl.play_rest_down & (1u64 << i) != 0 {
                f(pl.play_rest[i]);
            }
        }
    }

    /// Each triggered ability waiting in the bag (6.2.3), in the bag's order, given to `f` (`CardnetPending`).
    pub fn cardnet_bag(&self, mut f: impl FnMut(CardnetPending)) {
        for item in self.bag[..self.bag_len as usize].iter() {
            f(self.cardnet_bag_item(item));
        }
    }

    /// One bag row as `CardnetPending`: its card as planner_choice.rs `ChoiceCx::bag_card` reads it (a bag decision's
    /// `pick`), its program and which of the card's abilities that is, its event's card.
    fn cardnet_bag_item(&self, item: &BagItem) -> CardnetPending {
        let valid = |card: u16| card != u16::MAX && (card as usize) < self.db.cards.len();
        let live = |s: u8| s != EMPTY && (s as usize) < MAX_SLOTS && self.occupied[s as usize];
        let mut p = CardnetPending { controller: item.controller & 1, ..CardnetPending::default() };
        if (253..=255).contains(&item.ability) {
            if live(item.slot) && self.slots[item.slot as usize].card == item.ctx_card {
                p.card = Some(item.ctx_card);
                p.source = Some(item.slot);
            } else {
                p.card = valid(item.ctx_card).then_some(item.ctx_card);
            }
            if item.ability == 253 {
                // A Temporary Shift's delayed return (8.10.8.5): the card's Temporary Shift ability made it.
                p.keyword = Some("Shift");
                p.ability = p.card.and_then(|c| self.cardnet_temporary_ability(c));
            }
            return p;
        }
        let s = item.slot;
        if live(s) && (item.src_seq == u16::MAX || self.slots[s as usize].seq == item.src_seq) {
            p.card = Some(self.slots[s as usize].card);
            p.source = Some(s);
        } else if item.src_card != u16::MAX {
            p.card = valid(item.src_card).then_some(item.src_card);
        } else if s != EMPTY && (s as usize) < MAX_SLOTS && item.src_seq != u16::MAX {
            p.card = self.departed_of(s, item.src_seq).map(|(c, _)| c).filter(|&c| valid(c));
        }
        if item.ability == 182 {
            // Support another card granted (8.13.1; the engine's own program, `support_ip`).
            p.keyword = Some("Support");
        } else if item.ability < 181 {
            // A native ability of the card it is printed on (`queue_trigger`, `BagItem::src_card`; in Core only
            // printed Support).
            let support = self
                .db
                .cards
                .get(item.src_card as usize)
                .filter(|d| item.ability < d.ability_len)
                .and_then(|d| d.abilities.get(item.ability as usize).copied())
                .is_some_and(|ab| self.db.program.get(ab.ip as usize) == Some(&Instr::Support));
            if support {
                p.keyword = Some("Support");
            }
        }
        if item.ability == 181 {
            p.effect = Some(item.ctx_card);
            p.ability = p.card.and_then(|c| self.cardnet_ability_of(c, item.ctx_card));
            // The event's card in play is the one the event named while it stays that card (`EvFacts::subj_seq`).
            let subj = item.ctx_player;
            if live(subj) && item.ev.subj_seq != u16::MAX && self.slots[subj as usize].seq == item.ev.subj_seq {
                p.subject_slot = Some(subj);
            }
            p.subject = if valid(item.ev_card) { Some(item.ev_card) } else { p.subject_slot.map(|x| self.slots[x as usize].card) };
        }
        p
    }

    /// Which of `card`'s own abilities is its Temporary Shift (a `shift_mode` static of the Temporary variant,
    /// 8.10.8.5): its index among the card's abilities, its effects then its statics (`CardnetPending::ability`).
    fn cardnet_temporary_ability(&self, card: u16) -> Option<u8> {
        let lc = self.db.lab.cards.get(self.db.cards.get(card as usize)?.lab_ix as usize)?;
        (0..lc.n_statics)
            .find(|&k| self.db.lab.statics.get(lc.statics as usize + k as usize).is_some_and(|st| st.kind == 14 && st.shift == ShiftKind::Temporary))
            .map(|k| lc.n_effects + k)
    }

    /// Which of `card`'s own abilities the lab program `effect` is: its index among the card's effects
    /// (`CardnetPending::ability`); None for another card's, a granted or a spawned ability.
    pub fn cardnet_ability_of(&self, card: u16, effect: u16) -> Option<u8> {
        let ix = self.db.cards.get(card as usize)?.lab_ix;
        let lc = self.db.lab.cards.get(ix as usize)?;
        (effect >= lc.effects && effect < lc.effects + u16::from(lc.n_effects)).then(|| (effect - lc.effects) as u8)
    }

    /// The ability the current decision resolves (the active frame: a triggered ability from the bag, an activated
    /// ability, an action's own effect) as `CardnetPending`, its source as planner_choice.rs `choice_source` reads it;
    /// None while no ability resolves (a main-phase move, a bag choice, paying for a move).
    pub fn cardnet_resolving(&self) -> Option<CardnetPending> {
        let fr = &self.frame;
        if !fr.active {
            return None;
        }
        let valid = |card: u16| card != u16::MAX && (card as usize) < self.db.cards.len();
        let mut p = CardnetPending { controller: fr.controller & 1, ..CardnetPending::default() };
        let s = fr.source;
        if s != EMPTY && (s as usize) < MAX_SLOTS {
            if self.live_src(s) {
                p.card = Some(self.slots[s as usize].card);
                p.source = Some(s);
            } else if let Some((card, _)) = self.departed_rec(s) {
                p.card = valid(card).then_some(card);
            }
        } else if s == EMPTY && self.limbo_n > 0 {
            p.card = Some(self.limbo[0].card);
        }
        if fr.lab {
            p.effect = self.cardnet_frame_effect();
            p.ability = match (p.card, p.effect) {
                (Some(c), Some(e)) => self.cardnet_ability_of(c, e),
                _ => None,
            };
        } else if fr.end > 0 && self.db.program.get(fr.end as usize - 1) == Some(&Instr::Support) {
            // The engine's own program for Support, printed or granted (8.13.1): one instruction.
            p.keyword = Some("Support");
        }
        let subj = fr.subject;
        if subj != EMPTY
            && (subj as usize) < MAX_SLOTS
            && self.occupied[subj as usize]
            && fr.ev.subj_seq != u16::MAX
            && self.slots[subj as usize].seq == fr.ev.subj_seq
        {
            p.subject_slot = Some(subj);
        }
        p.subject = if valid(fr.ev_card) { Some(fr.ev_card) } else { p.subject_slot.map(|x| self.slots[x as usize].card) };
        Some(p)
    }

    /// The lab program the active frame runs: the effect whose program ends where the frame's outermost range ends (the
    /// range a nested block returns to is `Frame::stack`'s first). Programs are laid out one after another in effect
    /// order (`LabCatalog::push_effect`), so it is the last effect starting before that end.
    fn cardnet_frame_effect(&self) -> Option<u16> {
        let fr = &self.frame;
        let end = if fr.sp > 0 { fr.stack[0].1 } else { fr.end };
        let effects = &self.db.lab.effects;
        let e = effects.partition_point(|x| x.ops < end).checked_sub(1)?;
        (effects[e].nops > 0 && effects[e].ops + effects[e].nops == end).then_some(e as u16)
    }

    /// Exact last-target identity for the public-effect interface, using the selection's entry
    /// serial instead of attaching a departed target's context to a new card in its old slot.
    pub(super) fn cardnet_effect_last_target(&self) -> Option<(u16, Option<u8>)> {
        let slot=self.frame.last_target;
        if slot==EMPTY || slot as usize>=MAX_SLOTS {return None;}
        let seq=self.cardnet.picks[..self.cardnet.n_picks as usize].iter().rev()
            .find(|r|!r.zone && r.slot==slot).map(|r|r.seq)
            .or_else(||(slot==self.frame.source).then_some(self.frame.src_seq))?;
        if self.occupied[slot as usize] && self.slots[slot as usize].seq==seq {
            Some((self.slots[slot as usize].card,Some(slot)))
        } else {self.departed_of(slot,seq).map(|(c,_)|(c,None))}
    }

    /// What the ability the current decision resolves has picked so far, as `viewer` sees it: each permanent it has
    /// chosen (`Frame::chosen`, every pick of this ability, rule 6.1.6) or holds selected in a pick still being made
    /// (`Frame::sel`, less the ability's own card that a native ability starts from), and each card a zone instruction
    /// has picked so far from a discard (public) or a hand (seen by that hand's player and the chooser only:
    /// `ZT_PICK`, whose `Frame::sel` holds zone indices), in the order it picked them, given to `f` (`CardnetPick`): its
    /// place in that order, the decision bucket it answered (the bookkeeping, `CardnetBook::picks`), and the card: in
    /// play, or for one that has left play since, the card that left that place (`Trail::gone`) and no slot. Nothing
    /// while no ability resolves. Every player saw each permanent picked.
    pub fn cardnet_picked(&self, viewer: u8, mut f: impl FnMut(CardnetPick)) {
        let fr = &self.frame;
        if !fr.active {
            return;
        }
        let picked = self.cardnet_pick_set();
        // A zone instruction's picks so far, and whether `viewer` sees them.
        let zone_picks: &[u8] = if fr.lk_stage == ZT_PICK { &fr.sel[..(fr.sel_len as usize).min(fr.sel.len())] } else { &[] };
        let from_hand = !zone_picks.is_empty()
            && self.db.lab.ops.get(fr.ip as usize).and_then(|op| self.rv_spec(op.ext)).is_some_and(|spec| spec.zc_zone == 1);
        let sees_zone = !from_hand || viewer & 1 == fr.lk_player & 1 || viewer & 1 == fr.lk_who & 1;
        let card_of = |slot: usize| -> Option<(u16, Option<u8>)> {
            if self.occupied[slot] {
                Some((self.slots[slot].card, Some(slot as u8)))
            } else if self.trail.gone[slot] != u16::MAX && (self.trail.gone[slot] as usize) < self.db.cards.len() {
                Some((self.trail.gone[slot], None))
            } else {
                None
            }
        };
        let mut listed = 0u64;
        let mut order = 0u8;
        for row in &self.cardnet.picks[..self.cardnet.n_picks as usize] {
            if row.zone {
                if sees_zone && zone_picks.contains(&row.slot) {
                    f(CardnetPick { order, role: row.role, card: row.seq, slot: None });
                    order = order.saturating_add(1);
                }
                continue;
            }
            let s = row.slot as usize;
            let bit = 1u64 << s;
            // Still picked, by this card (a card put into that slot since is another card, 7.1.6).
            if picked & bit == 0 || listed & bit != 0 || (self.occupied[s] && self.slots[s].seq != row.seq) {
                continue;
            }
            if let Some((card, slot)) = card_of(s) {
                listed |= bit;
                f(CardnetPick { order, role: row.role, card, slot });
                order = order.saturating_add(1);
            }
        }
        // A pick the bookkeeping missed (none in Core games: tests/cardnet_book.rs) comes after, in slot order, with
        // the bucket of the move being made.
        for s in 0..MAX_SLOTS {
            let bit = 1u64 << s;
            if picked & bit != 0 && listed & bit == 0 {
                if let Some((card, slot)) = card_of(s) {
                    f(CardnetPick { order, role: self.cardnet.role, card, slot });
                    order = order.saturating_add(1);
                }
            }
        }
    }

    /// The slots the resolving ability has picked (`Frame::chosen`, and `Frame::sel` less its own card), one bit each.
    /// A zone instruction's `Frame::sel` holds indices of a hand or a discard, not slots (`ZT_PICK`).
    fn cardnet_pick_set(&self) -> u64 {
        let fr = &self.frame;
        let mut picked = fr.chosen;
        if fr.lk_stage != ZT_PICK {
            for &x in &fr.sel[..(fr.sel_len as usize).min(fr.sel.len())] {
                if x != fr.source && (x as usize) < MAX_SLOTS {
                    picked |= 1u64 << x;
                }
            }
        }
        picked
    }

    /// Test helper: how many of the resolving ability's picks the bookkeeping holds no row for (`cardnet_picked` lists
    /// them last, in slot order).
    pub fn test_cardnet_unlogged_picks(&self) -> usize {
        if !self.frame.active {
            return 0;
        }
        let picked = self.cardnet_pick_set();
        let mut logged = 0u64;
        for row in self.cardnet.picks[..self.cardnet.n_picks as usize].iter().filter(|r| !r.zone) {
            let s = row.slot as usize;
            if !self.occupied[s] || self.slots[s].seq == row.seq {
                logged |= 1u64 << s;
            }
        }
        (0..MAX_SLOTS)
            .filter(|&s| picked & (1u64 << s) != 0 && logged & (1u64 << s) == 0 && (self.occupied[s] || self.trail.gone[s] != u16::MAX))
            .count()
    }
}


/// Public move participants for CardNet V6. Bits match planner's V6_ROLE_NAMES:
/// origin, first base, second base, singer, already-chosen singer, cost, source, selected.
/// Reads only visible board identities and explicit move/payment parameters.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CardnetMoveV6 {
    pub roles: [u8; MAX_SLOTS],
    /// 0 cast,1 shift,2 duo,3 sing,4 sing-all,5 together,255 not a play.
    pub method: u8,
    pub exerted: bool,
    /// 0 hand,1 discard,2 under,3 deck,255 not a play.
    pub zone: u8,
    pub permission_exerted: bool,
    /// A public discard card spent as this permission play's alternate cost.
    pub cost_card: Option<u16>,
}
impl Game {
    pub fn cardnet_move_v6(&self, mv: Move) -> CardnetMoveV6 {
        let mut o = CardnetMoveV6 { roles: [0; MAX_SLOTS], method: 255, exerted: false, zone: 255,
            permission_exerted: false, cost_card: None };
        let add = |o: &mut CardnetMoveV6, slot: u8, role: usize| {
            if (slot as usize) < MAX_SLOTS && self.occupied[slot as usize] { o.roles[slot as usize] |= 1u8 << role; }
        };
        let how = match mv {
            Move::Play { how, .. } => { o.zone = 0; Some(how) },
            Move::PlayRule { zone, how, perm, cost, .. } => {
                o.zone = zone;
                if zone == 2 { if let Some((src, _)) = self.under_origin(perm & 0x3f) { add(&mut o, src, 0); } }
                if perm & 0xc0 == 0x40 {
                    if let Some(r) = self.play_perms.get((perm & 0x3f) as usize) {
                        o.permission_exerted = r.forced;
                        let slot = r.source;
                        if (slot as usize) < MAX_SLOTS && self.occupied[slot as usize] && self.slots[slot as usize].seq == r.source_seq {
                            add(&mut o, slot, 6);
                        }
                    }
                }
                if cost < 0x80 { o.cost_card = self.zone_card(self.active, 1, cost); }
                Some(how)
            },
            _ => None,
        };
        let mut payment_how = how;
        if payment_how.is_none() {
            match self.pending {
                Pending::ShiftCost { how, zone, perm, .. } => {
                    payment_how = Some(how); o.zone = zone;
                    if zone == 2 { if let Some((src, _)) = self.under_origin(perm & 0x3f) { add(&mut o, src, 0); } }
                    if perm & 0xc0 == 0x40 {
                        if let Some(r) = self.play_perms.get((perm & 0x3f) as usize) {
                            o.permission_exerted = r.forced;
                            let slot=r.source;
                            if (slot as usize)<MAX_SLOTS && self.occupied[slot as usize] && self.slots[slot as usize].seq==r.source_seq { add(&mut o,slot,6); }
                        }
                    }
                },
                Pending::Drops { mv: inner, .. } => match inner {
                    Move::Play { how, .. } | Move::PlayRule { how, .. } => {
                        // The nested direct play has a How, so this accessor does not
                        // recurse into Pending::Drops again. Reuse every origin/cost/permission fact.
                        o=self.cardnet_move_v6(inner);payment_how=Some(how);
                    },
                    _ => {},
                },
                Pending::Look if self.frame.lk_stage == PR_CHOICE => {
                    if let Move::Choose(k) = mv {
                        if let Some(spec) = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)) {
                            if let Some(p) = self.pr_options(&spec, self.frame.lk_player).get(k as usize) {
                                payment_how=Some(p.how); o.zone=match p.zone { 1=>0,2=>1,_=>3 };
                                for slot in 0..MAX_SLOTS { if p.singers & (1u64 << slot) != 0 { add(&mut o, slot as u8, 3); } }
                            }
                        }
                    }
                },
                _ => {},
            }
        }
        if let Some(how) = payment_how {
            match how {
                How::Cast { exerted } => { o.method=0; o.exerted=exerted; },
                How::Shift { onto, exerted } => { o.method=1; o.exerted=exerted; add(&mut o,onto,1); },
                How::Duo { a,b } => { o.method=2; add(&mut o,a,1); add(&mut o,b,2); },
                How::Sing { a,b,c } => { o.method=3; for s in [a,b,c] { add(&mut o,s,3); } },
                How::SingAll => { o.method=4; for slot in self.controlled_slots(self.active).filter(|s|self.can_sing(*s as u8)) { add(&mut o,slot as u8,3); } },
                How::Together => { o.method=5; },
            }
        }
        if self.pending == Pending::Singers {
            o.method=5;o.zone=match self.trail.sing_zone { 0|1=>0,2=>1,_=>3 };
            for slot in 0..MAX_SLOTS { if self.trail.sing_chosen & (1u64 << slot) != 0 { add(&mut o,slot as u8,4); } }
            if let Move::Choose(k) = mv { if k < MAX_SLOTS as u16 { add(&mut o,k as u8,3); } }
        }
        if let Some(p) = self.cardnet_resolving() { if let Some(src)=p.source { add(&mut o,src,6); } }
        o
    }
}
