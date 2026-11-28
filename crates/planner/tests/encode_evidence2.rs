//! The card evidence block (Nov 23, 2026; crate::encode::evidence2_names): each character slot's card vector, and the
//! opponent's hand cards `me` knows. Checked here:
//! - the layout before the block is exactly the board evidence one (or the deck-aware one when the header has no board
//!   block), bit for bit, and the block is the same either way;
//! - each slot's card vector belongs to the character whose stats the same slot of the deck-aware layout shows;
//! - known cards appear: a character bounced into the opponent's hand is in the block, in the game and in the AZ
//!   pilot's knowledge-carrying copy, and leaves it when the copy's own moves play it;
//! - unknown cards never appear: on random Core games, at every decision, the copy carries exactly the mover's
//!   knowledge (the real game's, compared position by position) and, of the other player's, only its facts on the
//!   mover's hand; the block equals one recomputed from the real game's knowledge; and two games that differ only in
//!   where the mover's unknown cards really are give identical copies, records and blocks, before and after the same
//!   moves played on them (so nothing a search sees depends on a card the mover didn't see);
//! - the AZ pilot records the block the real game gives, and with the new inputs' weights at zero it plays exactly the
//!   games it plays without the block (the same-games check in miniature);
//! - v4's scorer, whose search keeps no such copy, refuses an encoder with the block.

use std::path::{Path, PathBuf};

use lorcana_engine::*;
use lorcana_planner::az::*;
use lorcana_planner::encode::{evidence2_dim, evidence2_names, evidence_dim, evidence_names, Encoder, EV2_HAND_NAMES, SLOTS};
use lorcana_planner::schema::schema_id;
use serde_json::Value;

const V4_JSON: &str = include_str!("../data/encoder-v4.json");
const V4_BIN: &[u8] = include_bytes!("../data/encoder-v4.bin");
const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");
/// The deck-aware layout's scalars and the start of its slots (encode.rs `SCALAR_NAMES`, `SLOT_NAMES`).
const N_SCALARS: usize = 58;
const SLOT_FEATS: usize = 17;

/// v4's header with the deck-aware blocks, then the board evidence block when `ev`, then the card evidence block when
/// `ev2`.
fn encoder(ev: bool, ev2: bool) -> Encoder {
    let mut h: Value = serde_json::from_str(V4_JSON).unwrap();
    let card_names: Vec<String> =
        h["card_names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    let mut names: Vec<String> = h["names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    for p in ["library_me", "discard_opp"] {
        names.extend(card_names.iter().map(|n| format!("{p}:{n}")));
    }
    if ev {
        names.extend(evidence_names(card_names.len()));
    }
    if ev2 {
        names.extend(evidence2_names(card_names.len()));
    }
    h["dim"] = Value::from(names.len());
    h["schema_id"] = Value::from(schema_id(names.len(), &names));
    h["names"] = Value::from(names);
    Encoder::from_parts(&h.to_string(), V4_BIN, db()).unwrap()
}

fn card(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name}"))
}

fn core_pool(db: &CardDb) -> Vec<u16> {
    let mut out: Vec<u16> = CORE_POOL
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|name| db.get(name))
        .filter(|&id| db.cards[id as usize].implemented && db.cards[id as usize].inks != 0)
        .collect();
    out.sort_unstable();
    out.dedup();
    out
}

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/az_moves_v2.rs).
fn random_deck(db: &CardDb, pool: &[u16], rng: &mut Rng) -> Vec<u16> {
    loop {
        let a = rng.gen_index(6) as u8;
        let mut b = rng.gen_index(5) as u8;
        if b >= a {
            b += 1;
        }
        let colors = (1u8 << a) | (1u8 << b);
        let cards: Vec<u16> = pool.iter().copied().filter(|&c| db.cards[c as usize].inks & !colors == 0).collect();
        if cards.len() < 15 {
            continue;
        }
        let mut copies: Vec<u16> = cards.iter().flat_map(|&c| std::iter::repeat(c).take(4)).collect();
        rng.shuffle(&mut copies);
        copies.truncate(60);
        return copies;
    }
}

fn position(enc: &Encoder, g: &Game, me: u8) -> Vec<f32> {
    let mut x = vec![0f32; enc.dim()];
    enc.position(g, me, &mut x);
    x
}

