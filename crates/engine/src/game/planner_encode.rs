//! Read-only accessors for crates/planner (planner_encode). Nothing here may change a rule or the state.
//!
//! crates/planner/src/encode.rs ports planner/encode.py `Encoder.position`, which reads the Python
//! engine's state directly: `s.turn`, `s.players[seat]` (lore, inkwell, ready ink, hand, deck,
//! discard, `inked`), each permanent of `p.board` in list order, and for characters engine.py
//! `stat(b, …, s)` and `keywords(s, b)`. These give the same readings of this engine's state.
//! Stats come from the engine's own rule functions (`strength_of`, `willpower_of`, `lore_of`).
//! Keywords are the engine's own `flags_only`, `challenger_of`, `resist_of` and `sing_value` (less
//! its cost): a timed effect counts only while it is in force, in both engines (rule 6.1.13.1,
//! durations.py `timed_for`). Nothing here changes the state.
#[allow(unused_imports)]
use super::*;

/// The keywords `encode_character` reports, as `KW_*` bits: those planner/encode.py tests by name
/// (`SLOT_KW`, Evasive/Alert in `_threats`, Rush for who can attack).
const ENCODE_KEYWORDS: u16 = KW_EVASIVE | KW_WARD | KW_BODYGUARD | KW_RUSH | KW_SUPPORT | KW_RECKLESS | KW_ALERT;

impl Game {
    /// Python's `s.turn`: every player's turn counts, starting at 1 (the number `summary` reports).
    pub fn encode_turn(&self) -> u16 {
        self.clock
    }

    /// `s.players[seat]` as planner/encode.py reads it: (lore, inkwell size, ready ink, hand size,
    /// deck size, discard size, inked this turn). "Inked" is Python's `p.inked`: the player used an
    /// ink action since their own turn began (it is reset only as that player's turn starts, as
    /// `inked` here is; `summary` compares both).
    pub fn encode_player(&self, seat: u8) -> (i16, u8, u8, u8, u8, u8, bool) {
        let p = &self.players[seat as usize];
        (p.lore, p.ink_len, p.ready_ink(), p.hand_len, p.deck_len, p.discard_len, self.inked[seat as usize] > 0)
    }

    /// `seat`'s hand, in this engine's order. It follows Python's `p.hand` order: a drawn or
    /// returned card goes last and a card leaving the hand keeps the others in order
    /// (`push_hand`, `take_hand`).
    pub fn encode_hand(&self, seat: u8) -> &[u16] {
        let p = &self.players[seat as usize];
        &p.hand[..p.hand_len as usize]
    }

    /// `seat`'s deck (library), top first. Every player knows its contents and no one its order:
    /// planner/encode.py's deck-aware layout reads only the mean card of `me`'s own deck.
    pub fn encode_deck(&self, seat: u8) -> &[u16] {
        let p = &self.players[seat as usize];
        &p.deck[..p.deck_len as usize]
    }

    /// `seat`'s discard pile (public), in this engine's order: the deck-aware layout reads the mean card of
    /// the opponent's.
    pub fn encode_discard(&self, seat: u8) -> &[u16] {
        let p = &self.players[seat as usize];
        &p.discard[..p.discard_len as usize]
    }

