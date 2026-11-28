//! Hidden-zone reshuffle and a numeric view of a position.

use crate::effect::CType;
use crate::game::{Game, How, Move};
use crate::rng::Rng;
use crate::{ACTION_FEATS, CARD_FEATS, OBS_BOARD, OBS_GLOBAL, OBS_HAND, OBS_LEN};

impl Game {
    /// Resample hidden zones from `viewer`'s perspective.
    ///
    /// The viewer's hand stays put. Their deck and inkwell are one hidden pool.
    /// The opponent's hand, deck, and inkwell are reshuffled together and dealt
    /// back into those zones at the same sizes. Public zones are untouched.
    /// Decklists are treated as known, which is the usual tournament assumption.
    pub fn determinize(&self, viewer: u8, rng: &mut Rng) -> Game {
        let mut game = self.clone();
        game.resample(viewer, rng, false);
        game.resample(1 - viewer, rng, true);
        // A copy whose hidden cards were re-dealt keeps no record of what anyone knows
        // (knowledge.rs): the record would describe the real cards, not these.
        game.set_know_tracking(false);
        game
    }

    fn resample(&mut self, player: u8, rng: &mut Rng, include_hand: bool) {
        // A faceup top card is public (Roz - Always Watching: "Each opponent plays with the top
        // card of their deck faceup"; rules 1.2.1, 5.1.1.9, 7.1.3): it stays on top and only the
        // rest is reshuffled. `player_hidden_pool` lists the deck first, its top card last.
        let top = self.public_deck_top(player);
        let (mut pool, hand_n, ink_n, deck_n) = self.player_hidden_pool(player, include_hand);
        if top.is_some() {
            pool.remove(deck_n as usize - 1);
        }
        rng.shuffle(&mut pool);
        // `refill_hidden` deals the hand and the inkwell from the front and the deck last, so the
        // card pushed last is the deck's top again.
        if let Some(card) = top {
            pool.push(card);
        }
        self.refill_hidden(player, &pool, include_hand, hand_n, ink_n);
    }

    pub fn observe(&self, viewer: u8) -> Vec<f32> {
        let mut obs = vec![0.0; OBS_LEN];
        let me = viewer as usize;
        let them = 1 - viewer;
        obs[0] = self.lore(viewer) as f32 / 20.0;
        obs[1] = self.lore(them) as f32 / 20.0;
        obs[2] = self.ink_total(viewer) as f32 / 20.0;
        obs[3] = self.ink_ready(viewer) as f32 / 20.0;
        obs[4] = self.ink_total(them) as f32 / 20.0;
        obs[5] = self.ink_ready(them) as f32 / 20.0;
        obs[6] = self.deck_len(viewer) as f32 / 60.0;
        obs[7] = self.deck_len(them) as f32 / 60.0;
        obs[8] = self.hand_len(viewer) as f32 / 10.0;
        obs[9] = self.hand_len(them) as f32 / 10.0;
        obs[10] = self.turn() as f32 / 30.0;
        obs[11] = if self.active() == viewer { 1.0 } else { 0.0 };
        obs[12] = if self.starting_player() == viewer { 1.0 } else { 0.0 };
        let _ = (me, OBS_GLOBAL);
        let mut cursor = OBS_GLOBAL;
        for i in 0..OBS_HAND {
            if (i as u8) < self.hand_len(viewer) {
                write_card(
                    &mut obs[cursor..cursor + CARD_FEATS],
                    self,
                    self.hand_card(viewer, i as u8),
                    None,
                );
            }
            cursor += CARD_FEATS;
        }
        cursor = write_owned_board(&mut obs, cursor, self, viewer);
        write_owned_board(&mut obs, cursor, self, them);
        obs
    }

    pub fn action_features(&self, viewer: u8, mv: Move) -> [f32; ACTION_FEATS] {
        let mut f = [0.0; ACTION_FEATS];
        match mv {
            Move::Mulligan(mask) => {
                f[0] = 1.0;
                f[1] = mask.count_ones() as f32 / 7.0;
            }
            Move::Ink(h) => {
                f[2] = 1.0;
                if (h as u8) < self.hand_len(viewer) {
                    stamp_card(&mut f, self, self.hand_card(viewer, h));
                }
            }
            Move::InkDiscard(i) => {
                f[2] = 1.0;
                if let Some(card) = self.zone_card(self.active(), 1, i) {
                    stamp_card(&mut f, self, card);
                }
            }
            Move::Play { hand, how } => {
                f[3] = 1.0;
                if (hand as u8) < self.hand_len(self.active()) {
                    stamp_card(&mut f, self, self.hand_card(self.active(), hand));
                }
                if let How::Shift { onto, .. } = how {
                    f[8] = 1.0;
                    f[9] = onto as f32 / 40.0;
                }
                if matches!(how, How::Sing { .. } | How::SingAll | How::Together) {
                    f[10] = 1.0;
                }
            }
            Move::Quest(s) => {
                f[4] = 1.0;
                f[9] = s as f32 / 40.0;
            }
            Move::Challenge { attacker, defender } => {
                f[5] = 1.0;
                f[9] = attacker as f32 / 40.0;
                f[11] = defender as f32 / 40.0;
            }
            Move::Relocate { character, location } => {
                f[6] = 1.0;
                f[9] = character as f32 / 40.0;
                f[11] = location as f32 / 40.0;
            }
            Move::Activate { slot, ability } => {
                f[7] = 1.0;
                f[9] = slot as f32 / 40.0;
                f[12] = ability as f32;
            }
            Move::Boost(s) => {
                f[13] = 1.0;
                f[9] = s as f32 / 40.0;
            }
            Move::PlayRule { zone, index, how, .. } => {
                f[3] = 1.0;
                if let Some(card) = self.zone_card(self.active(), zone, index) {
                    stamp_card(&mut f, self, card);
                }
                if let How::Shift { onto, .. } = how {
                    f[8] = 1.0;
                    f[9] = onto as f32 / 40.0;
                }
            }
            Move::EndTurn => f[14] = 1.0,
            Move::Choose(i) => {
                f[15] = 1.0;
                f[1] = i as f32 / 16.0;
            }
            Move::Decline => f[15] = -1.0,
        }
        f
    }

