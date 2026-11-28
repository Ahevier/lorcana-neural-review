// Look and reveal instructions, ported from the Python engine: `RevealMixin` in reveal_rules.py
// (`reveal_*`) and the `look` instruction in resolution.py. As there, cards stay in their deck
// while they are looked at, and the same choices are offered in the same stages (take, place the
// rest one card at a time, top or bottom, partition, search, name a card, …). Deck positions are
// counted from the top here, as Python counts them; this engine keeps the top card last.
//
// A stage waits with `Pending::Look`; `look_moves` lists its moves and `rv_resume` takes the answer.
// Moves: `Choose(i)` picks position i (deck, hand or inkwell, by stage), `Choose(i | PICK_EXERTED)`
// plays the card exerted, `Choose(i | PICK_BOTTOM)` puts it on the bottom, `Decline` declines or
// finishes. Top/bottom (or top/discard) and player choices are `Choose(0)` / `Choose(1)`.

const LK_TAKE: u8 = 1;
const LK_REST: u8 = 2;
const RV_TOP_CHOICE: u8 = 3;
const RV_TAKE: u8 = 4;
const RV_ORDER: u8 = 5;
const RV_PLACE: u8 = 6;
const RV_PART_INK: u8 = 7;
const RV_PART_TOP: u8 = 8;
const RV_INK_LOOK: u8 = 9;
const RV_INK_TAKE: u8 = 10;
const RV_NAME: u8 = 11;
const RV_HAND_PLAYER: u8 = 12;
const RV_SEARCH: u8 = 13;
const RV_HAND_CHOICE: u8 = 14;
const RV_PLAYER: u8 = 15;
const RV_NP_CHAR: u8 = 16;
const RV_NP_HAND: u8 = 17;
const PD_CHOICE: u8 = 18;
/// A group of a player's cards just put on their deck, ordered by that player one position at a
/// time (`Choose(deck position)`, counted from the top; `dk_order_pick`): a card's stack put on
/// the top or bottom of a deck (zone_rules.py `zone_source_move`, resolution.py `bottom_deck` /
/// `top_deck` and `order_limbo`) and a mass move to the bottom (zone_rules.py `zone_mass_order`);
/// rules 7.2.3, 7.2.3.1, RULES-CHECK B20a.
const ZS_ORDER: u8 = 19;
const ZC_PLAYER: u8 = 20;
const ZC_CARD: u8 = 21;
const CO_CHOICE: u8 = 22;
const DFD_CHOICE: u8 = 23;
const DP_CHOICE: u8 = 24;
const PR_CHOICE: u8 = 25;
const RC_CHOICE: u8 = 26;
const PC_CHOICE: u8 = 27;
const HEAL_AMT: u8 = 28;
const MD_TO: u8 = 29;
const MD_AMT: u8 = 30;
const ACT_DISCARD: u8 = 31;
const MV_CHAR: u8 = 32;
const MV_LOC: u8 = 33;
const ZSU_TARGET: u8 = 34;
const ZT_PICK: u8 = 35;
const CR_TARGET: u8 = 36;
const CR_BOTTOM: u8 = 37;
const DPAY_TARGET: u8 = 38;
const MG_OTHER: u8 = 39;
const MG_LOC: u8 = 40;
const OD_CHOICE: u8 = 41;
const DOB_CHOICE: u8 = 42;
const RF_DISCARD: u8 = 43;
const PU_ORDER: u8 = 44;
const ACT_BANISH: u8 = 45;
const UD_TARGET: u8 = 46;
const ZH_BOTTOM: u8 = 47;
const PT_REVEAL: u8 = 48;
const ZCR_CHOICE: u8 = 49;
const DG_CHOICE: u8 = 50;
const ZT_PLAYER: u8 = 51;
/// The name the cards revealed for a "Reveal 2 cards with the same name" cost share, when they
/// may share more than one (`Choose(name id)`).
const ACT_REVEAL: u8 = 52;
/// "… unless their player pays N ⬡" (`choice_unless_pay`): the payer declines (`Decline`) or pays
/// in full with `Choose(d)`, d of it in ink drops.
const UP_PAY: u8 = 78;
/// zone_rules.py `zone_permanent_pick`: the next card in play to choose (`Choose(slot)`), or the
/// end of an "up to" choice (`Decline`).
const PCH_PICK: u8 = 90;
/// linked_rules.py `linked_family`: the chosen opponent picks one more of their characters.
const FAM_PICK: u8 = 91;
/// linked_rules.py `linked_family`: they name the chosen character for the next destination.
const FAM_DEST: u8 = 92;
/// `linked_heal_spread`: the next character to give an amount of damage to remove, or finish.
const LHS_PICK: u8 = 114;
/// `move_many`: the next character to move (`Decline` finishes), then the location.
const MM_CHAR: u8 = 144;
const MM_LOC: u8 = 145;
/// `zone_under_to_ink`: the next card from under one of your characters or locations,
/// `Choose(slot * UI_STRIDE + index in its pile)`; `Decline` finishes.
const UI_PICK: u8 = 146;
const UI_STRIDE: u16 = MAX_UNDER as u16;
/// A player about to get ink drops may replace one of them (Baymax - Amped Up's SUPERCHARGE):
/// `Choose(0)` replaces, `Decline` doesn't (`lab_gain_drops`).
const DROP_REPL: u8 = 126;
/// `damage_banish_group` ("banish any number of chosen opposing characters with total ¤ 10 or
/// less"): the next character to choose (`Choose(slot)`), or finish and banish them (`Decline`);
/// `lab_budget_banish`.
const BB_CHOICE: u8 = 183;
/// `after_play: singers_move` (People Gonna Come Here: "If a character sang this song, you may
/// move them to that location for free"): whether the character that sang the song, in
/// `Frame::lk_offset`, moves to the location just played, in `Frame::lk_target`: `Choose(1)`
/// moves it, `Decline` doesn't (Python `playrule_singer_move`). `Frame::slot_pool` holds the
/// singers still to be asked.
const PR_SINGER_MOVE: u8 = 232;

/// One way to play a card from a zone: the zone (1 hand, 2 discard, 4 deck top), its index there,
/// how (cast, shift onto, sing), and how many ink drops pay toward its cost (255: no choice made
/// here, see `drop_range`). A Sing Together option (`how` `Together`) has its singers chosen next,
/// one at a time (`Pending::Singers`), and is then played with them in `singers` (a slot mask; 0
/// before they are chosen and for every other option). `cost` is 255, or 0x80 | k when the Shift
/// `how` is paid with the card's own alternate Shift cost, its `play_rule` static k (Maleficent &
/// Diablo - Evil Incarnate's FOOLS!; as `Move::PlayRule`'s `cost`), whose cards are chosen next
/// (`pr_execute`, `Pending::ShiftCost`). A cast for free through the card's own "for free" rule
/// has `cost` 0x80 | k for a plain one (static k: Pudge - Controls the Weather's GOOD FRIEND) and
/// the discard index of the card that pays one with a cost card (Hand-in-the-Box - Sid's Toy's
/// SPRING-LOADED), as `Move::PlayRule`'s `cost` from another zone (`pr_options`).
#[derive(Clone, Copy, Debug)]
struct PlayOpt {
    zone: u8,
    index: u8,
    how: How,
    drops: u8,
    singers: u64,
    cost: u8,
}

/// `look` with `rest: choose_top` turns into "the rest on the bottom" after the top card is chosen.
const LKF_REST_BOTTOM: u8 = 1;
/// `reveal_inkwell`: the player looked / did either thing (then the whole inkwell is exerted).
const LKF_DID: u8 = 2;

const PICK_EXERTED: u16 = 1 << 8;
const PICK_BOTTOM: u16 = 1 << 9;

impl Game {
    fn rv_spec(&self, ext: u16) -> Option<RevealSpec> {
        if ext == 0 {
            return None;
        }
        self.db.lab.reveals.get(ext as usize).copied()
    }

    /// The reveal being resolved: the frame waits on the operation at `ip`.
    fn rv_current(&self) -> Option<(LabOp, RevealSpec)> {
        let op = *self.db.lab.ops.get(self.frame.ip as usize)?;
        Some((op, self.rv_spec(op.ext)?))
    }

    fn dk_len(&self, p: u8) -> usize {
        self.players[p as usize].deck_len as usize
    }

    fn dk_at(&self, p: u8, i: usize) -> u16 {
        let pl = &self.players[p as usize];
        pl.deck[pl.deck_len as usize - 1 - i]
    }

    /// Take the card `i` cards below the top of `p`'s deck: the card, and who knows which card it
    /// is (`out`: how it is seen as it leaves; knowledge.rs).
    fn dk_take(&mut self, p: u8, i: usize, out: Out) -> (u16, Kn) {
        let n = self.players[p as usize].deck_len as usize;
        let at = n - 1 - i;
        let kn = self.know_deck_out(p, at, out);
        let pl = &mut self.players[p as usize];
        let card = pl.deck[at];
        for j in at..n - 1 {
            pl.deck[j] = pl.deck[j + 1];
        }
        pl.deck_len -= 1;
        (card, kn)
    }

    /// Insert so the card is the i-th from the top; the viewers in `kn` know it is there.
    fn dk_insert(&mut self, p: u8, i: usize, card: u16, kn: Kn) {
        let n = self.players[p as usize].deck_len as usize;
        // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
        if n >= MAX_ZONE {
            return;
        }
        let at = n - i.min(n);
        self.know_deck_in(p, at, card, kn);
        let pl = &mut self.players[p as usize];
        for j in (at..n).rev() {
            pl.deck[j + 1] = pl.deck[j];
        }
        pl.deck[at] = card;
        pl.deck_len += 1;
    }

    fn shuffle_deck(&mut self, p: u8) {
        let n = self.players[p as usize].deck_len as usize;
        let mut deck = self.players[p as usize].deck;
        self.rng.shuffle(&mut deck[..n]);
        self.players[p as usize].deck = deck;
        // Lockstep harness: follow the outcome of the Python engine's shuffle for the card it then
        // revealed and used (any order is a possible shuffle).
        if let Some(hint) = self.shuffle_hint.as_mut() {
            let want = &mut hint[p as usize];
            let deck = &self.players[p as usize].deck[..n];
            if let Some((k, at)) = want.iter().enumerate().find_map(|(k, w)| deck.iter().position(|c| c == w).map(|at| (k, at))) {
                want.remove(k);
                let pl = &mut self.players[p as usize];
                let card = pl.deck[at];
                for j in at..n - 1 {
                    pl.deck[j] = pl.deck[j + 1];
                }
                pl.deck[n - 1] = card; // the top of the deck is the last element
            }
        }
        // Nobody knows any position in a shuffled deck, only that its cards are in it.
        self.know_shuffle(p);
    }

    /// Python `card_matches` (resolution.py); `not_type` also, as `_reveal_matches` does.
    fn card_matches(&self, m: u16, card: u16, not_type: bool) -> bool {
        if m == 0 {
            return true;
        }
        let Some(cm) = self.db.lab.cmatch.get(m as usize) else {
            return true;
        };
        let Some(def) = self.db.cards.get(card as usize) else {
            return false;
        };
        if not_type && cm.not_type == Some(def.ctype) {
            return false;
        }
        if !cm.any_of.is_empty() && !cm.any_of.iter().any(|a| self.card_matches(*a, card, false)) {
            return false;
        }
        if cm.ctype.is_some_and(|t| t != def.ctype) {
            return false;
        }
        if cm.class_id.is_some_and(|c| !def.has_class(c)) {
            return false;
        }
        if let Some(k) = cm.kw {
            let mask = self.lab_ix(card).map(|l| self.db.lab.cards[l].kw_mask).unwrap_or(0);
            if k == 0 || mask & k == 0 {
                return false;
            }
        }
        if cm.color.is_some_and(|c| c == 0 || def.inks & c == 0) {
            return false;
        }
        if cm.exact_cost.is_some_and(|n| def.cost != n)
            || cm.min_cost.is_some_and(|n| def.cost < n)
            || cm.max_cost.is_some_and(|n| def.cost > n)
        {
            return false;
        }
        if !cm.names.is_empty() && !cm.names.iter().any(|n| self.printed_names(card).contains(n)) {
            return false;
        }
        true
    }

    /// Our catalog's printed names of a card (Python `printed_names`).
    fn printed_names(&self, card: u16) -> &[u16] {
        match self.lab_ix(card) {
            Some(l) => {
                let lc = self.db.lab.cards[l];
                &self.db.lab.card_names[lc.names_at as usize..lc.names_at as usize + lc.n_names as usize]
            }
            None => &[],
        }
    }

    /// Whether `name` is one of a card's names, as an effect that looks for a card with a
    /// specified name sees them (rules 5.2.6 to 5.2.6.3): the name line, never the version, and for
    /// a character with an ampersand (or Chip 'n' Dale - Recovery Rangers, treated as having one)
    /// each singular name too. Our catalog's printed names, and for a card the catalog doesn't run
    /// its printed data's names (for every catalog card those are among the printed names).
    fn has_card_name(&self, card: u16, name: u16) -> bool {
        name != 0
            && (self.printed_names(card).contains(&name)
                || self.db.cards.get(card as usize).is_some_and(|c| c.has_name(name)))
    }

    /// Every name of a card (`has_card_name`), each once, in name order.
    fn card_name_ids(&self, card: u16) -> Vec<u16> {
        let mut out: Vec<u16> = self.printed_names(card).to_vec();
        if let Some(c) = self.db.cards.get(card as usize) {
            out.push(c.name);
            out.extend_from_slice(&c.name_ids[..c.name_len as usize]);
        }
        out.retain(|n| *n != 0);
        out.sort_unstable();
        out.dedup();
        out
    }

    /// Two cards have the same name when a name of one is a name of the other (5.2.6.1, 5.2.6.2:
    /// Flotsam & Jetsam is a character named Flotsam, one named Jetsam and one named Flotsam &
    /// Jetsam).
    fn share_a_name(&self, a: u16, b: u16) -> bool {
        self.card_name_ids(a).into_iter().any(|n| self.has_card_name(b, n))
    }

