//! Read-only accessors for crates/planner (planner_search): what the turn search
//! (crates/planner/src/search.rs, a port of planner/pilot.py and pilot2.py) reads from a position.
//!
//! Nothing here may change a rule or the state. Every method takes `&self`; `search_redeal` builds
//! and returns a separate copy and never touches the original. Names start with `search_` so they
//! cannot collide with the encoder's accessors in `planner_encode.rs`.
#[allow(unused_imports)]
use super::*;

/// What a re-deal keeps where it is for the player it is made for (`search_redeal_with`): per
/// player, how many cards from the top of their deck, whether their whole deck, their hand, their
/// inkwell.
#[derive(Clone, Copy, Debug, Default)]
struct Shown {
    top: [usize; 2],
    deck: [bool; 2],
    hand: [bool; 2],
    ink: [bool; 2],
}

impl Game {
    /// pilot.py `TurnPlannerPilot.determinize`: a copy in which every card `me` cannot see is
    /// re-dealt from a canonical order with the caller's RNG, so what the copy holds cannot depend
    /// on where those cards really are.
    ///
    /// - `me`'s deck: put in canonical order (card id), then shuffled.
    /// - The opponent's hand and deck: pooled, put in canonical order, shuffled, and dealt back at
    ///   the same sizes (hand first, as Python's `pool[:h]`, `pool[h:]`).
    /// - A deck's faceup top card stays on top, whoever the copy is for, as `Game::determinize`
    ///   keeps it (Roz - Always Watching: "Each opponent plays with the top card of their deck
    ///   faceup"; `Game::public_deck_top`). The card's text supersedes the facedown deck (1.2.1,
    ///   7.2.2), a faceup card is publicly known to all players, its owner included (5.1.1.9), and
    ///   only that card of the deck stops being private (7.1.3); the cards under it are re-dealt.
    ///   v4 (pilot.py) re-deals it too; nothing else changes when no deck has a faceup top card.
    /// - The engine's own RNG (shuffles and random discards later in the copy) is re-seeded from
    ///   the caller's RNG (Python `d.random_seed = self.rng.randrange(2 ** 31)`).
    /// - The lockstep harness's `random_hint` / `shuffle_hint` say where the referee's hidden cards
    ///   went, so the copy drops them.
    ///
    /// The RNG is used in Python's order: own deck, opponent pool, engine seed. As in v4, inkwells,
    /// the facedown cards under a permanent and this turn's history are copied as they are; the
    /// approved interface exception (AGENTS.md, November 16) names exactly the own deck order and
    /// the opponent's hand and deck. `Game::determinize` (view.rs) does not fit: it shuffles the
    /// cards from the order they really are in (no canonical order), also pools both inkwells,
    /// keeps the engine's RNG, and keeps the hints.
    pub fn search_redeal(&self, me: u8, rng: &mut Rng) -> Game {
        self.search_redeal_with(me, rng, false, false)
    }

