//! The observation (docs/CARDNET.md 2, contract v3): `Observer::observe(&Game, me) -> Obs`, everything the player `me`
//! may know of a position, and `Observer::moves`, every legal move as the policy reads it.
//!
//! # What is in it
//!
//! * **Scalars** (`SCALAR_NAMES`, in order):
//!   - the champion's 58 scalars (crate::encode `SCALAR_NAMES`) and the board evidence block's 15 (`ev:`,
//!     crate::encode `EV_SCALAR_NAMES`), computed by the code `Encoder::position` runs (`Encoder::cardnet_scalars`);
//!   - this turn's history per side (`turn_me:`, `turn_opp:`) and the previous turn's (`last_me:`, `last_opp:`, the
//!     engine's CardNet bookkeeping); `lorcana_engine::CARDNET_HIST_NAMES` says which rows each kind counts; / 5;
//!   - each side's pending discounts, play permissions and restrictions (`rules_me:`, `rules_opp:`;
//!     `lorcana_engine::CARDNET_RULE_NAMES`): the discounts (the most ⬡ the pending "next …" discounts take off one of
//!     that side's cards of each kind) / 5, the rest as counts;
//!   - the cards each side put back in its mulligan / 5 (`mulligan_me`, `mulligan_opp`; bookkeeping);
//!   - the step (`step:`, one-hot of `lorcana_engine::CARDNET_STEP_NAMES`) and the decision kind (`ctx:`, one-hot of
//!     `Game::choice_context`, the bucket the move codes carry);
//!   - each zone's size / 10 (`zone:`, `ZONE_NAMES`), each side's facedown cards (under its permanents, and facedown
//!     in its Play zone) / 10, and the songs in `me`'s discard / 10. Deck, hand, discard and inkwell sizes are among
//!     the 58.
//! * **Entities**: every permanent in play, `me`'s first, then the opponent's, each side in board order (entry order).
//!   `card` is its card; `at`, for a character at a location, that location's index in `entities` (the particular
//!   copy); `under`, the faceup cards under it (a Shift's base); `dyn_` follows `ENTITY_DYN_NAMES`: stats as the engine
//!   reads them now (`Game::encode_character`: ¤, ⛉ and ◊ / 10, / 10, / 5 as the champion's slots; Challenger and
//!   Resist / 5, Singer / 10), damage and willpower left / 10, printed cost / 10, the keywords in force (printed or
//!   granted), the 13 status bits (`Game::encode_status`), the cards under it and how many are facedown / 5
//!   (`Game::encode_under`), and the rules' threats (`Game::exposures_if_exerted`, as if it were exerted now: the
//!   opposing characters whose challenge would banish it, and how many of those would survive, / 4 as the move codes
//!   scale them; computed by `Game::cardnet_exposures`, the same numbers for less work).
//! * **Zones** (`ZONE_NAMES`), each sorted, one entry per copy: `hand_me` (exact), `discard_me`, `discard_opp`, and
//!   the two pools of cards whose place `me` does not know: `unseen_me`, `me`'s own cards in no public zone, not in
//!   its hand and not in `known`; `unseen_opp`, the opponent's decklist (the approved open-decklist assumption) less
//!   every card of theirs `me` sees in a public zone or has in `known`. A pool is a player's hidden cards together
//!   (deck, inkwell, facedown cards, and the opponent's hand) less what `me`'s record names, which is the decklist less
//!   the public cards and the known ones: it never shows where an unseen card is.
//! * **Known** (`known`): every fact and float of `me`'s knowledge record about either player's hidden cards
//!   (`Game::cardnet_known`, docs/KNOWLEDGE.md): the opponent's hand cards `me` knows (after a bounce, a reveal), deck
//!   cards it looked at and put back (with their position from the top), both players' turn-action inks (revealed,
//!   4.2.1.1), its own effect inks, facedown cards it saw go facedown under a permanent (with that permanent's entity:
//!   a public card put under, a known top card Boost put under) or that stayed facedown in a Play zone out of play
//!   (`KZ_PLAY_REST`), and remembered cards whose zone is uncertain (several `KZ_*` bits). Sorted.
//! * **Pending** (`pending`, the bag in its order) and **resolving** (the ability the current decision resolves):
//!   `Game::cardnet_bag` and `Game::cardnet_resolving`. `ability` is the ability's index in the source card's
//!   `CardTokens::abilities` (the card's program's effects in order, then its statics: data/executable.min.json's
//!   `effects` then `statics`, the order both the token export and the engine's catalog keep;
//!   tests/cardnet_obs.rs checks every Core card; a Temporary Shift's delayed return is its card's Temporary Shift
//!   static), `NO_ABILITY` for a granted or spawned ability, Support, a delayed return from the discard or the engine's
//!   own. `keyword` names the keyword whose ability it is (`KEYWORDS`: Support, printed or granted; Shift for a
//!   Temporary Shift's return), else `NO_KEYWORD`. **Picked**: what the resolving ability has chosen so far, in the
//!   order picked, each with its role, the decision bucket it answered (`Game::cardnet_picked`; the order is engine
//!   bookkeeping no rule reads): permanents with their entity, and cards a zone instruction picked from a discard
//!   (public) or from a hand (only for that hand's player and the chooser), with no entity.
//!
//! A card the token table lacks is `NO_CARD` (none in the pinned catalog), kept so each zone has one entry per copy.
//!
//! # Hidden information
//!
//! Nothing here depends on where a card `me` can't see really is: the pools are multisets of everything of a player's
//! `me` can't place, so moving an unseen card between a deck, a hand, an inkwell or a facedown pile, or reordering a
//! deck, changes nothing; `known` is `me`'s record, which holds only what `me` saw (a known top card, a revealed ink).
//! A search copy made by `Game::redeal_known_tracked` (which carries `me`'s knowledge) gives exactly the observation of
//! the real game; a copy without tracking (`redeal_known`, `determinize`) knows nothing (an empty `known`), so a search
//! must observe `redeal_known_tracked` copies. The history, the bookkeeping, the rules readings, the bag and the
//! decision are public (tests/cardnet_obs.rs checks all of this on random games and by hand).
//!
//! # Not in it
//!
//! * The identities of facedown cards nobody saw (Boost's unknown top card, 8.4.2): they are in the owner's pool. A
//!   facedown card a player saw before it went facedown is in its `known` (docs/KNOWLEDGE.md).
//! * "Returned to hand" alone: the history doesn't record where a card that left play went, so the count is of cards
//!   that left play without being banished (`left_play_not_banished`).

