//! The Rust port of planner/encode.py `Encoder.position` (crates/planner/src/encode.rs).
//!
//! Bit-for-bit agreement with Python on recorded games is checked by `encode_check`
//! (planner/rust_encode_parity.py) and on a small fixture by tests/encode_replay.rs. These tests
//! check the exported tables against the engine's card data, and two hand-built positions whose
//! numbers are worked out here from planner/encode.py.

use lorcana_engine::*;
use lorcana_planner::encode::{Encoder, SCALAR_NAMES, SLOTS, SLOT_NAMES};

fn card(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name}"))
}

/// Python's `x / y` for small integers, rounded to float32 as numpy assigns it.
fn q(x: i64, y: i64) -> f32 {
    (x as f64 / y as f64) as f32
}

fn feature<'a>(enc: &Encoder, x: &'a [f32], name: &str) -> f32 {
    let i = enc.names().iter().position(|n| n == name).unwrap_or_else(|| panic!("no feature {name}"));
    x[i]
}

#[test]
fn the_v4_tables_have_python_s_layout_and_cover_the_catalog() {
    let enc = Encoder::v4();
    assert_eq!(enc.dim(), 732);
    assert_eq!(enc.card_dim(), 134);
    let names = enc.names();
    assert_eq!(names.len(), enc.dim());
    for (i, n) in SCALAR_NAMES.iter().enumerate() {
        assert_eq!(&names[i], n);
    }
    assert_eq!(names[SCALAR_NAMES.len()], "me_slot0_strength");
    assert_eq!(names[SCALAR_NAMES.len() + SLOTS * SLOT_NAMES.len()], "opp_slot0_strength");
    assert_eq!(names[SCALAR_NAMES.len() + 2 * SLOTS * SLOT_NAMES.len()], "hand_me:cost");
    assert_eq!(names[enc.dim() - enc.card_dim()], "board_opp:cost");
    let (unmapped_rows, cards_without_row) = enc.coverage();
    assert_eq!(unmapped_rows, 0, "every card of our catalog is a card of the engine's database");
    let db = db();
    let lab_cards = db.cards.iter().filter(|c| c.lab_ix != u16::MAX).count();
    assert_eq!(db.cards.len() - cards_without_row, lab_cards, "exactly the cards the lab catalog runs have a vector");
    assert!(lab_cards >= 1227);
}

/// The printed values `encode_character` starts from are the engine's (data/cards.json); the
/// card vectors and keywords are our catalog's. They must agree for every card.
#[test]
fn the_engine_s_printed_cards_agree_with_the_catalog() {
    let enc = Encoder::v4();
    let db = db();
    let flags = [
        ("Evasive", KW_EVASIVE),
        ("Ward", KW_WARD),
        ("Bodyguard", KW_BODYGUARD),
        ("Rush", KW_RUSH),
        ("Support", KW_SUPPORT),
        ("Reckless", KW_RECKLESS),
        ("Alert", KW_ALERT),
    ];
    let mut wrong = Vec::new();
    for (i, c) in db.cards.iter().enumerate() {
        let Some((id, label, kw, v)) = enc.card_entry(i as u16) else { continue };
        let tag = format!("{label} ({id}, engine card {i})");
        for (name, bit) in flags {
            if kw.contains_key(name) != (c.kw.flags & bit != 0) {
                wrong.push(format!("{tag}: {name} catalog {:?} engine {}", kw.get(name), c.kw.flags & bit != 0));
            }
        }
        for (name, ours) in [("Challenger", c.kw.challenger as i64), ("Resist", c.kw.resist as i64), ("Singer", c.kw.singer.max(0) as i64)] {
            if kw.get(name).copied().unwrap_or(0) != ours {
                wrong.push(format!("{tag}: {name} catalog {:?} engine {ours}", kw.get(name)));
            }
        }
        // card_vector: cost/10, strength/10, willpower/10, lore/5, inkable, song, then the type.
        let printed = [(v[0] * 10.0).round() as i64, (v[1] * 10.0).round() as i64, (v[2] * 10.0).round() as i64, (v[3] * 5.0).round() as i64];
        let engine = [c.cost as i64, c.strength as i64, c.willpower as i64, c.lore as i64];
        if printed != engine {
            wrong.push(format!("{tag}: cost/strength/willpower/lore catalog {printed:?} engine {engine:?}"));
        }
        if (v[4] == 1.0) != c.inkable || (v[5] == 1.0) != c.is_song {
            wrong.push(format!("{tag}: inkable/song catalog {}/{} engine {}/{}", v[4], v[5], c.inkable, c.is_song));
        }
        let ty = [CType::Character, CType::Action, CType::Item, CType::Location];
        let t = (0..4).find(|k| v[6 + k] == 1.0).map(|k| ty[k]);
        if t != Some(c.ctype) {
            wrong.push(format!("{tag}: type catalog {t:?} engine {:?}", c.ctype));
        }
    }
    assert!(wrong.is_empty(), "{} differences:\n{}", wrong.len(), wrong.join("\n"));
}