    /// `search_redeal` with two options; with both off it is exactly `search_redeal` (same cards,
    /// same RNG calls).
    ///
    /// `keep_looked_at`: cards an effect still resolving shows `me` stay where they are, so the
    /// search judges the cards actually shown. Both engines keep looked-at cards in the deck while
    /// the look resolves (lab_reveal.rs, Python resolution.py `look`), so v4 shuffles them away and
    /// then answers "take position i" for cards it never saw. The waiting stage (`Pending::Look`)
    /// shows its cards to every player when they were revealed (6.1.14.1; Python's `public`
    /// selections, reveal_rules.py `reveal_observation`), and otherwise only to the player
    /// answering it (`Frame::lk_who`), whom the effect directs to look (7.1.3): nobody else may
    /// look at a hand, a deck or an inkwell (7.1.3.1, 7.2.2, 7.3.2, 7.5.4). A stage keeps:
    /// - the top `lk_offset + lk_count` cards of `lk_player`'s deck while a look or reveal of the
    ///   top of a deck waits: looked at, not revealed (look, reveal_look, reveal_partition:
    ///   `LK_TAKE`, `LK_REST`, `RV_TAKE`, `RV_PLACE`, `RV_PART_INK`, `RV_PART_TOP`, and the rest of
    ///   a look at `RV_ORDER`); revealed (the rest of reveal_many at `RV_ORDER`; reveal_top's
    ///   `RV_TOP_CHOICE` unless its "you may reveal" was declined, Monterey Jack - Watchful Ranger
    ///   and Simba - King in the Making's `private` reveal, which only its player looks at);
    ///   during reveal_both's first choice, the other player's revealed top card too;
    /// - the top card of `lk_player`'s deck at playrule_top's play-or-"Otherwise" choice
    ///   (`PR_CHOICE`): revealed by Kristoff's Lute and Dash Parr - Super Fast; Fairy Godmother -
    ///   Magical Benefactor's player may decline to reveal it and still decides about it, so they
    ///   look at it (7.1.3; lab f0606d1, D24). This engine keeps no record of whether that reveal
    ///   was declined, so the card is kept for the deciding player only: on the accepted path the
    ///   other player knows it but their copy re-deals it, knowing less, never more. Nobody has
    ///   seen it at the reveal question itself (`PT_REVEAL`), so nothing is kept there;
    /// - the searcher's whole deck during a search of it (`RV_SEARCH`), the searcher only;
    /// - the hand during a hand reveal with a choice (`RV_HAND_CHOICE`): revealed, or looked at by
    ///   the chooser when `private` (Dolores Madrigal - Hears Everything);
    /// - the inkwell while a card may be taken from it (`RV_INK_TAKE`), only once its player chose
    ///   to look at it (`LKF_DID`; Minnie Mouse - Urban Visionary's "you may look at the cards in
    ///   your inkwell and then you may return one to your hand").
    /// Cards revealed earlier and moved since (to a hand, to the bottom of a deck) are not tracked
    /// and are re-dealt, knowing less. The order of a stack put on a deck (`ZS_ORDER`) is not a
    /// look; its block is re-dealt too. The engine's own (non-lab) look instructions, which no card
    /// with a lab program runs, hold their cards outside the deck (`Frame::revealed`): every copy
    /// keeps those as they are.
    ///
    /// `hide_all`: also re-deal what v4 copies as it is although the player cannot see it, by the
    /// October 2026 rules: every inkwell card, own ones too (7.5.4: "Players can't look at a card
    /// in an inkwell at any time, even their own"), and every facedown card under a permanent, own
    /// ones too (8.4.2, 5.1.1.5, 5.1.1.10: "No player can look at the front of a facedown card ...
    /// not even their own"; 7.4.2.1). Each player's unseen cards are pooled and dealt back at the
    /// same sizes: `me`'s deck, inkwell and facedown under cards; the opponent's hand, deck,
    /// inkwell and facedown under cards. Faceup cards under a permanent (a Shift's bases) are
    /// public (5.1.1.5, 5.1.1.9) and stay, as do hands' sizes, both discards and everything in
    /// play. A card inked as the turn action was revealed on the way in (4.2.1.1-4.2.1.3), so a
    /// player may remember it; one put in by an effect was not (4.2.3.2, 7.5.6). The engine keeps
    /// no record of which inkwell cards were revealed, so `hide_all` forgets them all: it errs
    /// toward knowing less. Card counts are public in every zone (7.2.2, 7.3.2, 7.4.2.1, 7.5.4).
    ///
    /// Pools are dealt back zone by zone in a fixed order: hand, deck, inkwell, facedown under
    /// cards (slot by slot, in pile order).
    pub fn search_redeal_with(&self, me: u8, rng: &mut Rng, keep_looked_at: bool, hide_all: bool) -> Game {
        let me = me & 1;
        let mut shown = if keep_looked_at { self.search_shown(me) } else { Shown::default() };
        for p in 0..2u8 {
            if self.public_deck_top(p).is_some() {
                shown.top[p as usize] = shown.top[p as usize].max(1);
            }
        }
        let mut d = self.clone();
        d.random_hint = None;
        d.shuffle_hint = None;
        // The copy's knowledge record (engine knowledge_v1) would describe the real cards, which this re-deal moves;
        // nothing in a search reads it, and it never changes play, so the copy doesn't keep it (or pay for it).
        d.set_know_tracking(false);
        d.search_redeal_side(me, false, hide_all, &shown, rng);
        d.search_redeal_side(1 - me, true, hide_all, &shown, rng);
        d.rng = Rng::new(rng.next_u64());
        d
    }