use std::sync::Arc;

use lorcana_engine::{CType, CardDb, Game, Move, CARDNET_HIST_KINDS, CARDNET_RULES, ENCODE_STATUS_BITS, MAX_SLOTS};

use super::tokens::CardTokens;
use super::{keyword_index, move_nums, CardIx, Entity, KnownCard, MoveObs, Obs, Pending, Pick, ENTITY_DYN, MOVE_CARDS, NO_ABILITY, NO_CARD,
            NO_ENTITY, NO_KEYWORD, N_ZONES, PICK_ROLES};
use crate::az::{self, MoveCode, CTX};
use crate::encode::{self, CardnetChar, Encoder};

/// The observation's scalars, in order (see the module notes).
pub const SCALAR_NAMES: [&str; 235] = [
    "lore_me", "lore_opp", "lore_diff", "quest_me", "quest_opp", "race_me", "race_opp", "ink_me", "ink_opp",
    "ready_ink_me", "ready_ink_opp", "hand_me", "hand_opp", "deck_me", "deck_opp", "discard_me", "discard_opp",
    "hand_cost_le_ink", "hand_cost_ink_plus_1", "hand_cost_beyond", "hand_inkable", "hand_max_cost", "hand_mean_cost",
    "hand_characters", "hand_actions", "hand_items", "hand_locations", "hand_songs", "inked_this_turn", "turn",
    "turn_ended", "went_first", "chars_me", "ready_me", "exerted_me", "drying_me", "chars_opp", "ready_opp",
    "exerted_opp", "drying_opp", "strength_me", "will_left_me", "strength_opp", "will_left_opp", "their_free_kills",
    "their_free_kill_lore", "their_trades", "their_trade_lore", "my_free_kills", "my_free_kill_lore", "my_trades",
    "my_trade_lore", "items_me", "items_opp", "locations_me", "locations_opp", "location_lore_me",
    "location_lore_opp", "ev:drops_me", "ev:drops_opp", "ev:their_kills", "ev:their_free_kills", "ev:my_kills",
    "ev:my_free_kills", "ev:items_ready_me", "ev:items_exerted_me", "ev:items_ready_opp", "ev:items_exerted_opp",
    "ev:loc_left_me", "ev:loc_left_opp", "ev:at_loc_me", "ev:at_loc_opp", "ev:bag", "turn_me:played_character",
    "turn_me:played_action", "turn_me:played_song", "turn_me:played_item", "turn_me:played_location",
    "turn_me:quested", "turn_me:challenged", "turn_me:banished", "turn_me:discard_entered", "turn_me:drew",
    "turn_me:inked", "turn_me:healed", "turn_me:damaged", "turn_me:moved", "turn_me:sang", "turn_me:shifted",
    "turn_me:boosted", "turn_me:exerted", "turn_me:readied", "turn_me:left_play_not_banished", "turn_me:under_put",
    "turn_me:discarded", "turn_me:discard_left", "turn_opp:played_character", "turn_opp:played_action",
    "turn_opp:played_song", "turn_opp:played_item", "turn_opp:played_location", "turn_opp:quested",
    "turn_opp:challenged", "turn_opp:banished", "turn_opp:discard_entered", "turn_opp:drew", "turn_opp:inked",
    "turn_opp:healed", "turn_opp:damaged", "turn_opp:moved", "turn_opp:sang", "turn_opp:shifted", "turn_opp:boosted",
    "turn_opp:exerted", "turn_opp:readied", "turn_opp:left_play_not_banished", "turn_opp:under_put",
    "turn_opp:discarded", "turn_opp:discard_left", "last_me:played_character", "last_me:played_action",
    "last_me:played_song", "last_me:played_item", "last_me:played_location", "last_me:quested", "last_me:challenged",
    "last_me:banished", "last_me:discard_entered", "last_me:drew", "last_me:inked", "last_me:healed",
    "last_me:damaged", "last_me:moved", "last_me:sang", "last_me:shifted", "last_me:boosted", "last_me:exerted",
    "last_me:readied", "last_me:left_play_not_banished", "last_me:under_put", "last_me:discarded",
    "last_me:discard_left", "last_opp:played_character", "last_opp:played_action", "last_opp:played_song",
    "last_opp:played_item", "last_opp:played_location", "last_opp:quested", "last_opp:challenged",
    "last_opp:banished", "last_opp:discard_entered", "last_opp:drew", "last_opp:inked", "last_opp:healed",
    "last_opp:damaged", "last_opp:moved", "last_opp:sang", "last_opp:shifted", "last_opp:boosted", "last_opp:exerted",
    "last_opp:readied", "last_opp:left_play_not_banished", "last_opp:under_put", "last_opp:discarded",
    "last_opp:discard_left", "rules_me:next_character", "rules_me:next_action", "rules_me:next_song",
    "rules_me:next_item", "rules_me:next_location", "rules_me:next_shift", "rules_me:play_from_discard",
    "rules_me:play_from_under", "rules_me:next_entry", "rules_me:play_forbidden", "rules_me:inks_left",
    "rules_opp:next_character", "rules_opp:next_action", "rules_opp:next_song", "rules_opp:next_item",
    "rules_opp:next_location", "rules_opp:next_shift", "rules_opp:play_from_discard", "rules_opp:play_from_under",
    "rules_opp:next_entry", "rules_opp:play_forbidden", "rules_opp:inks_left", "mulligan_me", "mulligan_opp",
    "step:mulligan", "step:ready", "step:set", "step:draw", "step:main", "step:end", "ctx:none", "ctx:may", "ctx:pay",
    "ctx:unless_pay", "ctx:choose_one", "ctx:or_banish", "ctx:bag", "ctx:move_pay", "ctx:target_harm",
    "ctx:target_help", "ctx:target_other", "ctx:ready_cap", "ctx:singer", "ctx:replacement", "ctx:shift_cost",
    "ctx:duo_at", "ctx:move_char", "ctx:move_loc", "ctx:cost_banish", "ctx:hand_discard", "ctx:hand_other",
    "ctx:opp_hand", "ctx:zone_card", "ctx:deck_take", "ctx:deck_order", "ctx:ink_pick", "ctx:under_pick",
    "ctx:option", "ctx:player", "ctx:amount", "ctx:name", "ctx:play_option", "zone:hand_me", "zone:discard_me",
    "zone:discard_opp", "zone:unseen_me", "zone:unseen_opp", "facedown_me", "facedown_opp", "discard_songs_me",
];
pub const N_SCALARS: usize = SCALAR_NAMES.len();

