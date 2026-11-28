//! v4's scorer: encoder + network behind the Scorer trait.
//!
//! planner/pilot3.py ValuePlannerPilot._value, in Rust: a finished game scores `WIN_VALUE` for
//! the winner and `-WIN_VALUE` for the loser; any other position is encoded from `me`'s side
//! (crate::encode, planner/encode.py) and scored by the network (crate::net, planner/valuenet.py)
//! as a logit, the log-odds that `me` wins.
//!
//! One case has no Python counterpart: the Rust engine can end a game as a draw
//! (`Outcome::Draw`: its turn limit, or its loop guard), while the Python engine never does
//! (its game runner stops long games from outside, and such games are never scored). A draw
//! scores 0, the logit of an even game: better than a position the network expects to lose,
//! worse than one it expects to win. See [`finished_value`].

use std::cell::RefCell;
use std::path::Path;

use lorcana_engine::Outcome;

use crate::encode::Encoder;
use crate::net::Net;
use crate::{Game, Scorer, WIN_VALUE};

/// Feature vectors up to this length are built on the stack (v4: 732); longer ones in a
/// per-thread buffer that is allocated once.
const STACK_FEATURES: usize = 1024;

thread_local! {
    static WIDE: RefCell<Vec<f32>> = const { RefCell::new(Vec::new()) };
}

/// The value of a finished game from `me`'s side, or `None` while the game goes on:
/// `WIN_VALUE` for a win, `-WIN_VALUE` for a loss (ValuePlannerPilot._value) and 0 for a draw
/// (the Rust engine's turn limit or loop guard; the Python engine has no draws).
pub fn finished_value(outcome: Outcome, me: u8) -> Option<f64> {
    match outcome {
        Outcome::Ongoing => None,
        Outcome::Win(w) => Some(if w == me { WIN_VALUE } else { -WIN_VALUE }),
        Outcome::Draw => Some(0.0),
    }
}

/// v4's board score: planner/encode.py's position features through v4's network.
pub struct V4 {
    enc: Encoder,
    net: Net,
}

impl V4 {
    /// The scorer of `net` over `enc`'s features. Refuses (Err) a network without a feature schema
    /// id, an encoder and a network of different schemas (crate::schema), and different widths.
    pub fn try_new(enc: Encoder, net: Net) -> Result<V4, String> {
        if net.schema_id().is_empty() {
            return Err("the network names no feature schema; refusing to feed it inputs of unknown order".into());
        }
        if enc.schema_id() != net.schema_id() {
            return Err(format!(
                "the encoder's feature schema {} is not the network's {}: the network would read its inputs in another order",
                enc.schema_id(),
                net.schema_id()
            ));
        }
        if enc.dim() != net.inputs() {
            return Err(format!("the encoder gives {} features, the network takes {}", enc.dim(), net.inputs()));
        }
        if enc.has_evidence2() {
            // Its known-hand part reads the knowledge record, which only the AZ pilot's copies carry for the mover
            // (`Game::redeal_known_tracked`); v4's re-deal (`search_redeal_with`) keeps the real game's record.
            return Err("the card evidence block needs the AZ pilot's knowledge-carrying re-deal; v4's search does not make one".into());
        }
        Ok(V4 { enc, net })
    }

    /// [`V4::try_new`], panicking with the reason.
    pub fn new(enc: Encoder, net: Net) -> V4 {
        V4::try_new(enc, net).unwrap_or_else(|e| panic!("{e}"))
    }

    /// The encoder from `encoder` (crate::encode's file) and the network from `net`
    /// (`crates/planner/data/v4-net`, `.json` or `.bin`; see crate::net), with their schemas
    /// checked ([`V4::try_new`]).
    pub fn try_load(encoder: impl AsRef<Path>, net: impl AsRef<Path>) -> Result<V4, String> {
        let (encoder, net) = (encoder.as_ref(), net.as_ref());
        let enc = Encoder::try_load(encoder)?;
        let n = Net::try_load(net).map_err(|e| format!("loading network {}: {e}", net.display()))?;
        V4::try_new(enc, n).map_err(|e| format!("{} with {}: {e}", encoder.display(), net.display()))
    }

    /// [`V4::try_load`], panicking with the reason.
    pub fn load(encoder: impl AsRef<Path>, net: impl AsRef<Path>) -> V4 {
        V4::try_load(encoder, net).unwrap_or_else(|e| panic!("{e}"))
    }

    /// The feature schema id both halves share.
    pub fn schema_id(&self) -> &str {
        self.enc.schema_id()
    }

    pub fn encoder(&self) -> &Encoder {
        &self.enc
    }

    pub fn net(&self) -> &Net {
        &self.net
    }

    /// The network's logit for `g` from `me`'s side, whether or not the game is over (the
    /// planner's `value` checks that first). Allocation-free for feature vectors up to 1,024.
    pub fn logit(&self, g: &Game, me: u8) -> f64 {
        let dim = self.net.inputs();
        if dim <= STACK_FEATURES {
            let mut buf = [0.0f32; STACK_FEATURES];
            let x = &mut buf[..dim];
            self.enc.position(g, me, x);
            self.net.logit(x)
        } else {
            WIDE.with(|w| {
                let mut w = w.borrow_mut();
                w.clear();
                w.resize(dim, 0.0);
                self.enc.position(g, me, &mut w);
                self.net.logit(&w)
            })
        }
    }

    /// The features the network reads for `g` from `me`'s side (records and tests).
    pub fn features(&self, g: &Game, me: u8, out: &mut [f32]) {
        out.fill(0.0);
        self.enc.position(g, me, out);
    }
}

impl Scorer for V4 {
    fn value(&self, g: &Game, me: u8) -> f64 {
        match finished_value(g.outcome(), me) {
            Some(v) => v,
            None => self.logit(g, me),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn finished_games() {
        assert_eq!(finished_value(Outcome::Ongoing, 0), None);
        assert_eq!(finished_value(Outcome::Win(0), 0), Some(WIN_VALUE));
        assert_eq!(finished_value(Outcome::Win(0), 1), Some(-WIN_VALUE));
        assert_eq!(finished_value(Outcome::Win(1), 1), Some(WIN_VALUE));
        assert_eq!(finished_value(Outcome::Win(1), 0), Some(-WIN_VALUE));
        assert_eq!(finished_value(Outcome::Draw, 0), Some(0.0));
        assert_eq!(finished_value(Outcome::Draw, 1), Some(0.0));
    }

    #[test]
    fn net_is_shareable_across_threads() {
        fn send_sync<T: Send + Sync>() {}
        send_sync::<Net>();
    }
}
