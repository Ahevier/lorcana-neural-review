//! Move features version 5 (az.rs `MOVES_V5`, `MoveCode::preview`, `extras5`; lorcana_engine `Game::effect_preview`, the
//! effect preview): what the preview says on controlled positions (a quest, inking, a cast, ending the turn, a lethal
//! challenge either way, a winning quest, losing to an empty deck, a targeted action and its target), that it never
//! depends on which hidden cards are where, that it leaves the game as it was, that versions 1-4 make exactly the codes
//! and records they made before, that a network widened from version 4 (new columns zero) computes and plays exactly
//! what the version 4 network does, and the digest planner/test_az.py checks for `extras5`.

use std::sync::Arc;

use lorcana_engine::*;
use lorcana_planner::az::*;
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_hex;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");

fn card(db: &CardDb, name: &str) -> u16 {
    db.get(name).unwrap_or_else(|| panic!("no card {name}"))
}

/// Vanilla characters (no text, no keyword): (name, cost, strength, willpower, lore) per the card data.
const VANILLA: [&str; 6] = ["Mickey Mouse - True Friend", "Stitch - New Dog", "Mr. Smee - Loyal First Mate", "Sven - Official Ice Deliverer",
                            "Olaf - Friendly Snowman", "Pumbaa - Friendly Warthog"];

/// A 30-card deck of vanilla characters (five of each), in an order drawn from `seed`.
fn vanilla_deck(db: &CardDb, seed: u64) -> Vec<u16> {
    let mut d: Vec<u16> = VANILLA.iter().flat_map(|n| std::iter::repeat(card(db, n)).take(5)).collect();
    Rng::new(seed).shuffle(&mut d);
    d
}

/// Player 0's first main phase in a game of vanilla decks that player 0 starts (7 cards in each hand, no ink, nothing in
/// play): the first seed from `seed` whose deal makes player 0 the starting player.
fn vanilla_game(seed: u64) -> Game {
    let db = db();
    for s in seed..seed + 64 {
        let (a, b) = (vanilla_deck(&db, s), vanilla_deck(&db, s + 1));
        let mut g = Game::begin(db.clone(), &a, &b, s, Opening::Keep);
        if g.active() == 0 && g.to_move() == 0 {
            g.test_main(0);
            return g;
        }
    }
    panic!("no deal from seed {seed} starts with player 0");
}

fn want(fields: &[(usize, i8)]) -> [i8; PREVIEW_FIELDS] {
    let mut w = [0i8; PREVIEW_FIELDS];
    for &(k, v) in fields {
        w[k] = v;
    }
    w
}

fn legal(g: &Game, m: Move) -> Move {
    assert!(g.legal().as_slice().contains(&m), "{m:?} is not legal here: {:?}", g.legal().as_slice());
    m
}

#[test]
fn a_quest_gains_the_characters_lore_and_exerts_it() {
    let db = db();
    let mut g = vanilla_game(1);
    let mickey = g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
    let pv = g.effect_preview(0, legal(&g, Move::Quest(mickey)));
    assert_eq!(pv, want(&[(PV_LORE_ME, 2), (PV_EXERTED_ME, 1)]));
}

#[test]
fn inking_and_casting_move_cards_and_ink() {
    let db = db();
    let mut g = vanilla_game(2);
    let ink = *g.legal().as_slice().iter().find(|m| matches!(m, Move::Ink(_))).expect("an inkable card in hand");
    assert_eq!(g.effect_preview(0, ink), want(&[(PV_HAND_ME, -1), (PV_INK_READY_ME, 1), (PV_INKWELL_ME, 1)]));
    g.test_ink(0, 3);
    g.test_hand(0, card(&db, "Mickey Mouse - True Friend"));
    let h = (g.encode_hand(0).len() - 1) as u8;
    let cast = legal(&g, Move::Play { hand: h, how: How::Cast { exerted: false } });
    assert_eq!(g.effect_preview(0, cast), want(&[(PV_CHARS_ME, 1), (PV_HAND_ME, -1), (PV_INK_READY_ME, -3)]));
}

