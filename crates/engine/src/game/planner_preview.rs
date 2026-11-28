//! The effect preview, a read-only accessor for crates/planner (move features version 5, Nov 23, 2026): what a legal
//! move does right now, read as the change of a fixed set of public counters between the position and a copy of it
//! with the move made. Nothing here may change a rule or the state: each move is made on a copy, with the copy's
//! knowledge record switched off (no rule reads it and it draws nothing from the random stream, so the copy plays the
//! move exactly as the game would; `drops_split`'s probe does the same).
//!
//! Hidden information: a preview holds counts only, never a card's identity. Lore, the permanents in play and their
//! damage and exertion are public (rule 7.4.2), and so are the sizes of hands, decks and inkwells; the mover's ready ink
//! is on the table. A preview is as fair as the position it is made from: a move that draws, reveals or looks at hidden
//! cards is played with the cards that position holds, so the planner makes previews on its search copy, in which
//! every card the mover can't see is re-dealt (`redeal_known`, perfect memory). Made on the real game, a preview would
//! read where hidden cards really are, which only a diagnostic may do.
//!
//! A move that stops in a payment or a choice (a target to choose, a "may", an ink-drop split, the order of triggered
//! abilities, the opponent choosing) is previewed as it stands after the move: the `choice_me` / `choice_opp` flags say
//! the effect is not finished.
use super::*;

/// The numbers `Game::effect_preview` gives, in order (the planner's move features version 5 read them by position).
/// Each counter is (after the move - before it) from the mover's side ("me": the player making the move; "opp": the
/// other player), clamped to i8; the flags are 0 or 1:
///
/// | index | name | value |
/// |---:|---|---|
/// | 0, 1 | lore_me, lore_opp | lore |
/// | 2, 3 | chars_me, chars_opp | characters in play |
/// | 4, 5 | others_me, others_opp | items and locations in play |
/// | 6, 7 | damage_me, damage_opp | damage on the characters in play both before and after (the same card in play: slot and `Perm::seq`); a banished character's damage is not counted |
/// | 8, 9 | banished_me, banished_opp | characters that left play into their player's discard (banished; a banishment replaced by the inkwell, or a character returned to a hand or a deck, counts in chars only) |
/// | 10, 11 | hand_me, hand_opp | cards in hand |
/// | 12 | ink_ready_me | the mover's ready ink |
/// | 13 | inkwell_me | the mover's inkwell size |
/// | 14, 15 | exerted_me, exerted_opp | exerted characters in play |
/// | 16 | deck_me | the mover's deck size (a draw shows as -1) |
/// | 17 | turn_ends | the move ends the mover's turn: it was the mover's turn, and after the move it is the other player's |
/// | 18 | won | the mover has won the game |
/// | 19 | lost | the mover has lost the game (a draw sets neither) |
/// | 20 | choice_me | the game waits on a choice or payment step of the mover's (`Pending`, not a new main-phase decision) |
/// | 21 | choice_opp | … of the other player's |
pub const PREVIEW_FIELDS: usize = 22;
/// `PREVIEW_FIELDS`' names, by index.
pub const PREVIEW_NAMES: [&str; PREVIEW_FIELDS] = [
    "lore_me", "lore_opp", "chars_me", "chars_opp", "others_me", "others_opp", "damage_me", "damage_opp", "banished_me",
    "banished_opp", "hand_me", "hand_opp", "ink_ready_me", "inkwell_me", "exerted_me", "exerted_opp", "deck_me", "turn_ends",
    "won", "lost", "choice_me", "choice_opp",
];
pub const PV_LORE_ME: usize = 0;
pub const PV_LORE_OPP: usize = 1;
pub const PV_CHARS_ME: usize = 2;
pub const PV_CHARS_OPP: usize = 3;
pub const PV_OTHERS_ME: usize = 4;
pub const PV_OTHERS_OPP: usize = 5;
pub const PV_DAMAGE_ME: usize = 6;
pub const PV_DAMAGE_OPP: usize = 7;
pub const PV_BANISHED_ME: usize = 8;
pub const PV_BANISHED_OPP: usize = 9;
pub const PV_HAND_ME: usize = 10;
pub const PV_HAND_OPP: usize = 11;
pub const PV_INK_READY_ME: usize = 12;
pub const PV_INKWELL_ME: usize = 13;
pub const PV_EXERTED_ME: usize = 14;
pub const PV_EXERTED_OPP: usize = 15;
pub const PV_DECK_ME: usize = 16;
pub const PV_TURN_ENDS: usize = 17;
pub const PV_WON: usize = 18;
pub const PV_LOST: usize = 19;
pub const PV_CHOICE_ME: usize = 20;
pub const PV_CHOICE_OPP: usize = 21;

/// The numbers `Game::public_counts` reads, in order: lore (me, opp), characters in play (me, opp), items and locations
/// in play (me, opp), cards in hand (me, opp), ready ink (me), inkwell size (me), exerted characters (me, opp), deck
/// size (me).
pub const PUBLIC_COUNTS: usize = 13;

/// `public_counts` index -> `PREVIEW_FIELDS` index: the plain counters of a preview are the differences of these.
const COUNT_FIELD: [usize; PUBLIC_COUNTS] = [
    PV_LORE_ME, PV_LORE_OPP, PV_CHARS_ME, PV_CHARS_OPP, PV_OTHERS_ME, PV_OTHERS_OPP, PV_HAND_ME, PV_HAND_OPP, PV_INK_READY_ME,
    PV_INKWELL_ME, PV_EXERTED_ME, PV_EXERTED_OPP, PV_DECK_ME,
];

