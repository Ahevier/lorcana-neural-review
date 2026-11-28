//! Deterministic Disney Lorcana rules engine.
//!
//! The public surface is a clonable [`Game`], a shared [`CardDb`], and a flat
//! list of [`Move`]s. Hidden zones stay in the full state. [`Game::observe`] is a
//! numeric view of the position, and [`Game::determinize`] reshuffles hidden cards.

mod card;
mod compile;
mod effect;
mod game;
mod lab;
mod rng;
mod view;

pub use card::{coverage, ink_name, CardDb, CardRules, CardSpec, Coverage, Interner};
pub use lab::{narrowed_ops, LabCatalog};
pub use effect::*;
pub use game::{
    CardnetPublicEffect, CardnetEffectBinding, cardnet_effect_vocabulary, CardnetPending, CardnetPick, CardnetMoveV6, Game, How, Move, MoveList, Opening, Outcome, RefereeEffect, SeenPermanent, SeenPlayer, CARDNET_HIST_KINDS,
    CARDNET_HIST_NAMES, CARDNET_NO_POSITION, CARDNET_RULES, CARDNET_RULE_NAMES, CARDNET_STEP_NAMES, ENCODE_STATUS_BITS, KNOW_DECK, KNOW_HAND,
    KNOW_INK, KNOW_REST, KNOW_UNDER, MAX_SLOTS, MAX_ZONE, PREVIEW_FIELDS, PREVIEW_NAMES, PUBLIC_COUNTS, PV_BANISHED_ME, PV_BANISHED_OPP, PV_CHARS_ME,
    PV_CHARS_OPP, PV_CHOICE_ME, PV_CHOICE_OPP, PV_DAMAGE_ME, PV_DAMAGE_OPP, PV_DECK_ME, PV_EXERTED_ME, PV_EXERTED_OPP, PV_HAND_ME,
    PV_HAND_OPP, PV_INKWELL_ME, PV_INK_READY_ME, PV_LORE_ME, PV_LORE_OPP, PV_LOST, PV_OTHERS_ME, PV_OTHERS_OPP, PV_TURN_ENDS,
    PV_WON,
    PERMIT_CHALLENGE_READY, RESTRICT_BE_CHALLENGED, RESTRICT_CHALLENGE, RESTRICT_CHALLENGE_DAMAGE, RESTRICT_DAMAGE_CHALLENGING,
    RESTRICT_MOVE, RESTRICT_QUEST, RESTRICT_READY, RESTRICT_SING, UNTIL_CHALLENGE, UNTIL_END, UNTIL_READY, UNTIL_START,
};
/// What a `Move::Choose` / `Move::Decline` answer names (game/planner_choice.rs), for the planner's move features.
pub use game::planner_choice as choice;
pub use rng::Rng;

use std::sync::{Arc, OnceLock};

pub fn db() -> Arc<CardDb> {
    static DB: OnceLock<Arc<CardDb>> = OnceLock::new();
    DB.get_or_init(|| Arc::new(CardDb::load_default())).clone()
}

/// Flat observation width. See `view` docs in the README for the layout.
pub const OBS_GLOBAL: usize = 24;
pub const OBS_HAND: usize = 8;
pub const OBS_BOARD: usize = 10;
pub const CARD_FEATS: usize = 16;
pub const OBS_LEN: usize = OBS_GLOBAL + (OBS_HAND + OBS_BOARD + OBS_BOARD) * CARD_FEATS;
pub const ACTION_FEATS: usize = 16;