#[test]
fn ending_the_turn_sets_the_flag_and_starts_the_opponents_turn() {
    let db = db();
    let mut g = vanilla_game(3);
    g.test_spawn(1, card(&db, "Mr. Smee - Loyal First Mate"), true, false).unwrap();
    g.test_spawn(0, card(&db, "Stitch - New Dog"), true, false).unwrap();
    // the opponent's turn starts: their exerted character readies (theirs), they draw (their hand); mine stays exerted
    let pv = g.effect_preview(0, legal(&g, Move::EndTurn));
    assert_eq!(pv, want(&[(PV_TURN_ENDS, 1), (PV_HAND_OPP, 1), (PV_EXERTED_OPP, -1)]));
}

#[test]
fn a_lethal_challenge_banishes_either_way() {
    let db = db();
    // Sven (5/7) on an exerted Stitch (2/2): Stitch is banished, Sven exerts and takes 2.
    let mut g = vanilla_game(4);
    let sven = g.test_spawn(0, card(&db, "Sven - Official Ice Deliverer"), false, false).unwrap();
    let stitch = g.test_spawn(1, card(&db, "Stitch - New Dog"), true, false).unwrap();
    let m = legal(&g, Move::Challenge { attacker: sven, defender: stitch });
    assert_eq!(g.effect_preview(0, m), want(&[(PV_CHARS_OPP, -1), (PV_BANISHED_OPP, 1), (PV_EXERTED_OPP, -1), (PV_EXERTED_ME, 1),
                                               (PV_DAMAGE_ME, 2)]));
    assert_eq!(g.challenge_preview(sven, stitch), (5, 2, true, false), "version 3's preview agrees");
    // Stitch (2/2) on an exerted Smee (2/5): my Stitch is banished, Smee takes 2.
    let mut g = vanilla_game(5);
    let stitch = g.test_spawn(0, card(&db, "Stitch - New Dog"), false, false).unwrap();
    let smee = g.test_spawn(1, card(&db, "Mr. Smee - Loyal First Mate"), true, false).unwrap();
    let m = legal(&g, Move::Challenge { attacker: stitch, defender: smee });
    assert_eq!(g.effect_preview(0, m), want(&[(PV_CHARS_ME, -1), (PV_BANISHED_ME, 1), (PV_DAMAGE_OPP, 2)]));
    // A damaged survivor's damage counts once: Smee already holds 1, then takes 2 more.
    g.test_damage(smee, 1);
    assert_eq!(g.effect_preview(0, m)[PV_DAMAGE_OPP], 2);
}

#[test]
fn the_winning_quest_and_the_losing_turn_end_are_flagged() {
    let db = db();
    let mut g = vanilla_game(6);
    let mickey = g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
    g.test_lore(0, 19);
    let pv = g.effect_preview(0, legal(&g, Move::Quest(mickey)));
    assert_eq!((pv[PV_WON], pv[PV_LOST], pv[PV_LORE_ME]), (1, 0, 2), "{pv:?}");
    // Rule 1.8.1.2 (October 2026): a player whose deck is empty loses at the end of their turn.
    let mut g = vanilla_game(7);
    let hand = g.encode_hand(0).to_vec();
    g.set_zone_cards(0, &[], &hand, None);
    let pv = g.effect_preview(0, legal(&g, Move::EndTurn));
    assert_eq!((pv[PV_WON], pv[PV_LOST]), (0, 1), "{pv:?}");
    // the opponent's point of view of the same move
    assert_eq!((g.effect_preview(1, Move::EndTurn)[PV_WON], g.effect_preview(1, Move::EndTurn)[PV_LOST]), (1, 0));
}

#[test]
fn a_targeted_action_waits_on_its_target_and_the_target_shows_the_effect() {
    let db = db();
    let mut g = vanilla_game(8);
    let smee = g.test_spawn(1, card(&db, "Mr. Smee - Loyal First Mate"), false, false).unwrap();
    // a second character, so the target is a real choice
    g.test_spawn(0, card(&db, "Olaf - Friendly Snowman"), false, false).unwrap();
    g.test_ink(0, 1);
    g.test_hand(0, card(&db, "Fire the Cannons!"));
    let h = (g.encode_hand(0).len() - 1) as u8;
    let play = legal(&g, Move::Play { hand: h, how: How::Cast { exerted: false } });
    // played and paid, the damage not yet dealt: the mover chooses the target next
    assert_eq!(g.effect_preview(0, play), want(&[(PV_HAND_ME, -1), (PV_INK_READY_ME, -1), (PV_CHOICE_ME, 1)]));
    g.apply(play);
    assert_eq!(g.to_move(), 0);
    let targets = g.legal();
    let mut seen = 0;
    for &m in targets.as_slice() {
        if g.choice_target(0, m).state.map(|s| s.slot) == Some(smee) {
            // 2 damage on Smee (2/5), and the action has resolved
            assert_eq!(g.effect_preview(0, m), want(&[(PV_DAMAGE_OPP, 2)]), "{m:?}");
            seen += 1;
        }
    }
    assert_eq!(seen, 1, "one move targets Smee: {:?}", targets.as_slice());
}