fn same_bits(a: &[f32], b: &[f32]) -> bool {
    a.len() == b.len() && a.iter().zip(b).all(|(p, q)| p.to_bits() == q.to_bits())
}

/// The known-hand part of the block (the last card_dim + 2 values of an encoder whose block comes last).
fn known_part(enc: &Encoder, x: &[f32]) -> Vec<f32> {
    x[enc.dim() - enc.card_dim() - EV2_HAND_NAMES.len()..].to_vec()
}

/// The known-hand part as it must be for these known cards and this many "maybe" floats: their vectors summed in f64
/// and rounded once, then the two counts / 10.
fn expected_known(enc: &Encoder, cards: &[u16], maybe: usize) -> Vec<f32> {
    let d = enc.card_dim();
    let mut sum = vec![0f64; d];
    for &c in cards {
        if let Some((_, _, _, v)) = enc.card_entry(c) {
            for (s, x) in sum.iter_mut().zip(v) {
                *s += *x as f64;
            }
        }
    }
    let mut out: Vec<f32> = sum.into_iter().map(|s| s as f32).collect();
    out.push((cards.len() as f64 / 10.0) as f32);
    out.push((maybe as f64 / 10.0) as f32);
    out
}

/// What `viewer` knows of the other player's hand, from the game's public knowledge interface (independent of the
/// encoder's accessor): its facts there and its floats that can be only there; and its other floats that may be there.
fn known_from_record(g: &Game, viewer: u8, with_floats: bool) -> (Vec<u16>, usize) {
    let o = 1 - viewer;
    let mut known = g.know_hand_facts(viewer, o);
    let mut maybe = 0;
    if with_floats {
        for (c, mask) in g.know_floats(viewer, o) {
            if mask == KNOW_HAND {
                known.push(c);
            } else if mask & KNOW_HAND != 0 {
                maybe += 1;
            }
        }
    }
    known.sort_unstable();
    (known, maybe)
}

#[test]
fn the_card_evidence_block_follows_the_earlier_layouts_unchanged() {
    let (base, ev, ev2, ev2_only) = (encoder(false, false), encoder(true, false), encoder(true, true), encoder(false, true));
    let d = base.card_dim();
    assert!(!ev.has_evidence2() && ev2.has_evidence() && ev2.has_evidence2() && ev2_only.has_evidence2() && !ev2_only.has_evidence());
    assert_eq!(evidence2_dim(d), 17 * d + 2);
    assert_eq!(evidence2_dim(134), 2280);
    assert_eq!(ev2.dim(), ev.dim() + evidence2_dim(d));
    assert_eq!(ev2_only.dim(), base.dim() + evidence2_dim(d));
    assert_eq!(ev.dim(), base.dim() + evidence_dim(d));
    assert_eq!(&ev2.names()[..ev.dim()], ev.names());
    assert_eq!(&ev2_only.names()[..base.dim()], base.names());
    assert_eq!(ev2.names()[ev.dim()], "ev2:me0:card:0");
    assert_eq!(ev2.names()[ev2.dim() - 1], "ev2:opp_hand_maybe_n");
    let names = evidence2_names(d);
    let mut sorted = names.clone();
    sorted.sort();
    sorted.dedup();
    assert_eq!(sorted.len(), names.len(), "the block's names are distinct");
    assert!(names.iter().all(|n| n.starts_with("ev2:")));

    let db = db();
    let pool = core_pool(&db);
    let mut checked = 0usize;
    for k in 0..12u64 {
        let mut rng = Rng::new(31_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 31_000 + k, Opening::Keep);
        for _ in 0..300 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            for me in 0..2u8 {
                let (x0, x1, x2, x3) = (position(&base, &g, me), position(&ev, &g, me), position(&ev2, &g, me), position(&ev2_only, &g, me));
                assert!(same_bits(&x2[..ev.dim()], &x1), "game {k}: the board layout differs under the card block");
                assert!(same_bits(&x3[..base.dim()], &x0), "game {k}: the deck-aware layout differs under the card block");
                assert!(same_bits(&x2[ev.dim()..], &x3[base.dim()..]), "game {k}: the block depends on the board block");
                assert!(x2.iter().all(|v| v.is_finite()));
                checked += 1;
            }
            let legal = g.legal();
            g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
        }
    }
    assert!(checked > 2_000, "{checked} positions");
}

