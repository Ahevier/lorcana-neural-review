//! Read-only accessors for crates/planner's paired scenario suite (scenarios.rs, Nov 23, 2026): the facts a pair of
//! positions varies, read from the engine's own state, so the suite's tests can check that two positions differ in
//! exactly the intended fact. Nothing here may change a rule or the state.
#[allow(unused_imports)]
use super::*;

impl Game {
    /// The discounts waiting for `player`'s next play this turn (`Reduction` rows), as (amount, Shift only), in the
    /// order they were made.
    pub fn scenario_pending_discounts(&self, player: u8) -> Vec<(u8, bool)> {
        self.reductions[..self.red_len as usize]
            .iter()
            .filter(|r| r.player == player & 1)
            .map(|r| (r.amt, r.shift_only))
            .collect()
    }

    /// How many of this turn's history rows are `event` (an engine event name, as `load_history_event` takes it)
    /// with `player` as their player. 0 for a name the engine doesn't know.
    pub fn scenario_history_count(&self, event: &str, player: u8) -> usize {
        let Some(ev) = crate::lab::event_code(event) else { return 0 };
        self.turn_hist().filter(|h| h.ev == ev && h.player == player & 1).count()
    }

    /// The permissions to play cards from another zone this turn that `player` holds, by zone (2 discard, 3 under the
    /// permission's item), in the order they were made.
    pub fn scenario_play_permissions(&self, player: u8) -> Vec<u8> {
        self.play_perms.iter().filter(|p| p.owner == player & 1).map(|p| p.zone).collect()
    }
}