/// Every decision with two or more moves of `games` random-play games on vanilla decks.
fn vanilla_decisions(games: u64, seed: u64) -> Vec<Game> {
    let mut out = Vec::new();
    for k in 0..games {
        let db = db();
        let (a, b) = (vanilla_deck(&db, seed + 2 * k), vanilla_deck(&db, seed + 2 * k + 1));
        let mut g = Game::begin(db, &a, &b, seed + k, Opening::Keep);
        let mut rng = Rng::new(seed ^ k);
        for _ in 0..300 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            if legal.len > 1 {
                out.push(g.clone());
            }
            g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
        }
    }
    out
}

#[test]
fn the_preview_reads_counts_never_where_hidden_cards_are() {
    // Vanilla decks: no card's effect depends on which card it is, so any re-deal of the cards the mover can't see (the
    // opponent's hand, both decks' order) must give every move the same preview. A preview that read a hidden card's
    // identity, or its place, would differ between the copies.
    let positions = vanilla_decisions(6, 70_000);
    assert!(positions.len() > 300, "{} decisions", positions.len());
    let mut rng = Rng::new(11);
    let (mut moves, mut changed_hidden) = (0usize, 0usize);
    for (i, g) in positions.iter().enumerate() {
        let me = g.to_move();
        let legal = g.legal();
        let mut real = Vec::new();
        g.effect_previews(me, legal.as_slice(), &mut real);
        for _ in 0..3 {
            let copy = g.redeal_known(me, &mut rng);
            let mut seen = Vec::new();
            copy.effect_previews(me, legal.as_slice(), &mut seen);
            assert_eq!(real, seen, "decision {i}: a re-deal of the hidden cards changed a preview");
            let opp = (1 - me) as usize;
            if copy.encode_hand(opp as u8) != g.encode_hand(opp as u8) || copy.encode_deck(me) != g.encode_deck(me) {
                changed_hidden += 1;
            }
        }
        moves += legal.len;
    }
    assert!(moves > 2000 && changed_hidden > positions.len(), "{moves} moves, {changed_hidden} copies with other hidden cards");
}

#[test]
fn the_preview_leaves_the_game_as_it_was() {
    for g in vanilla_decisions(2, 71_000).iter().step_by(7) {
        let me = g.to_move();
        let legal = g.legal();
        let before = g.summary();
        let mut out = Vec::new();
        g.effect_previews(me, legal.as_slice(), &mut out);
        assert_eq!(g.summary(), before);
        // and the game goes on exactly as a copy made before the previews does
        let (mut a, mut b) = (g.clone(), g.clone());
        let m = legal.as_slice()[legal.len - 1];
        a.apply(m);
        g.clone().effect_previews(me, legal.as_slice(), &mut out);
        b.apply(m);
        assert_eq!(a.summary(), b.summary());
    }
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

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/az_eval_exact.rs).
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

/// Every decision with two or more moves of `games` random-play games on random Core decks.
fn core_decisions(db: &Arc<CardDb>, games: u64, seed: u64) -> Vec<Game> {
    let pool = core_pool(db);
    let mut out = Vec::new();
    for k in 0..games {
        let mut rng = Rng::new(seed + k);
        let (a, b) = (random_deck(db, &pool, &mut rng), random_deck(db, &pool, &mut rng));
        let opening = if k % 2 == 0 { Opening::Keep } else { Opening::Mulligan };
        let mut g = Game::begin(db.clone(), &a, &b, seed + k, opening);
        for _ in 0..500 {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            if legal.len > 1 {
                out.push(g.clone());
            }
            g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
        }
    }
    out
}