/// The slots' card vectors line up with the slots' stats: in every slot of each side, the vector is the card of a
/// character of that side whose current stats are the ones the deck-aware layout's same slot shows.
#[test]
fn each_slot_card_is_the_character_of_that_slot() {
    let ev2 = encoder(true, true);
    let d = ev2.card_dim();
    let at = ev2.dim() - evidence2_dim(d);
    let db = db();

    // One position by hand: three different characters of mine, two of theirs, no damage. Their vectors must differ
    // (the card table's are near-unique only: Olaf - Friendly Snowman's is Meeko - Lucky Raccoon's).
    let names = ["Meeko - Lucky Raccoon", "Fergus - King of DunBroch", "Big Nose - Lovesick Poet", "Pepita - Sweet Kitty",
                 "Thomas - Wide-Eyed Recruit"];
    let ids: Vec<u16> = names.iter().map(|n| card(&db, n)).collect();
    for (i, &a) in ids.iter().enumerate() {
        for &b in &ids[i + 1..] {
            assert_ne!(ev2.card_entry(a).unwrap().3, ev2.card_entry(b).unwrap().3, "the test needs distinct vectors");
        }
    }
    let deck: Vec<u16> = vec![ids[0]; 30];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    for &c in &ids[..3] {
        g.test_spawn(0, c, false, false).unwrap();
    }
    for &c in &ids[3..] {
        g.test_spawn(1, c, true, false).unwrap();
    }
    for me in 0..2u8 {
        let x = position(&ev2, &g, me);
        for (side, owner, n) in [(0usize, me, if me == 0 { 3 } else { 2 }), (1, 1 - me, if me == 0 { 2 } else { 3 })] {
            let mut seen = Vec::new();
            for k in 0..SLOTS {
                let v = &x[at + (side * SLOTS + k) * d..at + (side * SLOTS + k + 1) * d];
                if k >= n {
                    assert!(v.iter().all(|y| *y == 0.0), "seat {me} side {side} slot {k} should be empty");
                    continue;
                }
                let c = *ids.iter().find(|&&c| ev2.card_entry(c).unwrap().3 == v).expect("a vector of a card in play");
                let s = &x[N_SCALARS + (side * SLOTS + k) * SLOT_FEATS..];
                let spec = &db.cards[c as usize];
                assert_eq!(s[0], (spec.strength as f64 / 10.0) as f32, "seat {me} side {side} slot {k}: strength");
                assert_eq!(s[2], (spec.willpower as f64 / 10.0) as f32, "seat {me} side {side} slot {k}: willpower");
                assert_eq!(s[3], (spec.lore as f64 / 5.0) as f32, "seat {me} side {side} slot {k}: lore");
                seen.push(c);
            }
            let mut board = [0u8; MAX_SLOTS];
            let nb = g.encode_board(owner, &mut board);
            let mut want: Vec<u16> = board[..nb].iter().map(|&s| g.encode_perm(s).0).collect();
            want.sort_unstable();
            seen.sort_unstable();
            assert_eq!(seen, want, "seat {me} side {side}: the slots hold that side's characters");
        }
    }

    // Random games: every filled slot's vector is a character of that side with that slot's current stats.
    let pool = core_pool(&db);
    let mut filled = 0usize;
    for k in 0..10u64 {
        let mut rng = Rng::new(32_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let mut g = Game::begin(db.clone(), &a, &b, 32_000 + k, Opening::Keep);
        for _ in 0..300 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            for me in 0..2u8 {
                let x = position(&ev2, &g, me);
                for (side, owner) in [(0usize, me), (1, 1 - me)] {
                    let mut board = [0u8; MAX_SLOTS];
                    let n = g.encode_board(owner, &mut board);
                    let chars: Vec<u8> = board[..n].iter().copied().filter(|&s| db.cards[g.encode_perm(s).0 as usize].ctype == CType::Character).collect();
                    for k in 0..SLOTS {
                        let v = &x[at + (side * SLOTS + k) * d..at + (side * SLOTS + k + 1) * d];
                        let st = &x[N_SCALARS + (side * SLOTS + k) * SLOT_FEATS..N_SCALARS + (side * SLOTS + k + 1) * SLOT_FEATS];
                        if k >= chars.len() {
                            assert!(v.iter().all(|y| *y == 0.0) && st.iter().all(|y| *y == 0.0));
                            continue;
                        }
                        filled += 1;
                        let ok = chars.iter().any(|&s| {
                            let (c, _, _, damage, _, _) = g.encode_perm(s);
                            let (strength, willpower, lore, ..) = g.encode_character(s);
                            let left = (willpower as i32 - damage as i32).max(0);
                            ev2.card_entry(c).map(|e| e.3 == v).unwrap_or(v.iter().all(|y| *y == 0.0))
                                && st[0] == (strength as f64 / 10.0) as f32
                                && st[1] == (left as f64 / 10.0) as f32
                                && st[2] == (willpower as f64 / 10.0) as f32
                                && st[3] == (lore as f64 / 5.0) as f32
                                && st[4] == (damage as f64 / 10.0) as f32
                        });
                        assert!(ok, "game {k} seat {me} side {side} slot {k}: no character of that side has this card and these stats");
                    }
                }
            }
            let legal = g.legal();
            g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
        }
    }
    assert!(filled > 5_000, "{filled} filled slots");
}