/// Where each block of `SCALAR_NAMES` starts.
pub const SC_EV: usize = encode::SCALAR_NAMES.len();
pub const SC_TURN: usize = SC_EV + encode::EV_SCALAR_NAMES.len();
pub const SC_LAST: usize = SC_TURN + 2 * CARDNET_HIST_KINDS;
pub const SC_RULES: usize = SC_LAST + 2 * CARDNET_HIST_KINDS;
pub const SC_MULLIGAN: usize = SC_RULES + 2 * CARDNET_RULES;
pub const SC_STEP: usize = SC_MULLIGAN + 2;
pub const SC_CTX: usize = SC_STEP + lorcana_engine::CARDNET_STEP_NAMES.len();
pub const SC_ZONES: usize = SC_CTX + CTX;
pub const SC_FACEDOWN: usize = SC_ZONES + N_ZONES;
pub const SC_SONGS: usize = SC_FACEDOWN + 2;
const _: () = assert!(SC_SONGS + 1 == N_SCALARS, "SCALAR_NAMES and its blocks disagree");

/// The zones, by index in `ZONE_NAMES`.
pub const Z_HAND_ME: usize = 0;
pub const Z_DISCARD_ME: usize = 1;
pub const Z_DISCARD_OPP: usize = 2;
pub const Z_UNSEEN_ME: usize = 3;
pub const Z_UNSEEN_OPP: usize = 4;

/// `ENTITY_DYN_NAMES` positions.
pub const D_SIDE_ME: usize = 0;
pub const D_TYPE_CHARACTER: usize = 1;
pub const D_TYPE_ITEM: usize = 2;
pub const D_TYPE_LOCATION: usize = 3;
pub const D_READY: usize = 4;
pub const D_DRY: usize = 5;
pub const D_DAMAGE: usize = 6;
pub const D_STRENGTH: usize = 7;
pub const D_WILLPOWER: usize = 8;
pub const D_WILL_LEFT: usize = 9;
pub const D_LORE: usize = 10;
pub const D_COST: usize = 11;
/// The seven keywords, in `az::PERM_KEYWORDS` order (Evasive, Ward, Bodyguard, Rush, Support, Reckless, Alert).
pub const D_KEYWORDS: usize = 12;
pub const D_CHALLENGER: usize = 19;
pub const D_RESIST: usize = 20;
pub const D_SINGER: usize = 21;
/// The `ENCODE_STATUS_BITS` status bits, in `Game::encode_status` order.
pub const D_STATUS: usize = 22;
pub const D_UNDER: usize = 35;
pub const D_UNDER_FACEDOWN: usize = 36;
pub const D_AT_LOCATION: usize = 37;
pub const D_THREATENED: usize = 38;
pub const D_FREE_KILL: usize = 39;
const _: () = assert!(D_STATUS + ENCODE_STATUS_BITS as usize == D_UNDER && D_FREE_KILL + 1 == ENTITY_DYN);

/// The history counts' scale, the discounts' (⬡), and the sizes'.
const HIST_SCALE: f64 = 5.0;
const DISCOUNT_SCALE: f64 = 5.0;
/// `CARDNET_RULE_NAMES` readings that are ⬡ (the discounts); the rest are counts.
const DISCOUNTS: usize = 6;
const COUNT_SCALE: f64 = 10.0;

/// Builds observations for one card database, encoder and card token table (see the module notes).
pub struct Observer<'a> {
    enc: &'a Encoder,
    db: Arc<CardDb>,
    /// By engine card index: its row of the token table (`NO_CARD` when the table lacks it).
    by_card: Vec<CardIx>,
    /// By encoder card row (`MoveCode`'s card rows): its row of the token table.
    by_row: Vec<CardIx>,
    rows: usize,
}

