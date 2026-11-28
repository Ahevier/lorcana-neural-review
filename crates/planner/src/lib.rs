//! v4's turn search and learned board score in Rust (PARITY.md checkpoint 4).
//!
//! A port of this project's own planner: planner/pilot.py, pilot2.py and pilot3.py (the
//! search), planner/encode.py (the position features) and planner/valuenet.py (the network).
//! It never reads, copies or borrows from the guest's strategy (AGENTS.md, "Rust engine, engine
//! only"). Module owners while the four parts are built in parallel:
//!   encode  - encoder agent          net, scorer, record - network agent
//!   search  - search agent           bin/planner_guest   - guest-harness agent

pub mod az;
pub mod az_train;
pub mod cardnet;
pub mod cardnet_pilot;
pub mod cardnet_train;
pub mod chooser;
pub mod combo;
pub mod encode;
pub mod experience;
pub mod immediate_win;
pub mod winning_turn;
pub mod lines;
pub mod net;
pub mod pycompat;
pub mod record;
pub mod scenarios;
pub mod schema;
pub mod scorer;
pub mod search;
pub mod tasks;
pub mod teacher;
pub mod transfer;
pub mod usage;

pub use lorcana_engine::{Game, Move};

/// Value of a finished game, as in planner/evaluation.py (`WIN_VALUE = 1e4`).
pub const WIN_VALUE: f64 = 1e4;

/// Judges a position from seat `me`'s side; higher is better for `me`. A finished game scores
/// `WIN_VALUE` for a win and `-WIN_VALUE` for a loss, as ValuePlannerPilot._value does.
pub trait Scorer {
    fn value(&self, g: &Game, me: u8) -> f64;
}