    /// The slots of the permanents `seat` controls, in Python's board order, written to `out`;
    /// returns how many. Python appends each permanent that enters play to `p.board` with a fresh,
    /// increasing `uid`, a Shift keeps its base's place and uid, and nothing else reorders the list,
    /// so the list is in uid order. `Perm::seq` counts up the same way (a Shift keeps it).
    pub fn encode_board(&self, seat: u8, out: &mut [u8; MAX_SLOTS]) -> usize {
        let mut n = 0usize;
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && self.slots[s].owner == seat {
                // Insertion by `seq`: at most 40 entries, no allocation.
                let seq = self.slots[s].seq;
                let mut i = n;
                while i > 0 && self.slots[out[i - 1] as usize].seq > seq {
                    out[i] = out[i - 1];
                    i -= 1;
                }
                out[i] = s as u8;
                n += 1;
            }
        }
        n
    }

    /// The permanent in `slot`: (card, ready, dry, damage, at a location, `Perm::seq`). "Dry" is
    /// Python's `b.dry` (not drying); "at a location" is `b.location is not None`.
    pub fn encode_perm(&self, slot: u8) -> (u16, bool, bool, u8, bool, u16) {
        let p = &self.slots[slot as usize];
        let at = p.at != EMPTY && self.occupied.get(p.at as usize).copied().unwrap_or(false);
        (p.card, p.exerted == 0, p.drying == 0, p.damage, at, p.seq)
    }

    /// A character's current values, read as planner/encode.py reads engine.py:
    /// (¤ = `stat(b,'strength',s)`, at least 0, with Challenger only while it is challenging;
    ///  ⛉ = `stat(b,'willpower',s)`, not clamped; ◊ = `stat(b,'lore',s)`, at least 0;
    ///  keywords it has (`ENCODE_KEYWORDS` bits of `keywords(s,b)`); Challenger, Resist and Singer
    ///  as `keywords(s,b).get(...)`: Challenger and Resist add up, Singer is the largest).
    /// A timed effect counts only while it is in force (rule 6.1.13.1: `Aura::in_force`, Python's
    /// `timed_for` with `turn_effects_active`), in this engine's own readings since A29, so these
    /// are its rule functions as they are.
    pub fn encode_character(&self, slot: u8) -> (i16, i16, i16, u16, i16, i16, i16) {
        if !self.occupied[slot as usize] {
            return (0, 0, 0, 0, 0, 0, 0);
        }
        let strength = self.strength_of(slot).max(0);
        let willpower = self.willpower_of(slot);
        let lore = self.lore_of(slot).max(0);
        // `flags_only` leaves out `grant_next` (a "during their next turn" keyword before that
        // turn starts) and timed effects not yet in force, as engine.py `keywords` does.
        let kw = self.flags_only(slot, 0x03ff) & ENCODE_KEYWORDS;
        let challenger = self.challenger_of(slot) as i16;
        let resist = self.resist_of(slot);
        // `sing_value` without the cost: Singer printed, from card text in play or a timed effect,
        // or from the referee, whichever is largest, plus a Singer this turn (`singer_turn`).
        let card = &self.db.cards[self.slots[slot as usize].card as usize];
        let granted = self.lab_aura_amount(slot, 1 << 12).max(self.ref_singer(slot));
        let singer = (card.kw.singer.max(0) as i16).max(granted) + self.slots[slot as usize].singer_turn as i16;
        (strength, willpower, lore, kw, challenger, resist, singer)
    }

    /// The current ◊ of the permanent in `slot` (engine.py `stat(b,'lore',s)`, at least 0), for
    /// locations.
    pub fn encode_lore(&self, slot: u8) -> i16 {
        if !self.occupied[slot as usize] {
            return 0;
        }
        self.lore_of(slot).max(0)
    }
}

impl Game {
    /// The cards `viewer` knows are in the other player's hand (perfect memory, docs/KNOWLEDGE.md): its facts on that
    /// hand, then its floats that can be nowhere but that hand, written to `out` (sorted by card id: a hand's order
    /// tells a viewer nothing, the careful-opponent rule). Returns (how many it knows, how many of its other floats may
    /// be in that hand). Read from the game's knowledge record alone, and only while it is kept (`know_tracking`):
    /// in a game, what the engine recorded `viewer` seeing; in `redeal_known_tracked`'s copy, the knowledge it
    /// carries and its moves add; in a copy without tracking (`redeal_known`, `determinize`), nothing.
    pub fn encode_known_hand(&self, viewer: u8, out: &mut [u16; MAX_ZONE]) -> (usize, usize) {
        if !self.know.on {
            return (0, 0);
        }
        let Some(kd) = self.know.data.as_deref() else { return (0, 0) };
        let (v, o) = (viewer & 1, 1 - (viewer & 1));
        let mut n = 0usize;
        for i in 0..(self.players[o as usize].hand_len as usize).min(MAX_ZONE) {
            let f = kd.fact(KNOW_HAND, v, o, i);
            if f != NO_CARD {
                out[n] = f;
                n += 1;
            }
        }
        let mut maybe = 0usize;
        for r in kd.rows_of(v, o) {
            if r.mask == KNOW_HAND {
                if n < MAX_ZONE {
                    out[n] = r.card;
                    n += 1;
                }
            } else if r.mask & KNOW_HAND != 0 {
                maybe += 1;
            }
        }
        out[..n].sort_unstable();
        (n, maybe)
    }