impl<'a> Observer<'a> {
    /// Maps every card once: an engine card to its catalog row (`Encoder::card_row`), the row to its catalog id
    /// (`Encoder::row_id`), the id to its token-table row (`CardTokens::index_of_id`). Games must use the encoder's
    /// card database.
    pub fn new(enc: &'a Encoder, tokens: &CardTokens) -> Observer<'a> {
        let db = enc.db().clone();
        let by_row: Vec<CardIx> = (0..enc.card_rows()).map(|r| tokens.index_of_id(enc.row_id(r)).unwrap_or(NO_CARD)).collect();
        let by_card: Vec<CardIx> = (0..db.cards.len()).map(|c| enc.card_row(c as u16).map_or(NO_CARD, |r| by_row[r])).collect();
        Observer { enc, db, by_card, by_row, rows: tokens.len() }
    }

    /// The encoder the observer reads the champion's numbers and the move codes' card rows with.
    pub fn encoder(&self) -> &'a Encoder {
        self.enc
    }

    /// Rows of the card token table (every `CardIx` is below it, or `NO_CARD`).
    pub fn table_rows(&self) -> usize {
        self.rows
    }

    /// The token-table row of the engine card `card` (`NO_CARD` when the table lacks it).
    pub fn card_ix(&self, card: u16) -> CardIx {
        self.by_card.get(card as usize).copied().unwrap_or(NO_CARD)
    }

    /// The token-table row of an encoder card row (a `MoveCode` card field; -1 or a row the table lacks: `NO_CARD`).
    pub fn row_ix(&self, row: i16) -> CardIx {
        if row < 0 {
            return NO_CARD;
        }
        self.by_row.get(row as usize).copied().unwrap_or(NO_CARD)
    }

    /// (engine cards the token table lacks, encoder rows the token table lacks). The engine's database also holds
    /// cards outside the pinned catalog (no Core game deals them); every encoder row has a token row.
    pub fn coverage(&self) -> (usize, usize) {
        (self.by_card.iter().filter(|&&c| c == NO_CARD).count(), self.by_row.iter().filter(|&&c| c == NO_CARD).count())
    }

    /// An empty observation, for `observe_into`.
    pub fn empty() -> Obs {
        Obs {
            scalars: Vec::with_capacity(N_SCALARS),
            entities: Vec::with_capacity(MAX_SLOTS),
            zones: Default::default(),
            known: Vec::new(),
            pending: Vec::new(),
            resolving: None,
            picked: Vec::new(),
            effects: Some(Vec::new()),
        }
    }

    /// Each slot's index in `observe`'s `entities` (`NO_ENTITY` for an empty slot): `me`'s permanents first, then the
    /// opponent's, each side in board order.
    pub fn entity_index(&self, g: &Game, me: u8) -> [u16; MAX_SLOTS] {
        let mut index = [NO_ENTITY; MAX_SLOTS];
        let mut board = [0u8; MAX_SLOTS];
        let mut k = 0u16;
        for owner in [me & 1, 1 - (me & 1)] {
            let n = g.encode_board(owner, &mut board);
            for &s in &board[..n] {
                index[s as usize] = k;
                k += 1;
            }
        }
        index
    }

    /// What seat `me` may know of `g` (see the module notes).
    pub fn observe(&self, g: &Game, me: u8) -> Obs {
        let mut o = Self::empty();
        self.observe_into(g, me, &mut o);
        o
    }

