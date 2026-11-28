//! The board evidence block (Nov 22, 2026; crate::encode::evidence_names): after the deck-aware layout, per
//! character slot its restriction/status bits and the cards under it, the rules' threat counts and other table
//! state, and the mean card vector of `me`'s discard. The layout before it must be exactly the deck-aware one.

use lorcana_engine::*;
use lorcana_planner::encode::{evidence_dim, evidence_names, Encoder, EV_SCALAR_NAMES, EV_SLOT_FEATS, EV_STATUS_NAMES};
use lorcana_planner::schema::schema_id;
use serde_json::Value;

const V4_JSON: &str = include_str!("../data/encoder-v4.json");
const V4_BIN: &[u8] = include_bytes!("../data/encoder-v4.bin");

fn card(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name}"))
}

/// v4's header with the deck-aware blocks, and the evidence block when `evidence`.
fn encoder(evidence: bool) -> Encoder {
    let mut h: Value = serde_json::from_str(V4_JSON).unwrap();
    let card_names: Vec<String> =
        h["card_names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    let mut names: Vec<String> = h["names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    for p in ["library_me", "discard_opp"] {
        names.extend(card_names.iter().map(|n| format!("{p}:{n}")));
    }
    if evidence {
        names.extend(evidence_names(card_names.len()));
    }
    h["dim"] = Value::from(names.len());
    h["schema_id"] = Value::from(schema_id(names.len(), &names));
    h["names"] = Value::from(names);
    Encoder::from_parts(&h.to_string(), V4_BIN, db()).unwrap()
}

#[test]
fn the_evidence_block_follows_the_deck_aware_layout_unchanged() {
    let db = db();
    let (base, ev) = (encoder(false), encoder(true));
    let d = base.card_dim();
    assert!(!base.has_evidence() && ev.has_evidence());
    assert_eq!(ev.dim(), base.dim() + evidence_dim(d));
    assert_eq!(evidence_dim(d), 2 * 8 * EV_SLOT_FEATS + EV_SCALAR_NAMES.len() + d);
    assert_eq!(&ev.names()[..base.dim()], base.names());
    assert_eq!(ev.names()[base.dim()], format!("ev:me0:{}", EV_STATUS_NAMES[0]));

    let meeko = card(&db, "Meeko - Lucky Raccoon");
    let mut deck0 = vec![meeko; 20];
    deck0.extend(vec![card(&db, "Fergus - King of DunBroch"); 10]);
    let deck1 = vec![card(&db, "Big Nose - Lovesick Poet"); 20];
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
    g.test_main(0);
    let a = g.test_spawn(0, meeko, true, false).unwrap(); // exerted
    g.test_put_under(a, 2);
    let b = g.test_spawn(1, card(&db, "Big Nose - Lovesick Poet"), false, false).unwrap();
    g.test_damage(b, 1);
    g.test_discard(0, card(&db, "Fergus - King of DunBroch"));

    for me in 0..2u8 {
        let (mut x, mut y) = (vec![0f32; ev.dim()], vec![0f32; base.dim()]);
        ev.position(&g, me, &mut x);
        base.position(&g, me, &mut y);
        assert!(x[..base.dim()].iter().zip(&y).all(|(p, q)| p.to_bits() == q.to_bits()), "seat {me}: the base layout differs");
    }
    let mut x = vec![0f32; ev.dim()];
    ev.position(&g, 0, &mut x);
    let e = &x[base.dim()..];
    // My only character (slot 0 of my side): 2 cards under, so under = 2 / 5.
    assert_eq!(e[EV_STATUS_NAMES.len()], (2.0f64 / 5.0) as f32);
    assert_eq!(e[2 * 8 * EV_SLOT_FEATS + EV_SCALAR_NAMES.iter().position(|n| *n == "bag").unwrap()], 0.0);
    // My discard: exactly Fergus's vector.
    let fergus = ev.card_entry(card(&db, "Fergus - King of DunBroch")).unwrap().3.to_vec();
    assert_eq!(&e[evidence_dim(d) - d..], &fergus[..]);
    // The rules' threat counts read the engine's previews: my exerted Meeko against their Big Nose.
    let at = 2 * 8 * EV_SLOT_FEATS;
    let (kills, free) = (e[at + 2], e[at + 3]);
    let (_, _, def_b, atk_b) = g.challenge_preview(b, a);
    assert_eq!(kills, if def_b { 0.2 } else { 0.0 });
    assert_eq!(free, if def_b && !atk_b { 0.2 } else { 0.0 });
}
