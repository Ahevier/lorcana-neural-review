//! Fail-closed transitions for the planner's bounded winning-turn proof search.
//!
//! This is an audit of the actual interpreter path, not repeated tests of sampled deals.
//! Ordinary games have no audit. An audited copy uses its own known-card re-deal and rejects
//! hidden-zone operations, hidden-dependent quantities and opponent decisions. An opaque draw
//! is permitted only when the same transition ends in a win without using the card identity. Unsupported
//! operations make a branch unknown, even when their particular sampled outcome would win.
use super::*;
use std::sync::atomic::{AtomicBool, AtomicU8, Ordering};

#[derive(Clone, Debug)]
pub(super) struct WinningTurnAudit {
    viewer: u8,
    // Nested engine probes clone Game while generating moves. Share the flag within one
    // transition so an unsafe read on such a probe cannot silently disappear with its clone.
    blocked: Arc<AtomicBool>,
    draws: Arc<[AtomicU8; 2]>,
    drawing: Arc<AtomicBool>,
}
impl WinningTurnAudit {
    fn new(viewer: u8) -> Self {
        Self { viewer, blocked: Arc::new(AtomicBool::new(false)),
            draws: Arc::new([AtomicU8::new(0), AtomicU8::new(0)]), drawing: Arc::new(AtomicBool::new(false)) }
    }
}

// Stream typed rule fields into two compact digests. This preserves every field
// represented by the original key without formatting fixed arrays as Debug text.
struct ProofKeySink { a: u64, b: u64 }
impl ProofKeySink { fn new() -> Self { Self { a: 0xcbf29ce484222325, b: 0x9e3779b97f4a7c15 } } }
impl std::hash::Hasher for ProofKeySink {
    fn finish(&self) -> u64 { self.a }
    fn write(&mut self, bytes: &[u8]) {
        for &byte in bytes {
            self.a = (self.a ^ byte as u64).wrapping_mul(0x100000001b3);
            self.b = self.b.rotate_left(7).wrapping_add(byte as u64).wrapping_mul(0x9e3779b185ebca87);
        }
    }
}

impl Game {
    /// Make a separate, knowledge-safe verifier. Never consume the pilot's or referee's RNG.
    /// A result must subsequently be reached using only the audited legal/apply methods below.
    pub fn winning_turn_start(&self, me: u8) -> Option<Game> {
        if me > 1 || self.outcome != Outcome::Ongoing || self.to_move() != me {
            return None;
        }
        let mut rng = Rng::new(0x7774_7572_6e5f_7631);
        let mut g = self.redeal_known(me, &mut rng);
        g.random_hint = None;
        g.shuffle_hint = None;
        g.winning_turn_audit = Some(WinningTurnAudit::new(me));
        if !g.winning_turn_initial_context_public() { return None; }
        g.winning_turn_context_allowed(me).then_some(g)
    }

    /// Legal moves whose generation did not inspect an unknown card. `None` means unknown,
    /// not that no winning move exists. EndTurn is allowed only while its public end-step
    /// effects resolve before control passes to the opponent.
    pub fn winning_turn_legal(&self, me: u8) -> Option<MoveList> {
        let a = self.winning_turn_audit.as_ref()?;
        if a.viewer != me || a.blocked.load(Ordering::Relaxed) || !self.winning_turn_context_allowed(me) {
            return None;
        }
        let legal = self.legal();
        if a.blocked.load(Ordering::Relaxed) {
            return None;
        }
        let mut moves = MoveList::default();
        for &mv in legal.as_slice() {
            if !matches!(mv, Move::Mulligan(_) | Move::Boost(_)) {
                moves.push(mv);
            }
        }
        Some(moves)
    }