    /// `observe`, written into `out` (its buffers reused).
    pub fn observe_into(&self, g: &Game, me: u8, out: &mut Obs) {
        debug_assert!(Arc::ptr_eq(&g.db, &self.db) || g.db.cards.len() == self.db.cards.len(), "observe: another card database");
        let me = me & 1;
        let opp = 1 - me;
        let ix = |c: u16| self.card_ix(c);
        let sc = &mut out.scalars;
        sc.clear();
        sc.resize(N_SCALARS, 0.0);

        // The champion's numbers, and every character's readings and exposure for the entities.
        let mut chars: Vec<CardnetChar> = Vec::with_capacity(MAX_SLOTS);
        self.enc.cardnet_scalars(g, me, &mut sc[..SC_TURN], &mut chars);

        // This turn's and the previous turn's history, per side.
        let mut hist = [[0u16; CARDNET_HIST_KINDS]; 2];
        for (at, last) in [(SC_TURN, false), (SC_LAST, true)] {
            if last {
                g.cardnet_last_history(me, &mut hist);
            } else {
                g.cardnet_history(me, &mut hist);
            }
            for (side, row) in hist.iter().enumerate() {
                for (k, &n) in row.iter().enumerate() {
                    sc[at + side * CARDNET_HIST_KINDS + k] = (f64::from(n) / HIST_SCALE) as f32;
                }
            }
        }
        // Each side's pending discounts, permissions and restrictions, and its mulligan.
        let mulligans = g.cardnet_mulligans();
        for (side, seat) in [me, opp].into_iter().enumerate() {
            let r = g.cardnet_turn_rules(seat);
            for (k, &n) in r.iter().enumerate() {
                let v = if k < DISCOUNTS { f64::from(n) / DISCOUNT_SCALE } else { f64::from(n) };
                sc[SC_RULES + side * CARDNET_RULES + k] = v as f32;
            }
            sc[SC_MULLIGAN + side] = (f64::from(mulligans[seat as usize]) / HIST_SCALE) as f32;
        }
        sc[SC_STEP + usize::from(g.cardnet_step())] = 1.0;
        sc[SC_CTX + usize::from(g.choice_context()).min(CTX - 1)] = 1.0;

        // The permanents, each linked to its location and listing its public cards under it.
        let index = self.entity_index(g, me);
        let mut board = [0u8; MAX_SLOTS];
        let mut k = 0usize;
        for (mine, owner) in [(true, me), (false, opp)] {
            let n = g.encode_board(owner, &mut board);
            for &s in &board[..n] {
                if k == out.entities.len() {
                    out.entities.push(Entity { card: NO_CARD, mine, at: NO_ENTITY, under: Vec::new(), dyn_: [0.0; ENTITY_DYN] });
                }
                self.entity(g, s, mine, &chars, &index, &mut out.entities[k]);
                k += 1;
            }
        }
        out.entities.truncate(k);

        // The zones, and what `me` knows of the hidden cards.
        for z in out.zones.iter_mut() {
            z.clear();
        }
        let zones = &mut out.zones;
        zones[Z_HAND_ME].extend(g.encode_hand(me).iter().map(|&c| ix(c)));
        zones[Z_DISCARD_ME].extend(g.encode_discard(me).iter().map(|&c| ix(c)));
        zones[Z_DISCARD_OPP].extend(g.encode_discard(opp).iter().map(|&c| ix(c)));
        let mut facedown = [0usize; 2];
        for (z, seat) in [(Z_UNSEEN_ME, me), (Z_UNSEEN_OPP, opp)] {
            let pool = &mut zones[z];
            pool.extend(g.encode_deck(seat).iter().map(|&c| ix(c)));
            if seat == opp {
                pool.extend(g.encode_hand(seat).iter().map(|&c| ix(c)));
            }
            pool.extend(g.cardnet_inkwell(seat).iter().map(|&c| ix(c)));
            let before = pool.len();
            g.cardnet_facedown(seat, |c| pool.push(ix(c)));
            facedown[seat as usize] = pool.len() - before;
        }
        let known = &mut out.known;
        known.clear();
        g.cardnet_known(me, |owner, card, zones, position, slot| {
            let entity = slot.map_or(NO_ENTITY, |s| index[s as usize]);
            known.push(KnownCard { card: ix(card), mine: owner == me, zones, position, entity })
        });
        known.sort_unstable_by_key(|k| (k.mine, k.card, k.zones, k.position, k.entity));
        for z in zones.iter_mut() {
            z.sort_unstable();
        }
        // What `me`'s record names is not in the pools (`known` is sorted by owner, then card).
        let split = known.partition_point(|k| !k.mine);
        let (theirs, mine) = known.split_at(split);
        subtract_sorted(&mut zones[Z_UNSEEN_OPP], theirs.iter().map(|k| k.card));
        subtract_sorted(&mut zones[Z_UNSEEN_ME], mine.iter().map(|k| k.card));

        for (z, cards) in zones.iter().enumerate() {
            sc[SC_ZONES + z] = (cards.len() as f64 / COUNT_SCALE) as f32;
        }
        sc[SC_FACEDOWN] = (facedown[me as usize] as f64 / COUNT_SCALE) as f32;
        sc[SC_FACEDOWN + 1] = (facedown[opp as usize] as f64 / COUNT_SCALE) as f32;
        let songs = g.encode_discard(me).iter().filter(|&&c| self.db.cards[c as usize].is_song).count();
        sc[SC_SONGS] = (songs as f64 / COUNT_SCALE) as f32;

        // The same generic public effect snapshot enters live inference and records.
        out.effects = Some(g.cardnet_public_effects(me).into_iter().map(|e| super::effects::Effect {
            family: e.family.to_owned(), mine: e.controller.map(|p|p==me),
            bindings: e.bindings.into_iter().map(|b| super::effects::Binding {
                role:b.role.to_owned(), card:b.card.map_or(NO_CARD,ix),
                entity:b.slot.map_or(NO_ENTITY,|s|index[s as usize]),
            }).collect(), tokens:e.tokens, values:e.values,
        }).collect());
        super::effects::validate(out.effects.as_deref().unwrap(),&out.entities,self.rows)
            .expect("complete public effect snapshot");

        // The bag, the ability resolving, and its picks.
        let pend = |p: lorcana_engine::CardnetPending| -> Pending {
            let card = p.card.map_or(NO_CARD, |c| self.card_ix(c));
            let entity = |s: Option<u8>| s.map_or(NO_ENTITY, |s| index[s as usize]);
            Pending {
                card,
                ability: if card == NO_CARD { NO_ABILITY } else { p.ability.unwrap_or(NO_ABILITY) },
                keyword: p.keyword.map_or(NO_KEYWORD, keyword_index),
                mine: p.controller == me,
                source: entity(p.source),
                subject: p.subject.map_or(NO_CARD, |c| self.card_ix(c)),
                subject_entity: entity(p.subject_slot),
            }
        };
        out.pending.clear();
        let pending = &mut out.pending;
        g.cardnet_bag(|p| pending.push(pend(p)));
        out.resolving = g.cardnet_resolving().map(pend);
        out.picked.clear();
        let picked = &mut out.picked;
        g.cardnet_picked(me, |p| {
            let role = p.role.min((PICK_ROLES - 1) as u8);
            picked.push(Pick { order: p.order, role, card: ix(p.card), entity: p.slot.map_or(NO_ENTITY, |s| index[s as usize]) })
        });
    }

