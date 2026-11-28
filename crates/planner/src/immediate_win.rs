//! A small public-information certificate for an immediately winning quest.
//!
//! This deliberately does not try arbitrary moves on the referee's hidden state. A legal
//! quest gains the character's current public lore, then the engine checks the game state
//! before resolving its queued quest triggers. The public threshold is the certificate;
//! applying the move to a knowledge-safe copy verifies that payment or another pending
//! decision did not stop the quest before it finished.
//!
//! Other kinds of one-move wins and multi-action winning turns are outside this module's
//! scope. In particular, success on a sampled hidden deal is not a proof of a winning spell.
use lorcana_engine::{Game, Move, Outcome, Rng};

// October 2026 comprehensive rules 1.8.1.1, the same threshold as game.rs.
// The engine's constant is private to that module; this changes no game rule.
const LORE_TO_WIN: i16 = 20;

/// Indices into the caller's `legal` slice of quests that finish the game for `me` now.
///
/// The caller's move order is preserved. The game and its RNG are never changed; the
/// verifier owns a separate fixed RNG and never consumes the pilot's search RNG. Forged
/// or stale supplied moves are checked against the engine's actual legal move list.
pub fn certified_winning_quests(g: &Game, me: u8, legal: &[Move]) -> Vec<usize> {
    if me > 1 || g.outcome() != Outcome::Ongoing || g.to_move() != me || !g.is_settled() {
        return Vec::new();
    }
    let mut possible = Vec::new();
    for (i, &mv) in legal.iter().enumerate() {
        let Move::Quest(slot) = mv else { continue };
        // card_in is bounds checked. No legal-list regeneration or clone is needed
        // on the usual path where no publicly visible quest can reach twenty.
        if g.card_in(slot).is_some()
            && g.lore(me).saturating_add(g.encode_lore(slot).max(0)) >= LORE_TO_WIN
        {
            possible.push(i);
        }
    }
    if possible.is_empty() {
        return possible;
    }
    let actual = g.legal();
    possible.retain(|&i| actual.as_slice().contains(&legal[i]));
    if possible.is_empty() {
        return possible;
    }
    // Never use the real unseen deck order, opponent's hand, or referee RNG to verify a
    // move. The re-deal preserves public permanents and everything this player knows.
    let mut verifier_rng = Rng::new(0x7769_6e5f_7175_6573);
    let base = g.redeal_known(me, &mut verifier_rng);
    possible.retain(|&i| {
        let mv = legal[i];
        if !base.legal().as_slice().contains(&mv) {
            return false;
        }
        let mut after = base.clone();
        after.apply(mv);
        after.outcome() == Outcome::Win(me)
    });
    possible
}

#[cfg(test)]
mod tests {
    use super::*;
    use lorcana_engine::{CardDb, CardSpec, Opening, StaticFx, Stat};
    use std::sync::Arc;

    fn database(extra_lore: i8) -> Arc<CardDb> {
        let mut quester = CardSpec::character("Quester", 1, 1, 3, 1);
        if extra_lore != 0 {
            quester.statics.push(StaticFx::StatAdd(Stat::Lore, extra_lore));
        }
        CardDb::from_specs(vec![
            CardSpec::action("Filler", 1), quester,
            CardSpec::character("Other", 1, 2, 3, 1),
        ])
    }

    fn table(me: u8, extra_lore: i8) -> Game {
        let deck = vec![0u16; 24];
        let mut g = Game::begin(database(extra_lore), &deck, &deck, 17, Opening::Keep);
        g.test_main(me);
        g.test_empty_hand(0);
        g.test_empty_hand(1);
        g
    }

    #[test]
    fn certifies_finishing_quests_for_both_seats_and_preserves_caller_indices() {
        for me in 0..2 {
            let mut g = table(me, 0);
            let a = g.test_spawn(me, 1, false, false).unwrap();
            let b = g.test_spawn(me, 1, false, false).unwrap();
            g.test_lore(me, 19);
            let moves = [Move::EndTurn, Move::Quest(b), Move::Quest(a)];
            assert_eq!(certified_winning_quests(&g, me, &moves), vec![1, 2]);
            assert_eq!(g.outcome(), Outcome::Ongoing);
            assert_eq!(g.lore(me), 19);
        }
    }

    #[test]
    fn uses_current_lore_instead_of_only_printed_lore() {
        let mut g = table(0, 2);
        let s = g.test_spawn(0, 1, false, false).unwrap();
        g.test_lore(0, 17);
        assert_eq!(g.encode_lore(s), 3);
        assert_eq!(certified_winning_quests(&g, 0, &[Move::Quest(s)]), vec![0]);
    }