/// A character bounced into the opponent's hand (Mother Knows Best: "Return chosen character to their player's hand",
/// public to hidden) is a card its opponent knows there: in the game, in the knowledge-carrying copy (and in no plain
/// copy), after the opponent's draw, and in the copy until the copy's own moves play it.
#[test]
fn a_bounced_card_is_known_in_the_block_until_it_is_played() {
    let ev2 = encoder(true, true);
    let db = db();
    let (mkb, kitty, fill) = (card(&db, "Mother Knows Best"), card(&db, "Pepita - Sweet Kitty"), card(&db, "Big Nose - Lovesick Poet"));
    let deck: Vec<u16> = vec![fill; 30];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mkb], &[]], 0);
    g.test_ink(0, 3);
    g.test_ink(1, 6);
    let s = g.test_spawn(1, kitty, false, false).unwrap();
    let none = expected_known(&ev2, &[], 0);
    assert_eq!(known_part(&ev2, &position(&ev2, &g, 0)), none);
    let play = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Play { hand: 0, how: How::Cast { exerted: false } })).unwrap();
    g.apply(play);
    g.apply(Move::Choose(s as u16));
    while !g.is_settled() {
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert_eq!(g.know_hand_facts(0, 1), vec![kitty]);
    let one = expected_known(&ev2, &[kitty], 0);
    assert_eq!(known_part(&ev2, &position(&ev2, &g, 0)), one, "the game: seat 0 knows Pepita is in seat 1's hand");
    assert_eq!(known_part(&ev2, &position(&ev2, &g, 1)), none, "seat 1 knows nothing of seat 0's (empty) hand");

    let mut rng = Rng::new(5);
    let copy = g.redeal_known_tracked(0, &mut rng);
    assert!(copy.know_tracking() && copy.know_errors() == 0);
    assert_eq!(known_part(&ev2, &position(&ev2, &copy, 0)), one, "the copy carries what seat 0 knows");
    let plain = g.redeal_known(0, &mut Rng::new(5));
    assert_eq!(plain.test_hidden_key(), copy.test_hidden_key(), "the same deal as redeal_known");
    assert_eq!(known_part(&ev2, &position(&ev2, &plain, 0)), none, "a copy without tracking carries nothing");

    // Seat 0 ends its turn; seat 1 draws an unknown card: Pepita is still known.
    g.apply(Move::EndTurn);
    while !g.is_settled() {
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert_eq!(g.to_move(), 1);
    assert_eq!(g.hand_len(1), 2);
    assert_eq!(known_part(&ev2, &position(&ev2, &g, 0)), one, "after seat 1's draw");

    // In seat 0's copy, the same: the copy's own moves end the turn, seat 1 draws a re-dealt card, then plays Pepita.
    let mut c = copy.clone();
    c.apply(Move::EndTurn);
    while !c.is_settled() {
        let m = c.legal().as_slice()[0];
        c.apply(m);
    }
    assert_eq!(c.to_move(), 1);
    assert_eq!(known_part(&ev2, &position(&ev2, &c, 0)), one, "the copy, after seat 1's draw");
    assert_eq!(c.know_audit(), 0, "{:?}", c.know_problems());
    let replay = c
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if c.hand_card(1, *hand) == kitty))
        .expect("Pepita can be played");
    c.apply(replay);
    while !c.is_settled() {
        let m = c.legal().as_slice()[0];
        c.apply(m);
    }
    assert_eq!(known_part(&ev2, &position(&ev2, &c, 0)), none, "once played, Pepita is no longer in the hand");
    assert_eq!(c.know_audit(), 0, "{:?}", c.know_problems());
}