    /// The permanent in `slot`, written into `e` (see the module notes); a character's stats and exposure are the
    /// ones `chars` holds for it (read once, for the champion's scalars too).
    fn entity(&self, g: &Game, slot: u8, mine: bool, chars: &[CardnetChar], index: &[u16; MAX_SLOTS], e: &mut Entity) {
        let (card, ready, dry, damage, at, _seq) = g.encode_perm(slot);
        let def = &self.db.cards[card as usize];
        let (strength, willpower, lore, kw, challenger, resist, singer, threat, free) = match chars.iter().find(|c| c.slot == slot) {
            Some(c) => (c.strength, c.willpower, c.lore, c.kw, c.challenger, c.resist, c.singer, c.threatened, c.free),
            None => {
                let (s, w, l, k, ch, r, si) = g.encode_character(slot);
                (s, w, l, k, ch, r, si, 0, 0)
            }
        };
        let status = g.encode_status(slot);
        let (under, facedown) = g.encode_under(slot);
        let b = |x: bool| if x { 1.0f32 } else { 0.0 };
        let s = |v: f64, by: f64| (v / by) as f32;
        let d = &mut e.dyn_;
        d.fill(0.0);
        d[D_SIDE_ME] = b(mine);
        d[D_TYPE_CHARACTER] = b(def.ctype == CType::Character);
        d[D_TYPE_ITEM] = b(def.ctype == CType::Item);
        d[D_TYPE_LOCATION] = b(def.ctype == CType::Location);
        d[D_READY] = b(ready);
        d[D_DRY] = b(dry);
        d[D_DAMAGE] = s(f64::from(damage), 10.0);
        d[D_STRENGTH] = s(f64::from(strength), 10.0);
        d[D_WILLPOWER] = s(f64::from(willpower), 10.0);
        d[D_WILL_LEFT] = s(f64::from((i32::from(willpower) - i32::from(damage)).max(0)), 10.0);
        d[D_LORE] = s(f64::from(lore), 5.0);
        d[D_COST] = s(f64::from(def.cost), 10.0);
        for (i, &k) in az::PERM_KEYWORDS.iter().enumerate() {
            d[D_KEYWORDS + i] = b(kw & k != 0);
        }
        d[D_CHALLENGER] = s(f64::from(challenger), 5.0);
        d[D_RESIST] = s(f64::from(resist), 5.0);
        d[D_SINGER] = s(f64::from(singer), 10.0);
        for i in 0..ENCODE_STATUS_BITS as usize {
            d[D_STATUS + i] = b(status & (1 << i) != 0);
        }
        d[D_UNDER] = s(f64::from(under), 5.0);
        d[D_UNDER_FACEDOWN] = s(f64::from(facedown), 5.0);
        d[D_AT_LOCATION] = b(at);
        d[D_THREATENED] = s(f64::from(threat), 4.0);
        d[D_FREE_KILL] = s(f64::from(free), 4.0);
        e.card = self.card_ix(card);
        e.mine = mine;
        e.at = g.cardnet_at(slot).map_or(NO_ENTITY, |l| index[l as usize]);
        e.under.clear();
        g.cardnet_under_faceup(slot, |c| e.under.push(self.card_ix(c)));
    }

    /// Every legal move of `g` for seat `me` (to move), as the AZ search codes it (`az::move_codes` for move features
    /// version 4, or 5 with the effect preview when `preview`) and as the policy reads it, with its actor and target
    /// entities (`entity_index`, the order `observe` lists them). A re-encoder matches a recorded code to a legal move
    /// by equality with these codes. Version 5's preview is made on `g`, as `az::move_codes` makes it: `g` must be the
    /// searched copy (re-dealt for `me`).
    pub fn moves(&self, g: &Game, me: u8, preview: bool) -> Vec<(Move, MoveCode, MoveObs)> {
        let legal = g.legal();
        let mut out = Vec::with_capacity(legal.len);
        self.moves_of(g, me, legal.as_slice(), preview, &mut out);
        legal.as_slice().iter().copied().zip(out).map(|(m, (c, o))| (m, c, o)).collect()
    }

    /// `moves` for the moves `legal` (the position's legal moves, as `Game::legal` lists them), into `out`.
    pub fn moves_of(&self, g: &Game, me: u8, legal: &[Move], preview: bool, out: &mut Vec<(MoveCode, MoveObs)>) {
        self.moves_of_version(g, me, legal, if preview { az::MOVES_V5 } else { az::MOVES_V4 }, out);
    }

    /// Explicit versioned move contract. V6 starts from V4, never a hidden-world effect preview.
    pub fn moves_of_version(&self, g: &Game, me: u8, legal: &[Move], version: u8, out: &mut Vec<(MoveCode, MoveObs)>) {
        assert!([az::MOVES_V4, az::MOVES_V5, super::MOVES_V6].contains(&version), "unsupported CardNet move contract");
        let preview = version == az::MOVES_V5;
        let codes_version = if version == super::MOVES_V6 { az::MOVES_V4 } else { version };
        let mut codes = Vec::with_capacity(legal.len());
        let mut slots = Vec::with_capacity(legal.len());
        az::move_codes_with_slots(g, me, self.enc, legal, codes_version, &mut codes, &mut slots);
        let index = self.entity_index(g, me);
        let entity = |s: Option<u8>| s.map_or(NO_ENTITY, |s| index[s as usize]);
        out.clear();
        for (&mv, (c, (actor, target))) in legal.iter().zip(codes.into_iter().zip(slots)) {
            let mut o = self.move_obs(&c, preview);
            o.actor = entity(actor);
            o.target = entity(target);
            if version == super::MOVES_V6 { self.augment_move_v6(g, mv, &c, &index, &mut o); }
            out.push((c, o));
        }
    }