fn setup(db: &std::sync::Arc<CardDb>) -> Game {
    let filler = vec![card(db, "Meeko - Lucky Raccoon"); 20];
    Game::from_setup(db.clone(), [&filler, &filler], [&[], &[]], 0)
}

/// Seat 0 to act on turn 1 with two equal characters, a hand of three, and an exerted opposing
/// Bodyguard both of them would trade with.
#[test]
fn a_hand_built_position_on_its_own_turn() {
    let db = db();
    let enc = Encoder::v4();
    let mut g = setup(&db);
    g.test_main(0);
    g.test_spawn(0, card(&db, "Darkwing Duck - Crime Fighter"), false, false).unwrap();
    g.test_spawn(0, card(&db, "Donald Duck - Nephew Fred"), false, false).unwrap();
    g.test_spawn(1, card(&db, "Fergus - King of DunBroch"), true, false).unwrap();
    for name in ["Big Nose - Lovesick Poet", "Agrabah - Marketplace", "A Dark Age No More"] {
        g.test_hand(0, card(&db, name));
    }
    g.test_ink(0, 2);
    let mut x = vec![0f32; enc.dim()];
    enc.position(&g, 0, &mut x);
    let f = |n: &str| feature(&enc, &x, n);
    let (_, _, _, _, deck, _, _) = g.encode_player(0);
    let expect = [
        ("lore_me", 0.0), ("lore_opp", 0.0), ("lore_diff", 0.0),
        ("quest_me", q(2, 10)), ("quest_opp", q(1, 10)),
        // min(20, (20 - lore) / max(quest, 0.5)) / 20
        ("race_me", q(10, 20)), ("race_opp", 1.0),
        ("ink_me", q(2, 10)), ("ink_opp", 0.0), ("ready_ink_me", q(2, 10)), ("ready_ink_opp", 0.0),
        ("hand_me", q(3, 10)), ("hand_opp", 0.0), ("deck_me", q(deck as i64, 60)),
        ("hand_cost_le_ink", q(1, 10)), ("hand_cost_ink_plus_1", q(2, 10)), ("hand_cost_beyond", 0.0),
        ("hand_inkable", q(2, 10)), ("hand_max_cost", q(3, 10)),
        ("hand_mean_cost", ((7.0f64 / 3.0) / 10.0) as f32),
        ("hand_characters", q(1, 10)), ("hand_actions", q(1, 10)), ("hand_items", 0.0), ("hand_locations", q(1, 10)),
        ("hand_songs", 0.0), ("inked_this_turn", 0.0), ("turn", q(1, 40)), ("turn_ended", 0.0), ("went_first", 1.0),
        ("chars_me", q(2, 10)), ("ready_me", q(2, 10)), ("exerted_me", 0.0), ("drying_me", 0.0),
        ("chars_opp", q(1, 10)), ("ready_opp", 0.0), ("exerted_opp", q(1, 10)), ("drying_opp", 0.0),
        ("strength_me", q(4, 30)), ("will_left_me", q(4, 30)), ("strength_opp", q(3, 30)), ("will_left_opp", q(2, 30)),
        // Fergus can't be banished for free: he hits back for 3.
        ("their_free_kills", 0.0), ("their_trades", 0.0), ("my_free_kills", 0.0),
        ("my_trades", q(1, 5)), ("my_trade_lore", q(1, 10)),
        ("items_me", 0.0), ("locations_me", 0.0), ("location_lore_me", 0.0),
        // Equal ◊ and ¤ + willpower left: the older permanent first (Python's board uid).
        ("me_slot0_strength", q(2, 10)), ("me_slot0_will_left", q(2, 10)), ("me_slot0_lore", q(1, 5)),
        ("me_slot0_ready", 1.0), ("me_slot0_dry", 1.0), ("me_slot1_strength", q(2, 10)), ("me_slot2_strength", 0.0),
        ("opp_slot0_strength", q(3, 10)), ("opp_slot0_ready", 0.0), ("opp_slot0_kw:Bodyguard", 1.0), ("opp_slot0_kw:Evasive", 0.0),
    ];
    for (name, want) in expect {
        assert_eq!(f(name).to_bits(), want.to_bits(), "{name}: got {} want {want}", f(name));
    }
    // The sums: float32 additions in hand order and board order.
    let sum = |cards: &[u16]| {
        let mut acc = vec![0f32; enc.card_dim()];
        for c in cards {
            for (a, v) in acc.iter_mut().zip(enc.card_entry(*c).unwrap().3) {
                *a += *v;
            }
        }
        acc
    };
    let d = enc.card_dim();
    let base = enc.dim() - 3 * d;
    let hand: Vec<u16> = g.encode_hand(0).to_vec();
    assert_eq!(&x[base..base + d], &sum(&hand)[..]);
    assert_eq!(&x[base + d..base + 2 * d], &sum(&[card(&db, "Darkwing Duck - Crime Fighter"), card(&db, "Donald Duck - Nephew Fred")])[..]);
    assert_eq!(&x[base + 2 * d..], &sum(&[card(&db, "Fergus - King of DunBroch")])[..]);
    // The same position from the other seat: Darkwing is the first of the opponent's slots.
    let mut y = vec![0f32; enc.dim()];
    enc.position(&g, 1, &mut y);
    assert_eq!(feature(&enc, &y, "turn_ended"), 1.0);
    assert_eq!(feature(&enc, &y, "went_first"), 0.0);
    assert_eq!(feature(&enc, &y, "opp_slot0_strength"), q(2, 10));
    assert_eq!(feature(&enc, &y, "hand_me"), 0.0);
    assert_eq!(feature(&enc, &y, "hand_opp"), q(3, 10));
    assert_eq!(&y[base..base + d], &vec![0f32; d][..], "the opponent's hand is never described");
}