#[test]
fn versions_1_to_4_make_the_codes_they_made_and_version_5_adds_the_preview() {
    let db = db();
    let enc = Encoder::v4();
    let positions = core_decisions(&db, 12, 0x5_0000);
    assert!(positions.len() > 1000, "{} decisions", positions.len());
    let (mut moves, mut previewed, mut flagged) = (0usize, 0usize, [0usize; PREVIEW_FIELDS]);
    let (mut c4, mut c5, mut cv, mut pv) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
    for (i, g) in positions.iter().enumerate() {
        let me = g.to_move();
        let legal = g.legal();
        let legal = legal.as_slice();
        for version in [MOVES_V1, MOVES_V2, MOVES_V3, MOVES_V4] {
            move_codes(g, me, &enc, legal, version, &mut cv);
            assert!(cv.iter().all(|c| c.preview == [0; EXTRAS5]), "decision {i}: version {version} made a preview");
        }
        move_codes(g, me, &enc, legal, MOVES_V4, &mut c4);
        move_codes(g, me, &enc, legal, MOVES_V5, &mut c5);
        g.effect_previews(me, legal, &mut pv);
        for (k, (a, b)) in c4.iter().zip(&c5).enumerate() {
            assert_eq!(*a, MoveCode { preview: [0; EXTRAS5], ..*b }, "decision {i} move {k}: version 5 changed a version 4 field");
            assert_eq!(b.preview, pv[k]);
            // version 4's record bytes are the same whatever the preview holds
            assert_eq!(move_record(a, 7, MOVES_V4), move_record(b, 7, MOVES_V4));
            assert_eq!(move_record(b, 7, MOVES_V5)[..56], move_record(b, 7, MOVES_V4)[..]);
            if b.preview != [0; EXTRAS5] {
                previewed += 1;
            }
            for (f, &v) in b.preview.iter().enumerate() {
                if v != 0 {
                    flagged[f] += 1;
                }
            }
        }
        moves += legal.len();
    }
    eprintln!("{moves} moves, {previewed} with a preview; moves per field: {:?}",
              PREVIEW_NAMES.iter().zip(&flagged).collect::<Vec<_>>());
    // every field but the rare ones (the mover losing by their own move, a choice handed to the opponent, an opposing
    // item or location removed) moves somewhere in these games
    for (f, &n) in flagged.iter().enumerate() {
        if ![PV_LOST, PV_CHOICE_OPP, PV_OTHERS_OPP].contains(&f) {
            assert!(n > 0, "field {} ({}) never moved in {moves} moves: {flagged:?}", f, PREVIEW_NAMES[f]);
        }
    }
    assert!(previewed * 2 > moves, "{previewed} of {moves} moves have a non-zero preview");
}

