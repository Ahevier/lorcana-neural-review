//! Alex's ink rule (November 17): an ability whose cost, or whose first step, is an ink payment
//! can't be used unless that payment can be made in full. Rules 1.5.3 ("A cost must be paid in
//! full"), 4.4.3.4 (ink is paid by exerting ready ink cards, removing ink drops, or both, and costs
//! "must be paid in full"), 6.1.5 (an [A] that pays ⬡ is a cost, not an effect), 6.1.4.1, and 8.4.1
//! (Boost N ⬡: "Once during your turn, you may pay N ⬡ to …").
//!
//! Checked for every Core card ability with an ink payment, read from the compiled programs
//! (data/executable.min.json): activated abilities with ⬡ in the cost, Boost, and the costless
//! "Once during your turn, you may pay N ⬡ to …" abilities. Each must not be offered while the
//! player can't pay in full, with ready ink, ink drops or both, and must be offered once they can
//! (nothing else in the test position stops any of them). The Python twin is
//! test_ink_rules.py `CatalogInkPaymentChecks`.

use lorcana_engine::*;
use serde_json::Value;
use std::sync::Arc;

#[derive(Debug)]
struct InkAbility {
    label: String,
    card: u16,
    /// The ability's position in the card's program; `None` for Boost.
    index: Option<usize>,
    ink: u8,
    kind: &'static str,
}

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Every ability of the catalog with an ink payment, from the compiled programs.
fn ink_abilities(db: &CardDb) -> Vec<InkAbility> {
    let programs: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    let mut out = Vec::new();
    for program in programs["cards"].as_array().unwrap() {
        let label = program["label"].as_str().unwrap().to_string();
        let lix = *db.lab.by_label.get(&label.to_lowercase()).unwrap_or_else(|| panic!("no program for {label}"));
        let card = (0..db.cards.len())
            .find(|&c| db.cards[c].lab_ix == lix)
            .unwrap_or_else(|| panic!("no card for {label}")) as u16;
        for (i, effect) in program["effects"].as_array().unwrap().iter().enumerate() {
            if effect["trigger"] != "activate" {
                continue;
            }
            let cost = &effect["cost"];
            let paid = |key: &str| cost.get(key).map_or(false, |v| !v.is_null() && v != false && v != 0);
            let first = &effect["operations"][0];
            if let Some(n) = cost["ink"].as_u64().filter(|n| *n > 0) {
                out.push(InkAbility { label: label.clone(), card, index: Some(i), ink: n as u8, kind: "cost" });
            } else if !paid("exert") && !paid("ink") && !paid("extra") && first["op"] == "pay" {
                let n = first["amount"].as_u64().unwrap();
                out.push(InkAbility { label: label.clone(), card, index: Some(i), ink: n as u8, kind: "first step" });
            }
        }
        if let Some(n) = program["keywords"]["Boost"].as_u64() {
            out.push(InkAbility { label: label.clone(), card, index: None, ink: n as u8, kind: "Boost" });
        }
    }
    out
}

struct Fixture {
    db: Arc<CardDb>,
    /// Vanilla characters, for the hand (two pairs that share a name, for Merlin's Wand), the deck
    /// and the board; a vanilla location; Potato, an item with no ability that matters here.
    x: u16,
    y: u16,
    z: u16,
    place: u16,
    potato: u16,
}

impl Fixture {
    fn new() -> Self {
        let db = db();
        Self {
            x: card(&db, "Big Nose - Lovesick Poet"),
            y: card(&db, "Darkwing Duck - Crime Fighter"),
            z: card(&db, "Don Karnage - Khan's Courier"),
            place: card(&db, "Zootopia - Tundratown"),
            potato: card(&db, "Potato"),
            db,
        }
    }

    /// Player 0's main phase with the card ready and dry, cards in hand and deck, characters, a
    /// location and an item of theirs, two opposing characters, and the given ink.
    fn position(&self, card: u16, ready: u8, drops: u8) -> (Game, u8) {
        let deck = vec![self.z; 10];
        let hand = [self.x, self.x, self.y, self.y, self.z];
        let mut g = Game::from_setup(self.db.clone(), [&deck, &deck], [&hand, &[]], 0);
        let slot = g.test_spawn(0, card, false, false).unwrap();
        for helper in [self.x, self.y, self.place, self.potato] {
            g.test_spawn(0, helper, false, false).unwrap();
        }
        for helper in [self.x, self.y] {
            g.test_spawn(1, helper, false, false).unwrap();
        }
        g.test_ink(0, ready);
        g.test_drops(0, drops);
        (g, slot)
    }

    fn offered(&self, a: &InkAbility, ready: u8, drops: u8) -> bool {
        let (g, slot) = self.position(a.card, ready, drops);
        let legal = g.legal();
        let moves = legal.as_slice();
        // The ability is a lab program; no hand-written ("native") activation stands in for it.
        assert!(
            !moves.iter().any(|m| matches!(m, Move::Activate { slot: s, ability } if *s == slot && *ability < 160)),
            "{}: a native activation",
            a.label
        );
        match a.index {
            None => moves.contains(&Move::Boost(slot)),
            Some(i) => {
                let lix = self.db.cards[a.card as usize].lab_ix as usize;
                let effect = self.db.lab.cards[lix].effects + i as u16;
                g.test_usable_lab_abilities(slot)
                    .iter()
                    .position(|e| *e == effect)
                    .map_or(false, |k| moves.contains(&Move::Activate { slot, ability: 160 + k as u8 }))
            }
        }
    }
}

#[test]
fn every_ink_payment_ability_needs_the_full_payment() {
    let f = Fixture::new();
    let abilities = ink_abilities(&f.db);
    let count = |kind: &str| abilities.iter().filter(|a| a.kind == kind).count();
    assert_eq!(
        (count("cost"), count("Boost"), count("first step")),
        (70, 32, 3),
        "the Core catalog's abilities with an ink payment (a new card changes these counts)"
    );
    let mut wrong = Vec::new();
    for a in &abilities {
        let n = a.ink;
        assert!(n >= 1, "{a:?}");
        let what = format!("{} ({}, {} ⬡)", a.label, a.kind, n);
        // Can't pay in full: not offered (1.5.3, 4.4.3.4, 6.1.5).
        if f.offered(a, n - 1, 0) {
            wrong.push(format!("{what}: offered with {} ready ink", n - 1));
        }
        if f.offered(a, 0, n - 1) {
            wrong.push(format!("{what}: offered with {} ink drops", n - 1));
        }
        // Can pay in full, with ink, drops or both (4.4.3.4): offered.
        if !f.offered(a, n, 0) {
            wrong.push(format!("{what}: not offered with {n} ready ink"));
        }
        if !f.offered(a, n - 1, 1) {
            wrong.push(format!("{what}: not offered with {} ready ink and 1 drop", n - 1));
        }
        if !f.offered(a, 0, n) {
            wrong.push(format!("{what}: not offered with {n} ink drops"));
        }
    }
    assert!(wrong.is_empty(), "{} problems:\n{}", wrong.len(), wrong.join("\n"));
}
