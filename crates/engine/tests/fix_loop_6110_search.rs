//! Unit loop_6110 on the planner's branch: the search copies of `search_redeal_with` offer the moves the
//! game offers after a loop of free moves (rule 6.1.10; docs/RULES-DECISIONS.md section 27). The copies
//! re-deal the opponent's hand and both decks, and with `hide_all` the inkwells and facedown cards under
//! permanents too. A copy that offered a free move the game refuses would let a search pick a move the
//! game no longer has.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

#[test]
fn search_copies_offer_the_same_moves_after_a_free_move_loop() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let house = card(&db, "Carl's House - Flying High");
    let mut deck = Vec::new();
    for name in ["Hen Wen's Visions", "Tuk Tuk - Lively Partner", "Agrabah - Marketplace", "Rex - Protective Dinosaur"] {
        deck.extend(std::iter::repeat(card(&db, name)).take(10));
    }
    let hand: Vec<u16> = deck[..3].iter().copied().chain(deck[12..14].iter().copied()).collect();
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &hand], 0);
    assert!(g.is_settled());
    // A real card in the inkwell, so `hide_all` re-deals something there too.
    g.apply(Move::Ink(0));
    assert!(g.is_settled());
    let x = g.test_spawn(0, tuk, false, false).unwrap();
    let h1 = g.test_spawn(0, house, false, false).unwrap();
    let h2 = g.test_spawn(0, house, false, false).unwrap();
    for loc in [h1, h2, h1] {
        assert!(g.legal().as_slice().contains(&Move::Relocate { character: x, location: loc }));
        g.apply(Move::Relocate { character: x, location: loc });
        assert!(g.is_settled());
    }
    assert!(!g.legal().as_slice().contains(&Move::Relocate { character: x, location: h2 }), "one pass, then the loop stops");
    let mut rng = Rng::new(5);
    let mut redealt = 0;
    for keep in [false, true] {
        for hide_all in [false, true] {
            for _ in 0..10 {
                let c = g.search_redeal_with(0, &mut rng, keep, hide_all);
                if c.fingerprint() != g.fingerprint() {
                    redealt += 1;
                }
                assert_eq!(c.legal().as_slice(), g.legal().as_slice(), "keep_looked_at {keep}, hide_all {hide_all}");
                assert!(!c.legal().as_slice().contains(&Move::Relocate { character: x, location: h2 }));
            }
        }
    }
    assert!(redealt > 0, "the copies re-dealt hidden cards");
}
