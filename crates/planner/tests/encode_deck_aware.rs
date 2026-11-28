//! The deck-aware layout (Nov 20, 2026; planner/encode.py `DECK_PARTS`): after v4's 732 numbers, the mean
//! card vector of `me`'s remaining library and of the opponent's discard. The encoder here is built from v4's
//! own exported tables with the two blocks' names appended (as planner/deck_aware.py widen exports them), so
//! the card vectors are Python's to the bit.

use lorcana_engine::*;
use lorcana_planner::encode::Encoder;
use lorcana_planner::schema::schema_id;
use serde_json::Value;

const V4_JSON: &str = include_str!("../data/encoder-v4.json");
const V4_BIN: &[u8] = include_bytes!("../data/encoder-v4.bin");

fn card(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name}"))
}

/// v4's header with the given card blocks appended to its names (dim and schema id recomputed).
fn header_with(parts: &[&str]) -> String {
    let mut h: Value = serde_json::from_str(V4_JSON).unwrap();
    let card_names: Vec<String> =
        h["card_names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    let mut names: Vec<String> = h["names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    for p in parts {
        names.extend(card_names.iter().map(|n| format!("{p}:{n}")));
    }
    h["dim"] = Value::from(names.len());
    h["schema_id"] = Value::from(schema_id(names.len(), &names));
    h["names"] = Value::from(names);
    h.to_string()
}

fn deck_aware() -> Encoder {
    Encoder::from_parts(&header_with(&["library_me", "discard_opp"]), V4_BIN, db()).unwrap()
}

/// Python `_mean`: f64 sum of the f32 vectors, divided by the count, rounded once to f32.
fn mean(enc: &Encoder, cards: &[u16]) -> Vec<f32> {
    let d = enc.card_dim();
    if cards.is_empty() {
        return vec![0.0; d];
    }
    let mut acc = vec![0f64; d];
    for c in cards {
        for (a, v) in acc.iter_mut().zip(enc.card_entry(*c).unwrap().3) {
            *a += *v as f64;
        }
    }
    acc.iter().map(|s| (s / cards.len() as f64) as f32).collect()
}

fn game(db: &std::sync::Arc<CardDb>) -> Game {
    let mut deck0 = vec![card(db, "Meeko - Lucky Raccoon"); 9];
    deck0.extend(vec![card(db, "Fergus - King of DunBroch"); 7]);
    deck0.extend(vec![card(db, "A Dark Age No More"); 5]);
    let deck1 = vec![card(db, "Big Nose - Lovesick Poet"); 20];
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[], &[]], 0);
    g.test_main(0);
    g.test_spawn(0, card(db, "Darkwing Duck - Crime Fighter"), false, false).unwrap();
    g.test_hand(0, card(db, "Agrabah - Marketplace"));
    for name in ["Donald Duck - Nephew Fred", "Fergus - King of DunBroch", "Donald Duck - Nephew Fred"] {
        g.test_discard(1, card(db, name));
    }
    g.test_discard(0, card(db, "Meeko - Lucky Raccoon"));
    g
}

#[test]
fn the_deck_aware_layout_is_v4_then_two_means() {
    let db = db();
    let (v4, enc) = (Encoder::v4(), deck_aware());
    let d = v4.card_dim();
    assert_eq!(enc.dim(), v4.dim() + 2 * d);
    assert_eq!(&enc.names()[..v4.dim()], v4.names());
    assert_eq!(enc.names()[v4.dim()], "library_me:cost");
    assert_eq!(enc.names()[v4.dim() + d], "discard_opp:cost");
    let g = game(&db);
    for me in 0..2u8 {
        let (mut x, mut x4) = (vec![0f32; enc.dim()], vec![0f32; v4.dim()]);
        enc.position(&g, me, &mut x);
        v4.position(&g, me, &mut x4);
        assert!(x[..v4.dim()].iter().zip(&x4).all(|(a, b)| a.to_bits() == b.to_bits()), "seat {me}: v4's part differs");
        let lib = mean(&enc, g.encode_deck(me));
        let disc = mean(&enc, g.encode_discard(1 - me));
        assert!(x[v4.dim()..v4.dim() + d].iter().zip(&lib).all(|(a, b)| a.to_bits() == b.to_bits()), "seat {me}: library");
        assert!(x[v4.dim() + d..].iter().zip(&disc).all(|(a, b)| a.to_bits() == b.to_bits()), "seat {me}: discard");
    }
    // seat 0: a non-empty library mean, and the opponent's discard exactly (two Donald Ducks and a Fergus)
    let mut x = vec![0f32; enc.dim()];
    enc.position(&g, 0, &mut x);
    assert!(x[v4.dim()..v4.dim() + d].iter().any(|v| *v != 0.0), "a non-empty library has a non-zero mean");
    assert_eq!(g.encode_discard(1).len(), 3);
    let want = mean(&enc, &[card(&db, "Fergus - King of DunBroch"), card(&db, "Donald Duck - Nephew Fred"),
                            card(&db, "Donald Duck - Nephew Fred")]);
    assert!(x[v4.dim() + d..].iter().zip(&want).all(|(a, b)| a.to_bits() == b.to_bits()));
}

#[test]
fn a_mean_does_not_depend_on_card_order() {
    let db = db();
    let enc = deck_aware();
    let mut cards: Vec<u16> = ["Meeko - Lucky Raccoon", "Fergus - King of DunBroch", "A Dark Age No More",
                               "Big Nose - Lovesick Poet", "Agrabah - Marketplace", "Meeko - Lucky Raccoon"]
        .iter().map(|n| card(&db, n)).collect();
    let a = mean(&enc, &cards);
    cards.reverse();
    let b = mean(&enc, &cards);
    assert!(a.iter().zip(&b).all(|(x, y)| x.to_bits() == y.to_bits()));
}

#[test]
fn only_known_block_orders_load() {
    let db = db();
    for (parts, ok) in [(&["library_me"][..], true), (&["discard_opp"][..], true), (&[][..], true),
                        (&["discard_opp", "library_me"][..], false), (&["library_me", "library_me"][..], false)] {
        let r = Encoder::from_parts(&header_with(parts), V4_BIN, db.clone());
        assert_eq!(r.is_ok(), ok, "{parts:?}: {:?}", r.err());
    }
}