    /// Try one move on an isolated verifier. A successful return certifies only that this
    /// transition was public and deterministic. The planner must still prove a terminal win.
    pub fn winning_turn_apply(&self, me: u8, mv: Move) -> Option<Game> {
        let a = self.winning_turn_audit.as_ref()?;
        if a.viewer != me || a.blocked.load(Ordering::Relaxed) || !self.winning_turn_context_allowed(me) {
            return None;
        }
        let mut after = self.clone();
        // Sibling search branches do not poison each other. Internal clones in this transition
        // still share this new flag, including `drops_split`/free-play legality probes.
        after.winning_turn_audit = Some(WinningTurnAudit::new(me));
        let legal = after.winning_turn_legal(me)?;
        if !legal.as_slice().contains(&mv) {
            return None;
        }
        let hidden = after.winning_turn_hidden_snapshot(me);
        let mut before_rng = after.rng;
        let rng_next = before_rng.next_u64();
        after.apply(mv);
        let mut after_rng = after.rng;
        let audit = after.winning_turn_audit.as_ref()?;
        let blocked = audit.blocked.load(Ordering::Relaxed);
        let draws = [audit.draws[0].load(Ordering::Relaxed), audit.draws[1].load(Ordering::Relaxed)];
        let opaque_draw = draws.iter().any(|&n| n != 0);
        let hidden_after = after.winning_turn_hidden_snapshot(me);
        let hidden_ok = if opaque_draw {
            // The only permitted hidden change is taking exactly these top cards into hand.
            // Their identities never guide the move: any identity-sensitive continuation is
            // blocked below, and a nonterminal result is never returned to the search.
            let decks_ok = (0..2).all(|p| {
                let n = draws[p] as usize;
                n <= hidden.0[p].len() && hidden_after.0[p] == hidden.0[p][..hidden.0[p].len() - n]
            });
            let p = 1 - me as usize;
            let mut expected_hand = hidden.1.clone();
            expected_hand.extend(hidden.0[p].iter().rev().take(draws[p] as usize).copied());
            decks_ok && hidden_after.1 == expected_hand && hidden_after.2 == hidden.2
        } else { hidden == hidden_after };
        if blocked || (opaque_draw && after.outcome != Outcome::Win(me)) || after.active != self.active || after.turn != self.turn || after.clock != self.clock
            || after_rng.next_u64() != rng_next || !hidden_ok {
            return None;
        }
        if after.outcome == Outcome::Win(me) {
            return Some(after);
        }
        if after.outcome != Outcome::Ongoing || !after.winning_turn_context_allowed(me) {
            return None;
        }
        Some(after)
    }

    /// Compact cycle key including pending frames, once-only uses, payments and history.
    /// Knowledge is disabled in these re-dealt copies; database, audit and the frozen RNG
    /// are excluded. A digest collision can only prune a branch, never create a win proof.
    pub fn winning_turn_key(&self) -> String {
        use std::hash::Hash;
        let mut sink = ProofKeySink::new();
        // Vacant slots are always Perm::empty(); retain the occupied indices explicitly.
        for (slot, perm) in self.slots.iter().enumerate().filter(|(s, _)| self.occupied[*s]) {
            slot.hash(&mut sink);
            perm.hash(&mut sink);
        }
        self.players.hash(&mut sink);
        self.occupied.hash(&mut sink);
        self.turn.hash(&mut sink);
        self.active.hash(&mut sink);
        self.phase.hash(&mut sink);
        self.pending.hash(&mut sink);
        self.frame.hash(&mut sink);
        self.bag[..self.bag_len as usize].hash(&mut sink);
        self.bag_len.hash(&mut sink);
        self.bag_player.hash(&mut sink);
        self.challenge.hash(&mut sink);
        self.limbo[..self.limbo_n as usize].hash(&mut sink);
        self.limbo_n.hash(&mut sink);
        self.play_ser[..self.limbo_n as usize].hash(&mut sink);
        self.disc_ser.hash(&mut sink);
        self.ser_next.hash(&mut sink);
        self.reductions[..self.red_len as usize].hash(&mut sink);
        self.red_len.hash(&mut sink);
        self.outcome.hash(&mut sink);
        self.activations.hash(&mut sink);
        self.inked.hash(&mut sink);
        self.end_queued.hash(&mut sink);
        self.effects_cleared.hash(&mut sink);
        self.choosing.hash(&mut sink);
        self.trail.hash(&mut sink);
        self.hist.hash(&mut sink);
        self.free_moves.hash(&mut sink);
        self.merged.hash(&mut sink);
        self.clock.hash(&mut sink);
        self.ref_fx[..self.ref_n as usize].hash(&mut sink);
        self.ref_n.hash(&mut sink);
        self.pays[..self.pay_n as usize].hash(&mut sink);
        self.drops_plan.hash(&mut sink);
        self.play_perms.hash(&mut sink);
        self.force_exert.hash(&mut sink);
        self.pay_n.hash(&mut sink);
        self.once_fx[..self.once_n as usize].hash(&mut sink);
        self.once_slot[..self.once_n as usize].hash(&mut sink);
        self.once_n.hash(&mut sink);
        format!("{:016x}{:016x}", sink.a, sink.b)
    }

