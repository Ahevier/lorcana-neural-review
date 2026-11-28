//! Read-only accessors for crates/planner (planner_usage): what self-play's card-usage count
//! (crates/planner/src/usage.rs, bin selfplay `--card-usage`) reads from a position to list, per
//! game and seat, the cards played and the cards that were ever in play; and how full the table's
//! permanent slots are (bin eval_games `peak_slots`).
//!
//! Nothing here may change a rule or the state. Every method takes `&self`. Names start with
//! `usage_` so they cannot collide with the other planner accessors.
//!
//! What they rely on, in this engine:
//! - Every card played notes one "played" row in this turn's history (`Game::hist`, Python
//!   `s.history`): `enter_fresh` (a character, item or location entering play, however it was
//!   played: paid, for free, from a reveal or from another zone), `shift_onto` and `duo_onto`
//!   (Shift, Duo and Combo Shift: the row names the shifting card, now on top), and
//!   `begin_action` (an action or a song, paid, free or sung; no slot).
//! - `place`, the only way a new permanent enters play, is called by `enter_fresh` alone (and the
//!   test helper `test_spawn`), and numbers each entry (`Trail::next_seq` into `Perm::seq`). A
//!   Shift keeps the number of the card it covers.
//! - Rows are only added during a turn (`push_hist`) and the history is emptied as the next turn
//!   starts (`step_end` moves `clock` on, then empties it), so within one turn a row keeps its
//!   index. A row noted in the same move as the turn passes, before it passes, is gone by the
//!   time the move returns; the planner side counts what it can't see (`usage_next_seq`).
#[allow(unused_imports)]
use super::*;

impl Game {
    /// The referee turn number (`clock`: every player's turn counts). This turn's history belongs
    /// to it.
    pub fn usage_clock(&self) -> u16 {
        self.clock
    }

    /// How many rows this turn's history holds (`usage_plays_from` reads them by index).
    pub fn usage_history_len(&self) -> usize {
        self.hist.len()
    }

    /// The "played" rows of this turn's history at index `from` or later, oldest first, appended to
    /// `out` as (index, player, slot, card, entry number):
    /// - `player`: who played the card;
    /// - `slot`: where it entered play (or the slot it shifted onto), 255 for an action or song;
    /// - `card`: the card played (for a Shift, the shifting card, not the one under it);
    /// - entry number: the permanent's `Perm::seq` when the row was noted (a Shift keeps the covered
    ///   card's), u16::MAX for an action or song.
    pub fn usage_plays_from(&self, from: usize, out: &mut Vec<(usize, u8, u8, u16, u16)>) {
        for (i, h) in self.hist.iter().enumerate().skip(from) {
            if h.ev == EV_PLAYED && h.turn == self.clock {
                out.push((i, h.player, h.slot, h.card, h.seq));
            }
        }
    }

    /// Every row of this turn's history at index `from` or later, oldest first, appended to `out` as
    /// (index, event kind `EV_*`, player, slot, card): bin combo_trace exports them to count how often
    /// linked cards (combo packages) met and fired. Read-only, like the rest of this file.
    pub fn usage_rows_from(&self, from: usize, out: &mut Vec<(usize, u8, u8, u8, u16)>) {
        for (i, h) in self.hist.iter().enumerate().skip(from) {
            if h.turn == self.clock {
                out.push((i, h.ev, h.player, h.slot, h.card));
            }
        }
    }

    /// The next permanent entry number (`Trail::next_seq`): `place` gives it to the next card that
    /// enters play and counts up, so every entry since an earlier reading has a number in between.
    pub fn usage_next_seq(&self) -> u16 {
        self.trail.next_seq
    }

    /// The permanents in play, appended to `out` as (slot, owner, card on top, entry number), in
    /// slot order.
    pub fn usage_board(&self, out: &mut Vec<(u8, u8, u16, u16)>) {
        for s in 0..MAX_SLOTS {
            if self.occupied[s] {
                let p = &self.slots[s];
                out.push((s as u8, p.owner, p.card, p.seq));
            }
        }
    }

    /// How many of the table's `MAX_SLOTS` permanent slots are occupied now, both players together:
    /// one array holds every permanent in play, whoever owns it (`occupied`).
    pub fn usage_slots_in_use(&self) -> usize {
        self.occupied.iter().filter(|o| **o).count()
    }

    /// The card that last left `slot` and its entry number (`note_departed`'s last-known
    /// information, kept until another card leaves that slot), or None if none has.
    pub fn usage_departed(&self, slot: u8) -> Option<(u16, u16)> {
        let s = slot as usize;
        if s >= MAX_SLOTS || self.trail.gone[s] == u16::MAX {
            return None;
        }
        Some((self.trail.gone[s], self.trail.snap[s].seq))
    }
}