/// Seat 0 after its turn: an exerted Evasive character and a damaged one, against an Alert
/// attacker that is ready and dry and a Bodyguard still drying (it can't attack yet).
#[test]
fn a_hand_built_position_after_its_turn() {
    let db = db();
    let enc = Encoder::v4();
    let mut g = setup(&db);
    g.test_main(1);
    g.test_spawn(0, card(&db, "Dash Parr - Dodgeball Dynamo"), true, false).unwrap();
    let big_nose = g.test_spawn(0, card(&db, "Big Nose - Lovesick Poet"), true, false).unwrap();
    g.test_damage(big_nose, 1);
    g.test_spawn(1, card(&db, "Sina - Vigilant Parent"), false, false).unwrap();
    g.test_spawn(1, card(&db, "Fergus - King of DunBroch"), false, true).unwrap();
    let mut x = vec![0f32; enc.dim()];
    enc.position(&g, 0, &mut x);
    let f = |n: &str| feature(&enc, &x, n);
    let expect = [
        ("turn_ended", 1.0),
        ("exerted_me", q(2, 10)), ("ready_opp", q(2, 10)), ("drying_opp", q(1, 10)),
        ("will_left_me", q(3, 30)),
        // Sina (Alert) reaches Evasive Dash; each of her hits is a trade (Sina has 1 willpower).
        ("their_free_kills", 0.0), ("their_trades", q(2, 5)), ("their_trade_lore", q(2, 10)),
        ("my_free_kills", 0.0), ("my_trades", 0.0),
        // Big Nose (1 + 2 left) before Dash (1 + 1).
        ("me_slot0_strength", q(1, 10)), ("me_slot0_will_left", q(2, 10)), ("me_slot0_willpower", q(3, 10)),
        ("me_slot0_damage", q(1, 10)), ("me_slot0_ready", 0.0), ("me_slot0_kw:Evasive", 0.0),
        ("me_slot1_kw:Evasive", 1.0), ("me_slot1_will_left", q(1, 10)),
        // Sina (2 + 1) and Fergus (3 + 2) have one ◊ each: Fergus first.
        ("opp_slot0_kw:Bodyguard", 1.0), ("opp_slot0_dry", 0.0), ("opp_slot1_strength", q(2, 10)),
    ];
    for (name, want) in expect {
        assert_eq!(f(name).to_bits(), want.to_bits(), "{name}: got {} want {want}", f(name));
    }
}

#[test]
#[should_panic(expected = "out has 10 values")]
fn position_needs_room_for_every_feature() {
    let db = db();
    let enc = Encoder::v4();
    let g = setup(&db);
    let mut x = vec![0f32; 10];
    enc.position(&g, 0, &mut x);
}

#[test]
fn load_reads_the_same_tables_as_the_embedded_copy() {
    let db = db();
    let a = Encoder::v4();
    let b = Encoder::load(concat!(env!("CARGO_MANIFEST_DIR"), "/data/encoder-v4.json"));
    assert_eq!(a.dim(), b.dim());
    assert_eq!(a.names(), b.names());
    assert_eq!(a.catalog_sha256(), b.catalog_sha256());
    let mut g = setup(&db);
    g.test_main(0);
    g.test_spawn(0, card(&db, "Fergus - King of DunBroch"), false, false).unwrap();
    g.test_hand(0, card(&db, "Big Nose - Lovesick Poet"));
    let (mut x, mut y) = (vec![0f32; a.dim()], vec![0f32; b.dim()]);
    for seat in 0..2u8 {
        a.position(&g, seat, &mut x);
        b.position(&g, seat, &mut y);
        assert!(x.iter().zip(&y).all(|(p, q)| p.to_bits() == q.to_bits()));
    }
}