fn clamp_i8(v: i32) -> i8 {
    v.clamp(i32::from(i8::MIN), i32::from(i8::MAX)) as i8
}

impl Game {
    /// The public counters of the position from `me`'s side (`PUBLIC_COUNTS`, in its order): what both players see on
    /// the table, and `me`'s own ready ink and deck size. Counts only, never a card's identity.
    pub fn public_counts(&self, me: u8) -> [i16; PUBLIC_COUNTS] {
        let (mine, theirs) = (usize::from(me & 1), usize::from(1 - (me & 1)));
        let mut c = [0i16; PUBLIC_COUNTS];
        c[0] = self.players[mine].lore;
        c[1] = self.players[theirs].lore;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] {
                continue;
            }
            let side = usize::from(self.slots[s].owner & 1 != me & 1);
            match self.db.cards[self.slots[s].card as usize].ctype {
                CType::Character => {
                    c[2 + side] += 1;
                    if self.slots[s].exerted != 0 {
                        c[10 + side] += 1;
                    }
                }
                CType::Item | CType::Location => c[4 + side] += 1,
                // An action is never a permanent (it is played and goes to its player's discard).
                CType::Action => {}
            }
        }
        c[6] = i16::from(self.players[mine].hand_len);
        c[7] = i16::from(self.players[theirs].hand_len);
        c[8] = i16::from(self.players[mine].ready_ink());
        c[9] = i16::from(self.players[mine].ink_len);
        c[12] = i16::from(self.players[mine].deck_len);
        c
    }

    /// What `me`'s move `mv` does right now (`PREVIEW_FIELDS`): the move made on a copy of the game, and the change of
    /// the public counters from this position to the copy's (see the constant's table). A preview, not a rule: nothing
    /// here changes the state.
    pub fn effect_preview(&self, me: u8, mv: Move) -> [i8; PREVIEW_FIELDS] {
        let mut out = Vec::with_capacity(1);
        self.effect_previews(me, &[mv], &mut out);
        out[0]
    }

    /// `effect_preview` for each of `moves` (one copy of the game per move, each made from this position), written to
    /// `out` in the same order.
    pub fn effect_previews(&self, me: u8, moves: &[Move], out: &mut Vec<[i8; PREVIEW_FIELDS]>) {
        out.clear();
        if moves.is_empty() {
            return;
        }
        let before = self.public_counts(me);
        for &mv in moves {
            let mut g = self.clone();
            // The copy keeps no memory of what it does (no rule reads it; it draws nothing from `rng`).
            g.know.on = false;
            g.apply(mv);
            out.push(self.preview_against(&g, me, &before));
        }
    }

    /// The preview of the move that turned this position into `after` (`effect_previews`); `before` is this
    /// position's `public_counts(me)`.
    fn preview_against(&self, after: &Game, me: u8, before: &[i16; PUBLIC_COUNTS]) -> [i8; PREVIEW_FIELDS] {
        let me = me & 1;
        let mut pv = [0i8; PREVIEW_FIELDS];
        let now = after.public_counts(me);
        for (k, &field) in COUNT_FIELD.iter().enumerate() {
            pv[field] = clamp_i8(i32::from(now[k]) - i32::from(before[k]));
        }
        // The characters in play before the move: still in play (the same card: slot and entry), or gone.
        let mut damage = [0i32; 2];
        let mut banished = [0i32; 2];
        // Departed characters already matched to a card that entered their player's discard: (player, card, how many).
        let mut matched: Vec<(u8, u16, i32)> = Vec::new();
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.db.cards[self.slots[s].card as usize].ctype != CType::Character {
                continue;
            }
            let p = &self.slots[s];
            let side = usize::from(p.owner & 1 != me);
            if after.occupied[s] && after.slots[s].seq == p.seq {
                damage[side] += i32::from(after.slots[s].damage) - i32::from(p.damage);
                continue;
            }
            // It left play: banished if a copy of its card entered its player's discard (one per departed character).
            let owner = usize::from(p.owner & 1);
            let count = |g: &Game| -> i32 {
                let pl = &g.players[owner];
                pl.discard[..pl.discard_len as usize].iter().filter(|&&c| c == p.card).count() as i32
            };
            let entered = count(after) - count(self);
            let k = match matched.iter().position(|m| m.0 == p.owner & 1 && m.1 == p.card) {
                Some(k) => k,
                None => {
                    matched.push((p.owner & 1, p.card, 0));
                    matched.len() - 1
                }
            };
            if entered > matched[k].2 {
                matched[k].2 += 1;
                banished[side] += 1;
            }
        }
        pv[PV_DAMAGE_ME] = clamp_i8(damage[0]);
        pv[PV_DAMAGE_OPP] = clamp_i8(damage[1]);
        pv[PV_BANISHED_ME] = clamp_i8(banished[0]);
        pv[PV_BANISHED_OPP] = clamp_i8(banished[1]);
        pv[PV_TURN_ENDS] = i8::from(self.active & 1 == me && after.active & 1 != me);
        match after.outcome {
            Outcome::Win(w) => {
                pv[PV_WON] = i8::from(w & 1 == me);
                pv[PV_LOST] = i8::from(w & 1 != me);
            }
            Outcome::Draw | Outcome::Ongoing => {}
        }
        if after.outcome == Outcome::Ongoing && after.pending != Pending::None {
            if after.to_move() & 1 == me {
                pv[PV_CHOICE_ME] = 1;
            } else {
                pv[PV_CHOICE_OPP] = 1;
            }
        }
        pv
    }
}