    /// What the effect waiting for an answer shows `me` (see `search_redeal_with`): its cards when
    /// they were revealed to every player, or when `me` answers it and was directed to look.
    fn search_shown(&self, me: u8) -> Shown {
        let mut s = Shown::default();
        if self.pending != Pending::Look {
            return s;
        }
        let f = &self.frame;
        let current = self.rv_current();
        let kind = current.map(|(op, _)| op.kind);
        // The `private` mark of a reveal_top or reveal_hand; unknown counts as private.
        let private = current.map_or(true, |(_, spec)| spec.private);
        let p = (f.lk_player & 1) as usize;
        let deck_n = |q: usize| self.players[q].deck_len as usize;
        let window = (f.lk_offset as usize + f.lk_count as usize).min(deck_n(p));
        let public = match f.lk_stage {
            LK_TAKE | LK_REST | RV_TAKE | RV_PLACE | RV_PART_INK | RV_PART_TOP => {
                s.top[p] = window;
                false
            }
            RV_ORDER => {
                s.top[p] = window;
                kind == Some(OpKind::RevealMany)
            }
            RV_TOP_CHOICE => {
                s.top[p] = window;
                // reveal_both: both top cards were revealed at once; while the first player
                // (`active`, `lk_step` 1) chooses, the other one's card is still on its deck.
                let other = (1 - (self.active & 1)) as usize;
                if kind == Some(OpKind::RevealBoth) && f.lk_step == 1 && f.lk_target != EMPTY && f.lk_target & (1 << other) != 0 {
                    s.top[other] = 1usize.min(deck_n(other));
                }
                kind.is_some() && !private
            }
            PR_CHOICE if kind == Some(OpKind::PlayruleTop) => {
                s.top[p] = 1usize.min(deck_n(p));
                current.is_some_and(|(_, spec)| !spec.pr_optional_reveal)
            }
            RV_SEARCH => {
                s.deck[(f.controller & 1) as usize] = true;
                false
            }
            RV_HAND_CHOICE => {
                s.hand[p] = true;
                kind.is_some() && !private
            }
            RV_INK_TAKE if f.lk_flags & LKF_DID != 0 => {
                s.ink[p] = true;
                false
            }
            _ => return s,
        };
        if public || f.lk_who & 1 == me {
            s
        } else {
            Shown::default()
        }
    }

    /// Re-deal one player's unseen cards in this copy (the body of `search_redeal_with`; it only
    /// ever runs on the copy).
    fn search_redeal_side(&mut self, seat: u8, with_hand: bool, hide_all: bool, shown: &Shown, rng: &mut Rng) {
        let p = seat as usize;
        let take_hand = with_hand && !shown.hand[p];
        let take_ink = hide_all && !shown.ink[p];
        let (h, n, k) = (self.players[p].hand_len as usize, self.players[p].deck_len as usize, self.players[p].ink_len as usize);
        // The deck is kept bottom card first: the shown top cards are its last ones.
        let keep = if shown.deck[p] { n } else { shown.top[p].min(n) };
        let low = n - keep;
        let mut under: Vec<(usize, usize)> = Vec::new();
        if hide_all {
            for s in 0..MAX_SLOTS {
                if self.occupied[s] && self.slots[s].owner == seat {
                    for i in 0..self.slots[s].under_len as usize {
                        if self.slots[s].under_down & (1 << i) != 0 {
                            under.push((s, i));
                        }
                    }
                }
            }
        }
        let mut pool: Vec<u16> = Vec::with_capacity(h + n + k + under.len());
        if take_hand {
            pool.extend_from_slice(&self.players[p].hand[..h]);
        }
        pool.extend_from_slice(&self.players[p].deck[..low]);
        if take_ink {
            pool.extend_from_slice(&self.players[p].ink[..k]);
        }
        for &(s, i) in &under {
            pool.push(self.slots[s].under[i]);
        }
        pool.sort_unstable();
        rng.shuffle(&mut pool);
        let mut at = 0usize;
        if take_hand {
            self.players[p].hand[..h].copy_from_slice(&pool[at..at + h]);
            at += h;
        }
        self.players[p].deck[..low].copy_from_slice(&pool[at..at + low]);
        at += low;
        if take_ink {
            self.players[p].ink[..k].copy_from_slice(&pool[at..at + k]);
            at += k;
        }
        for &(s, i) in &under {
            self.slots[s].under[i] = pool[at];
            at += 1;
        }
    }