    fn winning_turn_context_allowed(&self, me: u8) -> bool {
        if self.frame.active && self.frame.controller != me { return false; }
        if self.to_move() != me || !matches!(self.phase, Phase::Main | Phase::End) {
            return false;
        }
        match self.pending {
            Pending::Reveal { .. } | Pending::TopCard | Pending::ReadyCap => return false,
            Pending::Hand { player, .. } if player != me => return false,
            Pending::ShiftCost { zone: 3, .. } => return false,
            Pending::Look => {
                // Cost choices on our hand/board are safe. Other Look contexts are allowed
                // only for an explicitly supported public operation (damage, movement,
                // recovery from the public discard); deck looks never pass this check.
                if !matches!(self.frame.lk_stage, ACT_DISCARD | ACT_BANISH | ACT_REVEAL) {
                    let Some(op) = self.db.lab.ops.get(self.frame.ip as usize).copied() else { return false };
                    if !self.winning_turn_op_allowed(op) { return false; }
                }
            }
            _ => {}
        }
        true
    }

    // A second, independent defence against helpers that move hidden cards. All decks and
    // the opposing hand are frozen; facedown piles cannot move. Known public cards may still
    // enter an inkwell. Moving existing ink cards is rejected by the operation allowlist.
    fn winning_turn_hidden_snapshot(&self, me: u8) -> (Vec<Vec<u16>>, Vec<u16>, Vec<(u8, u16, usize, u16)>) {
        let decks = self.players.iter().map(|p| p.deck[..p.deck_len as usize].to_vec()).collect();
        let p = &self.players[1 - me as usize];
        let hand = p.hand[..p.hand_len as usize].to_vec();
        let mut piles = Vec::new();
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] { continue; }
            let p = self.slots[s];
            for i in 0..p.under_len as usize {
                if p.under_down & (1u64 << i) != 0 { piles.push((s as u8, p.seq, i, p.under[i])); }
            }
        }
        (decks, hand, piles)
    }

    pub(super) fn winning_turn_has_opaque_draw(&self) -> bool {
        self.winning_turn_audit.as_ref().is_some_and(|a| a.draws.iter().any(|n| n.load(Ordering::Relaxed) != 0))
    }

    pub(super) fn winning_turn_draw_scope(&self, on: bool) {
        if let Some(a) = &self.winning_turn_audit { a.drawing.store(on, Ordering::Relaxed); }
    }

    pub(super) fn winning_turn_note_draw(&self, player: u8) {
        if let Some(a) = &self.winning_turn_audit { a.draws[player as usize].fetch_add(1, Ordering::Relaxed); }
    }

    pub(super) fn winning_turn_deck_pop_allowed(&self) -> bool {
        self.winning_turn_audit.as_ref().map_or(true, |a| a.drawing.load(Ordering::Relaxed))
    }

    pub(super) fn winning_turn_foreign_controller(&self, controller: u8) -> bool {
        self.winning_turn_audit.as_ref().is_some_and(|a| a.viewer != controller)
    }

    fn winning_turn_event_public(&self, card: u16, subject: u8, ser: u16) -> bool {
        if card == u16::MAX { return true; }
        if subject != EMPTY && (subject as usize) < MAX_SLOTS && self.occupied[subject as usize] {
            let p = self.slots[subject as usize];
            if p.card == card || (0..p.under_len as usize).any(|i| p.under_down & (1u64 << i) == 0 && p.under[i] == card) {
                return true;
            }
        }
        if ser != 0 {
            for player in 0..2u8 {
                let p = &self.players[player as usize];
                if (0..p.discard_len as usize).any(|i| self.disc_ser_at(player, i) == ser && p.discard[i] == card) { return true; }
            }
            if (0..self.limbo_n as usize).any(|i| self.play_ser[i] == ser && self.limbo[i].card == card) { return true; }
        }
        false
    }

    pub(super) fn winning_turn_frame_event_public(&self) -> bool {
        self.winning_turn_audit.is_none()
            || self.winning_turn_event_public(self.frame.ev_card, self.frame.subject, self.frame.ev_ser)
    }

    fn winning_turn_initial_context_public(&self) -> bool {
        if self.frame.active && !self.winning_turn_frame_event_public() { return false; }
        self.bag[..self.bag_len as usize].iter().all(|item| {
            item.ability != 181 || self.winning_turn_event_public(item.ev_card, item.ctx_player, item.ev_ser)
        })
    }

    pub(super) fn winning_turn_block(&self) {
        if let Some(a) = &self.winning_turn_audit {
            a.blocked.store(true, Ordering::Relaxed);
        }
    }

    pub(super) fn winning_turn_count_allowed(&self, ix: u16, owner: u8) -> bool {
        let Some(a) = &self.winning_turn_audit else { return true; };
        let Some(c) = self.db.lab.counts.get(ix as usize) else { return false; };
        if c.mode == 2 {
            // Filtered history may name a card privately put in an inkwell or drawn. Counts
            // without an identity filter/distinctness use only public event occurrence.
            return c.filt == 0 && c.distinct == 0;
        }
        if c.mode == 1 || c.zone == 6 { return true; } // public board
        if c.zone == 2 { return true; } // public discard
        if c.filt == 0 && c.distinct == 0 { return true; } // public zone size only
        // A filtered hand count is safe only if the sole counted seat is the verifier.
        let seat = match c.side { 2 => 1 - owner, 0 => return false, _ => owner };
        c.zone == 1 && seat == a.viewer && a.draws[a.viewer as usize].load(Ordering::Relaxed) == 0
    }

    pub(super) fn winning_turn_instr_allowed(&self, i: Instr) -> bool {
        if self.winning_turn_audit.is_none() { return true; }
        if self.winning_turn_has_opaque_draw() && matches!(i, Instr::InkHandAny | Instr::DiscardChosen(..) | Instr::ReturnDiscard(..) | Instr::PlayFree { .. }) { return false; }
        matches!(i,
            Instr::Draw(..) | Instr::GainLore(..) | Instr::DealChosen(..) | Instr::DealEach(..)
            | Instr::BanishChosen(..) | Instr::BanishEach(..) | Instr::ExertChosen(..)
            | Instr::ExertUpTo(..) | Instr::ReadyChosen(..) | Instr::ReadyEach(..)
            | Instr::HealChosen(..) | Instr::HealEach(..) | Instr::BuffChosen(..)
            | Instr::BuffEach(..) | Instr::GrantChosen(..) | Instr::BounceChosen(..)
            | Instr::InkwellChosen(..) | Instr::InkwellSelf(..) | Instr::InkHandAny
            | Instr::DiscardChosen(..) | Instr::ReturnDiscard(..) | Instr::NextDiscount {..}
            | Instr::PlayFree {..} | Instr::MarkCantQuest | Instr::MarkCantReady
            | Instr::MarkCantQuestNext | Instr::DamageYoursThenOther {..} | Instr::Support
            | Instr::BanishSelfOrBounceAnother | Instr::Optional {..} | Instr::If {..}
            | Instr::ChooseBranch {..} | Instr::Goto(..) | Instr::GainDrops(..)
            | Instr::PutDamageChosen(..) | Instr::PutDamageEach(..) | Instr::BanishSelf
            | Instr::ExertAllInk | Instr::MarkCantChallenge)
    }

    pub(super) fn winning_turn_op_allowed(&self, op: LabOp) -> bool {
        if self.winning_turn_audit.is_none() { return true; }
        // This legacy free-play path addresses the active hand. It cannot be
        // used as a viewer-controlled proof primitive on the opposing turn.
        if op.kind == OpKind::SpawnTrigger && op.ext == 0
            && self.winning_turn_audit.as_ref().is_some_and(|a| self.active != a.viewer) {
            return false;
        }
        if self.winning_turn_has_opaque_draw() && matches!(op.kind,
            OpKind::Discard | OpKind::DiscardOwnHand | OpKind::DiscardPayment | OpKind::DiscardPlayer
            | OpKind::Recover | OpKind::RecoverEvent | OpKind::SpawnTrigger | OpKind::ReturnHand
            | OpKind::ZoneSourceReturn | OpKind::Pay) { return false; }
        // Default-deny: new interpreter opcodes cannot silently become a proof primitive.
        // These operations use public permanents, our known hand, public discard or counters.
        matches!(op.kind,
            OpKind::Draw | OpKind::DrawBoth | OpKind::Apply | OpKind::Banish | OpKind::BanishAll | OpKind::BanishSource
            | OpKind::BatchBanish | OpKind::BatchDamage | OpKind::BatchExert | OpKind::Branch
            | OpKind::ChooseGroup | OpKind::Damage | OpKind::DamageAll
            | OpKind::DamageBanishGroup | OpKind::DamageBanishStatGroup | OpKind::DamageBarrier
            | OpKind::DamageChooseGroup | OpKind::DamageMoveEach | OpKind::DamagePayment
            | OpKind::Discard | OpKind::DiscardOwnHand | OpKind::DiscardPayment | OpKind::DiscardPlayer
            | OpKind::EffectBlock | OpKind::Exert | OpKind::GainDrops | OpKind::Group | OpKind::Heal
            | OpKind::If | OpKind::InkExert | OpKind::LinkedApplyIf | OpKind::LinkedEventCard
            | OpKind::LinkedHealSpread | OpKind::LinkedSameNameBanish | OpKind::LinkedSingersReady
            | OpKind::Lore | OpKind::ChoiceLore | OpKind::MoveDamage | OpKind::MoveFree
            | OpKind::MoveFromHere | OpKind::MoveGroup | OpKind::MoveMany
            | OpKind::NamedPaymentModifier | OpKind::NextEntryModifier | OpKind::NextReadyCap
            | OpKind::OpponentLosesLore | OpKind::Optional | OpKind::Pay | OpKind::PaymentModifier
            | OpKind::PlayerChoose | OpKind::Ready | OpKind::ReadyInk | OpKind::Recover
            | OpKind::RecoverEvent | OpKind::ReturnHand | OpKind::RuleChallengesForbidden
            | OpKind::RulePlayForbidden | OpKind::SelfOp | OpKind::SourceBoundApply
            | OpKind::SpawnTrigger | OpKind::ToInk | OpKind::ZoneMoveAllDamage
            | OpKind::ZoneSourceReturn)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{CardSpec, AbilitySpec};

    fn fixture() -> Game {
        let mut finisher = CardSpec::item("Finisher", 1);
        finisher.abilities.push(AbilitySpec::new(Trigger::Activated, Cost::Exert,
            vec![Instr::GainLore(Who::Controller, 2), Instr::Draw(Who::Controller, 1)]));
        let mut drawer = CardSpec::character("Drawer", 1, 1, 3, 1);
        drawer.abilities.push(AbilitySpec::new(Trigger::Activated, Cost::Exert,
            vec![Instr::Draw(Who::Controller, 1)]));
        let mut db = CardDb::from_specs(vec![CardSpec::action("Filler", 1), finisher, drawer]);
        let catalog = &mut Arc::get_mut(&mut db).unwrap().lab;
        catalog.filts.push(CardFilt { types: TYPE_CHAR, ..CardFilt::default() });
        catalog.counts.push(CountSpec { mode: 0, zone: 1, side: 1, filt: 1,
            event: 0, other: 0, source: 0, distinct: 0, state: 0, at_source: 0, under: 0, by_owner: 0 });
        catalog.counts.push(CountSpec { mode: 2, zone: 6, side: 1, filt: 1,
            event: EV_DRAW, other: 0, source: 0, distinct: 0, state: 0, at_source: 0, under: 0, by_owner: 0 });
        let deck = vec![0; 20];
        Game::from_setup(db, [&deck, &deck], [&[], &[]], 0)
    }

    #[test]
    fn typed_cycle_key_preserves_pending_once_and_latent_rule_fields() {
        let g = fixture();
        let proof = g.winning_turn_start(0).unwrap();
        let key = proof.winning_turn_key();
        assert_eq!(key, proof.clone().winning_turn_key());
        assert_eq!(key.len(), 32);
        let mut other = proof.clone();
        other.pending = Pending::YesNo;
        assert_ne!(key, other.winning_turn_key());
        let mut other = proof.clone();
        other.frame.choice_ready = true;
        other.frame.choice = 7;
        assert_ne!(key, other.winning_turn_key());
        let mut other = proof.clone();
        other.once_n = 1;
        other.once_fx[0] = 17;
        other.once_slot[0] = 3;
        assert_ne!(key, other.winning_turn_key());
        let mut other = proof.clone();
        // The former Debug key included even inactive snapshot entries. Typed hashing
        // deliberately retains them rather than silently coarsening that contract.
        other.trail.snap[1].cards[MAX_UNDER - 1] = 23;
        assert_ne!(key, other.winning_turn_key());
    }

    #[test]
    fn opaque_draw_after_known_lore_can_complete_a_guaranteed_win_in_both_seats() {
        for me in 0..2 {
            let mut g = fixture();
            g.test_main(me);
            let s = g.test_spawn(me, 1, false, false).unwrap();
            g.test_lore(me, 18);
            let proof = g.winning_turn_start(me).unwrap();
            let after = proof.winning_turn_apply(me, Move::Activate { slot: s, ability: 0 }).unwrap();
            assert_eq!(after.outcome(), Outcome::Win(me));
            assert_eq!(g.lore(me), 18);
            assert_eq!(g.hand_len(me), 0);
        }
    }

    #[test]
    fn opaque_draw_never_returns_a_nonterminal_hypothetical_hand_to_search() {
        let mut g = fixture();
        let s = g.test_spawn(0, 2, false, false).unwrap();
        let proof = g.winning_turn_start(0).unwrap();
        assert!(proof.winning_turn_apply(0, Move::Activate { slot: s, ability: 0 }).is_none());
    }

    #[test]
    fn a_later_filtered_own_hand_read_is_tainted_even_though_the_simulator_saw_the_draw() {
        let g = fixture();
        let mut proof = g.winning_turn_start(0).unwrap();
        assert!(proof.draw_one(0));
        assert_eq!(proof.lab_count(0, 0, EMPTY), 0);
        assert!(proof.winning_turn_audit.as_ref().unwrap().blocked.load(Ordering::Relaxed));
    }

    #[test]
    fn filtered_history_is_not_mistaken_for_public_board_by_its_zone_code() {
        let g = fixture();
        let proof = g.winning_turn_start(0).unwrap();
        assert_eq!(proof.lab_count(1, 0, EMPTY), 0);
        assert!(proof.winning_turn_audit.as_ref().unwrap().blocked.load(Ordering::Relaxed));
    }

    #[test]
    fn unrelated_unexecuted_draw_ability_does_not_block_public_questing() {
        let mut g = fixture();
        let s = g.test_spawn(0, 2, false, false).unwrap();
        g.test_lore(0, 18);
        let proof = g.winning_turn_start(0).unwrap();
        let after = proof.winning_turn_apply(0, Move::Quest(s)).unwrap();
        assert_eq!(after.lore(0), 19);
        assert_eq!(after.outcome(), Outcome::Ongoing);
    }

    #[test]
    fn incoming_private_event_context_is_not_a_certificate() {
        let mut g = fixture();
        g.frame.active = true;
        g.frame.lab = true;
        g.frame.controller = 0;
        g.frame.ev_card = 0;
        g.frame.subject = EMPTY;
        g.frame.ev_ser = 0;
        g.pending = Pending::YesNo;
        assert!(g.winning_turn_start(0).is_none());
    }

    #[test]
    fn foreign_frame_is_rejected_before_cost_or_condition_can_read_an_unknown_hand() {
        let g = fixture();
        let mut proof = g.winning_turn_start(0).unwrap();
        proof.start_frame(1, EMPTY, 0, 1, false);
        assert!(proof.winning_turn_audit.as_ref().unwrap().blocked.load(Ordering::Relaxed));
    }

    #[test]
    fn opposing_turn_legacy_free_play_cannot_inspect_the_active_players_hand() {
        let g = fixture();
        let mut proof = g.winning_turn_start(0).unwrap();
        let mut op = LabOp::default();
        op.kind = OpKind::SpawnTrigger;
        op.ext = 0;
        assert!(proof.winning_turn_op_allowed(op));
        proof.active = 1;
        assert!(!proof.winning_turn_op_allowed(op));
    }

    #[test]
    fn nested_probe_taint_is_shared_but_sibling_transitions_start_clean() {
        let mut g = fixture();
        let s = g.test_spawn(0, 2, false, false).unwrap();
        let proof = g.winning_turn_start(0).unwrap();
        let nested = proof.clone();
        nested.winning_turn_block();
        assert!(proof.winning_turn_apply(0, Move::Quest(s)).is_none());
        let clean = g.winning_turn_start(0).unwrap();
        assert!(clean.winning_turn_apply(0, Move::Quest(s)).is_some());
    }

    #[test]
    fn real_elinor_end_step_damage_lore_and_draw_finishes_before_turn_passes() {
        let db = crate::db();
        let elinor = db.get("Elinor - Renowned Diplomat").unwrap();
        let thomas = db.get("Thomas - Wide-Eyed Recruit").unwrap();
        let filler = db.get("Hen Wen's Visions").unwrap();
        let deck = vec![filler; 24];
        let mut g = Game::from_setup(db, [&deck, &deck], [&[], &[]], 0);
        g.test_spawn(0, elinor, true, false).unwrap();
        g.test_spawn(0, thomas, true, false).unwrap();
        g.test_spawn(0, thomas, true, false).unwrap();
        let target = g.test_spawn(1, thomas, false, false).unwrap();
        g.test_lore(0, 19);
        let proof = g.winning_turn_start(0).unwrap();
        let mut at = proof.winning_turn_apply(0, Move::EndTurn).unwrap();
        for _ in 0..5 {
            if at.outcome() == Outcome::Win(0) { return; }
            let legal = at.winning_turn_legal(0).unwrap();
            let mv = if legal.as_slice().contains(&Move::Choose(target as u16)) {
                Move::Choose(target as u16)
            } else { legal.as_slice()[0] };
            at = at.winning_turn_apply(0, mv).unwrap();
        }
        panic!("Elinor's public end-step line did not finish");
    }
}