    /// Add only legitimate, explicit participants to a V4 move. Role masks are indexed by
    /// the observation's entity order, not referee slots, and are interpreted as links by the model.
    pub fn augment_move_v6(&self, g: &Game, mv: Move, code: &MoveCode, index: &[u16; MAX_SLOTS], out: &mut MoveObs) {
        use super::{V6_ROLE_SLOTS, V6_METHOD_NUMS, v6_numeric_nums, move_nums_v6};
        assert_eq!(out.nums.len(), move_nums(false));
        let semantic = matches!(code.ctx, lorcana_engine::choice::CTX_MAY | lorcana_engine::choice::CTX_PAY | lorcana_engine::choice::CTX_UNLESS_PAY | lorcana_engine::choice::CTX_CHOOSE_ONE |
            lorcana_engine::choice::CTX_OR_BANISH | lorcana_engine::choice::CTX_REPLACEMENT | lorcana_engine::choice::CTX_OPTION | lorcana_engine::choice::CTX_PLAYER | lorcana_engine::choice::CTX_AMOUNT | lorcana_engine::choice::CTX_NAME);
        if code.kind == 17 && !semantic { out.nums[..4].fill(0.0); }
        let info = g.cardnet_move_v6(mv);
        let start = out.nums.len(); out.nums.resize(start + V6_METHOD_NUMS + V6_ROLE_SLOTS, 0.0);
        if info.method < 6 { out.nums[start + info.method as usize] = 1.0; }
        out.nums[start + 6] = if info.exerted {1.0} else {0.0};
        if info.zone < 4 { out.nums[start + 7 + info.zone as usize] = 1.0; }
        out.nums[start + 11] = if info.permission_exerted {1.0} else {0.0};
        out.nums[start + 12] = if code.kind == 17 && semantic {1.0} else {0.0};
        // PlayRule leaves dst unused; the played card remains in about. Its public
        // alternate-cost discard card now has a card embedding in dst, not an index.
        if code.kind == 15 { if let Some(card) = info.cost_card { out.cards[1] = self.card_ix(card); } }
        let tail = v6_numeric_nums();
        for (slot, &mask) in info.roles.iter().enumerate() {
            if mask != 0 {
                let e = index[slot]; assert!(e != NO_ENTITY && usize::from(e) < V6_ROLE_SLOTS, "visible participant missing from observation");
                out.nums[tail + usize::from(e)] = f32::from(mask);
            }
        }
        if out.target != NO_ENTITY {
            let e=usize::from(out.target); let mut mask=out.nums[tail+e] as u8; mask|=1<<7;
            if code.ctx == lorcana_engine::choice::CTX_COST_BANISH { mask|=1<<5; }
            out.nums[tail+e]=f32::from(mask);
        }
        assert_eq!(out.nums.len(), move_nums_v6());
    }

    /// One move code as the policy reads it: its kind, its five cards (src, dst, pick, about, aux) as token-table
    /// rows, and `nums` = exactly the numbers move features version 4 (and with `preview`, version 5) carry besides
    /// the kind one-hot and the card vectors, in their order (`move_nums`): `az::extras`, the decision bucket one-hot
    /// (`CTX`), `az::extras2`, `az::extras3`, `az::extras4`, then `az::extras5` with `preview`. A code names no
    /// permanent, so `actor` and `target` are `NO_ENTITY` here: `moves` fills them.
    pub fn move_obs(&self, code: &MoveCode, preview: bool) -> MoveObs {
        let mut m = MoveObs { kind: 0, cards: [NO_CARD; MOVE_CARDS], actor: NO_ENTITY, target: NO_ENTITY, nums: Vec::with_capacity(move_nums(preview)) };
        self.move_obs_into(code, preview, &mut m);
        m
    }

    /// `move_obs`, written into `out` (its buffer reused; `actor` and `target` set to `NO_ENTITY`).
    pub fn move_obs_into(&self, code: &MoveCode, preview: bool, out: &mut MoveObs) {
        out.kind = code.kind;
        out.cards = [code.src, code.dst, code.pick, code.about, code.aux].map(|r| self.row_ix(r));
        out.actor = NO_ENTITY;
        out.target = NO_ENTITY;
        let nums = &mut out.nums;
        nums.clear();
        nums.extend_from_slice(&az::extras(code));
        let at = nums.len();
        nums.resize(at + CTX, 0.0);
        nums[at + usize::from(code.ctx).min(CTX - 1)] = 1.0;
        nums.extend_from_slice(&az::extras2(code));
        nums.extend_from_slice(&az::extras3(code));
        nums.extend_from_slice(&az::extras4(code));
        if preview {
            nums.extend_from_slice(&az::extras5(code));
        }
        debug_assert_eq!(nums.len(), move_nums(preview));
    }
}