/// The arrays of a network of random weights (az_net.py's layout; tests/az_eval_exact.rs's values) for move features
/// `version`.
fn random_arrays(enc: &Encoder, version: u8, (h1, h2, p): (usize, usize, usize), seed: u64) -> Vec<(&'static str, Vec<f32>)> {
    let (d, md) = (enc.dim(), move_dim(enc.card_dim(), version));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> {
        (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect()
    };
    vec![
        ("mean", v(d, 0.2)),
        ("std", (0..d).map(|i| if i % 11 == 0 { 0.0 } else { 0.5 + (i % 7) as f32 * 0.1 }).collect()),
        ("w1", v(h1 * d, 0.2)),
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
    ]
}

fn write_net(dir: &std::path::Path, name: &str, enc: &Encoder, version: u8, (h1, h2, p): (usize, usize, usize),
             arrays: &[(&str, Vec<f32>)]) -> std::path::PathBuf {
    let mut blob: Vec<u8> = Vec::new();
    let mut index = serde_json::Map::new();
    let mut off = 0usize;
    for (n, vals) in arrays {
        index.insert(n.to_string(), serde_json::json!([off, vals.len()]));
        off += vals.len();
        for x in vals {
            blob.extend_from_slice(&x.to_le_bytes());
        }
    }
    let header = serde_json::json!({"format": NET_FORMAT, "dim": enc.dim(), "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(),
        "move_dim": move_dim(enc.card_dim(), version), "schema_id": enc.schema_id(), "arrays": index, "bin": format!("{name}.bin"),
        "moves": version});
    std::fs::create_dir_all(dir).unwrap();
    std::fs::write(dir.join(format!("{name}.bin")), blob).unwrap();
    let path = dir.join(format!("{name}.json"));
    std::fs::write(&path, header.to_string()).unwrap();
    path
}

/// `arrays` (version 4) with `ua` widened to version 5: its rows get `EXTRAS5` zero columns at the end
/// (planner/az_widen_v5.py `widen`).
fn widen(enc: &Encoder, p: usize, arrays: &[(&'static str, Vec<f32>)]) -> Vec<(&'static str, Vec<f32>)> {
    let (md4, md5) = (move_dim(enc.card_dim(), MOVES_V4), move_dim(enc.card_dim(), MOVES_V5));
    arrays
        .iter()
        .map(|(n, a)| {
            if *n != "ua" {
                return (*n, a.clone());
            }
            let mut w = vec![0f32; p * md5];
            for k in 0..p {
                w[k * md5..k * md5 + md4].copy_from_slice(&a[k * md4..(k + 1) * md4]);
            }
            (*n, w)
        })
        .collect()
}

#[test]
fn a_network_widened_from_version_4_computes_and_plays_what_it_did() {
    let db = db();
    let enc = Encoder::v4();
    let dir = std::env::temp_dir().join(format!("az-moves-v5-{}", std::process::id()));
    let shape = (64, 32, 16);
    let a4 = random_arrays(&enc, MOVES_V4, shape, 0x5ee5);
    let n4 = AzNet::load(&write_net(&dir, "v4", &enc, MOVES_V4, shape, &a4), &enc).unwrap();
    let n5 = AzNet::load(&write_net(&dir, "v5", &enc, MOVES_V5, shape, &widen(&enc, shape.2, &a4)), &enc).unwrap();
    // a version 5 network with its own (random) preview columns reads the preview: other logits
    let r5 = AzNet::load(&write_net(&dir, "r5", &enc, MOVES_V5, shape, &random_arrays(&enc, MOVES_V5, shape, 0x5ee6)), &enc).unwrap();
    assert_eq!((n4.moves(), n5.moves(), r5.moves()), (MOVES_V4, MOVES_V5, MOVES_V5));
    let (mut s, mut s5, mut l4, mut l5) = (Scratch::default(), Scratch::default(), Vec::new(), Vec::new());
    let (mut x, mut c4, mut c5) = (vec![0f32; enc.dim()], Vec::new(), Vec::new());
    let (mut logits, mut read) = (0usize, 0usize);
    for g in core_decisions(&db, 3, 0x5_1000).iter() {
        let me = g.to_move();
        let legal = g.legal();
        enc.position(g, me, &mut x);
        move_codes(g, me, &enc, legal.as_slice(), MOVES_V4, &mut c4);
        move_codes(g, me, &enc, legal.as_slice(), MOVES_V5, &mut c5);
        let v4 = n4.eval(&x, &c4, &mut s, &mut l4);
        let v5 = n5.eval(&x, &c5, &mut s5, &mut l5);
        assert_eq!(v4.to_bits(), v5.to_bits());
        assert_eq!(l4.iter().map(|v| v.to_bits()).collect::<Vec<_>>(), l5.iter().map(|v| v.to_bits()).collect::<Vec<_>>());
        // the version 4 network never reads the preview, wherever the codes come from
        n4.eval(&x, &c5, &mut s5, &mut l5);
        assert_eq!(l4.iter().map(|v| v.to_bits()).collect::<Vec<_>>(), l5.iter().map(|v| v.to_bits()).collect::<Vec<_>>());
        logits += l4.len();
        // with random preview columns the preview moves the logits
        let blank: Vec<MoveCode> = c5.iter().map(|c| MoveCode { preview: [0; EXTRAS5], ..*c }).collect();
        r5.eval(&x, &c5, &mut s, &mut l4);
        r5.eval(&x, &blank, &mut s5, &mut l5);
        read += c5.iter().zip(l4.iter().zip(&l5)).filter(|(c, (a, b))| c.preview != [0; EXTRAS5] && a != b).count();
    }
    assert!(logits > 1000 && read > 500, "{logits} logits compared, {read} moved by the preview");

    // Whole games: the widened network's pilot makes every choice the version 4 pilot makes, and records the same codes
    // but for the preview (made on the searched copy: the decisions and their visits are the same).
    let pool = core_pool(&db);
    let cfg = AzConfig { sims: 24, ..AzConfig::default() };
    let mut decided = 0usize;
    for k in 0..4u64 {
        let mut rng = Rng::new(53_000 + k);
        let (a, b) = (random_deck(&db, &pool, &mut rng), random_deck(&db, &pool, &mut rng));
        let play = |net: &AzNet| -> (Vec<Move>, Vec<Decision>) {
            let mut pilots = [0u64, 1].map(|s| {
                let mut p = AzPilot::new(net, &enc, cfg, 900 + 2 * k + s);
                p.record = true;
                p.noise = true;
                p.temp_moves = 4;
                p
            });
            let mut g = Game::begin(db.clone(), &a, &b, 53_000 + k, Opening::Keep);
            let mut moves = Vec::new();
            for _ in 0..400 {
                if g.outcome() != Outcome::Ongoing {
                    break;
                }
                let legal = g.legal();
                let legal = legal.as_slice().to_vec();
                let me = g.to_move();
                let i = pilots[me as usize].choose(&g, me, &legal);
                moves.push(legal[i]);
                g.apply(legal[i]);
            }
            let [p0, p1] = pilots;
            (moves, p0.decisions.into_iter().chain(p1.decisions).collect())
        };
        let (m4, d4) = play(&n4);
        let (m5, d5) = play(&n5);
        assert_eq!(m4, m5, "game {k}: the widened network played another game");
        assert_eq!(d4.len(), d5.len());
        for (a, b) in d4.iter().zip(&d5) {
            assert_eq!((a.ply, a.legal, a.mover, &a.x, &a.visits, a.root_value.to_bits()),
                       (b.ply, b.legal, b.mover, &b.x, &b.visits, b.root_value.to_bits()));
            for (c, e) in a.codes.iter().zip(&b.codes) {
                assert_eq!(*c, MoveCode { preview: [0; EXTRAS5], ..*e });
            }
        }
        decided += d4.len();
    }
    assert!(decided > 100, "{decided} decisions compared");
    std::fs::remove_dir_all(&dir).ok();
}

#[test]
fn previews_from_the_copy_replace_the_recorded_games_and_skip_moves_it_lacks() {
    let db = db();
    let enc = Encoder::v4();
    for g in core_decisions(&db, 2, 0x5_2000).iter().step_by(5) {
        let me = g.to_move();
        let legal = g.legal();
        let legal = legal.as_slice();
        let mut codes = Vec::new();
        move_codes(g, me, &enc, legal, MOVES_V5, &mut codes);
        let want = codes.clone();
        // the copy is the game itself: the same previews
        previews_from_copy(g, me, legal, &mut codes);
        assert_eq!(codes, want);
        // a move the copy doesn't offer gets none, the others theirs
        let mut extra = legal.to_vec();
        extra.push(Move::Choose(9_999));
        let mut more = want.clone();
        more.push(MoveCode { preview: [5; EXTRAS5], ..MoveCode::NONE });
        previews_from_copy(g, me, &extra, &mut more);
        assert_eq!(&more[..want.len()], &want[..]);
        assert_eq!(more[want.len()].preview, [0; EXTRAS5]);
    }
}

/// sha256 of `extras5` of `parity_codes(1024, rows)` (every value -20..20 in every field), as little-endian float32
/// rows: planner/test_az.py `test_version_5_synthetic_extras_match_rust` computes the same from its own codes.
const SYNTHETIC_EXTRAS5: &str = "10a18c693d22dbeef068d3de78deb4e2f878427c9138e63d2ea540023b70c3dc";

#[test]
fn synthetic_extras5_match_the_python_digest() {
    let codes = parity_codes(1024, Encoder::v4().card_rows());
    let mut bytes = Vec::new();
    for c in &codes {
        for v in extras5(c) {
            bytes.extend_from_slice(&v.to_le_bytes());
        }
    }
    let mut seen = std::collections::BTreeSet::new();
    for c in &codes {
        seen.extend(c.preview.iter().copied());
    }
    assert_eq!(seen.len(), 41, "values -20..20");
    assert_eq!(sha256_hex(&bytes), SYNTHETIC_EXTRAS5);
}