    /// A player's inkwell cards (for the planner's hidden-card tests).
    pub fn search_inkwell(&self, seat: u8) -> Vec<u16> {
        let p = &self.players[(seat & 1) as usize];
        p.ink[..p.ink_len as usize].to_vec()
    }

    /// The pile under the card in `slot`, as (card, facedown); empty for an empty slot (for the
    /// planner's hidden-card tests).
    pub fn search_under(&self, slot: u8) -> Vec<(u16, bool)> {
        if (slot as usize) < MAX_SLOTS && self.occupied[slot as usize] {
            self.under_entries(slot)
        } else {
            Vec::new()
        }
    }

    /// The cards `keep_looked_at` keeps for `me` (for the planner's tests): per player, how many
    /// from the top of the deck, and whether the whole deck, the hand and the inkwell. A faceup
    /// top card (`public_deck_top`), which every re-deal keeps, is not counted here.
    pub fn search_shown_to(&self, me: u8) -> ([usize; 2], [bool; 2], [bool; 2], [bool; 2]) {
        let s = self.search_shown(me & 1);
        (s.top, s.deck, s.hand, s.ink)
    }

    /// pilot2.py `_open`: the position is in the middle of resolving something (Python
    /// `pending or bag or selection or singing or challenge`). After `apply` this engine runs on
    /// until a decision is needed, so at a decision point this is `pending != None`: an effect's
    /// choice, an order for the bag, singers for Sing Together, a ready cap, a damage replacement,
    /// or the payment for a free move (`Pending::Drops`, `Pending::MoveDiscount`). The other
    /// terms can only hold between decision points; they are kept so the answer never depends on
    /// that.
    pub fn search_open(&self) -> bool {
        self.pending != Pending::None
            || self.bag_len > 0
            || self.challenge.is_some()
            || self.frame.active
            || self.limbo_n > 0
    }

    /// The position waits for the payment of a free move the active player just chose: how many
    /// ink drops to spend (`Pending::Drops`) or whether to use a move discount
    /// (`Pending::MoveDiscount`). Python lists each such payment as its own variant of the move
    /// (engine.py `payments`, static_rules.py `move_payment_options`), so the search treats the
    /// move and its payment as one step.
    pub fn search_paying(&self) -> bool {
        matches!(self.pending, Pending::Drops { .. } | Pending::MoveDiscount { .. })
    }

    /// pilot2.py `_key`, written into `out` (cleared first): the position as the duplicate check
    /// sees it. Same fields as Python:
    /// `(active, turn, phase, _open, len(floating), side(p0), side(p1))`, where a side is
    /// `(lore, hand in order, len(inkwell), ready_ink, inked, len(deck), len(discard), board)`
    /// and the board lists, in entry order, `(uid, card, ready, dry, damage, location,
    /// no_quest, no_challenge, boosted, len(under), lore, strength, willpower)`.
    ///
    /// Python's `uid` is `Perm::seq` here (both count entries into play; a slot is reused, a uid
    /// is not), and a location is named by its `seq` too, so two lines that put the same card
    /// into different free slots still meet. `turn` is `clock` (Python counts every player's
    /// turn, as `summary` does). Lore and strength are floored at 0 and willpower is not, as in
    /// engine.py `stat`. Lists carry their length, so different positions never share a key.
    ///
    /// `len(floating)` is the number of floating abilities kept (`Trail::floats`). Python keeps one
    /// whose character has left play until it expires; this engine drops it at the next event
    /// (`queue_floats`). Such an ability can never trigger, so the two keys differ only between
    /// positions that play the same.
    pub fn search_key(&self, out: &mut Vec<u16>) {
        out.clear();
        out.push(self.active as u16);
        out.push(self.clock);
        out.push(self.phase as u16);
        out.push(self.search_open() as u16);
        out.push(self.trail.floats.len() as u16);
        for seat in 0..2u8 {
            let p = &self.players[seat as usize];
            out.push(p.lore as u16);
            out.push(p.hand_len as u16);
            out.extend_from_slice(&p.hand[..p.hand_len as usize]);
            out.push(p.ink_len as u16);
            out.push(p.ready_ink() as u16);
            out.push((self.inked[seat as usize] != 0) as u16);
            out.push(p.deck_len as u16);
            out.push(p.discard_len as u16);
            let mut board = [(0u16, 0u8); MAX_SLOTS];
            let mut n = 0usize;
            for s in 0..MAX_SLOTS {
                if self.occupied[s] && self.slots[s].owner == seat {
                    board[n] = (self.slots[s].seq, s as u8);
                    n += 1;
                }
            }
            // Entry order: Python's board is a list the engine appends to as cards enter play.
            board[..n].sort_unstable();
            out.push(n as u16);
            for &(seq, s) in &board[..n] {
                let b = &self.slots[s as usize];
                out.push(seq);
                out.push(b.card);
                out.push((b.exerted == 0) as u16);
                out.push((b.drying == 0) as u16);
                out.push(b.damage as u16);
                let at = b.at;
                if at != EMPTY && (at as usize) < MAX_SLOTS && self.occupied[at as usize] {
                    out.push(1);
                    out.push(self.slots[at as usize].seq);
                } else {
                    out.push(0);
                    out.push(0);
                }
                out.push((b.cant_quest != 0) as u16);
                out.push((b.cant_challenge != 0) as u16);
                out.push((b.boosted != 0) as u16);
                out.push(b.under_len as u16);
                out.push(self.lore_of(s).max(0) as u16);
                out.push(self.strength_of(s).max(0) as u16);
                out.push(self.willpower_of(s) as u16);
            }
        }
    }