/// Random Core games (both opening kinds), at every decision with two or more moves, for the mover: the copy carries
/// exactly what it should and nothing it shouldn't, the block reads only that, and nothing depends on where the
/// mover's unknown cards really are, at the copy's root or after moves played on it.
#[test]
fn the_known_hand_shows_only_what_the_mover_saw() {
    let ev2 = encoder(true, true);
    let db = db();
    let pool = core_pool(&db);
    let (mut decisions, mut known_seen, mut maybe_seen, mut other_seen, mut twins, mut twin_moves, mut tree_moves) =
        (0usize, 0usize, 0usize, 0usize, 0usize, 0usize, 0usize);
    for k in 0..160u64 {
        let mut rng = Rng::new(33_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let opening = if k % 2 == 0 { Opening::Keep } else { Opening::Mulligan };
        let mut g = Game::begin(db.clone(), &a, &b, 33_000 + k, opening);
        let mut rrng = Rng::new(900 + k);
        for step in 0..400 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            let legal = legal.as_slice().to_vec();
            if legal.len() > 1 {
                decisions += 1;
                let me = g.to_move();
                let o = 1 - me;
                let seed = rrng.next_u64();
                let copy = g.redeal_known_tracked(me, &mut Rng::new(seed));
                let plain = g.redeal_known(me, &mut Rng::new(seed));
                assert_eq!(copy.test_hidden_key(), plain.test_hidden_key(), "game {k}: another deal than redeal_known's");
                assert_eq!(copy.summary(), plain.summary(), "game {k}: another position than redeal_known's");
                assert!(copy.know_tracking(), "game {k}: the copy tracks");
                assert_eq!(copy.know_errors(), 0, "game {k}: stale knowledge in the copy");
                // The mover's knowledge, exactly; the other player's: its facts on the mover's hand, nothing else.
                assert_eq!(copy.know_view(me), g.know_view(me), "game {k}: the mover's knowledge isn't carried exactly");
                assert_eq!(copy.know_hand_facts(o, me), g.know_hand_facts(o, me), "game {k}: the other's hand facts");
                for p in 0..2u8 {
                    assert!(copy.know_floats(o, p).is_empty(), "game {k}: the other's floats are carried");
                    assert!(copy.know_ink_facts(o, p).is_empty(), "game {k}: the other's inkwell facts are carried");
                    assert!((0..copy.deck_len(p)).all(|t| copy.know_deck_fact(o, p, t).is_none()), "game {k}: the other's deck facts");
                }
                assert!(copy.know_hand_facts(o, o).is_empty());
                let mut audit = copy.clone();
                assert_eq!(audit.know_audit(), 0, "game {k}: {:?}", audit.know_problems());

                // The block: the real game's, the copy's and one recomputed from the record all agree.
                let (known, maybe) = known_from_record(&g, me, true);
                let want = expected_known(&ev2, &known, maybe);
                let real = known_part(&ev2, &position(&ev2, &g, me));
                assert_eq!(real, want, "game {k}: the game's block isn't the record's");
                assert_eq!(known_part(&ev2, &position(&ev2, &copy, me)), want, "game {k}: the copy's block isn't the game's");
                known_seen += usize::from(!known.is_empty());
                maybe_seen += usize::from(maybe > 0);
                // From the other seat, the copy shows only its facts on the mover's hand.
                let (theirs, _) = known_from_record(&g, o, false);
                assert_eq!(known_part(&ev2, &position(&ev2, &copy, o)), expected_known(&ev2, &theirs, 0), "game {k}: the other seat's block");
                other_seen += usize::from(!theirs.is_empty());

                // Twins: the mover's unknown cards permuted (within each zone) give the same copy, the same records and
                // the same blocks, and stay the same under the same moves; the copy's record stays true to its cards.
                if step % 3 == 0 {
                    let mut twin = g.clone();
                    if twin.test_permute_unknown(me, &mut Rng::new(seed ^ 0x9e37), false) {
                        twins += 1;
                        let mut c1 = copy.clone();
                        let mut c2 = twin.redeal_known_tracked(me, &mut Rng::new(seed));
                        let mut mrng = Rng::new(seed ^ 0x51);
                        for t in 0..30 {
                            assert_eq!(c1.test_hidden_key(), c2.test_hidden_key(), "game {k} move {t}: the twins' copies differ");
                            for v in 0..2u8 {
                                assert_eq!(c1.know_view(v), c2.know_view(v), "game {k} move {t}: viewer {v}'s record differs");
                                assert!(same_bits(&position(&ev2, &c1, v), &position(&ev2, &c2, v)), "game {k} move {t}: seat {v}'s position differs");
                            }
                            if c1.outcome() != Outcome::Ongoing {
                                break;
                            }
                            let l = c1.legal();
                            let m = l.as_slice()[mrng.gen_index(l.len)];
                            c1.apply(m);
                            c2.apply(m);
                            twin_moves += 1;
                            let mut a1 = c1.clone();
                            assert_eq!(a1.know_audit(), 0, "game {k} move {t}: the copy's record left its cards: {:?}", a1.know_problems());
                            tree_moves += 1;
                        }
                    }
                }
            }
            g.apply(legal[rng.gen_index(legal.len())]);
        }
        assert_eq!(g.know_audit(), 0, "game {k}: the game's knowledge went stale");
    }
    eprintln!("decisions {decisions}, mover knows a hand card {known_seen}, maybe {maybe_seen}, other seat knows {other_seen}, \
               twins {twins} with {twin_moves} moves");
    assert!(decisions > 10_000, "{decisions} decisions");
    assert!(known_seen > 100 && other_seen > 100 && maybe_seen > 0, "coverage: {known_seen} known, {other_seen} other, {maybe_seen} maybe");
    assert!(twins > 1_000 && tree_moves > 10_000, "coverage: {twins} twins, {tree_moves} moves");
}