    /// The names offered for "Name a card" (Bruno Madrigal - Undetected Uncle). The player names a
    /// card name, never a version (5.2.6), and any name may be named; naming matters only through
    /// whether the revealed top card has that name (5.2.6.1). So the names of the player's own
    /// cards in every zone (their decklist, which they know) stand for every name that can match,
    /// and one name none of their cards has stands for all the others, so naming a card that isn't
    /// there is always possible. In name-id order: the list says nothing about the order or the
    /// contents of the deck, a private zone (7.2.2). Boost cards are in `under` with the rest of a
    /// permanent's pile.
    fn nameable_names(&self, player: u8) -> Vec<u16> {
        let p = &self.players[player as usize];
        let mut cards: Vec<u16> = Vec::new();
        cards.extend_from_slice(&p.deck[..p.deck_len as usize]);
        cards.extend_from_slice(&p.hand[..p.hand_len as usize]);
        cards.extend_from_slice(&p.discard[..p.discard_len as usize]);
        cards.extend_from_slice(&p.ink[..p.ink_len as usize]);
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && self.slots[s].owner == player {
                let perm = &self.slots[s];
                cards.push(perm.card);
                cards.extend_from_slice(&perm.under[..perm.under_len as usize]);
            }
        }
        cards.sort_unstable();
        cards.dedup();
        let mut names: Vec<u16> = Vec::new();
        for c in cards {
            names.extend(self.card_name_ids(c));
        }
        names.sort_unstable();
        names.dedup();
        if let Some(other) = self.db.names.iter().map(|(_, id)| id).find(|n| names.binary_search(n).is_err()) {
            let at = names.binary_search(&other).unwrap_or_else(|i| i);
            names.insert(at, other);
        }
        names
    }

    /// costs.py `extra_cost_choices` for `reveal_name_pair`: the printed names that two cards in
    /// the player's hand share, each once.
    fn reveal_pair_names(&self, player: u8) -> Vec<u16> {
        let p = &self.players[player as usize];
        let hand = &p.hand[..p.hand_len as usize];
        let mut out: Vec<u16> = Vec::new();
        for (i, a) in hand.iter().enumerate() {
            for b in &hand[i + 1..] {
                let theirs = self.printed_names(*b);
                out.extend(self.printed_names(*a).iter().filter(|n| theirs.contains(n)));
            }
        }
        out.sort_unstable();
        out.dedup();
        out
    }

    fn rv_count(&self, spec: &RevealSpec) -> i16 {
        // reveal_rules.py `_reveal_start_player`: `count_if_drop` when the action was played with
        // an ink drop (its context `played_with_drop`).
        if spec.count_drop > 0 && self.frame.action_drop {
            return spec.count_drop;
        }
        if spec.count_qty != 0 {
            self.lab_qty(spec.count_qty, self.frame.controller, self.frame.source)
        } else {
            spec.count
        }
    }

    fn rv_wait(&mut self, stage: u8) -> Flow {
        self.frame.lk_stage = stage;
        self.clear_choice();
        self.pending = Pending::Look;
        self.choosing = true;
        Flow::Wait
    }

    fn rv_done(&mut self) -> Flow {
        self.frame.lk_stage = 0;
        Flow::Cont
    }

    /// `otherwise_operations` (reveal_top), run before the rest of the program.
    fn rv_otherwise(&mut self, op: LabOp) -> Flow {
        self.frame.lk_stage = 0;
        if op.else_n > 0 {
            return self.enter_ops(op.else_at, op.else_n, self.frame.ip.saturating_add(1));
        }
        Flow::Cont
    }

    fn rv_to_ink(&mut self, p: u8, card: u16, exerted: bool, kn: Kn) {
        self.push_ink(p, card, exerted, kn);
        self.note(EV_INKWELL, p, EMPTY);
    }

    /// Python `rule_can_play`: the card's own `play_unless` rule. Play restrictions from effects
    /// aren't modelled here yet.
    fn rv_can_play(&self, player: u8, card: u16) -> bool {
        self.lab_can_play(player, card)
    }

    /// Python `entry_choice_options`.
    fn rv_entry_options(&self, card: u16, forced_exerted: bool) -> &'static [bool] {
        if forced_exerted {
            return &[true];
        }
        if self.db.cards[card as usize].may_enter_exerted {
            &[false, true]
        } else {
            &[false]
        }
    }

    /// Play a revealed card for free (Python `prepare_free_play` + `enter_played`).
    fn rv_play(&mut self, player: u8, card: u16, exerted: bool) {
        self.consume_reductions(player, card, false);
        if self.db.cards[card as usize].ctype == CType::Action {
            // Rule 1.5.5.3: a card played "for free" is played without paying its cost (6.1.7:
            // the player ignores all costs), so its "played" event says 0 ⬡ paid, which "Whenever
            // you pay 2 ⬡ or less to play a card" counts (decision 8), as for a permanent below.
            // No ink drop was removed for it either: `begin_action`'s "played with a drop" stays
            // false, as it was while `paid` read 255 (Python `enter_played`: paid 0, no drops).
            let drops = std::mem::replace(&mut self.trail.drops_spent, 0);
            self.trail.paid = 0;
            self.begin_action(player, card, 0, false);
            self.trail.paid = 255;
            self.trail.drops_spent = drops;
            return;
        }
        let slot = self.free_slot();
        // The same for a character, item or location: played for free, it is played "without
        // paying its cost" (1.5.5.3; 4.3.2.2 skips the payment of 4.3.2.4), so no ink drop was
        // removed to play it, whatever drops the last payment removed (`drops_spent`). Drops that
        // paid the ⬡ of the ability playing it (Closet Door Portal's WHO'S THERE?) were removed
        // to activate that ability (4.4.3.4), and "Each payment applies to only one cost at a time"
        // (1.5.3): `place` must not mark the card played with a drop (Wasabi - Future Thinker's
        // SAFETY FIRST: "if you removed an ink drop to play him"). Python `enter_played`: no drops.
        let drops = std::mem::replace(&mut self.trail.drops_spent, 0);
        self.trail.paid = 0;
        self.enter_fresh(player, card, exerted);
        self.trail.paid = 255;
        self.trail.drops_spent = drops;
        if exerted {
            if let Some(s) = slot {
                if self.occupied[s] && self.slots[s].card == card {
                    self.slots[s].exerted = 1;
                }
            }
        }
    }

    fn lab_reveal(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            self.frame.success = 0;
            return Flow::Cont;
        };
        if self.frame.lk_stage == 0 {
            return self.rv_start(op, &spec);
        }
        if !self.frame.choice_ready {
            self.pending = Pending::Look;
            self.choosing = true;
            return Flow::Wait;
        }
        self.rv_resume(op, &spec)
    }

    fn rv_start(&mut self, op: LabOp, spec: &RevealSpec) -> Flow {
        let owner = self.frame.controller;
        self.frame.lk_player = owner;
        self.frame.lk_who = owner;
        self.frame.lk_offset = 0;
        self.frame.lk_flags = 0;
        match op.kind {
            OpKind::Look => {
                // Fewer cards to look at than the text names is doing as much as possible (rule 1.2.3,
                // the Reflection example); looking at none didn't happen (`success` 0, 6.1.1).
                let count = (self.rv_count(spec).max(0) as usize).min(self.dk_len(owner));
                if count == 0 {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_count = count as u8;
                self.frame.lk_take = spec.take;
                // 7.1.3: the controller looks at these cards and nobody else does; what the other
                // player knew there must not follow a card through the choices (knowledge.rs).
                let to = KNOW_DECK | if spec.take > 0 { KNOW_HAND } else { 0 };
                self.know_look(owner, 0, count, Kn::only(owner), to);
                self.rv_wait(LK_TAKE)
            }
            OpKind::RevealBoth => self.rv_both_start(op, spec),
            OpKind::RevealTop | OpKind::RevealMany | OpKind::RevealLook => {
                if spec.side == 2 {
                    return self.rv_wait(RV_PLAYER);
                }
                self.rv_start_player(op, spec, owner)
            }
            OpKind::RevealHand => {
                if spec.side == 2 {
                    return self.rv_wait(RV_HAND_PLAYER);
                }
                let player = if spec.side == 1 { 1 - owner } else { owner };
                self.rv_hand_start(spec, player)
            }
            OpKind::RevealSearch => {
                // The searcher looks at their whole deck (7.1.3); the found card isn't revealed by
                // any catalog mark, so it counts as unrevealed (knowing less).
                self.know_look_all(owner, Kn::only(owner), KNOW_HAND);
                self.rv_wait(RV_SEARCH)
            }
            OpKind::RevealName => self.rv_wait(RV_NAME),
            OpKind::RevealPartition => {
                let count = (spec.count.max(0) as usize).min(self.dk_len(owner));
                if count == 0 {
                    return Flow::Cont;
                }
                self.frame.lk_count = count as u8;
                // Looked at by the controller only (Everything Else Is Obsolete).
                self.know_look(owner, 0, count, Kn::only(owner), KNOW_DECK | KNOW_INK);
                self.rv_wait(RV_PART_INK)
            }
            OpKind::RevealInkwell => {
                if spec.optional_look {
                    return self.rv_wait(RV_INK_LOOK);
                }
                self.frame.lk_flags = LKF_DID;
                // The player looks at the cards in their inkwell.
                self.know_zone_exact(owner, owner, KNOW_INK);
                self.rv_wait(RV_INK_TAKE)
            }
            OpKind::RevealNamePair => {
                if self.lab_choice_targets(spec.sel, owner, self.frame.source).is_empty() {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.rv_wait(RV_NP_CHAR)
            }
            _ => Flow::Cont,
        }
    }

    /// Python `_reveal_start_player`, for reveal_top / reveal_many / reveal_look.
    fn rv_start_player(&mut self, op: LabOp, spec: &RevealSpec, player: u8) -> Flow {
        if spec.shuffle_before {
            self.shuffle_deck(player);
        }
        // Fewer cards than the text names: as much as possible (rule 1.2.3); none: `success` 0.
        let count = (self.rv_count(spec).max(0) as usize).min(self.dk_len(player));
        self.frame.lk_player = player;
        self.frame.lk_who = self.frame.controller;
        self.frame.lk_offset = 0;
        if count == 0 {
            self.frame.success = 0;
            return self.rv_otherwise(op);
        }
        self.frame.lk_count = count as u8;
        match op.kind {
            OpKind::RevealTop => self.rv_top(op, spec, player),
            OpKind::RevealMany => {
                // Revealed (6.1.14.1): both players see every one of them.
                self.know_look(player, 0, count, Kn::BOTH, 0);
                let selected: Vec<usize> =
                    (0..count).filter(|i| self.card_matches(spec.filter, self.dk_at(player, *i), false)).collect();
                let mut taken = Vec::with_capacity(selected.len());
                for i in selected.iter().rev() {
                    taken.push(self.dk_take(player, *i, Out::PUBLIC));
                }
                for (c, kn) in taken.iter().rev() {
                    self.push_hand(player, *c, *kn);
                }
                let left = count - selected.len();
                if left == 0 {
                    self.frame.success = (!selected.is_empty()) as u8;
                    return self.rv_done();
                }
                self.frame.lk_count = left as u8;
                self.rv_wait(RV_ORDER)
            }
            _ => {
                // reveal_look: the controller looks at the cards (7.1.3); a taken card is revealed
                // only when the catalog says so (`reveal_take`), or when it is played.
                let to = KNOW_DECK
                    | match spec.dest {
                        1 => KNOW_HAND,
                        _ => 0,
                    }
                    | if spec.rest == 4 { KNOW_INK } else { 0 };
                self.know_look(player, 0, count, Kn::only(self.frame.controller), to);
                if spec.dest == 0 {
                    return self.rv_wait(RV_PLACE);
                }
                self.frame.lk_take = spec.take;
                self.frame.lk_quota = spec.quota_count;
                self.rv_wait(RV_TAKE)
            }
        }
    }

    /// `reveal_top` for one player: a miss goes on (or stays on) the deck; a hit may be taken.
    fn rv_top(&mut self, op: LabOp, spec: &RevealSpec, player: u8) -> Flow {
        self.frame.lk_player = player;
        self.frame.lk_count = 1;
        if self.dk_len(player) == 0 {
            self.frame.success = 0;
            return self.rv_otherwise(op);
        }
        // Revealed to both players (6.1.14.1); a `private` one (Monterey Jack's or Simba's declined
        // "may reveal") is looked at by its player only.
        let see = if spec.private { Kn::only(player) } else { Kn::BOTH };
        self.know_look(player, 0, 1, see, KNOW_DECK | if spec.dest == 1 { KNOW_HAND } else { 0 });
        let card = self.dk_at(player, 0);
        if !self.card_matches(spec.filter, card, false) {
            if spec.on_miss_bottom {
                let (c, kn) = self.dk_take(player, 0, Out::unseen(KNOW_DECK));
                self.put_bottom(player, c, kn);
            }
            self.frame.success = 0;
            // "If it's X, put it into your hand. Otherwise, put it on the bottom": the "otherwise"
            // alternative was performed, a full resolution (rule 6.1.1; Pongo - Determined Father).
            if spec.on_miss_bottom || op.else_n > 0 {
                self.frame.lim_alt = true;
            }
            return self.rv_otherwise(op);
        }
        if !spec.optional_take && spec.dest == 1 {
            let (c, kn) = self.dk_take(player, 0, Out::unseen(KNOW_HAND));
            self.push_hand(player, c, kn);
            self.frame.success = 1;
            return self.rv_done();
        }
        if spec.dest == 2 && !spec.optional_take && !self.rv_can_play(player, card) {
            self.frame.success = 0;
            return self.rv_done();
        }
        self.frame.lk_who = player;
        self.rv_wait(RV_TOP_CHOICE)
    }

    fn rv_both_start(&mut self, op: LabOp, spec: &RevealSpec) -> Flow {
        let owner = self.frame.controller;
        let players = [self.active, 1 - self.active];
        if spec.shuffle {
            for p in players {
                self.shuffle_deck(p);
            }
        }
        // Each player reveals their top card (6.1.14.1): both players see both.
        for p in players {
            self.know_look(p, 0, 1, Kn::BOTH, 0);
        }
        let cards: Vec<(u8, u16)> =
            players.iter().filter(|p| self.dk_len(**p) > 0).map(|p| (*p, self.dk_at(*p, 0))).collect();
        if spec.draw_colors {
            let colors = cards.iter().fold(0u8, |acc, (_, c)| acc | self.db.cards[*c as usize].inks);
            let n = colors.count_ones() as u8;
            self.draw_n(owner, n);
            self.frame.success = (n > 0) as u8;
            return Flow::Cont;
        }
        if spec.highest_cost {
            let max = cards.iter().map(|(_, c)| self.db.cards[*c as usize].cost).max();
            for (p, c) in &cards {
                let (top, kn) = self.dk_take(*p, 0, Out::PUBLIC);
                if Some(self.db.cards[*c as usize].cost) == max {
                    self.push_hand(*p, top, kn);
                } else {
                    self.put_bottom(*p, top, kn);
                }
            }
            self.frame.success = (!cards.is_empty()) as u8;
            return Flow::Cont;
        }
        // Otherwise each player who revealed a card, in turn order, resolves `reveal_top` for it.
        self.frame.lk_target = cards.iter().fold(0u8, |acc, (p, _)| acc | (1 << p));
        self.frame.lk_step = 0;
        self.rv_both_next(op, spec)
    }

    fn rv_both_next(&mut self, op: LabOp, spec: &RevealSpec) -> Flow {
        loop {
            let step = self.frame.lk_step;
            if step >= 2 {
                self.frame.lk_step = 0;
                self.frame.lk_target = EMPTY;
                return self.rv_done();
            }
            self.frame.lk_step = step + 1;
            let player = if step == 0 { self.active } else { 1 - self.active };
            if self.frame.lk_target & (1 << player) == 0 {
                continue;
            }
            if let Flow::Wait = self.rv_top(op, spec, player) {
                return Flow::Wait;
            }
        }
    }

    /// Python `start_reveal` for `reveal_hand`, once the player is known.
    fn rv_hand_start(&mut self, spec: &RevealSpec, player: u8) -> Flow {
        let owner = self.frame.controller;
        self.frame.lk_player = player;
        let hand: Vec<u16> = {
            let p = &self.players[player as usize];
            p.hand[..p.hand_len as usize].to_vec()
        };
        let indices: Vec<usize> = (0..hand.len()).filter(|i| self.card_matches(spec.filter, hand[*i], true)).collect();
        // The hand is revealed to everyone (6.1.14.1; Copper - Hound Pup), or with `private` looked
        // at by the controller only ("look at chosen opponent's hand": Dolores Madrigal, Madam Mim).
        for v in 0..2u8 {
            if v != player && (!spec.private || v == owner) {
                self.know_zone_exact(v, player, KNOW_HAND);
            }
        }
        if spec.discard_all {
            // The whole batch leaves the hand before any discard trigger looks at it.
            let mut cards = Vec::with_capacity(indices.len());
            let mut trips = Vec::with_capacity(indices.len());
            for i in indices.iter().rev() {
                // Into the discard: public.
                if let Some((c, hser)) = self.take_hand_ser(player, *i as u8, Out::PUBLIC) {
                    cards.push(c);
                    trips.push(hser);
                }
            }
            cards.reverse();
            trips.reverse();
            let mut sers: Vec<u16> = Vec::with_capacity(cards.len());
            for (c, hser) in cards.iter().zip(&trips) {
                let ser = self.push_discard_ser(player, *c);
                self.link_trip(ser, *hser);
                sers.push(ser);
            }
            for (c, ser) in cards.iter().zip(&sers) {
                self.note_discarded(player, *c, *ser);
            }
            self.frame.success = 1;
            return self.rv_done();
        }
        if (spec.discard && indices.is_empty()) || (!spec.discard && !spec.private) {
            return self.rv_done();
        }
        self.frame.lk_who = if spec.chooser_recipient { player } else { owner };
        self.rv_wait(RV_HAND_CHOICE)
    }

    fn rv_resume(&mut self, op: LabOp, spec: &RevealSpec) -> Flow {
        let declined = self.frame.declined;
        let pick = self.frame.choice;
        let index = (pick & 0xff) as usize;
        let player = self.frame.lk_player;
        let owner = self.frame.controller;
        match self.frame.lk_stage {
            LK_TAKE => {
                if !declined {
                    // The taken card is revealed when the text says so (`look` `reveal`); otherwise
                    // only the controller, who looked, knows which card it is.
                    let out = if spec.reveal { Out::PUBLIC } else { Out::unseen(KNOW_HAND) };
                    let (c, kn) = self.dk_take(player, index, out);
                    self.push_hand(player, c, kn);
                    self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                    self.frame.lk_take = self.frame.lk_take.saturating_sub(1);
                    let next = if self.frame.lk_take == 0 { LK_REST } else { LK_TAKE };
                    return self.rv_wait(next);
                }
                if self.frame.lk_count > 0 {
                    return self.rv_wait(LK_REST);
                }
                self.rv_done()
            }
            LK_REST => {
                let rest = if self.frame.lk_flags & LKF_REST_BOTTOM != 0 { 0 } else { spec.rest };
                match rest {
                    2 => {
                        if pick == 1 && self.frame.lk_count > 0 {
                            let (c, kn) = self.dk_take(player, 0, Out::unseen(KNOW_DECK));
                            self.put_bottom(player, c, kn);
                        }
                        self.rv_done()
                    }
                    3 => {
                        let (c, kn) = self.dk_take(player, index, Out::unseen(KNOW_DECK));
                        self.dk_insert(player, 0, c, kn);
                        self.frame.lk_flags |= LKF_REST_BOTTOM;
                        self.frame.lk_offset = 1;
                        self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                        if self.frame.lk_count > 0 {
                            return self.rv_wait(LK_REST);
                        }
                        self.rv_done()
                    }
                    _ => {
                        if declined {
                            return self.rv_done();
                        }
                        let (c, kn) = self.dk_take(player, index, Out::unseen(KNOW_DECK));
                        if rest == 1 {
                            self.dk_insert(player, self.frame.lk_offset as usize, c, kn);
                            self.frame.lk_offset += 1;
                        } else {
                            self.put_bottom(player, c, kn);
                        }
                        self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                        if self.frame.lk_count > 0 {
                            return self.rv_wait(LK_REST);
                        }
                        self.rv_done()
                    }
                }
            }
            RV_TOP_CHOICE => {
                if declined {
                    // A declined card of the named kind goes where "Otherwise" says (decision 6, from
                    // the official Prophetic Vision ruling, rule 1.1.4): the program's `on_decline`,
                    // which is its "Otherwise" destination.
                    if spec.on_decline_bottom {
                        let (c, kn) = self.dk_take(player, 0, Out::unseen(KNOW_DECK));
                        self.put_bottom(player, c, kn);
                    }
                    self.frame.success = 0;
                    if op.kind == OpKind::RevealBoth {
                        return self.rv_both_next(op, spec);
                    }
                    return self.rv_otherwise(op);
                }
                // Played: public. Into the hand: known to whoever saw the reveal.
                let out = if spec.dest == 2 { Out::PUBLIC } else { Out::unseen(KNOW_HAND) };
                let (c, kn) = self.dk_take(player, 0, out);
                if spec.dest == 2 {
                    self.rv_play(player, c, pick & PICK_EXERTED != 0 || spec.exerted);
                } else {
                    self.push_hand(player, c, kn);
                    if spec.reward_lore > 0 {
                        self.gain_lore(player, spec.reward_lore as i16);
                    }
                }
                self.frame.success = 1;
                self.rv_after_top(op, spec)
            }
            RV_TAKE => {
                if declined {
                    // A declined card of the named kind is left like any other card not taken: it
                    // takes "Otherwise", the look's rest (decision 6; Charles Muntz - Obsessive
                    // Explorer: on either the top or the bottom of the deck, his player choosing,
                    // rule 1.4.3, at RV_PLACE).
                    // Nothing taken (a declined "may", or no card that qualifies): not fully resolved
                    // (rules 6.1.1, 6.1.4). Taking fewer than the text names is as much as possible
                    // (1.2.3), a normal resolution.
                    if self.frame.lk_take >= spec.take {
                        self.frame.lim_unres = true;
                    }
                } else {
                    // A card played is public; one put into the hand is revealed when the catalog
                    // says so (`reveal_take`: "You may reveal … and put it into your hand"), and
                    // otherwise known only to the controller, who looked.
                    let out = match spec.dest {
                        2 => Out::PUBLIC,
                        3 | 4 => Out::unseen(KNOW_DECK),
                        _ if spec.reveal_take => Out::PUBLIC,
                        _ => Out::unseen(KNOW_HAND),
                    };
                    let (c, kn) = self.dk_take(player, index, out);
                    self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                    self.frame.lk_take = self.frame.lk_take.saturating_sub(1);
                    for j in 0..spec.n_quotas as usize {
                        if self.frame.lk_quota[j] > 0 && self.card_matches(spec.quota_filter[j], c, false) {
                            self.frame.lk_quota[j] -= 1;
                            break;
                        }
                    }
                    match spec.dest {
                        2 => self.rv_play(player, c, pick & PICK_EXERTED != 0 || spec.exerted),
                        3 => {
                            self.dk_insert(player, 0, c, kn);
                            self.frame.lk_offset = 1;
                        }
                        4 => {
                            if pick & PICK_BOTTOM != 0 {
                                self.put_bottom(player, c, kn);
                            } else {
                                self.dk_insert(player, 0, c, kn);
                                self.frame.lk_offset = 1;
                            }
                        }
                        _ => {
                            self.push_hand(player, c, kn);
                            if spec.reward_lore > 0 {
                                self.gain_lore(player, spec.reward_lore as i16);
                            }
                        }
                    }
                    self.frame.success = 1;
                    if self.frame.lk_count > 0 && self.frame.lk_take > 0 {
                        return self.rv_wait(RV_TAKE);
                    }
                }
                self.rv_rest(spec)
            }
            RV_ORDER => {
                // reveal_many's rest was revealed and both players follow its order (7.2.3); a
                // look's rest only the controller saw (`know_look` at the start).
                let out = match spec.rest {
                    4 => Out::unseen(KNOW_INK),
                    5 => Out::PUBLIC,
                    _ => Out::unseen(KNOW_DECK),
                };
                let (c, kn) = self.dk_take(player, index, out);
                match spec.rest {
                    4 => self.rv_to_ink(player, c, true, kn),
                    // reveal_rules.py `reveal_order`: `_to_discard(..., [cid], 'deck')`, a batch of one.
                    5 => self.discard_batch(player, &[c], ORIGIN_DECK),
                    _ => self.put_bottom(player, c, kn),
                }
                self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                if self.frame.lk_count > 0 {
                    return self.rv_wait(RV_ORDER);
                }
                self.rv_done()
            }
            RV_PLACE => {
                // "Look at the top card of your deck. You may put it on either the top or the
                // bottom" (Chief Tui - Weaving a Tale): putting it back on top changes nothing, the
                // same as declining the "may" (6.1.4), so that effect resolved with no effect and
                // the ability isn't fully resolved (6.1.1). Python `resume_reveal`, `reveal_place`.
                if pick == 0 && spec.dest == 0 {
                    self.frame.lim_unres = true;
                }
                if pick == 1 && self.dk_len(player) > 0 {
                    // Into the discard it is public; to the bottom, known to whoever looked.
                    let out = if spec.rest == 6 { Out::PUBLIC } else { Out::unseen(KNOW_DECK) };
                    let (c, kn) = self.dk_take(player, 0, out);
                    if spec.rest == 6 {
                        // reveal_rules.py `reveal_place`: `_to_discard(..., [cid], 'deck')`.
                        self.discard_batch(player, &[c], ORIGIN_DECK);
                    } else {
                        self.put_bottom(player, c, kn);
                    }
                }
                self.rv_done()
            }
            RV_PART_INK => {
                let (c, kn) = self.dk_take(player, index, Out::unseen(KNOW_INK));
                self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                self.rv_to_ink(player, c, true, kn);
                if self.frame.lk_count > 0 {
                    return self.rv_wait(RV_PART_TOP);
                }
                self.rv_done()
            }
            RV_PART_TOP => {
                let (c, kn) = self.dk_take(player, index, Out::unseen(KNOW_DECK));
                self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
                self.dk_insert(player, 0, c, kn);
                if self.frame.lk_count > 0 && self.dk_len(player) > 1 {
                    let (d, kd) = self.dk_take(player, 1, Out::unseen(KNOW_DECK));
                    self.put_bottom(player, d, kd);
                }
                self.rv_done()
            }
            RV_INK_LOOK => {
                if pick == 1 {
                    self.frame.lk_flags |= LKF_DID;
                    // Minnie Mouse - Urban Visionary: "you may look at the cards in your inkwell".
                    self.know_zone_exact(player, player, KNOW_INK);
                }
                self.rv_wait(RV_INK_TAKE)
            }
            RV_INK_TAKE => {
                if !declined {
                    // Its owner sees the card as it reaches their hand; the other player doesn't
                    // see which card left the inkwell.
                    if let Some(card) = self.take_ink(player, index, Out::seen_by(Kn::only(player), KNOW_HAND)) {
                        self.push_hand(player, card, Kn::only(player));
                        self.frame.lk_flags |= LKF_DID;
                    }
                }
                if self.frame.lk_flags & LKF_DID != 0 {
                    let p = &mut self.players[player as usize];
                    p.ink_exerted = p.ink_len;
                }
                self.rv_done()
            }
            RV_NAME => {
                // `pick` is the name named. The top card is "the named card" when one of its names
                // is exactly that name (5.2.6: the name line only, not the version; 5.2.6.1 and
                // 5.2.6.2 Example B: naming Flotsam matches Flotsam & Jetsam, naming Flotsam &
                // Jetsam doesn't match Flotsam).
                self.frame.success = 0;
                if self.dk_len(owner) > 0 {
                    // Revealed (6.1.14.1), whether it goes to the hand or stays on top.
                    self.know_look(owner, 0, 1, Kn::BOTH, 0);
                    let top = self.dk_at(owner, 0);
                    if self.has_card_name(top, pick) {
                        let (c, kn) = self.dk_take(owner, 0, Out::PUBLIC);
                        self.push_hand(owner, c, kn);
                        self.gain_lore(owner, spec.lore as i16);
                        self.frame.success = 1;
                    }
                }
                self.rv_done()
            }
            RV_HAND_PLAYER => self.rv_hand_start(spec, (pick & 1) as u8),
            RV_PLAYER => self.rv_start_player(op, spec, (pick & 1) as u8),
            RV_SEARCH => {
                if !declined {
                    let (c, kn) = self.dk_take(owner, index, Out::unseen(KNOW_HAND));
                    self.push_hand(owner, c, kn);
                    if spec.search_shuffle == 1 {
                        self.shuffle_deck(owner);
                    }
                    self.frame.success = 1;
                } else {
                    self.frame.success = 0;
                }
                if spec.search_shuffle == 2 {
                    self.shuffle_deck(owner);
                }
                self.rv_done()
            }
            RV_HAND_CHOICE => {
                if !declined {
                    if let Some((c, dser)) = self.discard_from_hand(player, index as u8) {
                        self.note_discarded(player, c, dser);
                    }
                }
                self.rv_done()
            }
            RV_NP_CHAR => {
                let slot = pick as u8;
                self.note_pick(op, spec.sel, owner, slot);
                self.frame.lk_target = slot;
                self.rv_wait(RV_NP_HAND)
            }
            RV_NP_HAND => {
                self.frame.success = 0;
                if !declined {
                    let card = self.players[owner as usize].hand[index];
                    // Rapunzel - Outgoing Artist: "reveal a character card in your hand".
                    self.know_learn_at(1 - owner, owner, KNOW_HAND, index);
                    let target = self.frame.lk_target;
                    if target != EMPTY && self.occupied[target as usize] {
                        let theirs = self.printed_names(self.slots[target as usize].card).to_vec();
                        if self.printed_names(card).iter().any(|n| theirs.contains(n)) {
                            self.draw_n(owner, 1);
                            self.frame.success = 1;
                        }
                    }
                }
                self.frame.lk_target = EMPTY;
                self.rv_done()
            }
            _ => self.rv_done(),
        }
    }

    /// After a reveal_top choice: the next player of a both-player reveal, or the rest of the
    /// program (Python `_reveal_finish`).
    fn rv_after_top(&mut self, op: LabOp, spec: &RevealSpec) -> Flow {
        if op.kind == OpKind::RevealBoth {
            return self.rv_both_next(op, spec);
        }
        self.rv_done()
    }

    /// The cards left after taking (Python, end of the reveal_take continuation).
    fn rv_rest(&mut self, spec: &RevealSpec) -> Flow {
        let player = self.frame.lk_player;
        if self.frame.lk_count > 0 && spec.rest == 5 {
            // reveal_rules.py: "Put the rest into your discard" moves them as one batch from the
            // deck (`_to_discard(s, player, cards, 'deck')`).
            let n = (self.frame.lk_count as usize).min(self.dk_len(player));
            // Into the discard: public.
            let rest: Vec<u16> = (0..n).map(|_| self.dk_take(player, 0, Out::PUBLIC).0).collect();
            self.discard_batch(player, &rest, ORIGIN_DECK);
            self.frame.lk_count = 0;
        }
        if self.frame.lk_count > 0 {
            if spec.rest == 2 {
                return self.rv_wait(RV_PLACE);
            }
            return self.rv_wait(RV_ORDER);
        }
        self.rv_done()
    }

    /// Python `player_draw`: draws for the side named, or offers the choice when the side is
    /// "any" (choose who draws) or the draw is optional (that player chooses).
    fn lab_player_draw(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let amount = self.lab_amount(op).max(0) as u8;
        if self.frame.lk_stage == PD_CHOICE {
            if !self.frame.choice_ready {
                self.pending = Pending::Look;
                self.choosing = true;
                return Flow::Wait;
            }
            let pick = self.frame.choice;
            if !self.frame.declined && pick & 1 == 1 {
                self.draw_n(((pick >> 1) & 1) as u8, amount);
            } else {
                // A declined "may draw" resolves with no effect (6.1.4, 6.1.1).
                self.frame.lim_unres = true;
            }
            return self.rv_done();
        }
        let owner = self.frame.controller;
        let player = match spec.side {
            0 => owner,
            1 => 1 - owner,
            3 => self.active,
            _ => 1 - self.active,
        };
        if spec.side == 2 || spec.optional {
            self.frame.lk_player = player;
            self.frame.lk_who = if spec.optional { player } else { owner };
            return self.rv_wait(PD_CHOICE);
        }
        self.draw_n(player, amount);
        Flow::Cont
    }

    /// Python `refill_hand` (6.1.8.1, 6.7.6): `freeze_refill` (control_rules.py) counts the hands
    /// once, when the instruction starts; `refill_prepared` (resolution.py) then has each player
    /// concerned, the active player first, draw up to the limit or choose and discard down to it
    /// (Goliath - Clan Leader), or the players with the most cards choose and discard that many
    /// (Search for Clues). Cards are picked one at a time in hand order, so each set Python offers
    /// (`combinations` of the hand) is offered once.
    fn lab_refill(&mut self, op: LabOp) -> Flow {
        if self.frame.lk_stage == RF_DISCARD {
            if !self.rv_resume_ready() {
                return Flow::Wait;
            }
            let player = self.frame.lk_player;
            let i = (self.frame.choice & 0xff) as u8;
            if !self.frame.declined {
                if let Some((card, dser)) = self.discard_from_hand(player, i) {
                    self.note_discarded(player, card, dser);
                }
            }
            self.frame.lk_offset = i;
            self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
            if self.frame.lk_count > 0 && !self.frame.declined {
                return self.rv_wait(RF_DISCARD);
            }
            // That player is done; the other player's frozen draw or discard follows.
            let rest = [[0, 0], self.frame.lk_quota];
            return self.rf_run(self.frame.lk_step + 1, rest);
        }
        let active = self.active;
        let owner = self.frame.controller;
        let hand = |p: u8| self.players[p as usize].hand_len;
        // [draw, discard] for the active player, then for the other player.
        let mut plan = [[0u8; 2]; 2];
        if op.side == SIDE_MOST {
            let most = hand(0).max(hand(1));
            for (k, p) in [active, 1 - active].into_iter().enumerate() {
                if hand(p) == most {
                    plan[k][1] = op.count;
                }
            }
        } else {
            let limit = if op.flags & F_OPPONENT_LIMIT != 0 { hand(1 - owner) } else { op.count };
            let players: &[u8] = match op.side {
                3 => &[active, 1 - active],
                4 => &[active],
                _ => &[owner],
            };
            for &p in players {
                let excess = if op.flags & F_DISCARD_EXCESS != 0 { hand(p).saturating_sub(limit) } else { 0 };
                plan[(p != active) as usize] = [limit.saturating_sub(hand(p)), excess];
            }
        }
        self.rf_run(0, plan)
    }

    /// The frozen refill from position `from` on (0 the active player, 1 the other player).
    fn rf_run(&mut self, from: u8, plan: [[u8; 2]; 2]) -> Flow {
        for k in from..2 {
            let player = if k == 0 { self.active } else { 1 - self.active };
            let [draw, discard] = plan[k as usize];
            if discard == 0 {
                self.draw_n(player, draw);
                continue;
            }
            let n = discard.min(self.players[player as usize].hand_len);
            if n > 0 {
                self.frame.lk_player = player;
                self.frame.lk_who = player;
                self.frame.lk_count = n;
                self.frame.lk_offset = 0;
                self.frame.lk_step = k;
                self.frame.lk_quota = plan[1];
                return self.rv_wait(RF_DISCARD);
            }
        }
        self.rv_done()
    }

    /// Python `zone_hand_bottom` (zone_rules.py), Aladdin & Genie - Mischievous Pals' SLEIGHT OF
    /// HAND: "you may put any number of cards from your hand on the bottom of your deck in any
    /// order. If you do, draw that number of cards plus 1." The controller puts hand cards on the
    /// bottom of their deck one at a time (`Choose(i)`, any card of the hand each time, each one
    /// beneath the cards put before it, so the cards reach the bottom in any order the player
    /// chooses: the card text's "in any order", 1.2.1, and 7.2.3's example) until they finish
    /// (`Decline`), then draw that many plus `draw_plus` (`op.amount`). Finishing with none puts no
    /// card on the bottom: that effect resolved with no effect, so [A] wasn't done (6.1.1) and [B],
    /// the draw, doesn't happen (6.1.5.1 and its Example B; decision 10, RULES-DECISIONS section
    /// 14). Choosing zero isn't doing [A]: it ends as a declined "may" does (6.1.4).
    fn lab_hand_bottom(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != ZH_BOTTOM {
            self.frame.lk_player = owner;
            self.frame.lk_who = owner;
            self.frame.lk_count = 0;
            self.frame.lk_offset = 0;
            return self.rv_wait(ZH_BOTTOM);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let i = (self.frame.choice & 0xff) as u8;
            // Unrevealed: only their owner knows which cards went to the bottom, and in what order.
            if let Some(card) = self.take_hand(owner, i, Out::unseen(KNOW_DECK)) {
                self.put_bottom(owner, card, Kn::only(owner));
                self.frame.lk_count = self.frame.lk_count.saturating_add(1);
                return self.rv_wait(ZH_BOTTOM);
            }
        }
        if self.frame.lk_count == 0 {
            self.frame.success = 0;
            return self.rv_done();
        }
        let n = self.frame.lk_count.saturating_add(op.amount.max(0) as u8);
        self.draw_n(owner, n);
        self.frame.success = 1;
        self.rv_done()
    }

    /// Remove a permanent from play without banishing it (Python `_remove`): it leaves play, and
    /// its "leaves play" abilities trigger.
    fn leave_play(&mut self, slot: u8) {
        self.announce_leave(slot);
        self.vacate(slot);
    }

    fn rv_resume_ready(&mut self) -> bool {
        if self.frame.choice_ready {
            return true;
        }
        self.pending = Pending::Look;
        self.choosing = true;
        false
    }

    /// Python `zone_source_move` (zone_rules.py): this card and every card under it leave play for
    /// the top of the owner's deck, in the order the owner chooses (or for the bottom).
    fn lab_source_move(&mut self, op: LabOp) -> Flow {
        if self.frame.lk_stage == ZS_ORDER {
            return self.zs_order_step();
        }
        // "This card" is the ability's own card while it is still in play (`live_src`). A card put
        // into its slot after it left play is another card (7.1.6) and is never moved; the card
        // that left is not moved from its new zone either (Python `zone_source_move` finds no
        // source; whether "this card" still finds it there is an open question, so both engines
        // keep doing nothing).
        let src = self.frame.source;
        if !self.live_src(src) {
            self.frame.success = 0;
            return Flow::Cont;
        }
        if op.dest == 1 {
            let owner = self.slots[src as usize].owner;
            // Faceup cards are followed by both (7.2.3); a facedown one only by whoever knew it,
            // its owner at its place (knowledge.rs, `know_stack_out`).
            let cards = self.know_stack_out(src, Out::unseen(KNOW_DECK), true);
            self.leave_play(src);
            for &(c, _, kn) in &cards {
                self.put_bottom(owner, c, kn);
            }
            return Flow::Cont;
        }
        if self.top_deck(src) {
            return Flow::Wait;
        }
        Flow::Cont
    }

    /// A `ZS_ORDER` op that ends once its one block is ordered (`dk_order_pick`).
    fn zs_order_step(&mut self) -> Flow {
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if self.dk_order_pick() {
            return Flow::Wait;
        }
        self.rv_done()
    }

    /// One pick of `ZS_ORDER`: the chosen card of the block (`lk_count` cards from `lk_offset`,
    /// counted from the top of `lk_player`'s deck) goes first in what is left of the block. True
    /// while two or more cards are left to order (it waits for the next pick); the caller goes on
    /// otherwise (the op ends, or the next block of a mass move, `mb_next`, or the next
    /// destination of The Family Scattered, `fam_next`).
    fn dk_order_pick(&mut self) -> bool {
        let player = self.frame.lk_player;
        let at = (self.frame.choice & 0xff) as usize;
        let lo = self.frame.lk_offset as usize;
        if at >= lo && at < lo + self.frame.lk_count as usize && at < self.dk_len(player) {
            // 7.2.3: the order of the faceup cards "must be known by all players", so whoever knew
            // a card of the block (its faceup cards: both) follows it; nobody knows a facedown one.
            let (c, kn) = self.dk_take(player, at, Out::unseen(KNOW_DECK));
            self.dk_insert(player, lo, c, kn);
        }
        self.frame.lk_offset = self.frame.lk_offset.saturating_add(1);
        self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
        if self.frame.lk_count > 1 {
            self.rv_wait(ZS_ORDER);
            return true;
        }
        false
    }

    /// Ask `player` to order the `count` cards of their deck from position `offset` (counted from
    /// the top), one position at a time (`ZS_ORDER`, `dk_order_pick`). False, with nothing asked,
    /// when fewer than 2 cards are there to order.
    fn order_block(&mut self, player: u8, offset: usize, count: usize) -> bool {
        if count < 2 {
            return false;
        }
        self.frame.lk_player = player;
        self.frame.lk_who = player;
        self.frame.lk_offset = offset as u8;
        self.frame.lk_count = count as u8;
        self.rv_wait(ZS_ORDER);
        true
    }

    /// resolution.py `bottom_deck` (Above the Crowd and Shere Khan - Ruthless Entrepreneur: "put
    /// chosen opposing character … on the bottom of their player's deck"; Hades - Looking for a
    /// Deal's refusal; The Family Scattered's bottom): the card leaves play (7.4.3,
    /// `lab_bottom_slot`), and it and every card under it go to the bottom of its owner's deck
    /// (rules 5.1.1.7, 8.10.7), in the order its owner chooses (Python `order_limbo`, chosen by the
    /// deck's owner). The rules give no order for the cards of one stack (7.2.3 covers "in any
    /// order"; RULES-CHECK B20a), so Python's choice is kept. True while the owner orders them:
    /// the op resumes at `ZS_ORDER`.
    fn bottom_deck(&mut self, slot: u8) -> bool {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return false;
        }
        let owner = self.slots[slot as usize].owner;
        let n = self.slots[slot as usize].under_len as usize + 1;
        self.lab_bottom_slot(slot);
        let k = n.min(self.dk_len(owner));
        self.order_block(owner, self.dk_len(owner) - k, k)
    }

    /// resolution.py `top_deck` and zone_rules.py `zone_source_move` to the top (Kevin -
    /// Flightless Bird; The Family Scattered's top): the card leaves play (7.4.3, `leave_play`),
    /// and it and every card under it go on top of its owner's deck, in the order its owner
    /// chooses (RULES-CHECK B20a). True while the owner orders them (`ZS_ORDER`).
    fn top_deck(&mut self, slot: u8) -> bool {
        if slot == EMPTY || !self.occupied[slot as usize] {
            return false;
        }
        let owner = self.slots[slot as usize].owner;
        // Faceup cards are followed by both (7.2.3); a facedown one only by whoever knew it, its
        // owner at its place, through the owner's ordering (knowledge.rs, `know_stack_out`).
        let cards = self.know_stack_out(slot, Out::unseen(KNOW_DECK), true);
        self.leave_play(slot);
        // The stack goes on top together: none of its cards is a top card a player sees until it
        // is placed and ordered (knowledge.rs, `know_together`, `ZS_ORDER`).
        self.know_together(owner, |g| {
            for &(c, _, kn) in cards.iter().rev() {
                g.put_top(owner, c, kn);
            }
        });
        self.order_block(owner, 0, cards.len())
    }

    /// `bottom_deck` as an op (OpKind::BottomDeck).
    fn lab_bottom_deck(&mut self, slot: u8) -> Flow {
        if self.frame.lk_stage == ZS_ORDER {
            return self.zs_order_step();
        }
        if self.bottom_deck(slot) {
            return Flow::Wait;
        }
        Flow::Cont
    }

    fn zc_cards(&self, spec: &RevealSpec, player: u8) -> Vec<usize> {
        let p = &self.players[player as usize];
        let cards: Vec<u16> = match spec.zc_zone {
            1 => p.hand[..p.hand_len as usize].to_vec(),
            2 => p.discard[..p.discard_len as usize].to_vec(),
            3 => p.ink[..p.ink_len as usize].to_vec(),
            _ => (0..self.dk_len(player)).map(|i| self.dk_at(player, i)).collect(),
        };
        (0..cards.len()).filter(|i| self.card_matches(spec.filter, cards[*i], false)).collect()
    }

    fn zc_start(&mut self, spec: &RevealSpec, player: u8) -> Flow {
        if self.zc_cards(spec, player).is_empty() {
            self.frame.success = 0;
            return self.rv_done();
        }
        self.frame.lk_player = player;
        self.frame.lk_who = self.frame.controller;
        self.rv_wait(ZC_CARD)
    }

    /// Python `zone_card` (resolution.py): choose a card in a zone (of a chosen player, for
    /// "any") and move it.
    fn lab_zone_card(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        match self.frame.lk_stage {
            ZC_PLAYER => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                self.zc_start(&spec, (self.frame.choice & 1) as u8)
            }
            ZC_CARD => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let player = self.frame.lk_player;
                let i = (self.frame.choice & 0xff) as usize;
                // A card from a hand or a discard pile keeps naming its trip to the discard
                // (`Player::hand_ser`, rule 6.1.6).
                let mut ser = 0;
                // Who can follow the card (knowledge.rs): into a public zone (the discard, faceup
                // under a card) both players see it; into a hidden zone only whoever saw it leave.
                // From a discard it was public already.
                let public_dest = spec.zc_dest == 5 || (spec.zc_dest == 2 && spec.zc_faceup);
                let to = match spec.zc_dest {
                    2 => KNOW_UNDER,
                    3 => KNOW_INK,
                    4 => KNOW_HAND,
                    _ => KNOW_DECK,
                };
                let chooser = Kn::only(self.frame.lk_who);
                let mut kn = Kn::BOTH;
                let card = {
                    match spec.zc_zone {
                        // From a hand, unrevealed (Daisy Duck - Savvy Investor, 7.5.6): its owner and
                        // the chooser see it.
                        1 => {
                            let out = if public_dest { Out::PUBLIC } else { Out::seen_by(chooser, to) };
                            kn = chooser.or(Kn::only(player));
                            self.take_hand_ser(player, i as u8, out).map(|(c, s)| {
                                ser = s;
                                c
                            })
                        }
                        2 => self.disc_remove(player, i).map(|(c, s)| {
                            ser = s;
                            c
                        }),
                        // Nobody looks at an inkwell (7.5.4): its owner sees the card only if it
                        // reaches their hand.
                        3 => {
                            let seen = if public_dest {
                                Kn::BOTH
                            } else if spec.zc_dest == 4 {
                                Kn::only(player)
                            } else {
                                Kn::NONE
                            };
                            kn = seen;
                            self.take_ink(player, i, Out::seen_by(seen, to))
                        }
                        // From a deck the chooser picked it by its face, so they saw the deck.
                        _ => {
                            self.know_look_all(player, chooser, to);
                            let (c, k) = self.dk_take(player, i, if public_dest { Out::PUBLIC } else { Out::unseen(to) });
                            kn = k;
                            Some(c)
                        }
                    }
                };
                let Some(card) = card else {
                    return self.rv_done();
                };
                if spec.zc_reward {
                    let lore = self.db.cards[card as usize].lore.max(0) as i16;
                    self.gain_lore(owner, lore);
                }
                match spec.zc_dest {
                    1 => self.put_top(player, card, kn),
                    2 => {
                        // resolution.py `zone_card` to "under": `{'card': cid, 'faceup': op['faceup']}`
                        // goes last in the source's one pile (The Black Cauldron: faceup).
                        // Facedown, it is remembered by whoever saw it go (knowledge.rs).
                        let src = self.frame.source;
                        if src != EMPTY && self.occupied[src as usize] && self.push_under(src, card, !spec.zc_faceup, kn) {
                            self.note(EV_UNDER, player, src);
                        }
                    }
                    3 => self.rv_to_ink(player, card, spec.exerted, kn),
                    4 => self.push_hand_ser(player, card, ser, kn),
                    5 => {
                        let dser = self.push_discard_ser(player, card);
                        self.link_trip(dser, ser);
                    }
                    _ => self.put_bottom(player, card, kn),
                }
                if spec.zc_zone == 2 && spec.zc_dest != 3 {
                    self.note(EV_DISCARD_LEFT, player, EMPTY);
                }
                if spec.search_shuffle != 0 {
                    self.shuffle_deck(player);
                }
                self.frame.success = 1;
                if spec.zc_all {
                    return self.zc_start(&spec, player);
                }
                self.rv_done()
            }
            _ => {
                if spec.zc_dest == 2 && (self.frame.source == EMPTY || !self.occupied[self.frame.source as usize]) {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                if spec.side == 2 {
                    self.frame.lk_who = owner;
                    return self.rv_wait(ZC_PLAYER);
                }
                let player = if spec.side == 1 { 1 - owner } else { owner };
                self.zc_start(&spec, player)
            }
        }
    }

    /// Python `choice_optional_player`: the named player may have the inner instructions done for
    /// them (Laugh Canister: "Chosen opponent may put the top card of their deck into their inkwell").
    fn lab_choice_optional(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        let payer = if spec.side == 1 { 1 - owner } else { owner };
        if self.frame.lk_stage != CO_CHOICE {
            self.frame.lk_player = payer;
            self.frame.lk_who = payer;
            return self.rv_wait(CO_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let accept = self.frame.choice == 1;
        self.frame.success = accept as u8;
        if accept {
            // The inner instructions act for the payer (Python `_choice_owned_operations`).
            self.frame.controller = payer;
            for k in 0..op.nchild {
                let child = self.db.lab.ops[(op.child + k) as usize];
                let _ = self.apply_lab(child);
            }
            self.frame.controller = owner;
        }
        self.rv_done()
    }

    /// Python `discard_for_damage`: with a chosen character and a card to discard, discard it and
    /// deal the damage to that character.
    ///
    /// When Resist is read depends on what the discard is (docs/RULES-DECISIONS.md §5):
    /// - An activated ability (Angel - Experiment 624, GOOD AIM: "Once during your turn, you may
    ///   choose and discard a card to deal 2 damage to chosen character") pays the discard as its
    ///   cost (1.6.1.2, 4.4.3.4) before its effect resolves (4.4.4), so the damage is calculated
    ///   after the discard: with her last card gone, UNTOUCHABLE's Resist +2 applies to her.
    /// - Otherwise (David Xanatos - Steel Clan Leader, Sprout - Experiment 509: "When you play this
    ///   character, you may choose and discard …") the discard is part of the effect (6.1.5,
    ///   6.1.5.1). The effect's damage is calculated first, Resist included (6.7.2.2, 1.9.4.2
    ///   Example B), then the instructions are performed in order, the discard and then the damage
    ///   calculated before it (6.7.2.3). Resist gained by the discard (Megavolt - Electrical
    ///   Menace, Angel: "While you have no cards in your hand, …") doesn't count.
    fn lab_discard_for_damage(&mut self, op: LabOp, slot: u8) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != DFD_CHOICE {
            let p = &self.players[owner as usize];
            let any = (0..p.hand_len).any(|i| self.lab_card_ok(op.filt, p.hand[i as usize]));
            if !any || slot == EMPTY || !self.occupied[slot as usize] {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_target = slot;
            self.frame.lk_player = owner;
            self.frame.lk_who = owner;
            // Python's prepared damage (resolution.py `discard_for_damage`): a target that can't
            // be dealt damage is dealt none.
            self.frame.calc_damage = if self.frame.activated {
                None
            } else {
                Some(self.lab_damage_calc(slot, self.lab_amount(op).max(0) as u8, false, false))
            };
            return self.rv_wait(DFD_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if let Some((c, dser)) = self.discard_from_hand(owner, (self.frame.choice & 0xff) as u8) {
            self.note_discarded(owner, c, dser);
        }
        let target = self.frame.lk_target;
        self.frame.lk_target = EMPTY;
        let calculated = self.frame.calc_damage.take();
        if target != EMPTY && self.occupied[target as usize] {
            match calculated {
                // damage_rules.py `ability_damage_rows` for a prepared row: "can't be dealt
                // damage" is checked again as the damage is dealt; Resist isn't applied again.
                Some((dealt, total)) => {
                    let (dealt, total) = if self.lab_forbids(target, LAB_NO_DAMAGE) { (0, 0) } else { (dealt, total) };
                    self.lab_deal_calculated(target, dealt, total, false);
                }
                None => {
                    let amount = self.lab_amount(op).max(0) as u8;
                    self.lab_hurt(target, amount, false);
                }
            }
        }
        self.rv_done()
    }

    /// Python `start_ink_operation` / `resume_ink` (ink_rules.py) for `gain_drops`. A player
    /// about to get ink drops from this ability who has a card with an `ink_drop_replacement`
    /// static in play (Baymax - Amped Up: "If you would get an ink drop, you may put the top card
    /// of your deck into your inkwell facedown and exerted instead") may replace one of those
    /// drops (6.5.1: "an ink drop" is one of them). The whole resolving ability is one
    /// replacement event (6.5.2), so each player is offered it once in it (6.5.5). "Each player
    /// gets" goes in turn order, the active player first (6.7.6). The gain counts as done
    /// (`success`, for "If you do") only when every drop was received.
    fn lab_gain_drops(&mut self, op: LabOp) -> Flow {
        let order = if op.side == 3 { [self.active, 1 - self.active] } else { [self.lab_who(op.side), EMPTY] };
        let mut i = 0usize;
        // The amount is computed once, when the gain starts (Python `start_ink_operation`), and
        // kept in `lk_count` while a player decides on the replacement.
        let n;
        if self.frame.lk_stage == DROP_REPL {
            if !self.rv_resume_ready() {
                return Flow::Wait;
            }
            self.frame.lk_stage = 0;
            n = self.frame.lk_count;
            self.frame.lk_count = 0;
            i = self.frame.lk_step as usize;
            self.frame.lk_step = 0;
            let who = order[i.min(1)];
            let replaced = !self.frame.declined;
            self.give_drops(who, n, replaced);
            i += 1;
        } else {
            n = self.lab_amount(op).max(0) as u8;
            // 6.1.1: getting 0 ink drops resolves with no effect.
            if n == 0 {
                self.frame.lim_unres = true;
            }
            self.frame.drops &= !4;
        }
        while i < 2 && order[i] != EMPTY {
            let who = order[i];
            if n > 0 && self.frame.drops & (1 << who) == 0 && self.drop_replacer(who) {
                self.frame.drops |= 1 << who;
                self.frame.lk_step = i as u8;
                self.frame.lk_count = n;
                self.frame.lk_player = who;
                self.frame.lk_who = who;
                return self.rv_wait(DROP_REPL);
            }
            self.give_drops(who, n, false);
            i += 1;
        }
        self.frame.success = (self.frame.drops & 4 == 0) as u8;
        Flow::Cont
    }

    /// `n` ink drops for `who`, one of them replaced by the top card of their deck going into
    /// their inkwell facedown and exerted (`ramp_deck`; Python `resume_ink`: the inkwell entry is
    /// announced before the drops).
    fn give_drops(&mut self, who: u8, n: u8, replaced: bool) {
        let mut n = n;
        if replaced && n > 0 {
            n -= 1;
            self.ramp_deck(who, 1, true);
        }
        if n == 0 || replaced {
            self.frame.drops |= 4;
        }
        self.add_drops(who, n);
    }

    /// ink_rules.py `_ink_rules`: a card of `who`'s in play with an `ink_drop_replacement` static.
    fn drop_replacer(&self, who: u8) -> bool {
        self.controlled_slots(who).into_iter().any(|s| {
            let Some(lix) = self.lab_ix(self.slots[s].card) else { return false };
            let lab_card = &self.db.lab.cards[lix];
            (0..lab_card.n_statics).any(|k| {
                let st = self.db.lab.statics[lab_card.statics as usize + k as usize];
                st.kind == 13 && (st.cond == 0 || self.lab_pred(st.cond, who, s as u8))
            })
        })
    }

    /// Python `discard_payment`: "you may discard a card to …" paid while the effect resolves.
    /// With no matching card the effect does nothing; otherwise the chosen card is discarded and
    /// the inner instructions follow.
    fn lab_discard_payment(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != DP_CHOICE {
            let p = &self.players[owner as usize];
            if !(0..p.hand_len).any(|i| self.lab_card_ok(op.filt, p.hand[i as usize])) {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_player = owner;
            self.frame.lk_who = owner;
            return self.rv_wait(DP_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if let Some((c, dser)) = self.discard_from_hand(owner, (self.frame.choice & 0xff) as u8) {
            self.note_discarded(owner, c, dser);
        }
        self.frame.lk_stage = 0;
        self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1))
    }

    /// Python `choice_opponent_discard` (choice_rules.py; Shere Khan - Opportunistic Tycoon):
    /// the opponent may choose and discard a matching card from their hand; if they don't (an
    /// empty hand leaves only that), the inner instructions run for this ability's controller.
    fn lab_opponent_discard(&mut self, op: LabOp) -> Flow {
        let opponent = 1 - self.frame.controller;
        if self.frame.lk_stage != OD_CHOICE {
            self.frame.lk_player = opponent;
            self.frame.lk_who = opponent;
            return self.rv_wait(OD_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            if let Some((c, dser)) = self.discard_from_hand(opponent, (self.frame.choice & 0xff) as u8) {
                self.note_discarded(opponent, c, dser);
            }
            self.frame.success = 1;
            return self.rv_done();
        }
        self.frame.success = 0;
        self.frame.lk_stage = 0;
        self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1))
    }

    /// Python `choice_unless_pay` (choice_rules.py `start_choice`, `choice_choices`,
    /// `resume_choice`; Source of the Vine: "you gain 1 lore unless their player pays 1 ⬡"). The
    /// payer, not this ability's controller, decides: `Decline` doesn't pay and the inner
    /// instructions happen; `Choose(d)` pays in full, d of it with ink drops, and they don't. A
    /// payment is offered only when it can be paid in full (1.5.3), and how many drops pay toward
    /// it is the payer's choice (1.13.1.2, 4.3.2.4, 4.4.3.4).
    fn lab_unless_pay(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != UP_PAY {
            // `_choice_payer`: `linked` is the player of the last chosen target, else the event's
            // player (here the player whose character quested).
            let payer = match op.side {
                1 => owner,
                2 => 1 - owner,
                0 if self.frame.target_owner != EMPTY => self.frame.target_owner,
                0 => self.frame.ev_player,
                _ => EMPTY,
            };
            // Every trigger that reaches here carries its event's player (`push_lab_ev`). With no
            // player bound to pay there is no rules-correct way on: granting the effect would deny
            // "their player" the choice the card gives them. Python `start_choice` raises.
            assert!(payer <= 1, "choice_unless_pay: no player is bound to pay (effect op {})", self.frame.ip);
            self.frame.lk_player = payer;
            self.frame.lk_who = payer;
            return self.rv_wait(UP_PAY);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        self.frame.lk_stage = 0;
        let payer = self.frame.lk_player;
        let cost = self.lab_amount(op).max(0) as u8;
        let range = self.drop_range(payer, cost);
        match range {
            Some((lo, hi)) if !self.frame.declined => {
                self.drops_plan = (self.frame.choice.min(255) as u8).clamp(lo, hi);
                self.pay(payer, cost);
                // `resume_choice`: `success` is "not paid".
                self.frame.success = 0;
                Flow::Cont
            }
            _ => {
                self.frame.success = 1;
                self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1))
            }
        }
    }

    /// Python `choice_discard_or_banish` (choice_rules.py, `start_choice` / `resume_choice`):
    /// "choose and discard a card or banish him" (Meeko - Skittish Scrounger, Containment Unit).
    /// Its controller picks a matching card in hand to discard (`Choose(i)`) or, while this card is
    /// still in play, banishes it (`Decline`). With neither possible, nothing happens. "This card"
    /// is the ability's own card (`live_src`): once it has left play, a card put into its slot is
    /// another card (7.1.6), so the banish can't be chosen and the discard has to be (6.1.5.2).
    fn lab_discard_or_banish(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        let src = self.frame.source;
        let live = self.live_src(src);
        if self.frame.lk_stage != DOB_CHOICE {
            let p = &self.players[owner as usize];
            let eligible = (0..p.hand_len).any(|i| self.lab_card_ok(op.filt, p.hand[i as usize]));
            if !eligible && !live {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_player = owner;
            self.frame.lk_who = owner;
            return self.rv_wait(DOB_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if self.frame.declined {
            if live {
                self.banish(src);
            }
        } else if let Some((c, dser)) = self.discard_from_hand(owner, (self.frame.choice & 0xff) as u8) {
            self.note_discarded(owner, c, dser);
        }
        self.frame.success = 1;
        self.rv_done()
    }

    /// Every way an instruction lets `player` play a matching card (Python `_instruction_choices`
    /// for `playrule_instruction`, and `play_free`). This engine's own play rules list the ways,
    /// on a copy with the card moved into the hand (and, for a free play, any cost covered).
    /// The ways that pay the card's own alternate Shift cost (FOOLS!) follow all the others, so
    /// the others keep their positions, and the ways that use the card's own "for free" rules
    /// (GOOD FRIEND, SPRING-LOADED) follow those.
    fn pr_options(&self, spec: &RevealSpec, player: u8) -> Vec<PlayOpt> {
        let mut out = Vec::new();
        let mut own_costs = Vec::new();
        let mut self_free = Vec::new();
        for zone in [1u8, 2, 4] {
            if spec.pr_zones & (1 << zone) == 0 {
                continue;
            }
            let cards: Vec<u16> = {
                let p = &self.players[player as usize];
                match zone {
                    1 => p.hand[..p.hand_len as usize].to_vec(),
                    2 => p.discard[..p.discard_len as usize].to_vec(),
                    _ => (0..self.dk_len(player).min(1)).map(|i| self.dk_at(player, i)).collect(),
                }
            };
            let under = if spec.pr_under_instances { self.pr_under_left() } else { Vec::new() };
            for (index, card) in cards.iter().enumerate() {
                if !self.card_matches(spec.filter, *card, false) {
                    continue;
                }
                if !self.pr_exact_ok(spec, player, zone, index, *card, &under) {
                    continue;
                }
                // Python `start_play_rule`: `target_names` / `target_max_cost` narrow the filter to
                // the chosen card's printed names / cost plus the amount (`context['target_card']`).
                if (spec.pr_target_names || spec.pr_target_max.is_some()) && !self.pr_target_card_ok(spec, *card) {
                    continue;
                }
                // Python `playrule_instruction`: `cost_card_max_cost` raises the filter's
                // `max_cost` to the banished card's cost plus it; with no such card, nothing.
                if let Some(extra) = spec.pr_cost_card_max {
                    let cc = self.frame.cost_card;
                    if cc == u16::MAX || self.db.cards[*card as usize].cost as u16 > self.db.cards[cc as usize].cost as u16 + extra as u16 {
                        continue;
                    }
                }
                let mut g = self.clone();
                let hand = if zone == 1 {
                    index as u8
                } else {
                    let p = &mut g.players[player as usize];
                    // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
                    if (p.hand_len as usize) >= MAX_ZONE {
                        continue;
                    }
                    p.hand[p.hand_len as usize] = *card;
                    p.hand_len += 1;
                    p.hand_len - 1
                };
                if spec.pr_free {
                    g.players[player as usize].ink_drops = 60;
                }
                let mut list = MoveList::default();
                g.legal_plays(player, &mut list);
                // Seen as `pr_execute` plays it, with `player` active (its cost, for `drops_split`).
                g.active = player;
                for m in list.as_slice() {
                    let Move::Play { hand: h, how } = *m else { continue };
                    if h != hand {
                        continue;
                    }
                    // Sing Together is one option, offered when all the ready singers together
                    // reach the number (`legal_sings`); its singers are chosen next, one at a time,
                    // as from the hand (`pr_execute`, `Pending::Singers`), so any group whose total
                    // reaches the number may sing it, extra singers included, with no limit on how
                    // many (rules 8.12.1, 8.12.2; play_rules.py `_instruction_songs` lists every
                    // such group as an option). Each group used to be its own option, the 512
                    // smallest only, so from ten singers on the largest groups were cut off (D06).
                    // A song sung pays its alternate cost, not ink, so there is no split to offer
                    // (`drops` 255). The singers are chosen by the active player (that pending's
                    // `to_move`): the player of every Core instruction that pays costs, each used
                    // during its player's own turn.
                    // For a player other than the active one (an instruction that resolves for
                    // its player during another player's turn) the option is theirs as much (rules
                    // 4.3.2.2, 1.5.5), but `Pending::Singers` chooses the active player's singers,
                    // so the engine stops rather than drop it (D20; no Core paid instruction
                    // resolves outside its player's turn: FRESH START, Look What You've Done and
                    // Mother Gothel - Evil as Ever are "During your turn", Kristoff's Lute is
                    // activated, Dash Parr - Super Fast's FOLLOW ME! is a quest trigger).
                    if how == How::Together {
                        if spec.pr_allow_play && !spec.pr_free {
                            assert!(
                                player == self.active,
                                "pr_options: an instruction lets player {player} play a song with Sing Together during player {}'s \
                                 turn; Pending::Singers chooses only the active player's singers (D20)",
                                self.active
                            );
                            out.push(PlayOpt { zone, index: index as u8, how, drops: 255, singers: 0, cost: 255 });
                        }
                        continue;
                    }
                    // Duo Shift and Combo Shift "are Shift abilities and follow all rules for the
                    // Shift keyword" (8.10.8), so an instruction that allows shifting offers the
                    // two-base Shift too (8.10.8.3, 8.10.8.4: Metamorphosis shifts Mickey Mouse &
                    // Minnie Mouse - Adventuring Duo, or Sulley & Boo - Scare Buddies onto both);
                    // `pr_execute` plays it as from hand (`duo_onto`), free or paid as instructed.
                    // play_rules.py `_instruction_choices` lists `variant_shift_targets`.
                    let ok = match how {
                        How::Cast { .. } => spec.pr_allow_play,
                        How::Shift { .. } | How::Duo { .. } => spec.pr_allow_shift,
                        How::Sing { .. } | How::SingAll => spec.pr_allow_play && !spec.pr_free,
                        How::Together => false,
                    };
                    if !ok {
                        continue;
                    }
                    // play_rules.py `_instruction_choices`: a paid play is offered once for each
                    // split of its cost between ink drops and ready ink (`payments`; rules
                    // 1.13.1.2, 4.3.2.4).
                    let split = if spec.pr_free { None } else { g.drops_split(Move::Play { hand, how }) };
                    match split {
                        Some((lo, hi)) => {
                            for d in lo..=hi {
                                out.push(PlayOpt { zone, index: index as u8, how, drops: d, singers: 0, cost: 255 });
                            }
                        }
                        None => out.push(PlayOpt { zone, index: index as u8, how, drops: 255, singers: 0, cost: 255 }),
                    }
                }
                // Maleficent & Diablo - Evil Incarnate, FOOLS!: "You may put 5 character cards from
                // your discard on the bottom of your deck in any order to shift this character for
                // free." An instruction to play a card paying its costs (Kristoff's Lute; Dash Parr
                // - Super Fast's FOLLOW ME! and Rapunzel & Flynn Rider - Unlikely Pair's FRESH
                // START: "(You pay all costs.)") leaves its player to choose how to pay, the ink
                // cost or an alternate cost (rules 4.3.2.1, 4.3.2.2, 1.5.5); shifting is one
                // (1.5.5.2), and FOOLS! is the card's own way to pay for its Shift (1.2.1). Offered
                // only when it can be paid in full (1.5.3, `shift_cost_plays`: with a character her
                // Shift can go onto, and her own card, played from the discard, not counted: the
                // current reading of open question OQ-11, as from a permission), and never for a
                // free play, which ignores all costs and allows no other alternate cost (6.1.7,
                // 4.3.2.2). play_rules.py `_instruction_choices` (`shift_bottom_cost`). Its cards are
                // chosen next (`pr_execute`, `Pending::ShiftCost`), by the active player (that
                // pending's `to_move`): the player of every Core instruction that pays costs, each
                // used during its player's own turn.
                // For a player other than the active one the alternate cost is theirs as much, but
                // `Pending::ShiftCost` is paid by the active player (`pay_shift_cost`), so the
                // engine stops rather than drop it (D20; see Sing Together above).
                if spec.pr_allow_shift && !spec.pr_free {
                    if let Some(lix) = self.lab_ix(*card) {
                        let lc = self.db.lab.cards[lix];
                        // `Move::PlayRule`'s zone numbering, with 3 for the top of the deck.
                        let rz = match zone {
                            1 => 0,
                            2 => 1,
                            _ => 3,
                        };
                        for k in 0..lc.n_statics.min(0x7F) {
                            let st = self.db.lab.statics[lc.statics as usize + k as usize];
                            for how in self.shift_cost_plays(player, rz, index as u8, *card, st, false) {
                                assert!(
                                    player == self.active,
                                    "pr_options: an instruction lets player {player} pay a card's own alternate Shift cost (FOOLS!) \
                                     during player {}'s turn; Pending::ShiftCost is paid only by the active player (D20)",
                                    self.active
                                );
                                own_costs.push(PlayOpt { zone, index: index as u8, how, drops: 255, singers: 0, cost: 0x80 | k });
                            }
                        }
                    }
                }
                // The card's own "for free" rules (play rules 2 and 12; play_rules.py
                // `_instruction_choices` -> `_card_self_free_options`): Pudge - Controls the
                // Weather, GOOD FRIEND: "If you have a character named Lilo in play, you can play
                // this character for free." (Club Door's WELCOME BACK, SIR and Buzz's Arm's MISSING
                // PIECE alike); Hand-in-the-Box - Sid's Toy, SPRING-LOADED: "You may put a Toy
                // character card from your discard on the bottom of your deck to play this
                // character for free." An instruction to play a card paying its costs (Kristoff's
                // Lute; Dash Parr - Super Fast's FOLLOW ME! and Rapunzel & Flynn Rider - Unlikely
                // Pair's FRESH START, whose "(You pay all costs.)" is reminder text, 1.1.7) changes
                // where the card is played from, not how it may be paid (1.2.1): its player still
                // announces how they play it, for its ink cost or an alternate cost (4.3.2.1,
                // 4.3.2.2, 1.5.5), and "for free" is one (1.5.5.3). Each free cast is offered when
                // the rule's condition holds and its cost can be paid in full (1.5.3), as through a
                // permission (`plays_as_from_hand`): a rule without a cost card as `cost` 0x80 | k
                // (its static k), one with a cost card once per discard card that can pay, `cost`
                // that card's index (its player chooses which, 4.3.2.4). Never the card being
                // played (from the discard, `index`): the current reading of open question OQ-11,
                // as for FOOLS!, not a rules result. Only where the instruction lets the card be
                // played (a cast, not a Shift), and never for a free play, which ignores all costs
                // and allows no other alternate cost (6.1.7, 4.3.2.2). `pr_execute` pays the cost
                // card, then plays the card for free.
                if spec.pr_allow_play && !spec.pr_free {
                    if let Some(lix) = self.lab_ix(*card) {
                        let lc = self.db.lab.cards[lix];
                        let d = &self.players[player as usize];
                        let mut costs: Vec<u8> = Vec::new();
                        for k in 0..lc.n_statics.min(0x7F) {
                            let st = self.db.lab.statics[lc.statics as usize + k as usize];
                            if st.kind != 9 || (st.rule != 2 && st.rule != 12) {
                                continue;
                            }
                            if st.cond != 0 && !self.lab_pred(st.cond, player, EMPTY) {
                                continue;
                            }
                            if st.rule == 2 {
                                costs.push(0x80 | k);
                                continue;
                            }
                            for j in 0..d.discard_len {
                                let own = zone == 2 && j as usize == index;
                                if !own && self.card_matches(st.cm, d.discard[j as usize], false) && !costs.contains(&j) {
                                    costs.push(j);
                                }
                            }
                        }
                        if !costs.is_empty() {
                            // "For free": whatever the ink (as `free_casts_of` reads a hand card's
                            // free casts), on the copy with the card in hand.
                            g.players[player as usize].ink_drops = 60;
                            let mut list = MoveList::default();
                            g.legal_plays(player, &mut list);
                            let mut casts: Vec<How> = Vec::new();
                            for m in list.as_slice() {
                                if let Move::Play { hand: h, how: how @ How::Cast { .. } } = *m {
                                    if h == hand && !casts.contains(&how) {
                                        casts.push(how);
                                    }
                                }
                            }
                            for how in casts {
                                for &cost in &costs {
                                    self_free.push(PlayOpt { zone, index: index as u8, how, drops: 255, singers: 0, cost });
                                }
                            }
                        }
                    }
                }
            }
        }
        out.extend(own_costs);
        out.extend(self_free);
        out
    }

    /// Rules 6.1.11 and 6.1.11.1: "this character", "that character", "it" is one particular
    /// card; once it has left the zone the instruction plays nothing, "even if there are other
    /// cards whose full name matches" (play_rules.py `exact_instance`, `exact_instances`).
    /// - `instance_event_field`: the event's card, by its discard serial (none when the event
    ///   has no card, as for an action's own effect).
    /// - `instance_context_field` (`recovered_instance`): the card this ability's `recover` put
    ///   in the hand, at that position.
    /// - `instances_context_field` (`discarded_cards`): the cards this ability's discard choice
    ///   put in the discard, by serial.
    /// - `instances_event_field: under_instances` (Sulley & Boo - Scare Buddies: "you may play
    ///   those characters from your discard"): the cards that were under the source, by the
    ///   serials they got entering the discard with it, not yet played (`under`, from
    ///   `pr_under_left`), never another card with one of their names.
    fn pr_exact_ok(&self, spec: &RevealSpec, player: u8, zone: u8, index: usize, card: u16, under: &[(u16, u16)]) -> bool {
        if spec.pr_under_instances {
            let ser = if zone == 2 { self.disc_ser_at(player, index) } else { 0 };
            if ser == 0 || !under.contains(&(card, ser)) {
                return false;
            }
        }
        if spec.pr_exact_event {
            let ok = match zone {
                2 => self.frame.ev_ser != 0 && self.disc_ser_at(player, index) == self.frame.ev_ser,
                _ => self.frame.ev_card != u16::MAX && card == self.frame.ev_card,
            };
            if !ok {
                return false;
            }
        }
        if spec.pr_exact_ctx
            && !(zone == 1 && self.frame.rec_hand != EMPTY && index == self.frame.rec_hand as usize && card == self.frame.rec_card)
        {
            return false;
        }
        if spec.pr_exact_ctxs {
            let ser = if zone == 2 { self.disc_ser_at(player, index) } else { 0 };
            if ser == 0 || !self.discarded_this_way().contains(&ser) {
                return false;
            }
        }
        true
    }

    /// Play the chosen option: the card leaves its zone (announced when it leaves the discard) and
    /// is played as from hand, by `player`. An option paying the card's own alternate Shift cost
    /// (`cost` 0x80 | k, FOOLS!) has that cost's cards chosen first, one at a time
    /// (`Pending::ShiftCost`, rule 4.3.2.4), while the card stays where it is (4.3.2.1; it is
    /// played once the cost is paid, 4.3.3); after the last, `pay_shift_cost` shifts it for free
    /// from there (`play_from_zone`) and the instruction's effect goes on. A Sing Together option
    /// likewise has its singers chosen first, one at a time (`Pending::Singers`, `begin_singing`),
    /// while the song stays where it is; once they are chosen, `choose_singers` comes back here with
    /// them in `singers` and the song is sung (`sing_group`), and the effect goes on. An option
    /// using the card's own "for free" rule (`cost` 0x80 | k for GOOD FRIEND, a discard index for
    /// the card that pays SPRING-LOADED) is played for free, whatever `free` says.
    fn pr_execute(&mut self, opt: PlayOpt, player: u8, free: bool) {
        if opt.how == How::Together && opt.singers == 0 {
            self.begin_singing(opt.zone, opt.index);
            return;
        }
        if opt.cost != 255 {
            // `Move::PlayRule`'s zone numbering, with 3 for the top of the deck; no permission
            // (`perm` 0x80 | k, the card's own rule, as from the hand).
            let zone = match opt.zone {
                1 => 0,
                2 => 1,
                _ => 3,
            };
            if opt.cost & 0x80 == 0 {
                // The discard card at `cost` pays the card's own `self_free_cost` rule (play rule
                // 12, Hand-in-the-Box - Sid's Toy's SPRING-LOADED; `pr_options`): a card that rule
                // takes, never the card being played (the current reading of open question
                // OQ-11). It goes to the bottom of the deck first (leaving the discard is
                // announced), then the card is played from its zone for free (rules 1.5.5.3,
                // 4.3.2.4, 4.3.3), as through a permission (`do_play_rule`).
                let j = opt.cost;
                let Some(card) = self.play_rule_card(player, zone, opt.index, 0x80) else { return };
                let Some(c) = self.zone_card(player, 1, j) else { return };
                let takes = self.lab_ix(card).is_some_and(|lix| {
                    let lc = self.db.lab.cards[lix];
                    (0..lc.n_statics).any(|k| {
                        let st = self.db.lab.statics[lc.statics as usize + k as usize];
                        st.kind == 9 && st.rule == 12 && (st.cond == 0 || self.lab_pred(st.cond, player, EMPTY)) && self.card_matches(st.cm, c, false)
                    })
                });
                if !takes || zone == 1 && j == opt.index {
                    return;
                }
                let Some((c, _)) = self.disc_remove(player, j as usize) else { return };
                // From the discard the card being played moves down past the cost card.
                let index = if zone == 1 && j < opt.index { opt.index - 1 } else { opt.index };
                // From the discard, a public zone.
                self.put_bottom(player, c, Kn::BOTH);
                let saved = self.trail.ev_card;
                self.trail.ev_card = c;
                self.note(EV_DISCARD_LEFT, player, EMPTY);
                self.trail.ev_card = saved;
                self.pr_execute(PlayOpt { index, cost: 255, ..opt }, player, true);
                return;
            }
            let rule = opt.cost & 0x7F;
            let perm = 0x80 | rule;
            let st = self.play_rule_card(player, zone, opt.index, perm).and_then(|c| self.self_play_rule(c, rule));
            if let Some(st) = st.filter(|st| st.kind == 9 && st.rule == 13 && st.amount > 0) {
                self.pending = Pending::ShiftCost { zone, index: opt.index, how: opt.how, perm, rule, left: st.amount as u8 };
            } else if st.is_some_and(|st| st.kind == 9 && st.rule == 2) {
                // The card's own plain "for free" rule (play rule 2: Pudge - Controls the
                // Weather's GOOD FRIEND; `pr_options`): played for free (rules 1.5.5.3, 4.3.2.2).
                self.pr_execute(PlayOpt { cost: 255, ..opt }, player, true);
            }
            return;
        }
        // A card from the discard keeps naming its trip there (`Player::hand_ser`): played from
        // there, its earlier trips this turn are its own, not "other" cards (rule 6.1.6).
        // The card is played, so public wherever it comes from; it passes through the hand.
        let taken = match opt.zone {
            1 => self.take_hand_ser(player, opt.index, Out::PUBLIC),
            2 => {
                let taken = self.disc_remove(player, opt.index as usize);
                // Leaving the discard is announced with the card that left (Python `_emit(s,
                // 'discard_left', owner, card=cid)`), as the other discard exits in this path do
                // (SPRING-LOADED's cost card, `pay_shift_cost`, `do_play_rule`): this turn's
                // history row names that card, never card 0 or the card of an earlier event
                // (D18; rules 6.1.11, 7.1.6). No Core reader asks which card left (UNUSUAL
                // TRANSFORMATION, GRAND MACHINATIONS and STROKE OF LUCK only count).
                if let Some((c, _)) = taken {
                    let saved = self.trail.ev_card;
                    self.trail.ev_card = c;
                    self.note(EV_DISCARD_LEFT, player, EMPTY);
                    self.trail.ev_card = saved;
                }
                taken
            }
            _ => (self.dk_len(player) > 0).then(|| (self.dk_take(player, 0, Out::PUBLIC).0, 0)),
        };
        let Some((card, ser)) = taken else { return };
        self.push_hand_ser(player, card, ser, Kn::BOTH);
        let hand = self.players[player as usize].hand_len - 1;
        let saved = self.active;
        self.active = player;
        if opt.drops != 255 {
            self.drops_plan = opt.drops;
        }
        if opt.how == How::Together && opt.singers != 0 {
            self.sing_group(hand, opt.singers);
        } else {
            self.do_play(hand, opt.how, free);
        }
        self.active = saved;
    }

    /// Python `playrule_top` (play_rules.py `start_play_rule`, `play_rule_choices`,
    /// `resume_play_rule`): the player reveals the top card of their deck (or, with
    /// `optional_reveal`, may: either way the choice below follows), then may play it as from hand
    /// (paying, or for free; shifting only when paying) if it matches. Otherwise it goes to the
    /// discard, or to the bottom of the deck.
    /// The player is the controller, or (`recipient: target_owner`) the player of the character
    /// chosen earlier in the ability, even if it left play since.
    fn lab_play_top(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        match self.frame.lk_stage {
            PT_REVEAL => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                if self.dk_len(self.frame.lk_player) == 0 {
                    self.frame.success = 0;
                    return self.rv_done();
                }
                // Revealed or not, the play-or-"Otherwise" choice follows: a declined "may reveal"
                // covers its own sentence only, the others resolve as normal (rules 6.1.4, 6.2.5).
                // Fairy Godmother - Magical Benefactor: "their player may reveal the top card of
                // their deck. If that card is a character or item card, they may play it for free.
                // Otherwise, they put it on the bottom of their deck." (play_rules.py
                // `resume_play_rule`, `playrule_reveal_optional`.)
                // Revealed (`Choose`): both players see the top card. Declined: its player still
                // decides about it, so they look at it alone (7.1.3).
                let player = self.frame.lk_player;
                let see = if self.frame.declined { Kn::only(player) } else { Kn::BOTH };
                self.know_look(player, 0, 1, see, KNOW_DECK);
                self.rv_wait(PR_CHOICE)
            }
            PR_CHOICE => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let player = self.frame.lk_player;
                if self.frame.declined {
                    // To the bottom: followed by whoever saw the top card; to the discard: public.
                    let out = if spec.pr_decline_bottom { Out::unseen(KNOW_DECK) } else { Out::PUBLIC };
                    if let Some((c, kn)) = self.pop_deck(player, out) {
                        if spec.pr_decline_bottom {
                            self.put_bottom(player, c, kn);
                        } else {
                            // play_rules.py `resume_play_rule`: the declined top card goes to the
                            // discard from the deck (`_to_discard(..., [cid], 'deck')`).
                            self.discard_batch(player, &[c], ORIGIN_DECK);
                        }
                    }
                    self.frame.success = 0;
                    return self.rv_done();
                }
                let opts = self.pr_options(&spec, player);
                self.frame.lk_stage = 0;
                if let Some(o) = opts.get(self.frame.choice as usize).copied() {
                    self.pr_execute(o, player, spec.pr_free);
                    self.frame.success = 1;
                }
                Flow::Cont
            }
            _ => {
                let player = if spec.pr_recipient { self.frame.target_owner } else { self.frame.controller };
                if player == EMPTY || self.dk_len(player) == 0 {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_player = player;
                self.frame.lk_who = player;
                // Kristoff's Lute, Dash Parr - Super Fast: "Reveal the top card" (6.1.14.1).
                if !spec.pr_optional_reveal {
                    self.know_look(player, 0, 1, Kn::BOTH, 0);
                }
                self.rv_wait(if spec.pr_optional_reveal { PT_REVEAL } else { PR_CHOICE })
            }
        }
    }

    /// The card this ability chose last (Python `context['target_card']`): the card in
    /// `last_target`, or the card that last left that slot when it is gone (Vine Pod banishes it
    /// first). u16::MAX when nothing was chosen.
    fn last_target_card(&self) -> u16 {
        let t = self.frame.last_target;
        if t == EMPTY || t as usize >= MAX_SLOTS {
            u16::MAX
        } else if self.occupied[t as usize] {
            self.slots[t as usize].card
        } else {
            self.trail.gone[t as usize]
        }
    }

    /// `card` passes the `target_names` / `target_max_cost` test against the chosen card
    /// (play_rules.py `start_play_rule`: `names` = its printed names, cost_patterns.py
    /// `printed_names`; `max_cost` = its cost plus the amount).
    fn pr_target_card_ok(&self, spec: &RevealSpec, card: u16) -> bool {
        let chosen = self.last_target_card();
        if chosen == u16::MAX || chosen as usize >= self.db.cards.len() {
            return false;
        }
        let c = &self.db.cards[chosen as usize];
        let d = &self.db.cards[card as usize];
        if spec.pr_target_names && !(d.has_name(c.name) || (0..c.name_len).any(|i| d.has_name(c.name_ids[i as usize]))) {
            return false;
        }
        if let Some(extra) = spec.pr_target_max {
            if d.cost as i16 > c.cost as i16 + extra as i16 {
                return false;
            }
        }
        true
    }

    /// Python `playrule_instruction` / `play_free` (play_rules.py, resolution.py).
    fn lab_play_rule(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        if self.frame.lk_stage == PR_SINGER_MOVE {
            if !self.rv_resume_ready() {
                return Flow::Wait;
            }
            if !self.frame.declined && self.frame.choice == 1 {
                self.pr_move_singer(self.frame.lk_offset, self.frame.lk_target);
            }
            return self.pr_offer_singer_move();
        }
        if self.frame.lk_stage != PR_CHOICE {
            let player = if spec.pr_recipient {
                // Python `start_play_rule`: `context['target_owner']`, which outlives the target
                // (Chernabog - Unnatural Force shuffles it away first).
                if self.frame.target_owner == EMPTY {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.target_owner
            } else {
                self.frame.controller
            };
            if spec.pr_under_instances {
                // The pile's cards already played this way (`exact_instances` shrinking).
                self.frame.slot_pool = 0;
            }
            if self.pr_options(&spec, player).is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_player = player;
            self.frame.lk_who = player;
            return self.rv_wait(PR_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let player = self.frame.lk_player;
        if self.frame.declined {
            self.frame.success = 0;
            return self.rv_done();
        }
        let opts = self.pr_options(&spec, player);
        self.frame.lk_stage = 0;
        if let Some(o) = opts.get(self.frame.choice as usize).copied() {
            let before = self.occupied;
            // The characters that sang the action resolving now (Python `song_singers`), read
            // before the play: playing a card doesn't change who sang this song.
            let singers = self.trail.singers;
            let queued = self.limbo_n;
            // `PlayOpt` zone 2 is the discard: the serial of the card played from there.
            let played = if o.zone == 2 { self.disc_ser_at(player, o.index as usize) } else { 0 };
            // The card played (`PlayOpt` zones: 1 the hand, 2 the discard, 4 the top of the deck).
            let card = match o.zone {
                1 => self.zone_card(player, 0, o.index),
                2 => self.zone_card(player, 1, o.index),
                _ => (self.dk_len(player) > 0).then(|| self.dk_at(player, 0)),
            };
            self.pr_execute(o, player, spec.pr_free);
            self.frame.success = 1;
            // The play may still wait on its player's choice as this op ends: FOOLS!'s cost cards
            // (`Pending::ShiftCost`) or Sing Together's singers (`Pending::Singers`), after which
            // the card is played from where it waited (`pr_execute`), or where a two-base Duo or
            // Combo Shift enters (`Pending::DuoAt`), after which it enters play. That happens after
            // this op; the instruction's effect goes on from the next one. A step below that reads
            // the card's entry or asks the instruction's next choice can't run as the instruction
            // says while the play waits (1.7.2: the effect resolves in full, in order), so the
            // engine stops there rather than skip it or ask over the waiting decision (D20). No
            // Core card reaches it: every instruction with such a step plays "for free" without
            // shifting (Lady Tremaine - Sinister Socialite and Max Goof - Chart Topper's
            // cleanup_bottom, Sulley & Boo - Scare Buddies' play_all, Mystical Inkcaster's
            // rush_end_banish), where neither FOOLS!, Sing Together nor a two-base Shift is offered
            // (`pr_options`, 6.1.7).
            let waiting = self.pending;
            // play_rules.py `cleanup_bottom` / `route_play_cleanup`: the action played this way goes
            // to the bottom of the deck instead of into the discard when it leaves play (6.5).
            if spec.pr_cleanup_bottom {
                assert!(
                    waiting != Pending::Singers,
                    "lab_play_rule: the song an instruction plays with Sing Together isn't in the Play zone until its singers \
                     are chosen, so its cleanup_bottom (\"on the bottom of your deck instead of into your discard\") can't \
                     reach it (D20)"
                );
                if self.limbo_n > queued {
                    self.limbo[self.limbo_n as usize - 1].bottom = true;
                }
            }
            if spec.pr_under_instances {
                self.pr_use_under(played);
                // play_rules.py `play_all`: the next card that was under the source, while any
                // can still be played.
                if spec.pr_play_all && !self.pr_options(&spec, player).is_empty() {
                    assert!(
                        waiting == Pending::None,
                        "lab_play_rule: play_all would offer the next card over the play still waiting on {waiting:?}, \
                         replacing that decision (D20)"
                    );
                    return self.rv_wait(PR_CHOICE);
                }
                self.frame.slot_pool = 0;
            }
            // play_rules.py `after_play == 'rush_end_banish'`: the played character gains Rush
            // (not while it can't gain Rush, `rule_restricted(…,'gain_Rush')`: Flash - Efficient
            // Clerk; as every grant, `grant_kw`) and a delayed trigger banishes it at the end of
            // the turn. "They" is the character played (6.1.11): a card played into an empty
            // place, or one shifted on top of its base (8.10.1; a two-base Duo or Combo Shift's
            // stack is in its first base's place, `duo_onto`), which a search for a newly occupied
            // place never found (D20; no Core instruction with it may shift: Mystical Inkcaster).
            if spec.pr_rush_end_banish {
                assert!(
                    !matches!(waiting, Pending::ShiftCost { .. } | Pending::DuoAt { .. }),
                    "lab_play_rule: the character an instruction plays hasn't entered play while its play waits on \
                     {waiting:?}, so its rush_end_banish (\"They gain Rush. At the end of your turn, banish them.\") \
                     can't reach it (D20)"
                );
                let entered = match o.how {
                    How::Shift { onto, .. } | How::Duo { a: onto, .. } => Some(onto as usize)
                        .filter(|&s| s < MAX_SLOTS && self.occupied[s] && self.slots[s].owner == player && Some(self.slots[s].card) == card),
                    _ => (0..MAX_SLOTS).find(|s| self.occupied[*s] && !before[*s] && self.slots[*s].owner == player),
                };
                if let Some(s) = entered {
                    self.slots[s].grant_turn |= KW_RUSH & !self.lab_cannot_gain(s as u8);
                    self.slots[s].end_banish = spec.spawn_eff + 1;
                }
            }
            // play_rules.py `after_play == 'singers_move'` (People Gonna Come Here: "If a
            // character sang this song, you may move them to that location for free"): "that
            // location" is the one just played (rule 6.1.11), "them" the characters that sang the
            // song (5.4.4.2). Paid with ink, the song has no singer (`begin_action`), and nothing
            // is asked.
            if spec.pr_singers_move && singers != 0 {
                if let Some(s) = (0..MAX_SLOTS).find(|s| self.occupied[*s] && !before[*s] && self.slots[*s].owner == player && self.is_location(*s as u8)) {
                    self.frame.lk_target = s as u8;
                    self.frame.slot_pool = singers;
                    return self.pr_offer_singer_move();
                }
            }
        }
        Flow::Cont
    }

    /// Python `_offer_singer_move` (play_rules.py): the next character that sang the song (in the
    /// order they entered play, as `sing_with` lists them) that is still in play, still the
    /// controller's, can move (`move_restricted`) and isn't already at the location (rule 4.7.2)
    /// is asked whether to move there: "you may" is a choice made as the effect resolves, one for
    /// each singer (6.1.4). With none left the instruction is done.
    fn pr_offer_singer_move(&mut self) -> Flow {
        let owner = self.frame.controller;
        let location = self.frame.lk_target;
        while self.frame.slot_pool != 0 {
            let pool = self.frame.slot_pool;
            let Some(s) = (0..MAX_SLOTS as u8)
                .filter(|s| pool & (1u64 << s) != 0)
                .min_by_key(|s| if self.occupied[*s as usize] { self.slots[*s as usize].seq } else { 0 })
            else {
                break;
            };
            self.frame.slot_pool &= !(1u64 << s);
            if self.occupied[s as usize]
                && self.slots[s as usize].owner == owner
                && self.is_character(s)
                && !self.move_restricted(s)
                && self.slots[s as usize].at != location
            {
                self.frame.lk_offset = s;
                self.frame.lk_who = owner;
                self.frame.lk_player = owner;
                return self.rv_wait(PR_SINGER_MOVE);
            }
        }
        self.frame.slot_pool = 0;
        self.frame.lk_target = EMPTY;
        self.rv_done()
    }

    /// The singer said yes (Python `resume_play_rule`, `playrule_singer_move`): it moves to the
    /// location for free. "For free" is the move's alternate cost, chosen at once, so no other
    /// cost is paid (rules 4.7.3.2, 1.2.1). It is a move like any other (4.7.4: "the chosen
    /// character moves to the chosen location"): it is noted as moved, so "whenever a character
    /// moves here" sees it (Ring of Stones - Place of Legends). And a move chooses its character
    /// and its location, whatever the effect's words ("them", "that location"; 4.7.1: "A player
    /// can choose only their characters to move. A player can choose only their locations to
    /// move characters to"; 4.7.3.1; docs/RULES-DECISIONS.md section 17; Python
    /// `record_move_choice`): the character, then the location, as `lab_move_free` notes them.
    /// Tod - Knows All the Tricks moved this way is chosen for an action.
    fn pr_move_singer(&mut self, singer: u8, location: u8) {
        let owner = self.frame.controller;
        if (singer as usize) >= MAX_SLOTS
            || (location as usize) >= MAX_SLOTS
            || !self.occupied[singer as usize]
            || !self.occupied[location as usize]
            || self.slots[singer as usize].owner != owner
            || self.slots[location as usize].owner != owner
            || self.move_restricted(singer)
            || self.slots[singer as usize].at == location
        {
            return;
        }
        self.note_chosen(owner, singer);
        self.note_chosen(owner, location);
        self.slots[singer as usize].at = location;
        self.note(EV_MOVED, owner, singer);
    }

    /// The cards that were under the source as it left play (`note_departed`, Python's
    /// `under_instances`), not yet played by this instruction (`Frame::slot_pool`, one bit per
    /// pile position): each card with the discard serial it got as it entered the discard with
    /// it (`Snap::under_ser`). A card is one of them only while it is still that card in the
    /// discard: one that left it, even if it came back (a new card, 7.1.6), or another card with
    /// its name, is not (rules 6.1.11, 6.1.11.1).
    fn pr_under_left(&self) -> Vec<(u16, u16)> {
        let Some(d) = self.departed_snap(self.frame.source) else {
            return Vec::new();
        };
        (0..d.under as usize)
            .filter(|&i| self.frame.slot_pool & (1u64 << i) == 0 && d.under_ser[i] != 0)
            .map(|i| (d.cards[i], d.under_ser[i]))
            .collect()
    }

    /// Mark the pile position of the card with discard serial `ser` as played (`exact_instances`
    /// loses that instance).
    fn pr_use_under(&mut self, ser: u16) {
        let Some(d) = self.departed_snap(self.frame.source) else {
            return;
        };
        if let Some(i) = (0..d.under as usize).find(|&i| ser != 0 && d.under_ser[i] == ser) {
            self.frame.slot_pool |= 1u64 << i;
        }
    }

    /// The discard cards a `recover` may return; "another" leaves out the source's own card once
    /// it has left play (Python compares the exact card): the card its leaving put into the
    /// discard (`source_ser`; rules 6.1.6, 6.1.11.1), found by `Frame::src_seq`, so a later card
    /// that entered and left the same place is never taken for it (7.1.6; D03: Alien - True
    /// Believer's HE HAS BEEN CHOSEN returned itself), and another copy with its name is still
    /// "another" card.
    fn rc_pool(&self, spec: &RevealSpec, player: u8) -> Vec<usize> {
        let p = &self.players[player as usize];
        let mut pool: Vec<usize> =
            (0..p.discard_len as usize).filter(|i| self.card_matches(spec.filter, p.discard[*i], false)).collect();
        let src = self.frame.source;
        if spec.rc_other && src != EMPTY && !self.live_src(src) {
            let ser = self.source_ser();
            if ser != 0 {
                pool.retain(|&i| self.disc_ser_at(player, i) != ser);
            }
        }
        pool
    }

    /// Python `recover`: choose a matching card in the discard and return it (to hand, inkwell or
    /// deck).
    fn lab_recover_choice(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        let player = if spec.side == 1 { 1 - owner } else { owner };
        if self.frame.lk_stage != RC_CHOICE {
            if self.rc_pool(&spec, player).is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_player = player;
            self.frame.lk_who = owner;
            return self.rv_wait(RC_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let i = (self.frame.choice & 0xff) as usize;
        let Some((card, ser)) = self.disc_remove(player, i) else {
            return self.rv_done();
        };
        match op.dest {
            // From the discard, a public zone: both players know where it went.
            2 => self.rv_to_ink(player, card, false, Kn::BOTH),
            6 | 1 => self.put_bottom(player, card, Kn::BOTH),
            _ => {
                // resolution.py `recover`: `recovered_instance`, the card returned (Widow Tweed -
                // Kindly Soul plays "that character" from the hand). It keeps naming its trip to
                // the discard (`Player::hand_ser`, rule 6.1.6).
                let in_hand = self.players[player as usize].hand_len;
                self.push_hand_ser(player, card, ser, Kn::BOTH);
                if self.players[player as usize].hand_len > in_hand {
                    self.frame.rec_hand = in_hand;
                    self.frame.rec_card = card;
                }
            }
        }
        self.note(EV_DISCARD_LEFT, player, EMPTY);
        self.frame.success = 1;
        self.rv_done()
    }

    /// Python `player_choose` / `choose_group` (resolution.py): the named player chooses one
    /// target (or up to `maximum`, in slot order so each group is offered once), seen from their
    /// side; then the inner instructions run on each chosen target. A lone banish is performed on
    /// all the chosen targets at once (`lab_leaves_play_together`).
    fn lab_choose(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        let group = op.kind == OpKind::ChooseGroup;
        if self.frame.pc_ip == self.frame.ip {
            // "Banish up to 2 chosen characters" (Grab Your Bow) is one instruction, performed on
            // every chosen card at once (rule 6.7.2.3), so they leave play together and each one's
            // abilities see the others leave (7.4.3; Python `resume_vm`, `banish_together`).
            // Banished one per slot, the lower slot left alone and missed the rest (Cruella De Vil
            // - Style Icon's OUT OF SEASON, Babyhead - Leader of Sid's Toys' REPLACEMENT PARTS).
            if group && self.frame.group_i == 0 && self.frame.sel_len > 1 && self.lab_leaves_play_together(op) {
                let slots = self.frame.sel[..self.frame.sel_len as usize].to_vec();
                for &slot in &slots {
                    // As `lab_step` for each member: one that has left play has no target (6.1.1).
                    if !self.occupied[slot as usize] {
                        self.frame.lim_unres = true;
                    }
                    self.set_last_target(slot);
                }
                self.banish_together(&slots, &[]);
                self.frame.group_i = self.frame.sel_len;
            }
            let i = self.frame.group_i as usize;
            if i < self.frame.sel_len as usize {
                let slot = self.frame.sel[i];
                self.frame.group_i += 1;
                self.frame.bound = slot;
                self.frame.use_bound = 1;
                self.set_last_target(slot);
                return self.enter_ops(op.child, op.nchild, self.frame.ip);
            }
            self.frame.pc_ip = u16::MAX;
            self.frame.use_bound = 0;
            self.frame.bound = EMPTY;
            self.frame.group_i = 0;
            self.frame.sel_len = 0;
            return Flow::Cont;
        }
        let chooser = if op.side == 2 { 1 - owner } else { owner };
        if self.frame.lk_stage != PC_CHOICE {
            let maximum = if group { op.maximum } else { 1 };
            if group && maximum == 0 {
                self.frame.success = 1;
                return Flow::Cont;
            }
            if self.lab_choice_targets(op.sel, chooser, self.frame.source).is_empty() {
                // No legal choice: this effect resolves with no effect (rule 1.7.7).
                self.frame.lim_unres = true;
                return Flow::Cont;
            }
            self.frame.sel_len = 0;
            self.frame.lk_who = chooser;
            self.frame.lk_player = chooser;
            self.frame.lk_count = maximum.min(8);
            return self.rv_wait(PC_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let slot = self.frame.choice as u8;
            self.note_pick(op, op.sel, chooser, slot);
            let n = self.frame.sel_len as usize;
            if n < self.frame.sel.len() {
                self.frame.sel[n] = slot;
                self.frame.sel_len += 1;
                self.cardnet_note_pick(slot);
            }
            if group && self.frame.sel_len < self.frame.lk_count {
                return self.rv_wait(PC_CHOICE);
            }
        }
        // "Up to N" finished with none chosen: legal (6.1.3), but nothing happens (6.1.1).
        if self.frame.sel_len == 0 {
            self.frame.lim_unres = true;
        }
        self.frame.lk_stage = 0;
        self.frame.pc_ip = self.frame.ip;
        self.frame.group_i = 0;
        self.lab_choose(op)
    }

    /// Python `leaves_play_together` (resolution.py): whether a `choose_group`'s instructions for
    /// each chosen card are one banish of that card, the form in which several chosen cards leave
    /// play (Grab Your Bow is the Core catalog's only `choose_group` or `group` whose instruction
    /// makes a card leave play). Other instructions still run once per chosen card.
    fn lab_leaves_play_together(&self, op: LabOp) -> bool {
        if op.nchild != 1 {
            return false;
        }
        let Some(child) = self.db.lab.ops.get(op.child as usize).copied() else {
            return false;
        };
        child.kind == OpKind::Banish && child.sel == 0 && !child.ref_last && !child.ref_subject && child.pred == 0 && child.flags & (1 << 5) == 0
    }

    /// Python `zone_conditional_return` (zone_rules.py): choose `count` characters of yours (all
    /// of them when fewer); if one of them costs at most `maximum` (`max_any_cost`), return all
    /// the chosen ones to their hand (Un Poco Loco). Chosen in slot order here, any order there.
    fn lab_conditional_return(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != ZCR_CHOICE {
            let pool = self.zcr_pool();
            if pool.is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.sel_len = 0;
            self.frame.lk_who = owner;
            self.frame.lk_player = owner;
            self.frame.lk_count = op.count.max(1).min(pool.len() as u8).min(8);
            return self.rv_wait(ZCR_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let slot = self.frame.choice as u8;
            self.note_pick(op, op.sel, owner, slot);
            let n = self.frame.sel_len as usize;
            if n < self.frame.sel.len() {
                self.frame.sel[n] = slot;
                self.frame.sel_len += 1;
                self.cardnet_note_pick(slot);
            }
            if self.frame.sel_len < self.frame.lk_count && !self.zcr_options().is_empty() {
                return self.rv_wait(ZCR_CHOICE);
            }
        }
        let chosen: Vec<u8> = self.frame.sel[..self.frame.sel_len as usize].to_vec();
        self.frame.sel_len = 0;
        let cheap = chosen
            .iter()
            .any(|&s| self.occupied[s as usize] && self.db.cards[self.slots[s as usize].card as usize].cost <= op.maximum);
        if cheap {
            // Python `remove_batch(rows, 'hand')`: they leave play together (7.4.3).
            self.bounce_batch(&chosen);
        }
        self.frame.success = cheap as u8;
        self.rv_done()
    }

    /// zone_rules.py `zone_permanent_choice` (`start_zone`, then `zone_permanent_pick`): the
    /// chooser picks `count` matching cards in play one at a time (all of them when fewer match,
    /// 6.1.2; "up to" lets them stop at any number, 0 included, 6.1.3), then the chosen cards leave
    /// play together for the destination (batch_rules.py `remove_batch`, 7.4.3). The chooser is the
    /// controller, or with `chooser_side` the active or the nonactive player, among their own
    /// characters (Escape Plan: "Each player chooses 2 of their characters …"; the active player
    /// acts first, 6.7.6). An opposing card with Ward can't be chosen (8.15.1). A card returned this
    /// way earns `reward_lore` (Family Fishing Pole: "Return chosen exerted character of yours to
    /// your hand to gain 2 lore", [A] to [B], 6.1.5.1), and a returned Hero runs the reward
    /// operations (Super Relocation Program: "If you returned a Hero character this way, draw 2").
    fn lab_permanent_choice(&mut self, op: LabOp) -> Flow {
        let spec = self.rv_spec(op.ext).unwrap_or_default();
        if self.frame.lk_stage == ZS_ORDER {
            if !self.rv_resume_ready() {
                return Flow::Wait;
            }
            if self.dk_order_pick() {
                return Flow::Wait;
            }
            return self.mb_next();
        }
        if self.frame.lk_stage != PCH_PICK {
            let player = match spec.zt_chooser {
                1 => self.active,
                2 => 1 - self.active,
                _ => self.frame.controller,
            };
            let pool: Vec<u8> = self
                .lab_targets(op.sel, player, self.frame.source)
                .into_iter()
                .filter(|s| self.lab_choosable(*s, player))
                .collect();
            if pool.is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.slot_pool = pool.iter().fold(0u64, |m, s| m | (1u64 << s));
            self.frame.sel_len = 0;
            self.frame.lk_who = player;
            self.frame.lk_player = player;
            self.frame.lk_count = spec.zt_count.max(1).min(pool.len() as u8).min(8);
            return self.rv_wait(PCH_PICK);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let slot = self.frame.choice as u8;
            self.note_pick(op, op.sel, self.frame.lk_player, slot);
            let n = self.frame.sel_len as usize;
            if n < self.frame.sel.len() {
                self.frame.sel[n] = slot;
                self.frame.sel_len += 1;
                self.cardnet_note_pick(slot);
            }
            if self.frame.sel_len < self.frame.lk_count {
                return self.rv_wait(PCH_PICK);
            }
        }
        let chosen: Vec<u8> =
            self.frame.sel[..self.frame.sel_len as usize].iter().copied().filter(|s| self.occupied[*s as usize]).collect();
        self.frame.sel_len = 0;
        self.frame.slot_pool = 0;
        self.frame.lk_stage = 0;
        // Python reads the classifications before the cards move (live ones: `classifications`).
        let hero = spec.pc_class != 0 && chosen.iter().any(|s| self.slot_has_class(*s, spec.pc_class));
        self.frame.success = (!chosen.is_empty()) as u8;
        match op.dest {
            2 => self.ink_batch(&chosen, spec.exerted),
            // zone_rules.py `zone_permanent_pick` sends a bottom destination through
            // `_zone_prepare_mass_bottom` (no reward there): the cards leave together and each
            // player orders theirs. No Core card's zone_permanent_choice goes to the bottom today
            // (all seven go to the hand or an inkwell), so this keeps the two engines' paths alike.
            1 => return self.mass_bottom(&chosen),
            _ => self.bounce_batch(&chosen),
        }
        if !chosen.is_empty() && spec.reward_lore > 0 {
            self.gain_lore(self.frame.controller, spec.reward_lore as i16);
        }
        if hero && op.nchild > 0 {
            return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
        }
        Flow::Cont
    }

    /// The `PCH_PICK` choices (Python `required_group_choices`): a pool card not chosen yet, after
    /// the last one chosen, so each set comes up once; an exact count leaves enough cards for the
    /// picks still owed, "up to" may finish at any time.
    fn pch_moves(&self, out: &mut MoveList) {
        let up_to = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).is_some_and(|sp| sp.zt_up_to);
        if up_to {
            out.push(Move::Decline);
        }
        let chosen = &self.frame.sel[..self.frame.sel_len as usize];
        if self.frame.sel_len < self.frame.lk_count {
            let last = chosen.last().copied();
            let owed = (self.frame.lk_count - self.frame.sel_len) as usize;
            let pool: Vec<u8> = (0..MAX_SLOTS as u8)
                .filter(|s| {
                    self.frame.slot_pool & (1u64 << s) != 0
                        && self.occupied[*s as usize]
                        && !chosen.contains(s)
                        && last.map_or(true, |l| *s > l)
                })
                .collect();
            for (k, s) in pool.iter().enumerate() {
                if up_to || pool.len() - k >= owed {
                    out.push(Move::Choose(*s as u16));
                }
            }
        }
        if out.len == 0 {
            out.push(Move::Decline);
        }
    }

    /// linked_rules.py `linked_family` (The Family Scattered: "Chosen opponent chooses 3 of their
    /// characters and returns one of those cards to their hand, puts one on the bottom of their
    /// deck, and puts one on the top of their deck"). The opponent chooses `maximum` characters of
    /// theirs (all of them when they have fewer: as much as possible, 6.1.2), then names the one
    /// for each destination in the order written, hand, then bottom, then top (6.1.2). Each card
    /// leaves play as it is named (`linked_family_resume` moves one card at a time, 7.4.3), and a
    /// stack put on the deck is ordered by its player (resolution.py `bottom_deck` / `top_deck`,
    /// `order_limbo`; 7.2.3.1). It used to do nothing.
    fn lab_linked_family(&mut self, op: LabOp) -> Flow {
        let chooser = 1 - self.frame.controller;
        match self.frame.lk_stage {
            FAM_PICK => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                if !self.frame.declined {
                    let slot = self.frame.choice as u8;
                    self.note_pick(op, op.sel, chooser, slot);
                    let n = self.frame.sel_len as usize;
                    if n < self.frame.sel.len() {
                        self.frame.sel[n] = slot;
                        self.frame.sel_len += 1;
                        self.cardnet_note_pick(slot);
                    }
                    if self.frame.sel_len < self.frame.lk_count {
                        return self.rv_wait(FAM_PICK);
                    }
                }
                self.frame.lk_step = 0;
                self.fam_next()
            }
            FAM_DEST => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let slot = self.frame.choice as u8;
                let n = self.frame.sel_len as usize;
                if let Some(i) = self.frame.sel[..n].iter().position(|s| *s == slot) {
                    self.frame.sel.copy_within(i + 1..n, i);
                    self.frame.sel_len -= 1;
                }
                let step = self.frame.lk_step;
                self.frame.lk_step += 1;
                if self.frame.declined || slot as usize >= MAX_SLOTS || !self.occupied[slot as usize] {
                    return self.fam_next();
                }
                if step == 0 {
                    self.bounce(slot);
                    return self.fam_next();
                }
                let ordering = if step == 1 { self.bottom_deck(slot) } else { self.top_deck(slot) };
                if ordering {
                    return Flow::Wait;
                }
                self.fam_next()
            }
            ZS_ORDER => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                if self.dk_order_pick() {
                    return Flow::Wait;
                }
                self.fam_next()
            }
            _ => {
                let pool: Vec<u8> = (0..MAX_SLOTS as u8)
                    .filter(|s| self.occupied[*s as usize] && self.slots[*s as usize].owner == chooser && self.is_character(*s))
                    .collect();
                if pool.is_empty() {
                    return Flow::Cont;
                }
                self.frame.slot_pool = pool.iter().fold(0u64, |m, s| m | (1u64 << s));
                self.frame.sel_len = 0;
                self.frame.lk_who = chooser;
                self.frame.lk_player = chooser;
                self.frame.lk_count = op.maximum.max(1).min(pool.len() as u8).min(8);
                self.rv_wait(FAM_PICK)
            }
        }
    }

    /// The Family Scattered's next destination (hand, bottom, top), while chosen cards are left.
    fn fam_next(&mut self) -> Flow {
        if self.frame.sel_len == 0 || self.frame.lk_step >= 3 {
            self.frame.sel_len = 0;
            self.frame.slot_pool = 0;
            return self.rv_done();
        }
        let chooser = 1 - self.frame.controller;
        self.frame.lk_who = chooser;
        self.frame.lk_player = chooser;
        self.rv_wait(FAM_DEST)
    }

    /// zone_rules.py `zone_mass_move` to the bottom (`_zone_prepare_mass_bottom`; Under the Sea:
    /// "Put all opposing characters with 2 ¤ or less on the bottom of their players' decks in any
    /// order"). Every match leaves play at once and nothing is chosen (6.1.3, 7.4.3); each card goes
    /// with the cards under it to the bottom of its player's deck, and that player orders them, the
    /// active player's cards first (7.2.3 and its example, 7.2.3.1: the stacks may be mixed). Only
    /// one character used to go.
    fn lab_mass_bottom(&mut self, op: LabOp) -> Flow {
        if self.frame.lk_stage == ZS_ORDER {
            if !self.rv_resume_ready() {
                return Flow::Wait;
            }
            if self.dk_order_pick() {
                return Flow::Wait;
            }
            return self.mb_next();
        }
        let slots = self.lab_targets(op.sel, self.frame.controller, self.frame.source);
        self.mass_bottom(&slots)
    }

    /// zone_rules.py `_zone_prepare_mass_bottom`: the cards in `slots` leave play together (each
    /// announced before any moves, 7.4.3) for the bottom of their players' decks, each with the
    /// cards under it, and each player orders theirs (`mb_next`, `ZS_ORDER`).
    fn mass_bottom(&mut self, slots: &[u8]) -> Flow {
        let slots: Vec<u8> = slots.iter().copied().filter(|s| *s != EMPTY && self.occupied[*s as usize]).collect();
        // Faceup cards are followed by both (7.2.3); a facedown one only by whoever knew it, its
        // owner at its place, through the owner's ordering (knowledge.rs, `know_stack_out`).
        let rows: Vec<(u8, Vec<(u16, bool, Kn)>)> =
            slots.iter().map(|s| (self.slots[*s as usize].owner, self.know_stack_out(*s, Out::unseen(KNOW_DECK), true))).collect();
        for &s in &slots {
            self.announce_leave(s);
        }
        for &s in &slots {
            self.vacate(s);
        }
        let mut counts = [0u8; 2];
        for (owner, cards) in rows {
            let k = if owner == self.active { 0 } else { 1 };
            for (c, _, kn) in cards {
                self.put_bottom(owner, c, kn);
                counts[k] = counts[k].saturating_add(1);
            }
        }
        self.frame.lk_quota = counts;
        self.frame.lk_step = 0;
        self.mb_next()
    }

    /// The next group of a mass move to the bottom to order (the active player's, then the
    /// other's; a single card needs no order).
    fn mb_next(&mut self) -> Flow {
        while self.frame.lk_step < 2 {
            let k = self.frame.lk_step as usize;
            self.frame.lk_step += 1;
            let seat = if k == 0 { self.active } else { 1 - self.active };
            let n = self.frame.lk_quota[k] as usize;
            let offset = self.dk_len(seat).saturating_sub(n);
            if self.order_block(seat, offset, n) {
                return Flow::Wait;
            }
        }
        self.frame.lk_quota = [0; 2];
        self.rv_done()
    }

    /// The characters `zone_conditional_return` may choose: the controller's own.
    fn zcr_pool(&self) -> Vec<u8> {
        let owner = self.frame.controller;
        (0..MAX_SLOTS as u8).filter(|s| self.occupied[*s as usize] && self.slots[*s as usize].owner == owner && self.is_character(*s)).collect()
    }

    /// The next character to choose: after the last one, leaving enough for the rest, since
    /// exactly that many are chosen.
    fn zcr_options(&self) -> Vec<u8> {
        let chosen = &self.frame.sel[..self.frame.sel_len as usize];
        let last = chosen.last().copied();
        let left = self.frame.lk_count.saturating_sub(self.frame.sel_len) as usize;
        let pool: Vec<u8> = self.zcr_pool().into_iter().filter(|s| !chosen.contains(s) && last.map_or(true, |l| *s > l)).collect();
        pool.iter().enumerate().filter(|(k, _)| pool.len() - k >= left).map(|(_, s)| *s).collect()
    }

    /// Python `damage_choose_group` (damage_rules.py): up to `maximum` chosen characters or
    /// locations (at least `take`, its `minimum`), one at a time in slot order, then each takes
    /// the damage (The Mob Song, Robin Hood - Ephemeral Archer).
    fn lab_damage_group(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != DG_CHOICE {
            let pool = self.dg_pool(op);
            let maximum = op.maximum.min(pool.len() as u8).min(8);
            if maximum == 0 {
                self.frame.success = 1;
                return Flow::Cont;
            }
            self.frame.sel_len = 0;
            self.frame.lk_who = owner;
            self.frame.lk_player = owner;
            self.frame.lk_count = maximum;
            return self.rv_wait(DG_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let slot = self.frame.choice as u8;
            self.note_pick(op, op.sel, owner, slot);
            let n = self.frame.sel_len as usize;
            if n < self.frame.sel.len() {
                self.frame.sel[n] = slot;
                self.frame.sel_len += 1;
                self.cardnet_note_pick(slot);
            }
            if self.frame.sel_len < self.frame.lk_count {
                return self.rv_wait(DG_CHOICE);
            }
        }
        let chosen: Vec<u8> = self.frame.sel[..self.frame.sel_len as usize].to_vec();
        self.frame.sel_len = 0;
        let amount = self.lab_amount(op).max(0) as u8;
        let put = op.method == 1;
        for s in chosen {
            self.lab_hurt(s, amount, put);
        }
        self.frame.success = 1;
        self.rv_done()
    }

    /// damage_rules.py `damage_banish_group`. The Leviathan - Guardian of Atlantis, IT'S A
    /// MACHINE!: "When you play this character, if 2 or more cards were put into your discard this
    /// turn, you may banish any number of chosen opposing characters with total ¤ 10 or less" (the
    /// "if" is checked as the ability resolves, 6.2.4, by `begin_lab_from`; the "may" is the
    /// effect's own, 6.1.4). The controller chooses the characters one at a time, in slot order so
    /// that each set is offered once (`bb_choices`, `BB_CHOICE`); each pick is a choice
    /// (`note_pick`: Flynn Rider - High-Climbing Rogue listens). The choice may finish at any time
    /// its requirement allows: "any number" includes none (6.1.3: "'Up to' includes 0 as a legal
    /// choice"). Finishing banishes the chosen characters together, so their abilities see each
    /// other leave (rules 7.4.3, 6.7.2.3; Python `remove_batch`). A banish places no damage counter
    /// (1.9.2: only dealing, putting or moving damage does). With no character to choose there is
    /// no choice to make (Python `start_damage` doesn't pause). The picks are kept in
    /// `Frame::slot_pool`, one bit per slot: "any number" can be more than the 8 `Frame::sel`
    /// holds (ten 1-¤ characters, or any number of 0-¤ ones). Moves: `Choose(slot)` picks,
    /// `Decline` finishes. It used to put 1 damage on every opposing character, Ward ones
    /// included, and banish the ones that damage made lethal, one at a time, with no choice and no
    /// ¤ total.
    fn lab_budget_banish(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != BB_CHOICE {
            self.frame.slot_pool = 0;
            if self.bb_choices(op).0.is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_who = owner;
            self.frame.lk_player = owner;
            return self.rv_wait(BB_CHOICE);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let pick = self.frame.choice;
            if (pick as usize) < MAX_SLOTS && self.bb_choices(op).0.contains(&(pick as u8)) {
                self.note_pick(op, op.sel, owner, pick as u8);
                self.frame.slot_pool |= 1u64 << pick;
            }
            return self.rv_wait(BB_CHOICE);
        }
        let mask = std::mem::take(&mut self.frame.slot_pool);
        let mut chosen: Vec<u8> = (0..MAX_SLOTS as u8).filter(|&s| mask & (1u64 << s) != 0 && self.occupied[s as usize]).collect();
        // Python's batch is in the order chosen, its canonical order: the order they came into
        // play (`Perm::seq`), as `lab_stat_group_banish` orders its batch.
        chosen.sort_by_key(|&s| (self.slots[s as usize].owner, self.slots[s as usize].seq));
        self.frame.success = !chosen.is_empty() as u8;
        self.banish_together(&chosen, &[]);
        self.rv_done()
    }

    /// `lab_budget_banish`'s choice as it stands (damage_rules.py `damage_choices` for
    /// `damage_banish_group`): the characters that may be chosen next, and whether the choice may
    /// finish now.
    /// - A character may be chosen if it matches the op's selector and isn't an opposing one with
    ///   Ward (8.15.1: "Your opponents can't choose this card when resolving an effect";
    ///   `lab_choice_targets`), and its ¤ fits in what the total still allows (the op's `amount`,
    ///   `parse_op`'s `budget`).
    /// - The total is of the characters' current ¤, a negative ¤ counting as 0 (6.6.2: it "counts
    ///   as having a Strength of 0 except for the purpose of applying modifiers"). The Wilds
    ///   Unknown release notes Q&A on this card says the same (current ¤, below 0 "considered to be
    ///   0 for this calculation"; not pinned in references/, known issue H01).
    /// - A character that its opponents must choose if able (John Smith - Undaunted Protector's DO
    ///   YOUR WORST: "Opponents must choose this character for actions and abilities if able"; card
    ///   text over the rules, 1.2.1; 6.7.3, example A; `required_ids`) is chosen while it fits: the
    ///   choice may finish only once one such character is chosen (either of two, 6.7.3 example B),
    ///   and any other pick is legal only if one of them can still be chosen after it, at a later
    ///   slot and within the ¤ that pick leaves. `required_group_choices` counts picks, not ¤, so
    ///   it can't tell whether one still fits.
    fn bb_choices(&self, op: LabOp) -> (Vec<u8>, bool) {
        let owner = self.frame.controller;
        let budget = self.lab_amount(op);
        let value = |s: u8| self.strength_of(s).max(0);
        let pool: Vec<u8> = self.lab_choice_targets(op.sel, owner, self.frame.source).into_iter().filter(|&s| value(s) <= budget).collect();
        let chosen = self.frame.slot_pool;
        let picked = |s: u8| chosen & (1u64 << s) != 0;
        let required = self.required_ids(&pool, owner);
        let satisfied = required.is_empty() || required.iter().any(|&r| picked(r));
        let spent: i16 = (0..MAX_SLOTS as u8).filter(|&s| picked(s) && self.occupied[s as usize]).map(value).sum();
        let left = budget - spent;
        let last = (chosen != 0).then(|| (63 - chosen.leading_zeros()) as u8);
        let picks = pool
            .iter()
            .copied()
            .filter(|&s| {
                last.map_or(true, |l| s > l)
                    && value(s) <= left
                    && (satisfied || required.contains(&s) || required.iter().any(|&r| r > s && value(r) <= left - value(s)))
            })
            .collect();
        (picks, satisfied)
    }

    /// linked_rules.py `linked_heal_spread` (I'm Never Not by Your Side: "Remove up to 4 damage
    /// total from any number of your characters. You gain 1 lore for each 1 damage removed this
    /// way."): the player gives characters of theirs an amount each, from 0 to the damage on it and
    /// at most the total still left (`vm_linked_heal`, each one a pick, `note_pick`), then finishes
    /// (`vm_linked_finish`). The damage is then removed from all of them together, each one healed
    /// is announced, and the player gains `amount` (`lore_per_damage`) lore for each 1 removed,
    /// which is also `removed_damage`. Characters come up in slot order after the last one given an
    /// amount, so each set of amounts is offered once. `sel` holds one entry per 1 damage given.
    /// Moves: `Choose(slot | amount << 8)`, `Decline` finishes. It used to remove nothing.
    fn lab_heal_spread(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != LHS_PICK {
            self.frame.sel_len = 0;
            self.frame.lk_step = 0;
            self.frame.lk_who = owner;
            self.frame.lk_count = op.maximum.min(self.frame.sel.len() as u8);
            return self.rv_wait(LHS_PICK);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let slot = (self.frame.choice & 0xff) as u8;
            let amount = ((self.frame.choice >> 8) as u8).min(self.frame.lk_count);
            // linked_rules.py `vm_linked_heal` -> `record_chosen`: a pick, chosen only when the
            // text chooses it (`note_pick`). "Any number of your characters" never says "choose"
            // or "chosen", and no rule makes it a choice: a selection, not a choice
            // (docs/RULES-DECISIONS.md section 17; the glossary's "requirement", 6.1.3.1 Example A,
            // 6.7.3, 8.15.2), so Tod - Knows All the Tricks given an amount, 0 included, is not
            // chosen for the action.
            self.note_pick(op, op.sel, owner, slot);
            for _ in 0..amount {
                let n = self.frame.sel_len as usize;
                self.frame.sel[n] = slot;
                self.frame.sel_len += 1;
                self.cardnet_note_pick(slot);
            }
            self.frame.lk_count -= amount;
            self.frame.lk_step = slot + 1;
            return self.rv_wait(LHS_PICK);
        }
        let given: Vec<u8> = self.frame.sel[..self.frame.sel_len as usize].to_vec();
        self.frame.sel_len = 0;
        self.frame.lk_step = 0;
        let mut rows: Vec<(u8, u8)> = Vec::new();
        for s in given {
            match rows.iter_mut().find(|r| r.0 == s) {
                Some(r) => r.1 += 1,
                None => rows.push((s, 1)),
            }
        }
        let mut removed = 0u8;
        let mut healed = Vec::new();
        for (s, n) in rows {
            if self.occupied[s as usize] {
                let actual = n.min(self.slots[s as usize].damage);
                self.slots[s as usize].damage -= actual;
                removed = removed.saturating_add(actual);
                if actual > 0 {
                    healed.push((s, actual));
                }
            }
        }
        // `_emit(s, 'healed', owner, b, amount=amount, by_owner=owner)`: the player removed the
        // damage (Grand Pabbie - Oldest and Wisest; Julieta's Arepas' "if you removed damage this
        // turn"), one event per character with that character's amount (Isabela Madrigal -
        // Caring Cultivator counts each, 1.9.2.3, 6.1.8).
        for (s, actual) in healed {
            self.note_removed(owner, s, actual);
        }
        self.frame.removed = removed;
        self.gain_lore(owner, removed as i16 * op.amount);
        self.rv_done()
    }

    /// The cards `damage_choose_group` may choose (damage_rules.py `start_damage`:
    /// `targets(chosen=True, required=False)`): an opposing card with Ward can't be chosen (rule
    /// 8.15.1), and with `exclude_event_subject` neither can the character the triggering event
    /// was about (Wasabi - Called into Battle, Mulan - Elite Archer: the character dealt damage in
    /// the challenge isn't one of the "other chosen characters", rules 6.1.2, 6.1.6).
    fn dg_pool(&self, op: LabOp) -> Vec<u8> {
        let owner = self.frame.controller;
        // Only the event's own card is left out: a card later put into its slot is another card
        // (7.1.6; `event_subject`).
        let subject = if op.exclude_subject { self.event_subject() } else { EMPTY };
        let mut pool = self.lab_targets(op.sel, owner, self.frame.source);
        pool.retain(|s| *s != subject && self.lab_choosable(*s, owner));
        pool
    }

    /// Python `heal` with a target: remove any amount from 0 to the card's number (capped by the
    /// damage there; "'Up to' includes 0", rule 6.1.3); "remove all" is handled elsewhere. A
    /// `name_amount` (names in `filt`, amount in `maximum`: `parse_op`; resolution.py
    /// `healing_maximum`) replaces the number when the chosen character, as the effect resolves,
    /// has one of those names (6.5.1.1, 6.5.3): Darkwing's Chair Set removes up to 4 instead of 2
    /// from a character named Darkwing Duck, Darkwing Duck & Launchpad included (every name of the
    /// card counts, 5.2.6.1). The Rust engine used to ignore it and offer at most 2.
    fn lab_heal(&mut self, op: LabOp, slot: u8) -> Flow {
        if self.frame.lk_stage != HEAL_AMT {
            if slot == EMPTY || !self.occupied[slot as usize] {
                self.frame.success = 0;
                return Flow::Cont;
            }
            let card = self.slots[slot as usize].card;
            let names = self.db.lab.filts.get(op.filt as usize).filter(|_| op.filt != 0).map(|f| [f.name_id, f.name2]);
            let named = names.is_some_and(|n| n.iter().any(|&name| self.has_card_name(card, name)));
            let amount = if named { op.maximum as i16 } else { self.lab_amount(op) };
            let max = (amount.max(0) as u8).min(self.slots[slot as usize].damage);
            if max == 0 {
                self.frame.removed = 0;
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_target = slot;
            self.frame.lk_count = max;
            self.frame.lk_who = self.frame.controller;
            return self.rv_wait(HEAL_AMT);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let target = self.frame.lk_target;
        self.frame.lk_target = EMPTY;
        let n = (self.frame.choice as u8).min(self.frame.lk_count);
        if target != EMPTY && self.occupied[target as usize] {
            let n = n.min(self.slots[target as usize].damage);
            self.slots[target as usize].damage -= n;
            self.frame.removed = n;
            self.frame.success = (n > 0) as u8;
            if n > 0 {
                self.note_removed(self.frame.controller, target, n);
            }
        }
        self.rv_done()
    }

    /// Python `move_damage`: from the chosen character to another chosen character (never the
    /// same one, 1.9.2.4), any amount up to the number, or exactly it.
    fn lab_move_damage(&mut self, op: LabOp, slot: u8) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        match self.frame.lk_stage {
            MD_TO | MD_AMT => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                if self.frame.lk_stage == MD_TO {
                    let dest = self.frame.choice as u8;
                    // The destination is chosen when the text chooses it (Mim's Malice: "to chosen
                    // opposing character"), not when it is "this character" (Luisa Madrigal - No
                    // Pressure: "to this character", `dest_sel` self-only): `note_pick`. Moving
                    // damage is no move of a character (4.7).
                    self.note_pick(op, op.dest_sel, owner, dest);
                    self.frame.lk_step = dest;
                    let origin = self.frame.lk_target;
                    // "Move all damage from X": every counter on X, the chosen origin (rule
                    // 1.9.2.4; engine.py `_choices`). Otherwise the number, capped by X's damage.
                    let on_origin = self.slots[origin as usize].damage;
                    let cap = if spec.md_all { on_origin } else { (self.lab_amount(op).max(0) as u8).min(on_origin) };
                    self.frame.lk_count = cap;
                    if spec.md_exact || cap == 0 {
                        return self.md_execute(cap);
                    }
                    return self.rv_wait(MD_AMT);
                }
                let n = (self.frame.choice as u8).min(self.frame.lk_count);
                self.md_execute(n)
            }
            _ => {
                if slot == EMPTY || !self.occupied[slot as usize] {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                // engine.py `_choices` for move_damage: the destination is chosen too (no Ward).
                if !self.md_destinations(op).iter().any(|d| *d != slot) {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_target = slot;
                self.frame.lk_who = owner;
                self.rv_wait(MD_TO)
            }
        }
    }

    fn md_execute(&mut self, n: u8) -> Flow {
        let origin = self.frame.lk_target;
        let dest = self.frame.lk_step;
        self.frame.lk_target = EMPTY;
        self.frame.lk_step = 0;
        if origin != EMPTY && self.occupied[origin as usize] && dest != EMPTY && self.occupied[dest as usize] {
            let amount = n.min(self.slots[origin as usize].damage);
            self.slots[origin as usize].damage -= amount;
            if amount > 0 {
                self.note_removed(self.frame.controller, origin, amount);
                self.lab_hurt(dest, amount, true);
            }
            self.frame.removed = amount;
            self.frame.success = (amount > 0) as u8;
        } else {
            self.frame.success = 0;
        }
        self.rv_done()
    }

    /// Python `_movement_locations`: the owner's locations allowed by the instruction.
    fn mv_locations(&self, spec: &RevealSpec, owner: u8, character: u8) -> Vec<u8> {
        self.mv_locations_from(spec, owner, character, self.frame.source)
    }

    fn mv_locations_from(&self, spec: &RevealSpec, owner: u8, character: u8, src: u8) -> Vec<u8> {
        let event = if spec.mv_ref_event { self.mv_event_location() } else { EMPTY };
        (0..MAX_SLOTS as u8)
            .filter(|s| {
                self.occupied[*s as usize]
                    && self.slots[*s as usize].owner == owner
                    && self.is_location(*s)
                    && (spec.mv_loc == 0 || self.lab_slot_ok(spec.mv_loc, *s, src, owner))
                    && (!spec.mv_ref_source || *s == src)
                    && (!spec.mv_ref_event || *s == event)
                    // "from here to another location" (movement_rules.py `move_from_here`).
                    && (!spec.mv_here || *s != src)
                    && (!spec.mv_diff || character == EMPTY || self.slots[character as usize].at != *s)
            })
            .collect()
    }

    /// Python `_movement_locations` with `location_reference: event`: the event's `location` (where
    /// its card was: Goofy - Set for Adventure's "that location") or else the event's own card (the
    /// location just played: Carl Fredricksen - On the Move's MOVING PARTNER), recorded when the
    /// ability triggered (`EvFacts::loc`). "That location" is the one the trigger named (6.1.11),
    /// even if the event's card has since moved or left play; it can be moved to only while that
    /// same location is still in play (4.7.1).
    fn mv_event_location(&self) -> u8 {
        let ev = self.frame.ev;
        if ev.loc != EMPTY && self.is_location(ev.loc) && self.slots[ev.loc as usize].seq == ev.loc_seq {
            ev.loc
        } else {
            EMPTY
        }
    }

    /// The location this ability's move chose is "that location" for its later draw (Touch the
    /// Sky; `Frame::moved_loc`), with the `Perm::seq` of the card there (`moved_loc_seq`), so that a
    /// location entering that place afterwards is never taken for it (7.1.6).
    fn set_moved_loc(&mut self, location: u8) {
        self.frame.moved_loc = location;
        self.frame.moved_loc_seq = if location != EMPTY && (location as usize) < MAX_SLOTS && self.occupied[location as usize] {
            self.slots[location as usize].seq
        } else {
            u16::MAX
        };
    }

    /// Python `_movement_complete` for one character: rule 4.7.2, "If a player chooses to move a
    /// character to a location and that character is already at that location, the move doesn't
    /// happen" (no "moved" event, the instruction isn't complete). The chosen location is still
    /// "that location" for what follows (`context['moved_location']`: Touch the Sky's draw).
    fn mv_move_one(&mut self, owner: u8, character: u8, location: u8) {
        self.set_moved_loc(location);
        if character != EMPTY
            && self.occupied[character as usize]
            && self.occupied[location as usize]
            && self.slots[character as usize].at != location
        {
            self.slots[character as usize].at = location;
            self.note(EV_MOVED, owner, character);
            self.frame.success = 1;
        } else {
            self.frame.success = 0;
        }
    }

    /// Whether the first instruction of a costless "Once during your turn, you may [A] …" ability
    /// on `slot` can be done now: the ink for "you may pay N ⬡ to …" (Pongo - Determined Father,
    /// Kronk - Meat Hut Cook, Magical Hunny Staff), a card for "you may discard a card to …"
    /// (Rapunzel - Escaping the Tower, Angel - Experiment 624, Goliath - Transformed Warrior), a
    /// legal move for "you may move …" (HeiHei - At the Crosswalk, Carl's House - Flying High).
    /// Using such an ability is choosing to do [A] (8.4.1, the same "Once during your turn, you
    /// may pay N ⬡ to …" shape as Boost): when [A] can't be done the use would resolve with no
    /// effect (6.1.4.1, 6.1.5.1, 1.7.7) and change nothing, so it isn't offered. Python
    /// `costless_activation_usable` (engine.py).
    ///
    /// These are activated abilities (1.6.1) whose [A] is their cost (1.6.1.2: "a cost and an effect
    /// that occurs if that cost is paid"); a cost must be paid in full to use the ability (1.5.2,
    /// 4.4.3.4). That holds for an ink payment and equally for a discard (Angel, Goliath, Rapunzel) or a
    /// move (Carl's House, HeiHei). See docs/RULES-DECISIONS.md.
    pub(crate) fn act_first_step_possible(&self, slot: u8, eff: LabEffect) -> bool {
        let Some(op) = self.db.lab.ops.get(eff.ops as usize).copied() else {
            return true;
        };
        let owner = self.slots[slot as usize].owner;
        match op.kind {
            OpKind::Pay => self.can_pay(owner, op.amount.max(0) as u8),
            OpKind::DiscardPayment | OpKind::DiscardForDamage => {
                let p = &self.players[owner as usize];
                (0..p.hand_len).any(|i| self.lab_card_ok(op.filt, p.hand[i as usize]))
            }
            OpKind::MoveFree if op.ext != 0 => {
                let Some(spec) = self.rv_spec(op.ext) else { return true };
                let chars: Vec<u8> = if spec.mv_self {
                    if self.occupied[slot as usize] && !self.move_restricted(slot) { vec![slot] } else { Vec::new() }
                } else {
                    self.lab_targets(spec.sel, owner, slot)
                        .into_iter()
                        .filter(|s| self.is_character(*s) && !self.move_restricted(*s))
                        .collect()
                };
                chars.into_iter().any(|c| !self.mv_locations_from(&spec, owner, c, slot).is_empty())
            }
            // Python `start_movement`, `move_from_here`: a character of yours here that may move,
            // and another location of yours.
            OpKind::MoveFromHere => {
                let here = (0..MAX_SLOTS as u8).any(|s| {
                    self.occupied[s as usize]
                        && self.slots[s as usize].owner == owner
                        && self.is_character(s)
                        && self.slots[s as usize].at == slot
                        && !self.move_restricted(s)
                });
                let elsewhere = (0..MAX_SLOTS as u8).any(|s| {
                    s != slot && self.occupied[s as usize] && self.slots[s as usize].owner == owner && self.is_location(s)
                });
                here && elsewhere
            }
            _ => true,
        }
    }

    /// Python `start_movement`: the characters that may move, none that `restricted(…,'move')`.
    fn mv_characters(&self, spec: &RevealSpec, owner: u8) -> Vec<u8> {
        let src = self.frame.source;
        // `move_from_here`: the characters of yours at this location (Carl's House - Flying High:
        // "move chosen character from here"), as `filter_required_targets` leaves them.
        if spec.mv_here {
            let here: Vec<u8> = (0..MAX_SLOTS as u8)
                .filter(|s| {
                    src != EMPTY
                        && self.occupied[*s as usize]
                        && self.slots[*s as usize].owner == owner
                        && self.is_character(*s)
                        && self.slots[*s as usize].at == src
                        && !self.move_restricted(*s)
                })
                .collect();
            return self.filter_required(here, owner);
        }
        if spec.mv_self {
            // "Move him": the ability's own card while it is still in play (`live_src`; Python
            // `start_movement` keeps only `live_source`). A card put into its slot after it left
            // play is a new card (7.1.6), so no character moves (Arthur - Merlin's Assistant's
            // MAGICAL TRAVEL, Colonel Hathi - On the March, Chief Bogo - Police Commissioner).
            return if self.live_src(src) && !self.move_restricted(src) { vec![src] } else { Vec::new() };
        }
        self.lab_targets(spec.sel, owner, src)
            .into_iter()
            .filter(|s| self.is_character(*s) && !self.move_restricted(*s))
            .collect()
    }

    /// Python `move_free` (movement_rules.py): choose a character of yours, then a location of
    /// yours, and move it there for free. The move chooses both, whatever the effect's words
    /// ("Move a character of yours", "move him", "to that location": rules 4.7.1, 4.7.3.1, 4.7.4;
    /// Python `record_move_choice`), so each is noted as chosen (`note_pick`), a character or a
    /// location the effect names included: the character first, then the location.
    fn lab_move_free(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        match self.frame.lk_stage {
            MV_CHAR => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let character = self.frame.choice as u8;
                // movement_rules.py `resume_movement` -> `record_move_choice`: the character picked
                // to move is chosen (rules 4.7.1, 4.7.3.1). Tod - Knows All the Tricks moved by
                // Touch the Sky or by Hyperia City Express.
                self.note_pick(op, spec.sel, owner, character);
                self.frame.lk_target = character;
                let locations = self.mv_locations(&spec, owner, character);
                if locations.is_empty() {
                    self.frame.success = 0;
                    return self.rv_done();
                }
                // Python `resume_movement`: a fixed location ("that location", "this location") is
                // chosen all the same (4.7.3.1: "the player chooses one of their characters and
                // one of their locations"; Goofy - Set for Adventure); the character moves there
                // at once (`_movement_complete`).
                if spec.mv_fixed_loc {
                    self.frame.lk_target = EMPTY;
                    self.note_pick(op, 0, owner, locations[0]);
                    self.mv_move_one(owner, character, locations[0]);
                    return self.rv_done();
                }
                self.rv_wait(MV_LOC)
            }
            MV_LOC => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let character = self.frame.lk_target;
                let location = self.frame.choice as u8;
                self.frame.lk_target = EMPTY;
                // The location is chosen too (4.7.3.1, 4.7.4; `record_move_choice`).
                self.note_pick(op, 0, owner, location);
                // Rule 4.7.2: a character moved to the location it is already at doesn't move, so
                // nothing "moves here" (Python `resume_movement`: no `moved` event, not complete).
                self.mv_move_one(owner, character, location);
                // "If you do, gain 1 lore" (`reward_operations`, Carl's House - Flying High)
                // follows a completed move only (movement_rules.py `_movement_complete`).
                if spec.mv_here && self.frame.success != 0 && op.nchild > 0 {
                    self.frame.lk_stage = 0;
                    return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
                }
                self.rv_done()
            }
            _ => {
                let chars = self.mv_characters(&spec, owner);
                // Python `start_movement`: with no character here or no other location of yours,
                // the move from here doesn't happen.
                if chars.is_empty() || (spec.mv_here && self.mv_locations(&spec, owner, EMPTY).is_empty()) {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_who = owner;
                self.frame.lk_player = owner;
                if spec.mv_self {
                    let locations = self.mv_locations(&spec, owner, chars[0]);
                    if locations.is_empty() {
                        self.frame.success = 0;
                        return Flow::Cont;
                    }
                    // "move him": the effect names him, and the move still chooses him (4.7.3.1;
                    // Python `start_movement` -> `record_move_choice`, Colonel Hathi - On the
                    // March).
                    self.note_pick(op, spec.sel, owner, chars[0]);
                    // Python `start_movement`: with a fixed location the move happens at once, and
                    // that location is chosen too.
                    if spec.mv_fixed_loc {
                        self.note_pick(op, 0, owner, locations[0]);
                        self.mv_move_one(owner, chars[0], locations[0]);
                        return Flow::Cont;
                    }
                    self.frame.lk_target = chars[0];
                    return self.rv_wait(MV_LOC);
                }
                self.rv_wait(MV_CHAR)
            }
        }
    }

    /// Python `zone_source_under`: this character goes facedown under a character or location of
    /// yours that the player picks (Roo - Little Helper: "under one of your characters or locations
    /// with Boost", a selection, not a choice: `note_pick`).
    fn lab_source_under(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        let src = self.frame.source;
        if self.frame.lk_stage != ZSU_TARGET {
            if src == EMPTY || !self.occupied[src as usize] || !self.is_character(src) {
                self.frame.success = 0;
                return Flow::Cont;
            }
            if !self.lab_choice_targets(op.sel, owner, src).iter().any(|s| *s != src) {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_who = owner;
            return self.rv_wait(ZSU_TARGET);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let target = self.frame.choice as u8;
        // zone_rules.py `resume_zone` (`zone_source_under_target`) -> `record_chosen`: the
        // recipient is picked, and chosen only when the text chooses it (`note_pick`; Roo's "one
        // of your characters or locations with Boost" doesn't: docs/RULES-DECISIONS.md section 17).
        self.note_pick(op, op.sel, owner, target);
        if src != EMPTY && self.occupied[src as usize] && self.occupied[target as usize] && target != src {
            // zone_rules.py `_zone_commit_source_under`: the card and the pile under it all go
            // facedown under the target (`block`), one `under_put` event per card. Where in the
            // target's pile they go isn't part of the position; they go last. The card was in play
            // and its pile's faceup cards public, so both players remember them there; a facedown
            // card of its pile stays known to whoever knew it (knowledge.rs, `know_stack_out`).
            let block = self.know_stack_out(src, Out::unseen(KNOW_UNDER), false);
            self.leave_play(src);
            for (card, _, kn) in block {
                if !self.push_under(target, card, true, kn) {
                    self.push_discard(owner, card);
                    continue;
                }
                self.note(EV_UNDER, owner, target);
            }
            self.frame.success = 1;
        }
        self.rv_done()
    }

    /// Python `zone_put_under` mode `each_other` (zone_rules.py; Scrooge McDuck - Reformed
    /// Ebenezer: "put a card from the top of your deck facedown under each of your other
    /// characters. If you do, those characters gain Ward until the start of your next turn").
    /// The player orders the characters without seeing the cards (`zone_put_under_order`): each
    /// in turn gets the top card of the deck. With fewer cards than characters only that many get
    /// one, and the placement is incomplete: no Ward (`required`).
    fn lab_put_under_each(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        // "Each of your other characters" leaves out only the ability's own card (6.1.6): the card
        // in its slot while that card is still the one the ability came from (`live_src`). A card
        // put into that slot after it left play is a new card (7.1.6) and one of the others
        // (Python's pool compares uids).
        let own = |g: &Game, s: u8| s == g.frame.source && g.live_src(s);
        if self.frame.lk_stage != PU_ORDER {
            let mut pool = 0u64;
            for s in 0..MAX_SLOTS as u8 {
                if !own(self, s) && self.occupied[s as usize] && self.slots[s as usize].owner == owner && self.is_character(s) {
                    pool |= 1u64 << s;
                }
            }
            let required = pool.count_ones() as u8;
            let maximum = required.min(self.dk_len(owner).min(255) as u8);
            if maximum == 0 {
                self.frame.success = (required == 0) as u8;
                return Flow::Cont;
            }
            self.frame.slot_pool = pool;
            self.frame.lk_who = owner;
            self.frame.lk_player = owner;
            self.frame.lk_count = maximum;
            self.frame.lk_offset = required;
            self.frame.lk_take = 0;
            self.frame.lk_target = 0;
            return self.rv_wait(PU_ORDER);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let s = (self.frame.choice & 0xff) as u8;
        if !self.frame.declined && (s as usize) < MAX_SLOTS && self.frame.slot_pool & (1u64 << s) != 0 {
            self.frame.slot_pool &= !(1u64 << s);
            self.frame.lk_count = self.frame.lk_count.saturating_sub(1);
            // Placing each card as its character is picked gives the same piles as Python's
            // placing them all after the last pick: the first picked gets the top card.
            if self.occupied[s as usize] && (self.slots[s as usize].under_len as usize) < MAX_UNDER {
                // Facedown under it, unseen (8.4.2): whoever knew the top card remembers it under
                // the character picked, which everyone sees (knowledge.rs).
                if let Some((card, kn)) = self.pop_deck(owner, Out::unseen(KNOW_UNDER)) {
                    self.push_under(s, card, true, kn);
                    self.frame.lk_take += 1;
                    self.frame.lk_target = s;
                    self.note(EV_UNDER, owner, s);
                }
            }
            if self.frame.lk_count > 0 && self.frame.slot_pool != 0 {
                return self.rv_wait(PU_ORDER);
            }
        }
        let complete = self.frame.lk_take >= self.frame.lk_offset;
        self.frame.success = complete as u8;
        if complete && op.kw != 0 {
            // The recipients are the whole pool: every one of them got a card.
            let ward = LabOp { kind: OpKind::Apply, kw: op.kw, dur: op.dur, ..LabOp::default() };
            for s in 0..MAX_SLOTS as u8 {
                if self.occupied[s as usize] && self.slots[s as usize].owner == owner && self.is_character(s) && !own(self, s) {
                    self.lab_apply(ward, s);
                }
            }
        }
        self.frame.slot_pool = 0;
        self.rv_done()
    }

    /// Python `zone_under_departed` (zone_rules.py; Mickey Mouse - Bob Cratchit: "you may put all
    /// cards that were under him under another chosen character or location of yours
    /// facedown"): the cards that were under the source when it was banished and are still in the
    /// discard (`under_instances`, `note_departed`) go under a chosen card of yours. Nothing is
    /// asked when no card or no recipient is left. Python then has the player put them there one
    /// at a time (`zone_under_order`); the order inside a pile is not part of the position, so
    /// they go in the order they were under the source.
    fn lab_under_departed(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        let src = self.frame.source;
        if self.frame.lk_stage != UD_TARGET {
            if self.departed_in_discard(owner, src).is_empty() || self.lab_choice_targets(op.dest_sel, owner, src).is_empty() {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_who = owner;
            self.frame.lk_player = owner;
            return self.rv_wait(UD_TARGET);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        let target = (self.frame.choice & 0xff) as u8;
        if self.frame.declined || target as usize >= MAX_SLOTS || !self.occupied[target as usize] {
            self.frame.success = 0;
            return self.rv_done();
        }
        // `record_chosen`: the recipient is picked, and chosen when the text chooses it
        // (`note_pick`; Mickey Mouse - Bob Cratchit: "another chosen character or location of
        // yours").
        self.note_pick(op, op.dest_sel, owner, target);
        for ser in self.departed_in_discard(owner, src) {
            if self.slots[target as usize].under_len as usize >= MAX_UNDER {
                break;
            }
            // Those cards themselves, by serial (6.1.11.1): never another copy in the discard.
            let n = self.players[owner as usize].discard_len as usize;
            let Some(pos) = (0..n).find(|&i| self.disc_ser_at(owner, i) == ser) else {
                continue;
            };
            let Some((card, _)) = self.disc_remove(owner, pos) else {
                continue;
            };
            // Python `zone_under_departed` `faceup` (Mickey Mouse - Bob Cratchit: facedown). From the
            // discard, a public zone: both players remember it there (knowledge.rs).
            self.push_under(target, card, !op.faceup, Kn::BOTH);
            self.note(EV_DISCARD_LEFT, owner, EMPTY);
            self.note(EV_UNDER, owner, target);
        }
        self.frame.success = 1;
        self.rv_done()
    }

    fn zt_zone(&self, spec: &RevealSpec, player: u8) -> Vec<u16> {
        let p = &self.players[player as usize];
        match spec.zc_zone {
            1 => p.hand[..p.hand_len as usize].to_vec(),
            _ => p.discard[..p.discard_len as usize].to_vec(),
        }
    }

    /// Python `_zone_pool`: the zone's cards the instruction may take, by position.
    fn zt_pool(&self, spec: &RevealSpec, player: u8) -> Vec<usize> {
        let cards = self.zt_zone(spec, player);
        // In the discard, "this card" and "that card" are one card, found by its discard serial
        // (rules 6.1.11, 6.1.11.1): once it has left the discard nothing is taken, even if another
        // card with its name is there or it came back as a new card (7.1.6).
        let in_discard = spec.zc_zone != 1;
        let exact = |ser: u16| (ser != 0).then(|| (0..cards.len()).find(|&i| self.disc_ser_at(player, i) == ser)).flatten();
        let this_card = if spec.zt_ref_source {
            let src = self.frame.source;
            if src == EMPTY {
                return Vec::new();
            }
            // "This card": the source's own card, once it has left play (`source_card`, by
            // `Frame::src_seq`: never a later card that entered and left its place, 7.1.6; D03):
            // in the discard, the card its leaving put there (`source_ser`; none while it is still
            // in play).
            let found = if in_discard {
                exact(self.source_ser())
            } else {
                let own = self.source_card();
                (0..cards.len()).rev().find(|i| cards[*i] == own).filter(|_| !self.live_src(src))
            };
            match found {
                Some(i) => Some(i),
                None => return Vec::new(),
            }
        } else if spec.zt_ref_event {
            // "That card": the event's card (Python `event_instance`): in the discard, the card
            // with the event's serial (`Frame::ev_ser`).
            let found = if in_discard {
                exact(self.frame.ev_ser).filter(|&i| self.ev_card() == Some(cards[i]))
            } else {
                self.ev_card().and_then(|c| (0..cards.len()).rev().find(|i| cards[*i] == c))
            };
            match found {
                Some(i) => Some(i),
                None => return Vec::new(),
            }
        } else {
            None
        };
        // `played_this_turn`: Python keeps the card instances of this turn's `played` events by the
        // controller; cards here have no instances, so each card counts as many of its most recent
        // copies as it was played.
        let mut fresh = vec![true; cards.len()];
        if spec.zt_played {
            let mut plays = self.played_this_turn(self.frame.controller);
            for i in (0..cards.len()).rev() {
                match plays.iter_mut().find(|(c, n)| *c == cards[i] && *n > 0) {
                    Some((_, n)) => *n -= 1,
                    None => fresh[i] = false,
                }
            }
        }
        (0..cards.len())
            .filter(|i| {
                fresh[*i]
                    && this_card.map_or(true, |t| t == *i)
                    && self.card_matches(spec.filter, cards[*i], false)
                    && self.zt_stat_ok(spec, cards[*i])
            })
            .collect()
    }

    /// `minimum_stat` (Python `_zone_pool`): the card's printed stat is at least the value.
    fn zt_stat_ok(&self, spec: &RevealSpec, card: u16) -> bool {
        if spec.zt_min_stat == 0 {
            return true;
        }
        let def = &self.db.cards[card as usize];
        let v = match spec.zt_min_stat {
            1 => def.strength as i16,
            2 => def.willpower as i16,
            3 => def.lore as i16,
            _ => def.cost as i16,
        };
        v >= spec.zt_min_val as i16
    }

    /// The cards `player` played this turn (this turn's `played` history), with how many times.
    fn played_this_turn(&self, player: u8) -> Vec<(u16, u8)> {
        let mut out: Vec<(u16, u8)> = Vec::new();
        for h in self.turn_hist() {
            if h.ev != EV_PLAYED || h.player != player || h.card == 0 {
                continue;
            }
            match out.iter_mut().find(|(c, _)| *c == h.card) {
                Some((_, n)) => *n = n.saturating_add(1),
                None => out.push((h.card, 1)),
            }
        }
        out
    }

    /// Python `start_zone` (`zone_transform`), once the zone's player is known: none to take ends
    /// it (unless "up to"); otherwise the picks begin, made by the zone's player with
    /// `chooser_side`. Fewer cards than the count are all taken: the player does as much as
    /// possible (1.2.3, 6.1.2). Mamá Imelda - No-Nonsense Ancestor's "put 3 cards from your discard
    /// on the bottom of your deck in any order or banish her" with 1 or 2 cards puts those on the
    /// bottom and she stays; [B] is its own mode, chosen at the gate (6.1.5.2; decision 4,
    /// RULES-DECISIONS section 8). Too few cards used to banish her (`fallback_banish_source`).
    fn zt_start(&mut self, spec: &RevealSpec, player: u8) -> Flow {
        let pool = self.zt_pool(spec, player).len();
        let max = (spec.zt_count as usize).min(pool);
        if max == 0 && !spec.zt_up_to {
            self.frame.success = 0;
            return self.rv_done();
        }
        self.frame.lk_player = player;
        self.frame.lk_who = if spec.zt_chooser != 0 { player } else { self.frame.controller };
        self.frame.lk_count = max as u8;
        self.frame.sel_len = 0;
        self.rv_wait(ZT_PICK)
    }

    /// The zone's player when the instruction doesn't ask for one (`side` not "any"). Python
    /// `_zone_seat`: `chooser_side` names the zone's player (who also chooses).
    fn zt_seat(&self, spec: &RevealSpec, owner: u8) -> u8 {
        match (spec.zt_chooser, spec.side) {
            (1, _) | (0, 3) => self.active,
            (2, _) | (0, 4) => 1 - self.active,
            (_, 1) => 1 - owner,
            _ => owner,
        }
    }

    /// Whether the instruction has a card to take (`lab_part_open`): a card of its pool
    /// (`zt_pool`) in its zone, of either player when it reads "chosen player's" (`side` "any").
    /// With none it moves no card, so it can't be done at all (1.7.7; decision 4); fewer than the
    /// count is done in part (1.2.3, `zt_start`). Python `_mode_part_choosable`.
    fn zt_open(&self, spec: &RevealSpec, owner: u8) -> bool {
        if spec.side == 2 {
            return (0..2u8).any(|p| !self.zt_pool(spec, p).is_empty());
        }
        !self.zt_pool(spec, self.zt_seat(spec, owner)).is_empty()
    }

    /// The destination (`zc_dest` codes), with `destination_if` read as Python reads it when the
    /// instruction starts (the picks in between change nothing it counts).
    fn zt_dest(&self, spec: &RevealSpec) -> u8 {
        if spec.zt_if == 0 {
            return spec.zc_dest;
        }
        if self.lab_pred(spec.zt_if, self.frame.controller, self.frame.source) {
            spec.zt_then
        } else {
            spec.zt_else
        }
    }

    /// Python `zone_transform` (zone_rules.py): with `side: any` the controller first chooses
    /// whose zone ("chosen player's discard", `zone_player`); then pick up to N matching cards in
    /// the zone (the pick commits when the last one is chosen; "up to" may stop early), then move
    /// them together to the top or bottom of the deck, the inkwell, the hand or the discard.
    fn lab_zone_transform(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        if self.frame.lk_stage == ZT_PLAYER {
            if !self.rv_resume_ready() {
                return Flow::Wait;
            }
            return self.zt_start(&spec, (self.frame.choice & 1) as u8);
        }
        if self.frame.lk_stage != ZT_PICK {
            if spec.side == 2 {
                self.frame.lk_who = owner;
                return self.rv_wait(ZT_PLAYER);
            }
            return self.zt_start(&spec, self.zt_seat(&spec, owner));
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let n = self.frame.sel_len as usize;
            if n < self.frame.sel.len() {
                self.frame.sel[n] = self.frame.choice as u8;
                self.frame.sel_len += 1;
                // CardNet's bookkeeping: a card of the zone, by its index there (no rule reads it).
                self.cardnet_note_zone_pick(self.frame.choice as u8);
            }
            if self.frame.sel_len < self.frame.lk_count {
                return self.rv_wait(ZT_PICK);
            }
        }
        // Commit: the chosen cards leave the zone, in the order chosen.
        let player = self.frame.lk_player;
        let chosen: Vec<usize> = self.frame.sel[..self.frame.sel_len as usize].iter().map(|i| *i as usize).collect();
        let zone = self.zt_zone(&spec, player);
        let cards: Vec<u16> = chosen.iter().filter_map(|i| zone.get(*i).copied()).collect();
        let mut remove = chosen.clone();
        remove.sort_unstable_by(|a, b| b.cmp(a));
        // Who can follow the cards (knowledge.rs): from a hand, unrevealed (Cinderella - Dream Come
        // True's inkwell, 7.5.6), their owner and the chooser; into the discard, everyone; from a
        // discard they were public already. The destination is read here for that, before the
        // cards move; with a `destination_if` it is read again below as before, and if the two
        // ever differed the owner's record is dropped (knowing less).
        let know_dest = if spec.zc_zone == 1 && self.know.on { self.zt_dest(&spec) } else { spec.zc_dest };
        let chooser = Kn::only(self.frame.lk_who);
        let kn = if spec.zc_zone == 1 { chooser.or(Kn::only(player)) } else { Kn::BOTH };
        let out = match know_dest {
            5 => Out::PUBLIC,
            1 => Out::seen_by(chooser, KNOW_DECK),
            3 => Out::seen_by(chooser, KNOW_INK),
            4 => Out::seen_by(chooser, KNOW_HAND),
            _ => Out::seen_by(chooser, KNOW_DECK),
        };
        for i in remove {
            match spec.zc_zone {
                1 => {
                    let _ = self.take_hand(player, i as u8, out);
                }
                _ => {
                    self.disc_remove(player, i);
                }
            }
        }
        let dest = self.zt_dest(&spec);
        if spec.zc_zone == 1 && dest != know_dest {
            self.know_forget(player);
        }
        match dest {
            1 => {
                // Put on top together (knowledge.rs, `know_together`).
                self.know_together(player, |g| {
                    for c in cards.iter().rev() {
                        g.dk_insert(player, 0, *c, kn);
                    }
                });
            }
            3 => {
                for c in &cards {
                    self.rv_to_ink(player, *c, spec.exerted, kn);
                }
            }
            4 => {
                for c in &cards {
                    self.push_hand(player, *c, kn);
                }
            }
            5 => {
                for c in &cards {
                    self.push_discard(player, *c);
                }
            }
            _ => {
                for c in &cards {
                    self.put_bottom(player, *c, kn);
                }
            }
        }
        if spec.zc_zone == 2 {
            for _ in &cards {
                self.note(EV_DISCARD_LEFT, player, EMPTY);
            }
        }
        self.frame.sel_len = 0;
        let complete = cards.len() >= spec.zt_count as usize || spec.zt_up_to;
        self.frame.success = complete as u8;
        self.frame.lk_stage = 0;
        if complete {
            if spec.zt_reward_lore > 0 {
                self.gain_lore(owner, spec.zt_reward_lore as i16);
            }
            if op.nchild > 0 {
                return self.enter_ops(op.child, op.nchild, self.frame.ip.saturating_add(1));
            }
        }
        Flow::Cont
    }

    /// Python `choice_refusal_draw` (Hades - Looking for a Deal): choose an opposing character;
    /// its player either puts it on the bottom of their deck or lets you draw.
    fn lab_refusal_draw(&mut self, op: LabOp) -> Flow {
        let owner = self.frame.controller;
        match self.frame.lk_stage {
            CR_TARGET => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let target = self.frame.choice as u8;
                self.note_pick(op, op.sel, owner, target);
                self.frame.lk_target = target;
                self.set_last_target(target);
                self.frame.lk_who = self.slots[target as usize].owner;
                self.rv_wait(CR_BOTTOM)
            }
            CR_BOTTOM => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let target = self.frame.lk_target;
                self.frame.lk_target = EMPTY;
                self.frame.success = 1;
                if self.frame.choice == 1 && target != EMPTY && self.occupied[target as usize] {
                    // Python puts it there with resolution.py `bottom_deck`, as Above the Crowd
                    // does: a stack goes with it (8.10.7) and its player orders the cards
                    // (`order_limbo`; `bottom_deck`). The stack used to keep its order.
                    if self.bottom_deck(target) {
                        return Flow::Wait;
                    }
                } else {
                    let n = self.lab_amount(op).max(0) as u8;
                    self.draw_n(owner, n);
                }
                self.rv_done()
            }
            ZS_ORDER => self.zs_order_step(),
            _ => {
                if self.lab_choice_targets(op.sel, owner, self.frame.source).is_empty() {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_who = owner;
                self.rv_wait(CR_TARGET)
            }
        }
    }

    /// Python `start_damage` for `damage_payment`: the payment can be made only with its item
    /// still in play, the ⬡ payable in full (`payments`; 1.5.3, 4.4.3.4) and a character it may
    /// choose ("chosen character": not an opposing one with Ward, 8.15.1).
    fn lab_dpay_ready(&self, op: LabOp) -> bool {
        let Some(spec) = self.rv_spec(op.ext) else {
            return false;
        };
        let owner = self.frame.controller;
        let src = self.frame.source;
        // "Banish this item": the ability's own item while it is still in play (`live_src`; Python
        // `live_source`). An item put into its slot after it left play is a new card (7.1.6), not
        // "this item", so [A] can't be done and the damage doesn't follow (6.1.5.1).
        let item = self.live_src(src) && self.db.cards[self.slots[src as usize].card as usize].ctype == CType::Item;
        item && self.drop_range(owner, spec.dp_ink).is_some() && !self.lab_choice_targets(op.sel, owner, src).is_empty()
    }

    /// Python `damage_payment` (The Robot Queen): with this item in play and the ink to pay,
    /// choose a character, pay, banish this item, and deal the damage.
    fn lab_damage_payment(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        let src = self.frame.source;
        if self.frame.lk_stage != DPAY_TARGET {
            if !self.lab_dpay_ready(op) {
                self.frame.success = 0;
                return Flow::Cont;
            }
            self.frame.lk_who = owner;
            return self.rv_wait(DPAY_TARGET);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        // `Choose(target | d << 8)`: d ink drops pay toward the ⬡ (damage_rules.py
        // `damage_choices` lists each target with each split of `payments`; 1.13.1.2).
        let target = (self.frame.choice & 0xff) as u8;
        self.note_pick(op, op.sel, owner, target);
        if let Some((lo, hi)) = self.drop_range(owner, spec.dp_ink) {
            self.drops_plan = ((self.frame.choice >> 8) as u8).clamp(lo, hi);
        }
        self.pay(owner, spec.dp_ink);
        // This item only (`live_src`, as `lab_dpay_ready` checked): never a new card in its slot.
        if self.live_src(src) {
            self.banish(src);
        }
        if self.occupied[target as usize] {
            let amount = self.lab_amount(op).max(0) as u8;
            self.lab_hurt(target, amount, false);
        }
        self.frame.success = 1;
        self.rv_done()
    }

    /// Python `move_group` (Roxanne - Concert Lover): this character and another of yours (or
    /// none, when optional) move to one of your locations for free; the other gets a bonus. The
    /// move chooses him, the other character and the location, a location the effect names ("that
    /// location") included (rules 4.7.1, 4.7.3.1, 4.7.4; Python `record_move_choice`): each is
    /// noted as chosen (`note_pick`), him first, then the other character, then the location
    /// (`mg_complete`).
    fn lab_move_group(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        let src = self.frame.source;
        let movable = |g: &Game, s: u8| g.occupied[s as usize] && g.slots[s as usize].owner == owner && g.is_character(s) && !g.move_restricted(s);
        match self.frame.lk_stage {
            MG_OTHER => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                self.frame.lk_step = if self.frame.declined { EMPTY } else { self.frame.choice as u8 };
                // movement_rules.py `resume_movement` (`move_group_other`) ->
                // `record_move_choice`: the other character is chosen (rules 4.7.1, 4.7.3.1).
                if self.frame.lk_step != EMPTY {
                    self.note_pick(op, 0, owner, self.frame.lk_step);
                }
                // Python `resume_movement`: "that location" (Carl Fredricksen - On the Move: the
                // location just played) is fixed; the move completes there at once, and chooses it
                // (`mg_complete`).
                if spec.mv_fixed_loc {
                    let other = self.frame.lk_step;
                    self.frame.lk_step = 0;
                    return match self.mv_locations(&spec, owner, EMPTY).first() {
                        Some(&location) => self.mg_complete(op, &spec, location, other),
                        None => {
                            self.frame.success = 0;
                            self.rv_done()
                        }
                    };
                }
                self.rv_wait(MG_LOC)
            }
            MG_LOC => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let location = self.frame.choice as u8;
                let other = self.frame.lk_step;
                self.frame.lk_step = 0;
                // `move_group_location`: the location is chosen too (`mg_complete`).
                self.mg_complete(op, &spec, location, other)
            }
            _ => {
                let locations = self.mv_locations(&spec, owner, EMPTY);
                if locations.is_empty() {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_who = owner;
                self.frame.lk_player = owner;
                self.frame.lk_step = EMPTY;
                // "move him and one of your other characters": he is chosen to move as well
                // (4.7.3.1; Python `start_movement` -> `record_move_choice`, while he is still in
                // play and may move: Tuk Tuk - Lively Partner, Carl Fredricksen - On the Move).
                if src != EMPTY && self.live_src(src) && movable(self, src) {
                    self.note_pick(op, 0, owner, src);
                }
                // "One of your other characters" leaves out only him (6.1.6): the card in his slot
                // while it is still him (`live_src`). A card put into that slot after he left play
                // is a new card (7.1.6) and can be the other (Python's pool compares uids).
                let him = self.live_src(src);
                let others = (0..MAX_SLOTS as u8).any(|s| !(him && s == src) && movable(self, s));
                // Python `start_movement`: with no other character and a fixed location, the move
                // completes at once.
                if !others && spec.mv_fixed_loc {
                    self.frame.lk_step = 0;
                    return self.mg_complete(op, &spec, locations[0], EMPTY);
                }
                self.rv_wait(if others { MG_OTHER } else { MG_LOC })
            }
        }
    }

    /// Python `_movement_complete` for `move_group`: this character and the other (if any) move
    /// to `location` together, then their "moved" events; one that can't move or is already there
    /// (rule 4.7.2) stays, and the instruction isn't complete; the other gets its bonus. The
    /// location, picked or named ("that location"), is chosen first (rules 4.7.3.1, 4.7.4;
    /// `record_move_choice`).
    fn mg_complete(&mut self, op: LabOp, spec: &RevealSpec, location: u8, other: u8) -> Flow {
        let owner = self.frame.controller;
        let src = self.frame.source;
        self.note_pick(op, 0, owner, location);
        let movable = |g: &Game, s: u8| g.occupied[s as usize] && g.slots[s as usize].owner == owner && g.is_character(s) && !g.move_restricted(s);
        let mut complete = self.occupied[location as usize];
        if !spec.mg_optional_other && other == EMPTY {
            complete = false;
        }
        let mut moved = Vec::new();
        // "Him/her/this character" is the ability's own card while it is still in play
        // (`live_src`; Python `_movement_complete` checks `live_source`). Once it has left play, a
        // card put into its slot is a new card (7.1.6): it is not moved as "him", and the move
        // isn't complete. That card can still be the other character, picked as such.
        let him = self.live_src(src);
        for (k, s) in [src, other].into_iter().enumerate() {
            if s == EMPTY {
                continue;
            }
            if (k == 0 && !him) || !movable(self, s) || self.slots[s as usize].at == location {
                complete = false;
                continue;
            }
            self.slots[s as usize].at = location;
            moved.push(s);
        }
        for s in moved {
            self.note(EV_MOVED, owner, s);
        }
        self.frame.success = complete as u8;
        self.set_moved_loc(location);
        if other != EMPTY && self.occupied[other as usize] && (complete || !spec.mg_requires_complete) {
            let p = &mut self.slots[other as usize];
            p.str_mod = p.str_mod.saturating_add(spec.mg_d[0]);
            p.wp_mod = p.wp_mod.saturating_add(spec.mg_d[1]);
            p.lore_mod = p.lore_mod.saturating_add(spec.mg_d[2]);
        }
        self.rv_done()
    }

    /// Python `move_many` (movement_rules.py; The Game's Afoot!: "Move up to 2 of your characters
    /// to the same location for free. That location gains Resist +2 until the start of your next
    /// turn."): pick characters of yours one at a time, up to the maximum (or finish), then one of
    /// your locations; they move there together, then their "moved" events, then the location gets
    /// its bonus. Every pick is chosen: the move chooses each character and the location, though
    /// the text never says "choose" (rules 4.7.1, 4.7.3.1, 4.7.4; `resume_movement` ->
    /// `record_move_choice` for each character and for the location; `note_pick`).
    fn lab_move_many(&mut self, op: LabOp) -> Flow {
        let Some(spec) = self.rv_spec(op.ext) else {
            return Flow::Cont;
        };
        let owner = self.frame.controller;
        match self.frame.lk_stage {
            MM_CHAR => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                if !self.frame.declined {
                    let picked = self.frame.choice as u8;
                    let n = self.frame.sel_len as usize;
                    if n < self.frame.sel.len() {
                        self.frame.sel[n] = picked;
                        self.frame.sel_len += 1;
                        self.cardnet_note_pick(picked);
                    }
                    self.note_pick(op, 0, owner, picked);
                    let room = self.mm_pool(owner).len().min(spec.mm_max as usize);
                    if (self.frame.sel_len as usize) < room {
                        return self.rv_wait(MM_CHAR);
                    }
                }
                self.rv_wait(MM_LOC)
            }
            MM_LOC => {
                if !self.rv_resume_ready() {
                    return Flow::Wait;
                }
                let location = self.frame.choice as u8;
                self.note_pick(op, 0, owner, location);
                let chosen: Vec<u8> = self.frame.sel[..self.frame.sel_len as usize].to_vec();
                self.frame.sel_len = 0;
                let mut complete = self.occupied[location as usize];
                let mut moved = Vec::new();
                for c in chosen {
                    if !self.occupied[c as usize]
                        || self.slots[c as usize].owner != owner
                        || !self.is_character(c)
                        || self.move_restricted(c)
                        || self.slots[c as usize].at == location
                    {
                        complete = false;
                        continue;
                    }
                    self.slots[c as usize].at = location;
                    moved.push(c);
                }
                for c in moved {
                    self.note(EV_MOVED, owner, c);
                }
                self.frame.success = complete as u8;
                self.set_moved_loc(location);
                // `location_modifiers` as a timed row on the location (`add_timed`).
                if self.occupied[location as usize] && spec.mm_resist != 0 {
                    let p = &mut self.slots[location as usize];
                    if spec.mm_next_start {
                        p.resist_long[owner as usize] = p.resist_long[owner as usize].saturating_add(spec.mm_resist);
                    } else {
                        p.resist_turn = p.resist_turn.saturating_add(spec.mm_resist);
                    }
                }
                self.rv_done()
            }
            _ => {
                if self.mv_locations(&spec, owner, EMPTY).is_empty() {
                    self.frame.success = 0;
                    return Flow::Cont;
                }
                self.frame.lk_who = owner;
                self.frame.lk_player = owner;
                self.frame.sel_len = 0;
                if self.mm_pool(owner).is_empty() || spec.mm_max == 0 {
                    return self.rv_wait(MM_LOC);
                }
                self.rv_wait(MM_CHAR)
            }
        }
    }

    /// Python `start_movement` `move_many`: the characters of yours that may move.
    fn mm_pool(&self, owner: u8) -> Vec<u8> {
        (0..MAX_SLOTS as u8)
            .filter(|s| {
                self.occupied[*s as usize] && self.slots[*s as usize].owner == owner && self.is_character(*s) && !self.move_restricted(*s)
            })
            .collect()
    }

    /// Python `zone_under_to_ink` (zone_rules.py; Visiting Christmas Past: "Put any number of cards
    /// from under your characters and locations into your inkwell facedown and exerted."): any
    /// number of cards from under the controller's characters and locations, one at a time, then
    /// finish; they go into the inkwell exerted, then one "inkwell_entered" each (`_put_inkwell`,
    /// origin "under"). Rule 1.2.1 (the card text supersedes a rule) over 5.1.1.5's "can't choose
    /// any card that's under". A picked card leaves its pile at once (nothing reads the piles
    /// before the effect is done: no game state check runs while it waits), and the inkwell events
    /// wait for the finish. Picks are offered in pile order (the set is what counts, as the cards
    /// all go to the inkwell), so the same choices aren't searched in every order.
    fn lab_under_to_ink(&mut self) -> Flow {
        let owner = self.frame.controller;
        if self.frame.lk_stage != UI_PICK {
            self.frame.lk_who = owner;
            self.frame.lk_player = owner;
            self.frame.lk_target = 0;
            self.frame.lk_offset = 0;
            self.frame.lk_count = 0;
            return self.rv_wait(UI_PICK);
        }
        if !self.rv_resume_ready() {
            return Flow::Wait;
        }
        if !self.frame.declined {
            let slot = (self.frame.choice / UI_STRIDE) as u8;
            let index = (self.frame.choice % UI_STRIDE) as u8;
            // Visiting Christmas Past puts the chosen cards into the inkwell together, but each
            // picked card leaves its pile and enters the inkwell here, as it is picked (D13 item 8).
            // Nothing can tell the two apart: no game state check runs while the picks are made
            // (1.8.1), no triggered ability resolves before the effect is done (the inkwell events
            // are noted after the last pick; 7.7), and the picks left to make are the same cards
            // either way. Only the position shown at each pick has them already moved.
            if let Some((card, _, kn)) = self.ui_take(slot, index) {
                // A faceup card was public; a facedown one only whoever knew it follows (8.4.2).
                self.push_ink(owner, card, true, kn);
                self.frame.lk_count = self.frame.lk_count.saturating_add(1);
            }
            self.frame.lk_target = slot;
            self.frame.lk_offset = index;
            return self.rv_wait(UI_PICK);
        }
        for _ in 0..self.frame.lk_count {
            self.note(EV_INKWELL, owner, EMPTY);
        }
        self.frame.lk_count = 0;
        self.frame.lk_target = EMPTY;
        self.frame.success = 1;
        self.rv_done()
    }

    /// Remove the card at `index` of the pile under `slot` (one pile: Shift, put-under and Boost
    /// cards, Python `b.under`), if `slot` holds one of the controller's characters or locations.
    /// Everyone sees which card of the pile is taken; into the inkwell nobody looks at it (7.5.4):
    /// who knows which card it is (knowledge.rs, `know_under_out`).
    fn ui_take(&mut self, slot: u8, index: u8) -> Option<(u16, bool, Kn)> {
        if slot as usize >= MAX_SLOTS
            || !self.occupied[slot as usize]
            || self.slots[slot as usize].owner != self.frame.controller
            || !(self.is_character(slot) || self.is_location(slot))
        {
            return None;
        }
        self.remove_under(slot, index as usize, Out::unseen(KNOW_INK))
    }

    fn look_moves(&self, out: &mut MoveList) {
        match self.frame.lk_stage {
            CR_TARGET | DPAY_TARGET => {
                // choice_rules.py `choice_refusal_draw` and damage_rules.py `damage_payment` take
                // their pool from `targets(required=True)`: the requirement applies (6.7.3).
                if let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() {
                    // `lab_damage_payment`: each target with each way to pay the ⬡ in full.
                    let (lo, hi) = if self.frame.lk_stage == DPAY_TARGET {
                        let ink = self.rv_spec(op.ext).map_or(0, |spec| spec.dp_ink);
                        self.drop_range(self.frame.controller, ink).unwrap_or((0, 0))
                    } else {
                        (0, 0)
                    };
                    // Both pick a "chosen" character: never an opposing one with Ward (8.15.1),
                    // then the requirement among the rest (target_rules.py: Ward first, then
                    // `filter_required_targets`).
                    let pool = self.lab_choice_targets(op.sel, self.frame.controller, self.frame.source);
                    for s in self.filter_required(pool, self.frame.controller) {
                        for d in lo..=hi {
                            out.push(Move::Choose(s as u16 | (d as u16) << 8));
                        }
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            UP_PAY => {
                // choice_rules.py `choice_choices`: don't pay, then each way to pay in full.
                out.push(Move::Decline);
                if let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() {
                    let cost = self.lab_amount(op).max(0) as u8;
                    if let Some((lo, hi)) = self.drop_range(self.frame.lk_player, cost) {
                        for d in lo..=hi {
                            out.push(Move::Choose(d as u16));
                        }
                    }
                }
                return;
            }
            CR_BOTTOM => {
                out.push(Move::Choose(0));
                let t = self.frame.lk_target;
                if t != EMPTY && self.occupied[t as usize] {
                    out.push(Move::Choose(1));
                }
                return;
            }
            UI_PICK => {
                // Python `zone_choices`: finish, then every card under the controller's characters
                // and locations not picked yet (here: at or after the last pick, in pile order).
                out.push(Move::Decline);
                let owner = self.frame.controller;
                for s in 0..MAX_SLOTS as u8 {
                    if !self.occupied[s as usize]
                        || self.slots[s as usize].owner != owner
                        || !(self.is_character(s) || self.is_location(s))
                        || s < self.frame.lk_target
                    {
                        continue;
                    }
                    let from = if s == self.frame.lk_target { self.frame.lk_offset } else { 0 };
                    for i in from..self.slots[s as usize].under_len {
                        out.push(Move::Choose(s as u16 * UI_STRIDE + i as u16));
                    }
                }
                return;
            }
            MM_CHAR | MM_LOC => {
                let spec = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).unwrap_or_default();
                let owner = self.frame.controller;
                if self.frame.lk_stage == MM_CHAR {
                    // Python `movement_choices`: each character not picked yet, then finish.
                    let chosen = &self.frame.sel[..self.frame.sel_len as usize];
                    for s in self.mm_pool(owner) {
                        if !chosen.contains(&s) {
                            out.push(Move::Choose(s as u16));
                        }
                    }
                    out.push(Move::Decline);
                } else {
                    for s in self.mv_locations(&spec, owner, EMPTY) {
                        out.push(Move::Choose(s as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            MG_OTHER | MG_LOC => {
                let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
                    out.push(Move::Decline);
                    return;
                };
                let spec = self.rv_spec(op.ext).unwrap_or_default();
                let owner = self.frame.controller;
                let src = self.frame.source;
                if self.frame.lk_stage == MG_OTHER {
                    if spec.mg_optional_other {
                        out.push(Move::Decline);
                    }
                    // "One of your other characters": every character of yours but him, the card in
                    // his slot while it is still him (`live_src`, 6.1.6). A card put into that slot
                    // after he left play is a new card (7.1.6) and is offered.
                    let him = self.live_src(src);
                    for s in 0..MAX_SLOTS as u8 {
                        if !(him && s == src)
                            && self.occupied[s as usize]
                            && self.slots[s as usize].owner == owner
                            && self.is_character(s)
                            && !self.move_restricted(s)
                        {
                            out.push(Move::Choose(s as u16));
                        }
                    }
                } else {
                    for s in self.mv_locations(&spec, owner, EMPTY) {
                        out.push(Move::Choose(s as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ZT_PICK => {
                let spec = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).unwrap_or_default();
                let chosen = &self.frame.sel[..self.frame.sel_len as usize];
                // Python lists every card not chosen yet, then "finish". Cards bound for the hand,
                // inkwell or discard arrive in no order that matters, so each set is offered once
                // here (increasing positions, leaving enough for the picks still owed), and an "up
                // to" finish comes first: the same outcomes, without searching every order
                // (Kida - Crystal Scion: up to 5 cards for each player).
                let unordered = matches!(self.zt_dest(&spec), 3 | 4 | 5);
                if spec.zt_up_to {
                    out.push(Move::Decline);
                }
                if self.frame.sel_len < self.frame.lk_count {
                    let owed = (self.frame.lk_count - self.frame.sel_len) as usize;
                    let pool = self.zt_pool(&spec, self.frame.lk_player);
                    for (k, i) in pool.iter().enumerate() {
                        if chosen.contains(&(*i as u8)) {
                            continue;
                        }
                        if unordered
                            && (chosen.last().is_some_and(|l| *i as u8 <= *l) || !spec.zt_up_to && pool.len() - k < owed)
                        {
                            continue;
                        }
                        out.push(Move::Choose(*i as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            MV_CHAR | MV_LOC | ZSU_TARGET => {
                let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
                    out.push(Move::Decline);
                    return;
                };
                let spec = self.rv_spec(op.ext).unwrap_or_default();
                let owner = self.frame.controller;
                let slots = match self.frame.lk_stage {
                    MV_CHAR => self.mv_characters(&spec, owner),
                    MV_LOC => self.mv_locations(&spec, owner, self.frame.lk_target),
                    _ => self.lab_choice_targets(op.sel, owner, self.frame.source).into_iter().filter(|s| *s != self.frame.source).collect(),
                };
                for s in slots {
                    out.push(Move::Choose(s as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ACT_BANISH | PU_ORDER => {
                // A pool the stage keeps itself (`Frame::slot_pool`).
                for s in 0..MAX_SLOTS as u8 {
                    if self.frame.slot_pool & (1u64 << s) != 0 && self.occupied[s as usize] {
                        out.push(Move::Choose(s as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            UD_TARGET => {
                if let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() {
                    for s in self.lab_choice_targets(op.dest_sel, self.frame.controller, self.frame.source) {
                        out.push(Move::Choose(s as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ACT_DISCARD => {
                let p = &self.players[self.frame.lk_player as usize];
                for i in 0..p.hand_len {
                    out.push(Move::Choose(i as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ACT_REVEAL => {
                for n in self.reveal_pair_names(self.frame.lk_player) {
                    out.push(Move::Choose(n));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            // Python `ink_choices`: replace one drop, or get them all ("you may").
            DROP_REPL => {
                out.push(Move::Choose(0));
                out.push(Move::Decline);
                return;
            }
            RF_DISCARD => {
                // In hand order from the last card taken, leaving enough cards for the picks to come.
                let len = self.players[self.frame.lk_player as usize].hand_len;
                for i in self.frame.lk_offset..=len.saturating_sub(self.frame.lk_count) {
                    out.push(Move::Choose(i as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ZH_BOTTOM => {
                // Python `zone_choices`: finish, or put any card of the hand on the bottom, beneath
                // the cards put so far. Every hand card is offered each time, so every order of
                // every set of cards can be reached ("in any order", 1.2.1; 7.2.3's example: the
                // player "can freely order" the cards placed on the bottom of the deck).
                out.push(Move::Decline);
                let len = self.players[self.frame.lk_player as usize].hand_len;
                for i in 0..len {
                    out.push(Move::Choose(i as u16));
                }
                return;
            }
            HEAL_AMT | MD_AMT => {
                for n in 0..=self.frame.lk_count {
                    out.push(Move::Choose(n as u16));
                }
                return;
            }
            // linked_rules.py `linked_choices`: finish, or an amount from 0 to the damage on it
            // (at most the total left) for a character of the player's not given one yet.
            LHS_PICK => {
                out.push(Move::Decline);
                let owner = self.frame.controller;
                for s in self.frame.lk_step..MAX_SLOTS as u8 {
                    if self.occupied[s as usize] && self.slots[s as usize].owner == owner && self.is_character(s) {
                        let most = self.frame.lk_count.min(self.slots[s as usize].damage);
                        for n in 0..=most {
                            out.push(Move::Choose(s as u16 | (n as u16) << 8));
                        }
                    }
                }
                return;
            }
            MD_TO => {
                let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
                    out.push(Move::Decline);
                    return;
                };
                // engine.py `_choices`: the destinations other than the origin (1.9.2.4), then the
                // requirement (John Smith - Undaunted Protector, 6.7.3) unless the destination is
                // "this character".
                let mut pool = self.md_destinations(op);
                pool.retain(|d| *d != self.frame.lk_target);
                if !self.db.lab.filts.get(op.dest_sel as usize).is_some_and(|f| f.self_only != 0) {
                    pool = self.filter_required(pool, self.frame.controller);
                }
                for d in pool {
                    out.push(Move::Choose(d as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ZCR_CHOICE => {
                for s in self.zcr_options() {
                    out.push(Move::Choose(s as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            DG_CHOICE => {
                let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
                    out.push(Move::Decline);
                    return;
                };
                // damage_rules.py `damage_choices` (`damage_group`): `required_group_choices`; the
                // choice may end once the requirement is met and at least `minimum` are chosen.
                let chosen = &self.frame.sel[..self.frame.sel_len as usize];
                // `dg_pool`: no opposing Ward card (8.15.1), nor the triggering event's card when
                // the op excludes it (Wasabi - Called into Battle, Mulan - Elite Archer).
                let pool = self.dg_pool(op);
                let (picks, finish) = self.required_group_choices(&pool, self.frame.controller, chosen, self.frame.lk_count, true);
                if finish && self.frame.sel_len >= op.take {
                    out.push(Move::Decline);
                }
                for s in picks {
                    out.push(Move::Choose(s as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            BB_CHOICE => {
                let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
                    out.push(Move::Decline);
                    return;
                };
                // damage_rules.py `damage_choices` (`damage_banish_group`): finish
                // (`vm_damage_finish`) once the requirement is met, and each character that may
                // be chosen next (`vm_damage_choose`): `bb_choices`.
                let (picks, finish) = self.bb_choices(op);
                if finish {
                    out.push(Move::Decline);
                }
                for s in picks {
                    out.push(Move::Choose(s as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            PC_CHOICE => {
                let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else {
                    out.push(Move::Decline);
                    return;
                };
                // resolution.py: `choose_group` offers `required_group_choices` (finishing only once
                // the requirement is met); `player_choose` is one choice from
                // `targets(required=True)`. The chooser is the op's player (`lk_who`).
                let chosen = &self.frame.sel[..self.frame.sel_len as usize];
                let chooser = self.frame.lk_who;
                // A "chosen" pool: never an opposing card with Ward (8.15.1), then the requirement.
                let pool = self.lab_choice_targets(op.sel, chooser, self.frame.source);
                if op.kind == OpKind::ChooseGroup {
                    let (picks, finish) = self.required_group_choices(&pool, chooser, chosen, self.frame.lk_count, true);
                    if finish {
                        out.push(Move::Decline);
                    }
                    for s in picks {
                        out.push(Move::Choose(s as u16));
                    }
                } else {
                    for s in self.filter_required(pool, chooser) {
                        if !chosen.contains(&s) {
                            out.push(Move::Choose(s as u16));
                        }
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            PT_REVEAL => {
                // Python `play_rule_choices` for `playrule_reveal_optional`: reveal or not.
                out.push(Move::Decline);
                out.push(Move::Choose(1));
                return;
            }
            PR_SINGER_MOVE => {
                // Python `play_rule_choices` for `playrule_singer_move`: move the singer there or
                // not, a yes/no as `Pending::YesNo` lists one (yes first).
                out.push(Move::Choose(1));
                out.push(Move::Decline);
                return;
            }
            PR_CHOICE => {
                let spec = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).unwrap_or_default();
                let n = self.pr_options(&spec, self.frame.lk_player).len();
                if spec.pr_optional {
                    out.push(Move::Decline);
                }
                for k in 0..n {
                    out.push(Move::Choose(k as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            RC_CHOICE => {
                let spec = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).unwrap_or_default();
                for i in self.rc_pool(&spec, self.frame.lk_player) {
                    out.push(Move::Choose(i as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ZS_ORDER => {
                for i in self.frame.lk_offset..self.frame.lk_offset + self.frame.lk_count {
                    out.push(Move::Choose(i as u16));
                }
                return;
            }
            PCH_PICK => {
                self.pch_moves(out);
                return;
            }
            FAM_PICK => {
                // Exactly `lk_count` characters, each set once (Python offers every order).
                let chosen = &self.frame.sel[..self.frame.sel_len as usize];
                let last = chosen.last().copied();
                let owed = self.frame.lk_count.saturating_sub(self.frame.sel_len) as usize;
                let pool: Vec<u8> = (0..MAX_SLOTS as u8)
                    .filter(|s| {
                        self.frame.slot_pool & (1u64 << s) != 0
                            && self.occupied[*s as usize]
                            && !chosen.contains(s)
                            && last.map_or(true, |l| *s > l)
                    })
                    .collect();
                for (k, s) in pool.iter().enumerate() {
                    if pool.len() - k >= owed {
                        out.push(Move::Choose(*s as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            FAM_DEST => {
                for s in &self.frame.sel[..self.frame.sel_len as usize] {
                    if self.occupied[*s as usize] {
                        out.push(Move::Choose(*s as u16));
                    }
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            ZC_PLAYER | CO_CHOICE | ZT_PLAYER => {
                out.push(Move::Choose(0));
                out.push(Move::Choose(1));
                return;
            }
            ZC_CARD => {
                let spec = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).unwrap_or_default();
                for i in self.zc_cards(&spec, self.frame.lk_player) {
                    out.push(Move::Choose(i as u16));
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            DFD_CHOICE | DP_CHOICE | DOB_CHOICE => {
                let filt = self.db.lab.ops.get(self.frame.ip as usize).map(|op| op.filt).unwrap_or(0);
                let p = &self.players[self.frame.controller as usize];
                for i in 0..p.hand_len {
                    if self.lab_card_ok(filt, p.hand[i as usize]) {
                        out.push(Move::Choose(i as u16));
                    }
                }
                // `choice_discard_or_banish`: banishing this card is offered while it's in play, and
                // only while the card in its slot is still it (`live_src`, 7.1.6).
                let src = self.frame.source;
                if self.frame.lk_stage == DOB_CHOICE && self.live_src(src) {
                    out.push(Move::Decline);
                }
                if out.len == 0 {
                    out.push(Move::Decline);
                }
                return;
            }
            OD_CHOICE => {
                // Python `choice_choices`: each matching card in the opponent's hand, then refuse.
                let filt = self.db.lab.ops.get(self.frame.ip as usize).map(|op| op.filt).unwrap_or(0);
                let p = &self.players[self.frame.lk_player as usize];
                for i in 0..p.hand_len {
                    if self.lab_card_ok(filt, p.hand[i as usize]) {
                        out.push(Move::Choose(i as u16));
                    }
                }
                out.push(Move::Decline);
                return;
            }
            _ => {}
        }
        if self.frame.lk_stage == PD_CHOICE {
            let spec = self.db.lab.ops.get(self.frame.ip as usize).and_then(|op| self.rv_spec(op.ext)).unwrap_or_default();
            let players: &[u8] = if spec.side == 2 { &[0, 1] } else { std::slice::from_ref(&self.frame.lk_player) };
            for p in players {
                if spec.optional {
                    out.push(Move::Choose((*p as u16) << 1));
                }
                out.push(Move::Choose(((*p as u16) << 1) | 1));
            }
            return;
        }
        let Some((_, spec)) = self.rv_current() else {
            out.push(Move::Decline);
            return;
        };
        let f = self.frame;
        let player = f.lk_player;
        let owner = f.controller;
        match f.lk_stage {
            LK_TAKE => {
                let mut eligible = false;
                for i in 0..f.lk_count as usize {
                    if self.card_matches(spec.filter, self.dk_at(player, i), false) {
                        eligible = true;
                        if f.lk_take > 0 {
                            out.push(Move::Choose(i as u16));
                        }
                    }
                }
                if spec.optional || !eligible || f.lk_take == 0 {
                    out.push(Move::Decline);
                }
            }
            LK_REST => {
                let rest = if f.lk_flags & LKF_REST_BOTTOM != 0 { 0 } else { spec.rest };
                match rest {
                    2 => {
                        out.push(Move::Choose(0));
                        out.push(Move::Choose(1));
                    }
                    3 => {
                        for i in 0..f.lk_count {
                            out.push(Move::Choose(i as u16));
                        }
                    }
                    _ => {
                        if f.lk_count > 0 {
                            for i in f.lk_offset..f.lk_offset + f.lk_count {
                                out.push(Move::Choose(i as u16));
                            }
                        } else {
                            out.push(Move::Decline);
                        }
                    }
                }
            }
            RV_TOP_CHOICE => {
                if spec.optional_take {
                    out.push(Move::Decline);
                }
                if spec.dest == 2 {
                    let card = self.dk_at(player, 0);
                    if self.rv_can_play(player, card) {
                        for e in self.rv_entry_options(card, spec.exerted) {
                            out.push(Move::Choose(if *e { PICK_EXERTED } else { 0 }));
                        }
                    } else if out.len == 0 {
                        out.push(Move::Decline);
                    }
                } else {
                    out.push(Move::Choose(0));
                }
            }
            RV_TAKE => {
                let indices: Vec<usize> = (0..f.lk_count as usize)
                    .filter(|i| {
                        let c = self.dk_at(player, *i);
                        self.card_matches(spec.filter, c, false)
                            && (spec.n_quotas == 0
                                || (0..spec.n_quotas as usize)
                                    .any(|j| f.lk_quota[j] > 0 && self.card_matches(spec.quota_filter[j], c, false)))
                    })
                    .collect();
                if spec.dest == 4 {
                    for i in &indices {
                        out.push(Move::Choose(*i as u16));
                        out.push(Move::Choose(*i as u16 | PICK_BOTTOM));
                    }
                    return;
                }
                let mut actions = 0;
                for i in &indices {
                    if spec.dest == 2 {
                        let c = self.dk_at(player, *i);
                        if !self.rv_can_play(player, c) {
                            continue;
                        }
                        for e in self.rv_entry_options(c, spec.exerted) {
                            out.push(Move::Choose(*i as u16 | if *e { PICK_EXERTED } else { 0 }));
                            actions += 1;
                        }
                    } else {
                        out.push(Move::Choose(*i as u16));
                        actions += 1;
                    }
                }
                if spec.optional_take || indices.is_empty() || actions == 0 {
                    out.push(Move::Decline);
                }
            }
            RV_ORDER => {
                for i in f.lk_offset..f.lk_offset + f.lk_count {
                    out.push(Move::Choose(i as u16));
                }
            }
            RV_PLACE | RV_INK_LOOK | RV_HAND_PLAYER | RV_PLAYER => {
                out.push(Move::Choose(0));
                out.push(Move::Choose(1));
            }
            RV_PART_INK | RV_PART_TOP => {
                for i in 0..f.lk_count {
                    out.push(Move::Choose(i as u16));
                }
            }
            RV_INK_TAKE => {
                out.push(Move::Decline);
                for i in 0..self.players[player as usize].ink_len {
                    out.push(Move::Choose(i as u16));
                }
            }
            RV_NAME => {
                // `Choose(name)`: a card name (an id of `CardDb::names`), never a version (5.2.6),
                // listed whatever the deck's order (7.2.2).
                for n in self.nameable_names(owner) {
                    out.push(Move::Choose(n));
                }
            }
            RV_SEARCH => {
                for i in 0..self.dk_len(owner) {
                    if self.card_matches(spec.filter, self.dk_at(owner, i), false) {
                        out.push(Move::Choose(i as u16));
                    }
                }
                out.push(Move::Decline);
            }
            RV_HAND_CHOICE => {
                if spec.discard {
                    let p = &self.players[player as usize];
                    for i in 0..p.hand_len {
                        if self.card_matches(spec.filter, p.hand[i as usize], true) {
                            out.push(Move::Choose(i as u16));
                        }
                    }
                } else {
                    out.push(Move::Decline);
                }
            }
            RV_NP_CHAR => {
                // reveal_rules.py `reveal_name_pair` takes its pool from `targets(required=True)`
                // (Rapunzel - Outgoing Artist: "choose another character"): no opposing Ward card
                // (8.15.1), then the requirement (6.7.3).
                for s in self.filter_required(self.lab_choice_targets(spec.sel, owner, f.source), owner) {
                    out.push(Move::Choose(s as u16));
                }
            }
            RV_NP_HAND => {
                let p = &self.players[owner as usize];
                for i in 0..p.hand_len {
                    if self.db.cards[p.hand[i as usize] as usize].ctype == CType::Character {
                        out.push(Move::Choose(i as u16));
                    }
                }
                out.push(Move::Decline);
            }
            _ => out.push(Move::Decline),
        }
        if out.len == 0 {
            out.push(Move::Decline);
        }
    }
}

// ---- Plays through a permission (Python move kind `play_rule`, play_rules.py) ----
impl Game {
    /// play_rules.py `start_play_rule` for `playrule_permission`: until the end of the turn the
    /// controller may play matching cards from their discard (Remember Me) or from under the
    /// source item (The Black Cauldron), which the row remembers.
    fn lab_play_permission(&mut self, op: LabOp) {
        let Some(spec) = self.rv_spec(op.ext) else { return };
        let zone = if spec.pr_zones & (1 << 3) != 0 { 3 } else { 2 };
        let src = self.frame.source;
        // "Under this item": the ability's own item while it is still in play (`live_src`).
        if zone == 3 && !self.live_src(src) {
            self.frame.success = 0;
            return;
        }
        // Every permission is kept (`play_perms`: no limit; a table of 4 dropped the fifth, D07).
        // A move names a permission in 6 bits, so a 65th in one turn is a game no move can play:
        // the engine stops there instead.
        assert!(self.play_perms.len() < 64, "lab_play_permission: a 65th play permission this turn; Move::PlayRule names at most 64");
        self.play_perms.push(PlayPerm {
            owner: self.frame.controller,
            zone,
            source: if zone == 3 { src } else { EMPTY },
            source_card: if zone == 3 { self.slots[src as usize].card } else { 0 },
            // The Black Cauldron's RISE AND JOIN ME! ("This turn, you may play characters from
            // under this item") lasts the turn for that item only (`under_origin`).
            source_seq: if zone == 3 { self.slots[src as usize].seq } else { 0 },
            filter: spec.filter,
            forced: spec.exerted,
            name_lock: spec.pr_name_lock,
            ..PlayPerm::empty()
        });
    }

    /// play_rules.py `play_rule_can_play`: a character whose name was played through a
    /// name-locking permission this turn cannot be played again. Remember Me: "you can't play
    /// characters with the same name as characters you played this way this turn": a name of the
    /// card, as `has_card_name` reads it (rules 5.2.6 to 5.2.6.2), so a card our catalog doesn't
    /// run (`lab_ix` u16::MAX, no printed names there) is held by its printed data's names; for
    /// every catalog card those are among its printed names, so nothing changes for them (D19).
    fn name_locked(&self, p: u8, card: u16) -> bool {
        if self.db.cards[card as usize].ctype != CType::Character || self.play_perms.is_empty() {
            return false;
        }
        self.play_perms
            .iter()
            .any(|r| r.owner == p && r.name_lock && r.used.iter().any(|u| self.has_card_name(card, *u)))
    }

    /// Every name a card played through a name-locking permission locks (`play_from_zone`): our
    /// catalog's printed names, in their order, then any other name of the card
    /// (`card_name_ids`): a card the catalog doesn't run has only its printed data's names, and
    /// for every catalog card those are among the printed names, so its list is unchanged (D19).
    fn lock_names(&self, card: u16) -> Vec<u16> {
        let mut names: Vec<u16> = self.printed_names(card).to_vec();
        for n in self.card_name_ids(card) {
            if !names.contains(&n) {
                names.push(n);
            }
        }
        names
    }

    /// The Shifts a card can make at no cost (its own `self_shift_free_cost` rule; Python
    /// `_instruction_choices` with `allow_shift` and `free`): each base and entry choice its Shift
    /// (or variant Shift) takes, whatever the ink (rule 1.5.5.3: "for free" means the card is
    /// played without paying its cost). `card` is at `index` in `zone` (as in `Move::PlayRule`).
    /// A card in another zone than the hand is read off a copy with it in hand, as
    /// `plays_as_from_hand` reads its paid plays: its Shifts, each entering exerted with `forced`
    /// (the permission's "they enter play exerted"; rule 8.10.3), its two-base Duo or Combo
    /// Shifts included (8.10.8: "These variant keywords are Shift abilities"), whose move carries
    /// no entry state: a permission's exerted entry is read as it is played (`play_from_zone`).
    fn free_shifts_of(&self, p: u8, zone: u8, index: u8, card: u16, forced: bool) -> Vec<How> {
        let mut g = self.clone();
        g.players[p as usize].ink_drops = 60;
        let hand = if zone == 0 {
            index
        } else {
            let pl = &mut g.players[p as usize];
            if pl.hand_len as usize >= MAX_ZONE {
                return Vec::new();
            }
            pl.hand[pl.hand_len as usize] = card;
            pl.hand_len += 1;
            pl.hand_len - 1
        };
        let mut list = MoveList::default();
        g.legal_plays(p, &mut list);
        let mut out = Vec::new();
        for m in list.as_slice() {
            let Move::Play { hand: h, how } = *m else { continue };
            if h != hand {
                continue;
            }
            let how = match how {
                How::Shift { onto, exerted } => How::Shift { onto, exerted: exerted || forced },
                How::Duo { .. } => how,
                _ => continue,
            };
            if !out.contains(&how) {
                out.push(how);
            }
        }
        out
    }

    /// A card's own `play_rule` static number `k` (the `perm & 0x7F` of a `PlayRule` move from
    /// the hand; the `cost & 0x7F` of one paying its own alternate Shift cost from another zone).
    fn self_play_rule(&self, card: u16, k: u8) -> Option<LabStatic> {
        let lc = self.db.lab.cards[self.lab_ix(card)?];
        (k < lc.n_statics).then(|| self.db.lab.statics[lc.statics as usize + k as usize])
    }

    /// The free Shifts a card's own `self_shift_free_cost` rule `st` (FOOLS!) offers for the card
    /// at `index` in `zone`: none unless the rule's condition holds and its cost can be paid in
    /// full (rule 1.5.3), `amount` discard cards its `cm` matches. The card being played isn't
    /// counted among them (another copy of it is): the task file's reading and play_rules.py's
    /// (`c.instance!=cid.instance`), not a rules result. Whether the card being played may pay
    /// its own cost is a question the rules text doesn't decide (FOOLS! has no "other", 6.1.6).
    fn shift_cost_plays(&self, p: u8, zone: u8, index: u8, card: u16, st: LabStatic, forced: bool) -> Vec<How> {
        if st.kind != 9 || st.rule != 13 || st.amount <= 0 {
            return Vec::new();
        }
        if st.cond != 0 && !self.lab_pred(st.cond, p, EMPTY) {
            return Vec::new();
        }
        let d = &self.players[p as usize];
        let can_pay = (0..d.discard_len)
            .filter(|&j| !(zone == 1 && j == index) && self.card_matches(st.cm, d.discard[j as usize], false))
            .count();
        if can_pay < st.amount as usize {
            return Vec::new();
        }
        self.free_shifts_of(p, zone, index, card, forced)
    }

    /// Maleficent & Diablo - Evil Incarnate's FOOLS! when a permission lets her be played from
    /// another zone (The Horned King - Merciless Master, CAULDRON'S POWER: "you may play
    /// characters from your discard. If you do, they enter play exerted. (You pay all costs.)";
    /// Remember Me; The Black Cauldron): one move per free Shift of each of the card's
    /// `self_shift_free_cost` rules, marked `cost: 0x80 | k` (rules 1.2.1, 1.5.5.2, 4.3.2.2: an
    /// alternate cost, chosen as the card is played; play_rules.py `extra_play_actions`, method
    /// `shift_bottom_cost`). Its cards are chosen next (`Pending::ShiftCost`).
    fn push_shift_cost_plays(&self, p: u8, zone: u8, index: u8, card: u16, perm: u8, forced: bool, out: &mut MoveList) {
        let Some(lix) = self.lab_ix(card) else { return };
        let lc = self.db.lab.cards[lix];
        for k in 0..lc.n_statics.min(0x7F) {
            let st = self.db.lab.statics[lc.statics as usize + k as usize];
            for how in self.shift_cost_plays(p, zone, index, card, st, forced) {
                out.push(Move::PlayRule { zone, index, how, perm, cost: 0x80 | k });
            }
        }
    }

    /// `Pending::ShiftCost`'s moves: each discard card the cost may take (play_rules.py
    /// `play_rule_choices` for `playrule_shift_bottom_cost`), never the card being played (from
    /// the discard, `index`). The player paying chooses which cards and, one at a time, their
    /// order (FOOLS!: "5 character cards from your discard ... in any order"; rules 1.2.1,
    /// 4.3.2.4).
    fn shift_cost_choices(&self, out: &mut MoveList) {
        let Pending::ShiftCost { zone, index, perm, rule, .. } = self.pending else { return };
        let p = self.active;
        let Some(card) = self.play_rule_card(p, zone, index, perm) else { return };
        let Some(st) = self.self_play_rule(card, rule) else { return };
        let pl = &self.players[p as usize];
        for j in 0..pl.discard_len {
            if !(zone == 1 && j == index) && self.card_matches(st.cm, pl.discard[j as usize], false) {
                out.push(Move::Choose(j as u16));
            }
        }
    }

    /// Pay one card of an alternate Shift cost (play_rules.py `resume_play_rule`,
    /// `playrule_shift_bottom_cost`): discard card j goes to the bottom of the deck, under the
    /// cards the cost put there before it, and leaving the discard is announced; after the last
    /// card the card is played from its zone through its permission, its Shift made for free
    /// (rules 1.5.5.3, 4.3.2.4, 4.3.3.1). A card the cost can't take is no choice: nothing
    /// happens.
    fn pay_shift_cost(&mut self, j: u16) {
        let Pending::ShiftCost { zone, mut index, how, perm, rule, left } = self.pending else { return };
        let p = self.active;
        let Some(card) = self.play_rule_card(p, zone, index, perm) else { return };
        let Some(st) = self.self_play_rule(card, rule) else { return };
        let pl = &self.players[p as usize];
        if j >= pl.discard_len as u16 || (zone == 1 && j == index as u16) || !self.card_matches(st.cm, pl.discard[j as usize], false) {
            return;
        }
        let Some((c, _)) = self.disc_remove(p, j as usize) else { return };
        if zone == 1 && j < index as u16 {
            index -= 1;
        }
        // From the discard, a public zone.
        self.put_bottom(p, c, Kn::BOTH);
        let saved = self.trail.ev_card;
        self.trail.ev_card = c;
        self.note(EV_DISCARD_LEFT, p, EMPTY);
        self.trail.ev_card = saved;
        if left > 1 {
            self.pending = Pending::ShiftCost { zone, index, how, perm, rule, left: left - 1 };
        } else {
            self.pending = Pending::None;
            self.play_from_zone(zone, index, how, perm, card, true);
        }
    }

    /// The ways a hand card can be played at no cost (for its own `self_free` rules).
    fn free_casts_of(&self, p: u8, hand: u8) -> Vec<How> {
        let mut g = self.clone();
        g.players[p as usize].ink_drops = 60;
        let mut list = MoveList::default();
        g.legal_plays(p, &mut list);
        let mut out = Vec::new();
        for m in list.as_slice() {
            if let Move::Play { hand: h, how: how @ How::Cast { .. } } = *m {
                if h == hand && !out.contains(&how) {
                    out.push(how);
                }
            }
        }
        out
    }

    /// Permissions to play from the discard (play_rules.py `_play_permissions`): a
    /// `zone_permission` static on the player's own board whose condition holds (The Horned
    /// King, while exerted), then the turn permissions. (perm, covered cards, enters exerted).
    fn discard_permissions(&self, p: u8) -> Vec<(u8, u16, bool)> {
        let mut out = Vec::new();
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.slots[s].owner != p {
                continue;
            }
            let Some(lix) = self.lab_ix(self.slots[s].card) else { continue };
            let lc = self.db.lab.cards[lix];
            for k in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + k as usize];
                if st.kind == 9 && st.rule == 14 && st.zone == 2 && (st.cond == 0 || self.lab_pred(st.cond, p, s as u8)) {
                    out.push((s as u8, st.cm, st.exerted != 0));
                }
            }
        }
        for (t, r) in self.play_perms.iter().enumerate() {
            if r.owner == p && r.zone == 2 {
                out.push((0x40 | t as u8, r.filter, r.forced));
            }
        }
        out
    }

    /// Whether the permission `perm` that lets player `p` play a card from `zone` (1 the discard,
    /// 2 under its item) makes it enter play exerted: The Horned King - Merciless Master's
    /// CAULDRON'S POWER ("If you do, they enter play exerted.") and Remember Me do, The Black
    /// Cauldron's RISE AND JOIN ME! doesn't (`discard_permissions`; `PlayPerm::forced`). A card's
    /// own rule (`perm` 0x80 | k) and the top of the deck have no such permission.
    fn perm_exerts(&self, p: u8, zone: u8, perm: u8) -> bool {
        match zone {
            1 => self.discard_permissions(p).iter().any(|&(q, _, forced)| q == perm && forced),
            2 => perm & 0xC0 == 0x40 && self.play_perms.get((perm & 0x3F) as usize).is_some_and(|r| r.forced),
            _ => false,
        }
    }

    /// Python `extra_play_actions` (play_rules.py): `perm` is 0x80 | static index for a hand
    /// card's own rule (always free), 0x40 | row for a turn permission, otherwise the slot whose
    /// static permits it. `self_free_cost` lists one move per discard card that can pay;
    /// `self_shift_free_cost` one per free Shift, its cost chosen next (`Pending::ShiftCost`):
    /// from the hand through its own rule (`perm` 0x80 | k), from another zone through the
    /// permission with `cost` 0x80 | k (`push_shift_cost_plays`).
    pub(crate) fn legal_play_rules(&self, p: u8, out: &mut MoveList) {
        let hand_len = self.players[p as usize].hand_len;
        for i in 0..hand_len {
            let card = self.players[p as usize].hand[i as usize];
            let Some(lix) = self.lab_ix(card) else { continue };
            let lc = self.db.lab.cards[lix];
            for k in 0..lc.n_statics {
                let st = self.db.lab.statics[lc.statics as usize + k as usize];
                if st.kind != 9 || (st.rule != 2 && st.rule != 12 && st.rule != 13) {
                    continue;
                }
                if st.cond != 0 && !self.lab_pred(st.cond, p, EMPTY) {
                    continue;
                }
                // Maleficent & Diablo - Evil Incarnate, FOOLS!: "You may put 5 character cards
                // from your discard on the bottom of your deck in any order to shift this character
                // for free." An alternate cost for the card's Shift (rules 1.5.5, 1.5.5.2, 4.3.2.2,
                // 8.10.1), offered only when it can be paid in full (1.5.3): `amount` cards its `cm`
                // matches. One move per base the Shift takes; the cards are chosen next.
                if st.rule == 13 {
                    for how in self.shift_cost_plays(p, 0, i, card, st, false) {
                        out.push(Move::PlayRule { zone: 0, index: i, how, perm: 0x80 | k, cost: 255 });
                    }
                    continue;
                }
                let costs: Vec<u8> = if st.rule == 2 {
                    vec![255]
                } else {
                    let d = &self.players[p as usize];
                    (0..d.discard_len).filter(|&j| self.card_matches(st.cm, d.discard[j as usize], false)).collect()
                };
                if costs.is_empty() {
                    continue;
                }
                for how in self.free_casts_of(p, i) {
                    for &cost in &costs {
                        out.push(Move::PlayRule { zone: 0, index: i, how, perm: 0x80 | k, cost });
                    }
                }
            }
        }
        for (perm, filter, forced) in self.discard_permissions(p) {
            let n = self.players[p as usize].discard_len;
            for j in 0..n {
                let card = self.players[p as usize].discard[j as usize];
                if !self.card_matches(filter, card, false) || self.name_locked(p, card) {
                    continue;
                }
                for (how, cost) in self.plays_as_from_hand(p, 1, j, card, forced) {
                    out.push(Move::PlayRule { zone: 1, index: j, how, perm, cost });
                }
                // "You pay all costs": the card's own alternate Shift cost too (FOOLS!).
                self.push_shift_cost_plays(p, 1, j, card, perm, forced, out);
            }
        }
        // play_rules.py `_play_rule_rows` for zone "under": the faceup cards under that particular
        // item, from where it sits in its stack up (`_play_under_origin`; `u['faceup']`).
        for t in 0..self.play_perms.len() as u8 {
            let r = &self.play_perms[t as usize];
            if r.owner != p || r.zone != 3 {
                continue;
            }
            let Some((src, start)) = self.under_origin(t) else { continue };
            for j in start..self.slots[src as usize].under_len {
                let card = self.slots[src as usize].under[j as usize];
                if self.slots[src as usize].under_down & (1 << j) != 0 {
                    continue;
                }
                if !self.card_matches(r.filter, card, false) || self.name_locked(p, card) {
                    continue;
                }
                for (how, cost) in self.plays_as_from_hand(p, 2, j, card, r.forced) {
                    out.push(Move::PlayRule { zone: 2, index: j, how, perm: 0x40 | t, cost });
                }
                self.push_shift_cost_plays(p, 2, j, card, 0x40 | t, r.forced, out);
            }
        }
    }

    /// The ways a card from another zone can be played under a permission, each with the `cost`
    /// of its `Move::PlayRule`, read off a copy with the card in hand; with `forced`, "they enter
    /// play exerted" (applied_rules.py `entry_choice_options`). `card` is at `index` in `zone` (1
    /// the discard, 2 under the permission's item).
    /// - Paid casts and Shifts: `cost` 255. Every Shift the card has, a two-base Duo or Combo
    ///   Shift included (`How::Duo`): "These variant keywords are Shift abilities and follow all
    ///   rules for the Shift keyword" (8.10.8; 8.10.8.3, 8.10.8.4), and neither The Horned King -
    ///   Merciless Master's CAULDRON'S POWER nor Remember Me nor The Black Cauldron's RISE AND JOIN
    ///   ME! changes how the card may be paid (4.3.2.2, 1.5.5.2): its Duo or Combo Shift cost, when
    ///   it can be paid (1.5.3; `legal_shifts`). That move carries no entry state, so "they enter
    ///   play exerted" is the permission's, read as the card is played (`play_from_zone`, 8.10.3).
    /// - The card's own "for free" rules (play rules 2 and 12; play_rules.py
    ///   `_card_self_free_options`): Pudge - Controls the Weather, GOOD FRIEND: "If you have a
    ///   character named Lilo in play, you can play this character for free."; Hand-in-the-Box -
    ///   Sid's Toy, SPRING-LOADED: "You may put a Toy character card from your discard on the
    ///   bottom of your deck to play this character for free." A permission changes only where
    ///   the card is played from (1.2.1); its player still announces how to play it, for its ink
    ///   cost or an alternate cost (4.3.2.1, 4.3.2.2, 1.5.5), and "for free" is one (1.5.5.3).
    ///   CAULDRON'S POWER's "(You pay all costs.)" is reminder text, not rules text (1.1.7), and no
    ///   Core permission plays "for free" (6.1.7). Each free cast is offered when its condition
    ///   holds: a rule without a cost card as `cost` 0x80 | k (its static k), one with a cost card
    ///   once per discard card that can pay (1.5.3), `cost` that card's index, the card put on the
    ///   bottom of the deck as from the hand. Never the card being played (from the discard,
    ///   `index`): the current reading of open question OQ-11, as for FOOLS!
    ///   (`shift_cost_plays`), not a rules result.
    fn plays_as_from_hand(&self, p: u8, zone: u8, index: u8, card: u16, forced: bool) -> Vec<(How, u8)> {
        let mut g = self.clone();
        {
            let pl = &mut g.players[p as usize];
            // Never reached: decks hold at most MAX_ZONE cards and every card stays in its own player's zones (MAX_ZONE, D07).
            if pl.hand_len as usize >= MAX_ZONE {
                return Vec::new();
            }
            pl.hand[pl.hand_len as usize] = card;
            pl.hand_len += 1;
        }
        let h = g.players[p as usize].hand_len - 1;
        // The copy's casts and Shifts of the card, entering exerted with `forced` (a two-base
        // Shift's exerted entry is applied as it is played: `play_from_zone`).
        let entries = |g: &Game, casts_only: bool| -> Vec<How> {
            let mut list = MoveList::default();
            g.legal_plays(p, &mut list);
            let mut seen: Vec<How> = Vec::new();
            for m in list.as_slice() {
                let Move::Play { hand, how } = *m else { continue };
                if hand != h {
                    continue;
                }
                let how = match how {
                    How::Cast { exerted } => How::Cast { exerted: exerted || forced },
                    How::Shift { onto, exerted } if !casts_only => How::Shift { onto, exerted: exerted || forced },
                    How::Duo { .. } if !casts_only => how,
                    _ => continue,
                };
                if !seen.contains(&how) {
                    seen.push(how);
                }
            }
            seen
        };
        let mut out: Vec<(How, u8)> = entries(&g, false).into_iter().map(|how| (how, 255)).collect();
        let Some(lix) = self.lab_ix(card) else { return out };
        let lc = self.db.lab.cards[lix];
        let d = &self.players[p as usize];
        let mut costs: Vec<u8> = Vec::new();
        for k in 0..lc.n_statics.min(0x7F) {
            let st = self.db.lab.statics[lc.statics as usize + k as usize];
            if st.kind != 9 || (st.rule != 2 && st.rule != 12) {
                continue;
            }
            if st.cond != 0 && !self.lab_pred(st.cond, p, EMPTY) {
                continue;
            }
            if st.rule == 2 {
                costs.push(0x80 | k);
                continue;
            }
            for j in 0..d.discard_len {
                if !(zone == 1 && j == index) && self.card_matches(st.cm, d.discard[j as usize], false) && !costs.contains(&j) {
                    costs.push(j);
                }
            }
        }
        if costs.is_empty() {
            return out;
        }
        // "For free": whatever the ink (as `free_casts_of` reads a hand card's free casts).
        g.players[p as usize].ink_drops = 60;
        for how in entries(&g, true) {
            for &cost in &costs {
                out.push((how, cost));
            }
        }
        out
    }

    /// play_rules.py `_play_under_origin`: the permission's item and the first index of the
    /// cards under it in that slot's stack (0 while the item is the top card; past it once a
    /// Shift covered it). None once the item has left play: the card in its slot is then another
    /// card (`Perm::seq` differs, rule 7.1.6), even a second copy of the item with cards put under
    /// it, and "this item" of The Black Cauldron's RISE AND JOIN ME! isn't it.
    fn under_origin(&self, t: u8) -> Option<(u8, u8)> {
        let r = self.play_perms.get(t as usize)?;
        let src = r.source;
        if r.zone != 3 || src == EMPTY || !self.occupied[src as usize] || self.slots[src as usize].seq != r.source_seq {
            return None;
        }
        let perm = &self.slots[src as usize];
        if perm.card == r.source_card {
            return Some((src, 0));
        }
        let k = perm.under[..perm.under_len as usize].iter().position(|c| *c == r.source_card)?;
        Some((src, k as u8 + 1))
    }

    /// The card a `PlayRule` move plays: from the hand, the discard, or under its item. Zone 3 is
    /// the top of the deck (`index` counted from the top), where a card a play instruction plays
    /// waits while its own alternate Shift cost is paid (`pr_execute`, `Pending::ShiftCost`).
    pub fn play_rule_card(&self, player: u8, zone: u8, index: u8, perm: u8) -> Option<u16> {
        if zone == 3 {
            return ((index as usize) < self.dk_len(player)).then(|| self.dk_at(player, index as usize));
        }
        if zone != 2 {
            return self.zone_card(player, zone, index);
        }
        let (src, _) = self.under_origin(perm & 0x3F)?;
        let s = &self.slots[src as usize];
        (index < s.under_len).then(|| s.under[index as usize])
    }

    /// Python `perform_play_rule`: the cost card goes to the bottom of the deck first, then the
    /// card is played from its zone (leaving the discard is announced), and a name-locking
    /// permission remembers the names played through it.
    pub(crate) fn do_play_rule(&mut self, zone: u8, mut index: u8, how: How, perm: u8, cost: u8) {
        let p = self.active;
        let Some(card) = self.play_rule_card(p, zone, index, perm) else { return };
        let mut free = perm & 0x80 != 0;
        // A `self_shift_free_cost` rule (FOOLS!): its cards are chosen and paid first, one at a
        // time (`Pending::ShiftCost`), then the Shift is made for free (rules 4.3.2.4, 4.3.3).
        // From the hand the rule is the move's own (`perm` 0x80 | k); from another zone the move
        // is the permission's and names the rule in `cost` (0x80 | k; `push_shift_cost_plays`).
        let own = if zone == 0 && free {
            Some(perm & 0x7F)
        } else if zone != 0 && cost != 255 && cost & 0x80 != 0 {
            Some(cost & 0x7F)
        } else {
            None
        };
        if let Some(rule) = own {
            if let Some(st) = self.self_play_rule(card, rule).filter(|st| st.kind == 9 && st.rule == 13) {
                if matches!(how, How::Shift { .. } | How::Duo { .. }) && st.amount > 0 {
                    self.pending = Pending::ShiftCost { zone, index, how, perm, rule, left: st.amount as u8 };
                }
                return;
            }
            if zone != 0 {
                // The card's own plain "for free" rule (play rule 2: Pudge - Controls the
                // Weather's GOOD FRIEND) through the permission: played for free (rules 1.5.5.3,
                // 4.3.2.2; `plays_as_from_hand`).
                if self.self_play_rule(card, rule).is_some_and(|st| st.kind == 9 && st.rule == 2) {
                    self.play_from_zone(zone, index, how, perm, card, true);
                }
                return;
            }
        }
        if cost != 255 {
            // From another zone `cost` is the discard card that pays the card's own
            // `self_free_cost` rule (play rule 12, Hand-in-the-Box - Sid's Toy's SPRING-LOADED;
            // `plays_as_from_hand`): a card that rule takes, never the card being played (the
            // current reading of open question OQ-11). The card is then played for free.
            if zone != 0 {
                let Some(c) = self.zone_card(p, 1, cost) else { return };
                let takes = self.lab_ix(card).is_some_and(|lix| {
                    let lc = self.db.lab.cards[lix];
                    (0..lc.n_statics).any(|k| {
                        let st = self.db.lab.statics[lc.statics as usize + k as usize];
                        st.kind == 9 && st.rule == 12 && (st.cond == 0 || self.lab_pred(st.cond, p, EMPTY)) && self.card_matches(st.cm, c, false)
                    })
                });
                if !takes || zone == 1 && cost == index {
                    return;
                }
                free = true;
            }
            if let Some((c, _)) = self.disc_remove(p, cost as usize) {
                // From the discard the card being played moves down past the cost card.
                if zone == 1 && cost < index {
                    index -= 1;
                }
                // From the discard, a public zone.
                self.put_bottom(p, c, Kn::BOTH);
                let saved = self.trail.ev_card;
                self.trail.ev_card = c;
                self.note(EV_DISCARD_LEFT, p, EMPTY);
                self.trail.ev_card = saved;
            }
        }
        self.play_from_zone(zone, index, how, perm, card, free);
    }

    /// The rest of Python `perform_play_rule` once the costs are paid: the card leaves its zone
    /// and is played (leaving the discard is announced), and a name-locking permission remembers
    /// the names played through it. `card` is the card at `index` in `zone`.
    fn play_from_zone(&mut self, zone: u8, index: u8, how: How, perm: u8, card: u16, free: bool) {
        let p = self.active;
        // From another zone an exerted entry is the permission's ("they enter play exerted");
        // a card that may enter exerted anyway is unaffected. A two-base Duo or Combo Shift's
        // move carries no entry state, so its permission says: "If an effect on a shifted
        // character causes it to enter play exerted, it becomes exerted as it enters play, even if
        // the card it was on top of is ready" (8.10.3; 8.10.8: the variants are Shifts).
        self.force_exert = zone != 0
            && match how {
                How::Cast { exerted } | How::Shift { exerted, .. } => exerted,
                How::Duo { .. } => self.perm_exerts(p, zone, perm),
                _ => false,
            };
        match zone {
            0 => self.do_play(index, how, free),
            // Python `perform_play_rule` for zone "under": the card leaves the stack (no event)
            // and is played as from hand.
            2 => {
                if let Some((src, _)) = self.under_origin(perm & 0x3F) {
                    // A faceup card (only those are offered), played: public.
                    self.remove_under(src, index as usize, Out::PUBLIC);
                    // It is played: public.
                    self.push_hand(p, card, Kn::BOTH);
                    let hand = self.players[p as usize].hand_len - 1;
                    self.do_play(hand, how, free);
                }
            }
            // The top of the deck: a card a play instruction revealed there (Kristoff's Lute, Dash
            // Parr - Super Fast), once its alternate Shift cost is paid (`pr_execute`).
            3 => self.pr_execute(PlayOpt { zone: 4, index, how, drops: 255, singers: 0, cost: 255 }, p, free),
            _ => self.pr_execute(PlayOpt { zone: 2, index, how, drops: 255, singers: 0, cost: 255 }, p, free),
        }
        self.force_exert = false;
        if perm & 0xC0 == 0x40 {
            let t = (perm & 0x3F) as usize;
            if t < self.play_perms.len() && self.play_perms[t].name_lock {
                let names: Vec<u16> = self.lock_names(card);
                let r = &mut self.play_perms[t];
                // Every name is kept (`PlayPerm::used`: no limit).
                for n in names {
                    if !r.used.contains(&n) {
                        r.used.push(n);
                    }
                }
            }
        }
    }
}