    #[test]
    fn a_quest_short_of_twenty_is_not_certified() {
        let mut g = table(0, 0);
        let s = g.test_spawn(0, 1, false, false).unwrap();
        g.test_lore(0, 18);
        assert!(certified_winning_quests(&g, 0, &[Move::Quest(s)]).is_empty());
    }

    #[test]
    fn rejects_illegal_stale_opposing_and_out_of_bounds_quests() {
        let mut g = table(0, 0);
        let exerted = g.test_spawn(0, 1, true, false).unwrap();
        let drying = g.test_spawn(0, 1, false, true).unwrap();
        let opposing = g.test_spawn(1, 1, false, false).unwrap();
        g.test_lore(0, 19);
        let supplied = [Move::Quest(exerted), Move::Quest(drying), Move::Quest(opposing), Move::Quest(255)];
        assert!(certified_winning_quests(&g, 0, &supplied).is_empty());
        assert!(certified_winning_quests(&g, 1, &supplied).is_empty());
        assert!(certified_winning_quests(&g, 2, &supplied).is_empty());
    }

    #[test]
    fn finished_games_are_not_new_immediate_win_opportunities() {
        let mut g = table(0, 0);
        let s = g.test_spawn(0, 1, false, false).unwrap();
        g.test_lore(0, 19);
        g.apply(Move::Quest(s));
        assert_eq!(g.outcome(), Outcome::Win(0));
        assert!(certified_winning_quests(&g, 0, &[Move::Quest(s)]).is_empty());
        assert!(certified_winning_quests(&g, 1, &[Move::Quest(s)]).is_empty());
    }

    #[test]
    fn payment_choice_is_not_falsely_called_an_immediate_terminal_win() {
        let db = lorcana_engine::db();
        let filler = db.get("Hen Wen's Visions").unwrap();
        let rc = db.get("RC - Remote-Controlled Car").unwrap();
        let deck = vec![filler; 24];
        let mut g = Game::from_setup(db, [&deck, &deck], [&[], &[]], 0);
        let slot = g.test_spawn(0, rc, false, false).unwrap();
        g.test_lore(0, 18);
        g.test_ink(0, 1);
        g.test_drops(0, 1);
        let mv = Move::Quest(slot);
        assert!(g.legal().as_slice().contains(&mv));
        let mut pending = g.clone();
        pending.apply(mv);
        assert_eq!(pending.outcome(), Outcome::Ongoing);
        assert!(!pending.is_settled());
        assert!(certified_winning_quests(&g, 0, &[mv]).is_empty());
        // With a unique payment, the very same finishing quest resolves and wins.
        g.test_drops(0, 0);
        assert_eq!(certified_winning_quests(&g, 0, &[mv]), vec![0]);
    }

    #[test]
    fn hidden_permutations_and_unknown_hand_contents_cannot_change_the_certificate() {
        let db = database(0);
        let own: Vec<u16> = (0..24).map(|i| (i % 3) as u16).collect();
        let mut own_other = own.clone();
        own_other.reverse();
        let other = own.clone();
        let mut changed = other.clone();
        // Pooling the opponent's hand and deck yields the same multiset.
        changed[0] = 2;
        let make = |deck0: &[u16], deck1: &[u16], hand1: &[u16]| {
            let mut g = Game::from_setup(db.clone(), [deck0, deck1], [&[], hand1], 0);
            g.test_main(0);
            let slot = g.test_spawn(0, 1, false, false).unwrap();
            g.test_lore(0, 19);
            (g, slot)
        };
        let (a, sa) = make(&own, &other, &[2, 0]);
        changed.reverse();
        let (b, sb) = make(&own_other, &changed, &[0, 0]);
        assert_eq!(sa, sb);
        assert_eq!(certified_winning_quests(&a, 0, &[Move::Quest(sa)]), vec![0]);
        assert_eq!(certified_winning_quests(&a, 0, &[Move::Quest(sa)]),
                   certified_winning_quests(&b, 0, &[Move::Quest(sb)]));
    }

    #[test]
    fn probing_leaves_every_game_field_and_its_rng_unchanged() {
        let mut g = table(0, 0);
        let s = g.test_spawn(0, 1, false, false).unwrap();
        g.test_lore(0, 19);
        let mut before = Vec::new();
        g.search_key(&mut before);
        let mut rng = g.seed_rng();
        let expected = rng.next_u64();
        let _ = certified_winning_quests(&g, 0, &[Move::Quest(s)]);
        let mut after = Vec::new();
        g.search_key(&mut after);
        assert_eq!(before, after);
        assert_eq!(g.seed_rng().next_u64(), expected);
    }
}