/// v4's search re-deals with `search_redeal_with`, whose copies keep the real game's record, so its scorer refuses an
/// encoder with the block (it accepts the board encoder).
#[test]
fn the_v4_scorer_refuses_the_card_evidence_block() {
    use lorcana_planner::net::Net;
    use lorcana_planner::scorer::V4;
    for (ev2, ok) in [(false, true), (true, false)] {
        let enc = encoder(true, ev2);
        let d = enc.dim();
        let net = Net::from_layers(vec![(vec![0.0; d], vec![0.0], d, 1)]).unwrap().with_schema_id(enc.schema_id());
        assert_eq!(V4::try_new(enc, net).is_ok(), ok);
    }
}

/// A network file of random weights (the az_net.py layout, as tests/az_eval_exact.rs writes it) for move features
/// `version`; with `widen` = (old dim, new dim) the first layer's columns for the inputs from the old dim on are zero,
/// and their mean 0 and std 1, as planner/runs widen scripts make them: the same network on a wider encoder.
fn write_net(dir: &Path, name: &str, enc: &Encoder, version: u8, seed: u64, widen: Option<usize>) -> PathBuf {
    let (h1, h2, p) = (24usize, 16usize, 8usize);
    let d = enc.dim();
    let d0 = widen.unwrap_or(d);
    let md = move_dim(enc.card_dim(), version);
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> {
        (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect()
    };
    let mean0 = v(d0, 0.2);
    let std0: Vec<f32> = (0..d0).map(|i| if i % 11 == 0 { 0.0 } else { 0.5 + (i % 7) as f32 * 0.1 }).collect();
    let w10 = v(h1 * d0, 0.2);
    let mut mean = mean0.clone();
    mean.resize(d, 0.0);
    let mut std = std0.clone();
    std.resize(d, 1.0);
    let mut w1 = Vec::with_capacity(h1 * d);
    for row in w10.chunks(d0) {
        w1.extend_from_slice(row);
        w1.extend(std::iter::repeat(0.0).take(d - d0));
    }
    let arrays: Vec<(&str, Vec<f32>)> = vec![
        ("mean", mean),
        ("std", std),
        ("w1", w1),
        ("b1", v(h1, 0.4)),
        ("w2", v(h2 * h1, 0.4)),
        ("b2", v(h2, 0.4)),
        ("wv", v(h2, 0.5)),
        ("bv", v(1, 0.1)),
        ("ua", v(p * md, 0.6)),
        ("uh", v(p * h2, 0.5)),
        ("bp", v(p, 0.3)),
        ("w2p", v(p, 0.8)),
        ("b2p", v(1, 0.1)),
    ];
    let mut blob: Vec<u8> = Vec::new();
    let mut index = serde_json::Map::new();
    let mut off = 0usize;
    for (n, vals) in &arrays {
        index.insert(n.to_string(), serde_json::json!([off, vals.len()]));
        off += vals.len();
        for x in vals {
            blob.extend_from_slice(&x.to_le_bytes());
        }
    }
    let header = serde_json::json!({"format": NET_FORMAT, "dim": d, "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(),
        "move_dim": md, "schema_id": enc.schema_id(), "arrays": index, "bin": format!("{name}.bin"), "moves": version});
    std::fs::write(dir.join(format!("{name}.bin")), blob).unwrap();
    let path = dir.join(format!("{name}.json"));
    std::fs::write(&path, header.to_string()).unwrap();
    path
}

/// The AZ pilot with the block: it records the known-hand part the real game gives (so its copies carry the mover's
/// knowledge), and with the new inputs' weights at zero it plays exactly the games the same network plays on the board
/// encoder (a same-games check: the knowledge-carrying copies change no move).
#[test]
fn the_az_pilot_carries_knowledge_and_plays_the_same_games() {
    let (ev, ev2) = (encoder(true, false), encoder(true, true));
    let dir = std::env::temp_dir().join(format!("encode-evidence2-{}", std::process::id()));
    std::fs::create_dir_all(&dir).unwrap();
    let p_ev = write_net(&dir, "ev", &ev, MOVES_V4, 77, None);
    let p_ev2 = write_net(&dir, "ev2", &ev2, MOVES_V4, 77, Some(ev.dim()));
    let (net_ev, net_ev2) = (AzNet::load(&p_ev, &ev).unwrap(), AzNet::load(&p_ev2, &ev2).unwrap());
    let db = db();
    let pool = core_pool(&db);
    let cfg = AzConfig { sims: 12, ..AzConfig::default() };
    let (mut recorded, mut known_recorded, mut plies) = (0usize, 0usize, 0usize);
    for k in 0..16u64 {
        let mut rng = Rng::new(34_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let opening = if k % 4 == 3 { Opening::Mulligan } else { Opening::Keep };
        let mut games: Vec<Vec<Move>> = Vec::new();
        for (enc, net) in [(&ev, &net_ev), (&ev2, &net_ev2)] {
            let mut pilots = [AzPilot::new(net, enc, cfg, 1_000 + 2 * k), AzPilot::new(net, enc, cfg, 1_001 + 2 * k)];
            for p in pilots.iter_mut() {
                p.record = true;
                if k % 4 == 3 {
                    p.mulligan = MulliganMode::Value { screen: 2, finalists: 2, samples: 3 };
                }
            }
            let mut g = Game::begin(db.clone(), &a, &b, 34_000 + k, opening);
            let mut moves = Vec::new();
            for _ in 0..250 {
                if g.outcome() != Outcome::Ongoing {
                    break;
                }
                let legal = g.legal();
                let legal = legal.as_slice().to_vec();
                let me = g.to_move();
                let before = pilots[me as usize].decisions.len();
                let real = (enc.has_evidence2()).then(|| known_part(enc, &position(enc, &g, me)));
                let pick = pilots[me as usize].choose(&g, me, &legal);
                if let Some(real) = real {
                    if pilots[me as usize].decisions.len() > before {
                        let x = &pilots[me as usize].decisions.last().unwrap().x;
                        assert_eq!(known_part(enc, x), real, "game {k}: the recorded block isn't the game's");
                        recorded += 1;
                        known_recorded += usize::from(real[..enc.card_dim()].iter().any(|v| *v != 0.0));
                    }
                }
                moves.push(legal[pick]);
                g.apply(legal[pick]);
            }
            games.push(moves);
        }
        plies += games[0].len();
        assert_eq!(games[0], games[1], "game {k}: the pilot played another game with the card block (zero weights)");
    }
    let _ = std::fs::remove_dir_all(&dir);
    eprintln!("{plies} plies, {recorded} recorded decisions, {known_recorded} with a known hand card");
    assert!(plies > 1_000 && recorded > 500 && known_recorded > 0, "coverage: {plies} plies, {recorded} recorded, {known_recorded} known");
}