    /// Triggered abilities waiting in the bag (Python `len(s.bag)`). The planner's encoder check
    /// (`encode_check`) uses it with `summary` and `to_move` to find this engine's position for a
    /// Python position inside a segment: the summary alone can't tell a trigger still waiting from
    /// one that resolved when the trigger changes only a keyword.
    pub fn encode_bag_len(&self) -> u16 {
        self.bag_len
    }
}

impl Game {
    /// What a challenge by `attacker` on `defender` would do at its Challenge Damage step if it were declared now, for
    /// the planner's move features (crates/planner az.rs, move features version 3): (damage the defender would be
    /// dealt, damage the attacker would be dealt, whether that banishes the defender, whether it banishes the
    /// attacker). Read on a copy of the game with the challenge under way, as the damage step reads it: the challenger
    /// exerted (rule 4.6.4.4) and "while challenging" effects such as Challenger in force (4.6.4.5, 8.5.1). The amounts
    /// follow `challenge_damage`: each deals its base damage (`challenge_base`, 1.9.4.1), less the other's Resist
    /// (8.8.1); a location deals none (4.6.8.3); a combatant that can't be dealt damage, or takes none from challenges,
    /// is dealt none. A combatant is banished when its damage reaches its ⛉ (1.8.1.4). This is a preview: it runs no
    /// triggered ability, replacement effect (6.5) or cost, so those can make the real challenge differ. Nothing here
    /// changes the state (the copy is the one changed).
    pub fn challenge_preview(&self, attacker: u8, defender: u8) -> (u8, u8, bool, bool) {
        let mut out = Vec::with_capacity(1);
        self.challenge_previews(&[(attacker, defender)], &mut out);
        out[0]
    }

    /// `challenge_preview` for each (attacker, defender) pair of one position, on one copy of the game.
    pub fn challenge_previews(&self, pairs: &[(u8, u8)], out: &mut Vec<(u8, u8, bool, bool)>) {
        out.clear();
        if pairs.is_empty() {
            return;
        }
        let mut g = self.clone();
        for &(attacker, defender) in pairs {
            out.push(g.preview_on_copy(attacker, defender));
        }
    }

    /// One preview on a copy (`challenge_previews`): set the challenge up, read the damage step, put it back.
    fn preview_on_copy(&mut self, attacker: u8, defender: u8) -> (u8, u8, bool, bool) {
        let (a, d) = (attacker as usize, defender as usize);
        if a >= MAX_SLOTS || d >= MAX_SLOTS || a == d || !self.occupied[a] || !self.occupied[d] {
            return (0, 0, false, false);
        }
        let saved = (self.challenge, self.slots[a].exerted);
        self.slots[a].exerted = 1;
        self.challenge = Some(Challenge { attacker, defender, stage: 0, hit: 0, seq: [self.slots[d].seq, self.slots[a].seq] });
        let location = self.is_location(defender);
        let atk = self.challenge_base(attacker);
        let def = if location { 0 } else { self.challenge_base(defender) };
        let mut to_def = (atk - self.resist_of(defender)).max(0);
        let mut to_atk = if location { 0 } else { (def - self.resist_of(attacker)).max(0) };
        if self.lab_forbids(defender, LAB_NO_DAMAGE) || self.no_challenge_damage(defender) {
            to_def = 0;
        }
        if self.lab_forbids(attacker, LAB_NO_DAMAGE) || self.no_challenge_damage(attacker) {
            to_atk = 0;
        }
        let def_banished = to_def > 0 && self.slots[d].damage as i16 + to_def >= self.willpower_of(defender);
        let atk_banished = to_atk > 0 && self.slots[a].damage as i16 + to_atk >= self.willpower_of(attacker);
        (self.challenge, self.slots[a].exerted) = saved;
        (to_def.min(255) as u8, to_atk.min(255) as u8, def_banished, atk_banished)
    }
}

/// `Game::encode_status` bits, in order (the planner's move features version 4 read them by position):
/// 0 can't quest now, 1 can't quest during its player's next turn, 2 can't challenge now, 3 can't be challenged,
/// 4 can't ready, 5 can't move to a location, 6 banished at the end of its player's turn, 7 a damage barrier waits on
/// it, 8 takes no damage from challenges, 9 a Temporary Shift return waits on it, 10 Boost used this turn, 11 a
/// once-per-turn ability of it used, 12 may challenge ready characters this turn.
pub const ENCODE_STATUS_BITS: u32 = 13;

