//! What picks the moves of this project's Rust planner at the referee's table: the `planner_guest`
//! binary, which speaks planner/GUEST_PROTOCOL.md. It is not the black-box guest of AGENTS.md.
//!
//! The binary keeps one Rust position for the game, `g` below. It is rebuilt from the referee's
//! visible state (`lorcana_guest::Session::load_position`) and then kept alive through the turn:
//! every engine move taken for a reply is applied to it, and at the next decision it is followed
//! on and compared with what the referee shows. While it agrees it is used as it is, so a
//! permanent keeps its slot from one decision to the next and a plan naming slots stays valid; it
//! is rebuilt when it disagrees, when the opponent has moved (each new turn of ours), or when its
//! moves differ from the referee's list. Hidden cards in it (both inkwells, both deck orders, the
//! opponent's hand, face-down cards under a permanent) were dealt from the decklist remainder by
//! a fixed seed, never from the real hidden cards, and cards it drew are replaced by our real
//! hand; a planner re-deals the hidden cards itself (`Game::search_redeal`).

use lorcana_engine::{Game, Move};
use serde_json::Value;

/// The game a chooser is about to play, from the referee's `game_start` and `hello`.
#[derive(Clone, Debug)]
pub struct GameInfo {
    pub game: String,
    pub you: u8,
    pub first_player: u8,
    /// Seconds the referee allows per reply (`decision_timeout_seconds`).
    pub timeout_seconds: f64,
}

/// Picks the guest's moves. `search::Pilot`'s `choose` has the same signature.
pub trait Chooser {
    /// Pick one of `legal` and return its index there. `me` is the guest's seat, and
    /// `g.to_move() == me`. `legal` is never empty, in the engine's order, and is one of:
    /// - at a free move: the engine's legal moves at `g` that the referee also offers;
    /// - at a choice inside an effect (a triggered ability to resolve or decline, a target, a
    ///   mode, a card to discard, the payment of a free move): the engine's choice moves at `g`
    ///   that fit at least one of the referee's options still open;
    /// - a single move: a step the binary takes for us because it is the only one that fits what
    ///   the referee offers or did (a lone bag pick, the engine's half of a choice the referee made
    ///   in one action). The move is taken whatever the answer; the call keeps a plan in step.
    ///
    /// The binary calls this, in order, for every engine move it applies on our side, so a plan
    /// made at one decision can be followed through the next ones.
    fn choose(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize;

    /// A decision the binary can't map onto its position (a choice at the start of our turn or in
    /// the opponent's, a position that disagrees with the referee's, cards revealed from a hidden
    /// zone, options the engine splits differently). Return an index into `actions` (the
    /// referee's list, as sent), or `None` for the binary's default, the first offered action.
    fn choose_unrebuilt(&mut self, _decide: &Value, _actions: &[Value]) -> Option<usize> {
        None
    }

    /// Called at each `game_start` the adapter accepts, before the game's first decision.
    fn new_game(&mut self, _info: &GameInfo) {}

    /// Called with every `decide` message as sent, before the decision is answered: everything that
    /// happened since the previous one (`moves`, including the cards inked as a turn action), the
    /// visible `state` and the `prompt`, for a chooser that follows the game itself.
    fn observe_decide(&mut self, _decide: &Value) {}

    /// A short name for the logs and the hello reply's version.
    fn name(&self) -> String {
        "chooser".into()
    }

    /// Counters for the binary's per-game record (a search's searches and replans), or null.
    fn report(&self) -> Value {
        Value::Null
    }
}