    pub fn describe(&self, mv: Move) -> String {
        match mv {
            Move::Mulligan(0) => "keep opening hand".into(),
            Move::Mulligan(mask) => format!("mulligan mask {mask:07b}"),
            Move::Ink(h) => format!("ink {}", self.hand_name(self.to_move(), h)),
            Move::InkDiscard(i) => {
                let name = self.zone_card(self.active(), 1, i).map(|c| self.db.cards[c as usize].full_name.clone()).unwrap_or_default();
                format!("ink {name} from discard")
            }
            Move::Play { hand, how } => format!("play {} ({how:?})", self.hand_name(self.active(), hand)),
            Move::Quest(s) => format!("quest with {}", self.slot_name(s)),
            Move::Challenge { attacker, defender } => {
                format!("challenge {} vs {}", self.slot_name(attacker), self.slot_name(defender))
            }
            Move::Relocate { character, location } => {
                format!("move {} to {}", self.slot_name(character), self.slot_name(location))
            }
            Move::Activate { slot, ability } => format!("activate {ability} of {}", self.slot_name(slot)),
            Move::Boost(s) => format!("boost {}", self.slot_name(s)),
            Move::PlayRule { zone, index, how, .. } => {
                let name = self.zone_card(self.active(), zone, index).map(|c| self.db.cards[c as usize].full_name.clone()).unwrap_or_default();
                format!("play {name} from {} ({how:?})", if zone == 0 { "hand" } else { "discard" })
            }
            Move::EndTurn => "end turn".into(),
            Move::Choose(i) => format!("choose {i}"),
            Move::Decline => "decline".into(),
        }
    }

    fn hand_name(&self, player: u8, index: u8) -> String {
        if index >= self.hand_len(player) {
            return "?".into();
        }
        self.db.cards[self.hand_card(player, index) as usize].full_name.clone()
    }

    fn slot_name(&self, slot: u8) -> String {
        self.test_card_at(slot)
            .map(|c| self.db.cards[c as usize].full_name.clone())
            .unwrap_or_else(|| "empty".into())
    }
}

fn write_owned_board(obs: &mut [f32], mut cursor: usize, game: &Game, player: u8) -> usize {
    let mut written = 0;
    for s in 0..crate::game::MAX_SLOTS {
        if written >= OBS_BOARD {
            break;
        }
        if game.slot_owner(s as u8) == Some(player) {
            if let Some(card) = game.test_card_at(s as u8) {
                write_card(&mut obs[cursor..cursor + CARD_FEATS], game, card, Some(s as u8));
                cursor += CARD_FEATS;
                written += 1;
            }
        }
    }
    while written < OBS_BOARD {
        cursor += CARD_FEATS;
        written += 1;
    }
    cursor
}

fn write_card(dst: &mut [f32], game: &Game, card: u16, slot: Option<u8>) {
    if dst.len() < CARD_FEATS {
        return;
    }
    let def = &game.db.cards[card as usize];
    dst[0] = def.cost as f32 / 10.0;
    dst[1] = if def.inkable { 1.0 } else { 0.0 };
    dst[2] = match def.ctype {
        CType::Character => 0.25,
        CType::Action => 0.5,
        CType::Item => 0.75,
        CType::Location => 1.0,
    };
    dst[3] = def.strength as f32 / 10.0;
    dst[4] = def.willpower as f32 / 10.0;
    dst[5] = def.lore as f32 / 5.0;
    dst[6] = def.inks as f32 / 63.0;
    dst[7] = if def.is_song { 1.0 } else { 0.0 };
    dst[8] = def.kw.flags as f32 / 1024.0;
    dst[9] = def.kw.challenger as f32 / 5.0;
    dst[10] = def.kw.resist as f32 / 5.0;
    if let Some(slot) = slot {
        dst[11] = if game.test_exerted(slot) { 1.0 } else { 0.0 };
        dst[12] = if game.test_drying(slot) { 1.0 } else { 0.0 };
        dst[13] = game.test_damage_of(slot) as f32 / 10.0;
        dst[14] = game.test_strength(slot) as f32 / 10.0;
        dst[15] = game.test_at(slot) as f32 / 40.0;
    }
}

fn stamp_card(dst: &mut [f32], game: &Game, card: u16) {
    let def = &game.db.cards[card as usize];
    dst[1] = def.cost as f32 / 10.0;
    dst[8] = def.lore as f32 / 4.0;
}

impl Game {
    pub fn board_slots(&self, player: u8) -> Vec<u8> {
        let mut v = Vec::new();
        for s in 0..crate::MAX_SLOTS {
            if self.slot_owner(s as u8) == Some(player) {
                v.push(s as u8);
            }
        }
        v
    }

    pub fn slot_owner(&self, slot: u8) -> Option<u8> {
        // Exposed for the view. Implemented by reading the same occupied table
        // the rules use: a missing slot is None.
        if self.test_in_play(slot) {
            Some(self.owner_of(slot))
        } else {
            None
        }
    }
}