impl Game {
    /// The cards under the permanent in `slot` (rules 5.1.1.5-5.1.1.7): (how many, how many of them facedown).
    pub fn encode_under(&self, slot: u8) -> (u8, u8) {
        if slot as usize >= MAX_SLOTS || !self.occupied[slot as usize] {
            return (0, 0);
        }
        let p = &self.slots[slot as usize];
        let n = p.under_len;
        let mask = if n >= 64 { u64::MAX } else { (1u64 << n) - 1 };
        (n, (p.under_down & mask).count_ones() as u8)
    }

    /// The restrictions and lasting statuses on the permanent in `slot`, as `ENCODE_STATUS_BITS` bits (see the
    /// constant): what a player sees on the table (rule 7.4.2: a permanent's state is public) and the planner's move
    /// features version 4 give the network. The same tests the rules use (`can_quest`, `can_challenge`,
    /// `move_restricted`, `no_challenge_damage`) for the restriction itself, without the state checks (exerted,
    /// drying) those add, which the planner reads separately.
    pub fn encode_status(&self, slot: u8) -> u16 {
        if slot as usize >= MAX_SLOTS || !self.occupied[slot as usize] {
            return 0;
        }
        let s = &self.slots[slot as usize];
        let bits = [
            s.cant_quest != 0 || self.lab_forbids(slot, LAB_NO_QUEST) || self.ref_blocks(slot, RESTRICT_QUEST),
            s.cant_quest_next != 0,
            s.cant_challenge != 0 || self.lab_forbids(slot, LAB_NO_CHALLENGE) || self.ref_blocks(slot, RESTRICT_CHALLENGE),
            self.lab_forbids(slot, LAB_NO_BE_CHALLENGED) || self.ref_blocks(slot, RESTRICT_BE_CHALLENGED),
            s.cant_ready != 0 || self.lab_forbids(slot, LAB_NO_READY) || self.ref_blocks(slot, RESTRICT_READY),
            self.move_restricted(slot),
            s.end_banish != 0,
            s.prevent != 0,
            self.no_challenge_damage(slot),
            s.temp_shift != 0,
            s.boosted != 0,
            s.once_used != 0,
            s.may_challenge_ready != 0,
        ];
        bits.iter().enumerate().fold(0u16, |acc, (i, &b)| acc | (u16::from(b) << i))
    }

    /// How exposed each character in `slots` would be on its opponent's next turn if it were exerted now (the planner's
    /// quest and sing moves, move features version 4): (opposing characters whose challenge would banish it, how many of
    /// those would survive that challenge). Each opposing character is read as `challenge_preview` reads a challenger,
    /// on one copy of the game with the character exerted. Evasive is respected (rule 8.6.1: only a character with
    /// Evasive, or Alert, 8.17.1, can challenge it), and so are "can't be challenged" and a challenger's "can't
    /// challenge" now. Not modelled: Bodyguard's forced target, restrictions that end or start before that turn, and
    /// characters the opponent will play. A preview, not a rule.
    pub fn exposures_if_exerted(&self, slots: &[u8], out: &mut Vec<(u8, u8)>) {
        out.clear();
        if slots.is_empty() {
            return;
        }
        let mut g = self.clone();
        for &slot in slots {
            let v = slot as usize;
            if v >= MAX_SLOTS || !g.occupied[v] || !g.is_character(slot) || g.encode_status(slot) & (1 << 3) != 0 {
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
                if !g.occupied[cu] || g.slots[cu].owner == me || !g.is_character(c) || g.encode_status(c) & (1 << 2) != 0 {
                    continue;
                }
                if evasive && g.flags(c) & (KW_EVASIVE | KW_ALERT) == 0 {
                    continue;
                }
                let (_, _, def_banished, atk_banished) = g.preview_on_copy(c, slot);
                if def_banished {
                    n = n.saturating_add(1);
                    if !atk_banished {
                        free = free.saturating_add(1);
                    }
                }
            }
            g.slots[v].exerted = saved;
            out.push((n, free));
        }
    }
}