/// Removes one copy of each of `remove`'s cards (ascending) from `zone` (sorted); a card `zone` lacks is skipped.
fn subtract_sorted(zone: &mut Vec<CardIx>, remove: impl Iterator<Item = CardIx>) {
    let mut remove = remove.peekable();
    let mut w = 0usize;
    for i in 0..zone.len() {
        let x = zone[i];
        while remove.peek().is_some_and(|&r| r < x) {
            remove.next();
        }
        if remove.peek() == Some(&x) {
            remove.next();
            continue;
        }
        zone[w] = x;
        w += 1;
    }
    zone.truncate(w);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cardnet::{ENTITY_DYN_NAMES, ZONE_NAMES};
    use lorcana_engine::choice::CHOICE_CONTEXT_NAMES;
    use lorcana_engine::{CARDNET_HIST_NAMES, CARDNET_RULE_NAMES, CARDNET_STEP_NAMES};

    #[test]
    fn scalar_names_are_the_blocks_in_order() {
        let mut want: Vec<String> = encode::SCALAR_NAMES.iter().map(|s| s.to_string()).collect();
        want.extend(encode::EV_SCALAR_NAMES.iter().map(|s| format!("ev:{s}")));
        for block in ["turn", "last"] {
            for side in ["me", "opp"] {
                want.extend(CARDNET_HIST_NAMES.iter().map(|k| format!("{block}_{side}:{k}")));
            }
        }
        for side in ["me", "opp"] {
            want.extend(CARDNET_RULE_NAMES.iter().map(|k| format!("rules_{side}:{k}")));
        }
        want.push("mulligan_me".into());
        want.push("mulligan_opp".into());
        want.extend(CARDNET_STEP_NAMES.iter().map(|s| format!("step:{s}")));
        want.extend(CHOICE_CONTEXT_NAMES.iter().map(|s| format!("ctx:{s}")));
        want.extend(ZONE_NAMES.iter().map(|s| format!("zone:{s}")));
        want.extend(["facedown_me", "facedown_opp", "discard_songs_me"].map(String::from));
        assert_eq!(SCALAR_NAMES.to_vec(), want);
        let mut sorted = want.clone();
        sorted.sort();
        sorted.dedup();
        assert_eq!(sorted.len(), N_SCALARS, "scalar names are distinct");
        assert_eq!(SCALAR_NAMES[SC_EV], "ev:drops_me");
        assert_eq!(SCALAR_NAMES[SC_TURN], "turn_me:played_character");
        assert_eq!(SCALAR_NAMES[SC_LAST], "last_me:played_character");
        assert_eq!(SCALAR_NAMES[SC_RULES], "rules_me:next_character");
        assert_eq!(SCALAR_NAMES[SC_MULLIGAN], "mulligan_me");
        assert_eq!(SCALAR_NAMES[SC_STEP], "step:mulligan");
        assert_eq!(SCALAR_NAMES[SC_CTX], "ctx:none");
        assert_eq!(SCALAR_NAMES[SC_ZONES], "zone:hand_me");
        assert_eq!(SCALAR_NAMES[SC_FACEDOWN], "facedown_me");
        assert_eq!(SCALAR_NAMES[SC_SONGS], "discard_songs_me");
        assert_eq!(N_SCALARS, 235);
    }

    #[test]
    fn dyn_positions_match_the_contract_names() {
        let at = |n: &str| ENTITY_DYN_NAMES.iter().position(|x| *x == n).unwrap();
        assert_eq!(at("side_me"), D_SIDE_ME);
        assert_eq!(at("type_character"), D_TYPE_CHARACTER);
        assert_eq!(at("type_item"), D_TYPE_ITEM);
        assert_eq!(at("type_location"), D_TYPE_LOCATION);
        assert_eq!(at("ready"), D_READY);
        assert_eq!(at("dry"), D_DRY);
        assert_eq!(at("damage"), D_DAMAGE);
        assert_eq!(at("strength"), D_STRENGTH);
        assert_eq!(at("willpower"), D_WILLPOWER);
        assert_eq!(at("will_left"), D_WILL_LEFT);
        assert_eq!(at("lore"), D_LORE);
        assert_eq!(at("cost"), D_COST);
        for (i, k) in ["evasive", "ward", "bodyguard", "rush", "support", "reckless", "alert"].iter().enumerate() {
            assert_eq!(at(&format!("kw_{k}")), D_KEYWORDS + i);
        }
        assert_eq!(at("challenger"), D_CHALLENGER);
        assert_eq!(at("resist"), D_RESIST);
        assert_eq!(at("singer"), D_SINGER);
        for (i, n) in encode::EV_STATUS_NAMES.iter().enumerate() {
            assert_eq!(at(&format!("st_{n}")), D_STATUS + i, "status bit {i}");
        }
        assert_eq!(at("under"), D_UNDER);
        assert_eq!(at("under_facedown"), D_UNDER_FACEDOWN);
        assert_eq!(at("at_location"), D_AT_LOCATION);
        assert_eq!(at("threatened"), D_THREATENED);
        assert_eq!(at("free_kill"), D_FREE_KILL);
        assert_eq!(ZONE_NAMES[Z_HAND_ME], "hand_me");
        assert_eq!(ZONE_NAMES[Z_DISCARD_ME], "discard_me");
        assert_eq!(ZONE_NAMES[Z_DISCARD_OPP], "discard_opp");
        assert_eq!(ZONE_NAMES[Z_UNSEEN_ME], "unseen_me");
        assert_eq!(ZONE_NAMES[Z_UNSEEN_OPP], "unseen_opp");
    }

    #[test]
    fn subtract_sorted_removes_one_copy_each() {
        let mut z: Vec<CardIx> = vec![1, 2, 2, 2, 5, 7, 7];
        subtract_sorted(&mut z, [0, 2, 2, 6, 7, 9].into_iter());
        assert_eq!(z, vec![1, 2, 5, 7]);
        let mut e: Vec<CardIx> = vec![];
        subtract_sorted(&mut e, [1].into_iter());
        assert!(e.is_empty());
    }
}