    /// pilot.py `signature`, written into `out` (cleared first): what the pilot can see and
    /// cares about when following a plan. `me`'s hand in order; every permanent (owner, slot,
    /// card, ready, damage), player 0's first; both players' lore; the active player; `me`'s
    /// inkwell size; the opponent's hand size.
    ///
    /// Python names a permanent by its `uid`; a planned move here names it by its slot, so the
    /// slot is what must not change for the plan to still mean the same thing. (`Perm::seq` is
    /// left out: a caller that rebuilds the position from a referee view renumbers it.)
    pub fn search_signature(&self, me: u8, out: &mut Vec<u16>) {
        out.clear();
        let p = &self.players[(me & 1) as usize];
        out.push(p.hand_len as u16);
        out.extend_from_slice(&p.hand[..p.hand_len as usize]);
        for seat in 0..2u8 {
            for s in 0..MAX_SLOTS {
                if self.occupied[s] && self.slots[s].owner == seat {
                    let b = &self.slots[s];
                    out.push(seat as u16);
                    out.push(s as u16);
                    out.push(b.card);
                    out.push((b.exerted == 0) as u16);
                    out.push(b.damage as u16);
                }
            }
        }
        out.push(0xffff);
        out.push(self.players[0].lore as u16);
        out.push(self.players[1].lore as u16);
        out.push(self.active as u16);
        out.push(p.ink_len as u16);
        out.push(self.players[(1 - (me & 1)) as usize].hand_len as u16);
    }

    /// pilot2.py `_win_line`'s `reach`: the lore of all of `me`'s characters that may quest this
    /// turn (ready or not; Python's `not b.no_quest`).
    pub fn search_lethal_reach(&self, me: u8) -> i32 {
        let mut reach = 0i32;
        for s in 0..MAX_SLOTS {
            let b = &self.slots[s];
            if self.occupied[s]
                && b.owner == me
                && b.cant_quest == 0
                && self.db.cards[b.card as usize].ctype == CType::Character
            {
                reach += self.lore_of(s as u8).max(0) as i32;
            }
        }
        reach
    }

    /// pilot2.py `_win_line`'s `score`: `10 * lore + (lore of my ready characters that may
    /// quest) + 0.01 * hand size`.
    pub fn search_lethal_score(&self, me: u8) -> f64 {
        let p = &self.players[(me & 1) as usize];
        let mut ready = 0i32;
        for s in 0..MAX_SLOTS {
            let b = &self.slots[s];
            if self.occupied[s]
                && b.owner == me
                && b.exerted == 0
                && b.cant_quest == 0
                && self.db.cards[b.card as usize].ctype == CType::Character
            {
                ready += self.lore_of(s as u8).max(0) as i32;
            }
        }
        10.0 * p.lore as f64 + ready as f64 + 0.01 * p.hand_len as f64
    }

    /// A player's deck, top card first (for the planner's hidden-card tests).
    pub fn search_deck(&self, seat: u8) -> Vec<u16> {
        let p = &self.players[(seat & 1) as usize];
        p.deck[..p.deck_len as usize].iter().rev().copied().collect()
    }
}
