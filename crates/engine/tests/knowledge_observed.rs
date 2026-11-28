//! Unit knowledge_v1, review round 1 (docs/KNOWLEDGE.md): two checks the audit and the choice-
//! independence test can't make.
//!
//! 1. A true fact a player never observed. The audit only asks whether a fact is true, and choice
//!    independence only looks at private choices. Here a twin game differs from the real one in a
//!    single card nobody may look at (a facedown card under a permanent, 8.4.2), replaced by a card in
//!    neither deck (a "ghost"). Both games are played on with the same moves. As long as they look
//!    the same to a player (public zones, sizes, faceup tops, that player's own hand), that player's
//!    knowledge must be identical in both: knowledge is a function of what was observed. A player who
//!    saw the card before it went facedown (a public card put under, a known top card Boosted)
//!    remembers it (`test_facedown_knowers`): the twin contradicts what that player saw, so only the
//!    players who never saw it are compared.
//! 2. A re-dealt copy offers its player the same moves as the real game, at every decision with two
//!    or more moves: a search maps its moves back to the game's by equality, and a move names a hand
//!    or inkwell position.
//! 3. A hand's order teaches nobody anything. A player may rearrange their hand at any time (7.3.2),
//!    and a careful opponent does, so the index a card leaves a hand from must never tell which copy
//!    it was (the careful-opponent hand rule, Alex, November 21, 2026). A twin game holds the same
//!    cards in a player's hand in another order (`test_shuffle_hand`: what each player knows moves
//!    with the cards). Both are played on with moves that do the same thing to the cards: the same
//!    move when it does, otherwise one of the moves of that kind that does, at random (another copy
//!    of the same card, say). While the twins hold the same cards everywhere, hands as multisets,
//!    each player's knowledge must be the same as multisets of card ids, though not at the same
//!    indices.
//!
//! `KNOW_GAMES` sets the number of games.

mod knowledge_common;

use knowledge_common::*;
use lorcana_engine::*;

fn games(default: usize) -> usize {
    std::env::var("KNOW_GAMES").ok().and_then(|v| v.parse().ok()).unwrap_or(default)
}


/// Check 1 from position `g`: for each facedown card under a permanent, a twin with a ghost in its
/// place, played on with the same moves for up to `steps` moves, comparing the players who never saw
/// it. Returns the comparisons made.
fn ghost_twins(g: &Game, ghost: u16, seed: u64, steps: usize, failures: &mut Vec<String>, label: &str) -> usize {
    let mut compared = 0;
    for p in 0..2u8 {
        for k in 0..g.test_hidden_cards(p)[3].len() {
            let knowers = g.test_facedown_knowers(p, k);
            if knowers == 3 {
                continue;
            }
            let mut a = g.clone();
            let mut b = g.clone();
            if b.test_replace_facedown(p, k, ghost).is_none() {
                continue;
            }
            let mut rng = Rng::new(seed ^ ((p as u64) << 40) ^ ((k as u64) << 32));
            for step in 0..steps {
                if a.outcome() != Outcome::Ongoing {
                    break;
                }
                let moves = a.legal().as_slice().to_vec();
                if moves.is_empty() || moves != b.legal().as_slice() {
                    break;
                }
                let m = moves[rng.gen_index(moves.len())];
                a.apply(m);
                b.apply(m);
                if public_view(&a) != public_view(&b) {
                    break;
                }
                for v in 0..2u8 {
                    // A player sees their own hand: once the card reaches it, that player may know it. A
                    // player who saw the card before it went facedown remembers it.
                    if a.test_hand_with_sers(v) != b.test_hand_with_sers(v) || knowers & (1 << v) != 0 {
                        continue;
                    }
                    compared += 1;
                    if a.know_view(v) != b.know_view(v) && failures.len() < 20 {
                        failures.push(format!(
                            "{label}: player {p}'s facedown card #{k}, step {step} ({m:?}): player {v}'s knowledge depends on it\n  real  {}\n  ghost {}",
                            a.know_view(v),
                            b.know_view(v)
                        ));
                    }
                }
                let still_facedown = (0..2u8).any(|q| b.test_hidden_cards(q)[3].contains(&ghost) || b.test_hidden_cards(q)[4].contains(&ghost));
                if !still_facedown {
                    break;
                }
            }
        }
    }
    compared
}

fn check_ghosts(pool: &[u16], n: usize, base: u64, label: &str) -> (Vec<String>, usize) {
    let db = db();
    let core = core_ids(&db);
    let mut failures = Vec::new();
    let mut compared = 0usize;
    for i in 0..n as u64 {
        let mut rng = Rng::new(base + i);
        let a = random_deck(pool, &mut rng);
        let b = random_deck(pool, &mut rng);
        // A card in neither deck can only be known by observing that very card.
        let ghost = *core.iter().find(|c| !a.contains(c) && !b.contains(c)).expect("a card in neither deck");
        let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
        let mut g = Game::begin(db.clone(), &a, &b, base * 7 + i, opening);
        let mut steps = 0;
        while g.outcome() == Outcome::Ongoing && steps < 1500 {
            if steps % 3 == 0 {
                compared += ghost_twins(&g, ghost, base ^ (i << 16) ^ steps as u64, 40, &mut failures, &format!("{label} game {i} step {steps}"));
            }
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            steps += 1;
        }
        if failures.len() >= 20 {
            break;
        }
    }
    (failures, compared)
}

/// Check 1 with decks built around facedown cards, Roz - Always Watching and stacks that move. 100
/// games by default (the slowest of these tests): with the Roz stack leak put back on purpose, its
/// first failure came at game 7.
#[test]
fn a_facedown_card_teaches_nobody_anything() {
    let db = db();
    let (failures, compared) = check_ghosts(&facedown_pool(&db), games(100), 0x6057_0000, "facedown pool");
    println!("{compared} comparisons");
    assert!(failures.is_empty(), "{}", failures.join("\n"));
    assert!(compared > 10_000, "too few comparisons: {compared}");
}

/// Check 1 with decks drawn from the whole Core pool.
#[test]
fn a_facedown_card_teaches_nobody_anything_core_pool() {
    let db = db();
    let (failures, compared) = check_ghosts(&core_ids(&db), games(400), 0x6057_8000, "core pool");
    println!("{compared} comparisons");
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}

/// Everything but the order of the hands: the public view and every hidden zone, hands as multisets
/// with their discard trips.
fn twin_key(g: &Game) -> String {
    let mut s = public_view(g);
    for p in 0..2u8 {
        let mut hand = g.test_hand_with_sers(p);
        hand.sort_unstable();
        let h = g.test_hidden_cards(p);
        s.push_str(&format!(" p{p} hand {hand:?} deck {:?} ink {:?} under {:?} rest {:?}", h[1], h[2], h[3], h[4]));
    }
    s
}

/// What `viewer` knows, with its facts on each hand and inkwell as multisets of card ids (deck
/// facts by position: a deck's order is no player's to rearrange).
fn known_multisets(g: &Game, viewer: u8) -> String {
    let mut s = String::new();
    for p in 0..2u8 {
        let deck: Vec<Option<u16>> = (0..g.deck_len(p)).map(|t| g.know_deck_fact(viewer, p, t)).collect();
        s.push_str(&format!(
            "p{p} deck {deck:?} hand {:?} ink {:?} floats {:?}; ",
            g.know_hand_facts(viewer, p),
            g.know_ink_facts(viewer, p),
            g.know_floats(viewer, p)
        ));
    }
    s
}

/// Both hands as multisets, with their discard trips.
fn hand_multisets(g: &Game) -> [Vec<(u16, u16)>; 2] {
    [0u8, 1].map(|p| {
        let mut h = g.test_hand_with_sers(p);
        h.sort_unstable();
        h
    })
}

/// The twin's moves that may do to the cards what `m` did in the game (`a` before it, `na` after):
/// for a card shown from a hand by its index (`test_hand_reveal_choice`), each index of the twin's
/// hand that holds the same card; `m` itself when it moved no card into or out of a hand; for a move
/// naming a hand index (a play, an ink, a play from the hand through a permission), that move
/// naming each index of the twin's hand that holds the same card; for any other move, every move of
/// its kind.
fn twin_candidates(a: &Game, na: &Game, b: &Game, m: Move) -> Vec<Move> {
    let legal = b.legal().as_slice().to_vec();
    if let (Some(q), Move::Choose(i)) = (a.test_hand_reveal_choice(), m) {
        let x = a.hand_card(q, i as u8);
        return legal.into_iter().filter(|mb| matches!(*mb, Move::Choose(j) if b.hand_card(q, j as u8) == x)).collect();
    }
    if hand_multisets(a) == hand_multisets(na) {
        return vec![m];
    }
    let me = a.to_move();
    let same_card = |h: u8, x: u8| b.hand_card(me, h) == a.hand_card(me, x);
    match m {
        Move::Play { hand, how } => {
            legal.into_iter().filter(|mb| matches!(*mb, Move::Play { hand: h, how: w } if w == how && same_card(h, hand))).collect()
        }
        Move::Ink(hand) => legal.into_iter().filter(|mb| matches!(*mb, Move::Ink(h) if same_card(h, hand))).collect(),
        Move::PlayRule { zone: 0, index, how, perm, cost } => legal
            .into_iter()
            .filter(|mb| {
                matches!(*mb, Move::PlayRule { zone: 0, index: h, how: w, perm: q, cost: k } if w == how && q == perm && k == cost && same_card(h, index))
            })
            .collect(),
        _ => legal.into_iter().filter(|mb| std::mem::discriminant(mb) == std::mem::discriminant(&m)).collect(),
    }
}

/// Check 3 from the settled position `g`: for each player with two or more cards in hand, a twin
/// with that hand in another order, played on for up to `steps` moves. Returns the comparisons made
/// and how many of the twin's moves differed from the game's (another copy, another index).
fn hand_twins(g: &Game, seed: u64, steps: usize, failures: &mut Vec<String>, label: &str) -> (usize, usize) {
    let (mut compared, mut differed) = (0, 0);
    for p in 0..2u8 {
        let mut rng = Rng::new(seed ^ ((p as u64) << 40));
        let mut a = g.clone();
        let mut b = g.clone();
        if !b.test_shuffle_hand(p, &mut rng) {
            continue;
        }
        for step in 0..steps {
            if a.outcome() != Outcome::Ongoing {
                break;
            }
            let moves = a.legal().as_slice().to_vec();
            if moves.is_empty() {
                break;
            }
            let m = moves[rng.gen_index(moves.len())];
            let mut na = a.clone();
            na.apply(m);
            let key = twin_key(&na);
            let mut found: Vec<(Move, Game)> = Vec::new();
            for mb in twin_candidates(&a, &na, &b, m) {
                let mut nb = b.clone();
                nb.apply(mb);
                if twin_key(&nb) == key {
                    found.push((mb, nb));
                }
            }
            if found.is_empty() {
                break;
            }
            let (mb, nb) = found.swap_remove(rng.gen_index(found.len()));
            if mb != m {
                differed += 1;
            }
            a = na;
            b = nb;
            for v in 0..2u8 {
                compared += 1;
                let (ka, kb) = (known_multisets(&a, v), known_multisets(&b, v));
                if ka != kb && failures.len() < 20 {
                    failures.push(format!(
                        "{label}: player {p}'s hand in another order, step {step} ({m:?} / {mb:?}): player {v}'s knowledge differs\n  game {ka}\n  twin {kb}"
                    ));
                }
            }
        }
    }
    (compared, differed)
}

/// Check 3: hand-order twins from every 6th settled position of `n` random games, each played on for
/// up to 24 moves.
fn check_hand_twins(pool: &[u16], n: usize, base: u64, label: &str) -> (Vec<String>, usize, usize) {
    let db = db();
    let mut failures = Vec::new();
    let (mut compared, mut differed) = (0usize, 0usize);
    for i in 0..n as u64 {
        let mut rng = Rng::new(base + i);
        let a = random_deck(pool, &mut rng);
        let b = random_deck(pool, &mut rng);
        let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
        let mut g = Game::begin(db.clone(), &a, &b, base * 5 + i, opening);
        let (mut steps, mut settled) = (0, 0);
        while g.outcome() == Outcome::Ongoing && steps < 1500 {
            if g.is_settled() {
                if settled % 6 == 0 {
                    let (c, d) = hand_twins(&g, base ^ (i << 16) ^ steps as u64, 24, &mut failures, &format!("{label} game {i} step {steps}"));
                    compared += c;
                    differed += d;
                }
                settled += 1;
            }
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            steps += 1;
        }
        if failures.len() >= 20 {
            break;
        }
    }
    (failures, compared, differed)
}

/// Check 3 with decks drawn from the whole Core pool.
#[test]
fn a_hands_order_teaches_nobody_which_copy_left() {
    let db = db();
    let (failures, compared, differed) = check_hand_twins(&core_ids(&db), games(80), 0x0a4d_0000, "core pool");
    println!("{compared} comparisons, {differed} twin moves differed from the game's");
    assert!(failures.is_empty(), "{}", failures.join("\n"));
    assert!(differed > 100, "too few twin moves took another copy or index: {differed}");
}

/// Check 3 with decks of 20 distinct cards (more copies of a card in a hand), among them cards that
/// put cards back into hands (Mother Knows Best, Bruno's Return, Gazelle - Ballad Singer, Scram!)
/// so the other player knows some of them, and Rapunzel - Outgoing Artist, who shows a hand card. 100
/// games by default: with round 1's departure rule put back on purpose, the first failure came at
/// game 1; with the reveal rule taken out, at game 23.
#[test]
fn a_hands_order_teaches_nobody_which_copy_left_few_cards() {
    let db = db();
    let pool: Vec<u16> = [
        "Mother Knows Best",
        "Bruno's Return",
        "Gazelle - Ballad Singer",
        "Pepita - Sweet Kitty",
        "Olaf - Friendly Snowman",
        "Thomas - Wide-Eyed Recruit",
        "Big Nose - Lovesick Poet",
        "Genie - Supportive Friend",
        "Kevin - Flightless Bird",
        "Rapunzel - Outgoing Artist",
        "Copper - Hound Pup",
        "Scram!",
        "Let It Go",
        "Put That Thing Back",
        "Sudden Scare",
        "Above the Crowd",
        "Do You Want to Build A Snowman?",
        "Roo - Little Helper",
        "Minnie Mouse - Mrs. Cratchit",
        "Morty Fieldmouse - Tiny Tim",
    ]
    .iter()
    .map(|n| card(&db, n))
    .collect();
    // `random_deck` puts at most 4 copies of a card in a 60-card deck.
    assert!(pool.len() * 4 >= 60);
    let (failures, compared, differed) = check_hand_twins(&pool, games(100), 0x0a4d_8000, "few cards");
    println!("{compared} comparisons, {differed} twin moves differed from the game's");
    assert!(failures.is_empty(), "{}", failures.join("\n"));
}

/// Check 2: at every decision with two or more moves, the mover's re-dealt copy offers exactly the
/// real game's moves (both opening kinds; whole Core pool, and the facedown pool). 1,000 games by
/// default: with the earlier known-cards-first hand layout put back, the first failures came at
/// games 341 and 358.
#[test]
fn a_redealt_copy_offers_the_movers_moves() {
    let db = db();
    let core = core_ids(&db);
    let facedown = facedown_pool(&db);
    let n = games(1000);
    let mut failures: Vec<String> = Vec::new();
    let mut checked = 0usize;
    for i in 0..n as u64 {
        let pool = if i % 4 == 3 { &facedown } else { &core };
        let mut rng = Rng::new(0x4ed3_a100 + i);
        let a = random_deck(pool, &mut rng);
        let b = random_deck(pool, &mut rng);
        let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
        let mut g = Game::begin(db.clone(), &a, &b, 0x51 * i + 9, opening);
        let mut steps = 0;
        while g.outcome() == Outcome::Ongoing && steps < 2000 {
            let legal = g.legal().as_slice().to_vec();
            if legal.len() >= 2 {
                let me = g.to_move();
                let d = g.redeal_known(me, &mut Rng::new(i * 7_919 + steps as u64));
                checked += 1;
                if d.legal().as_slice() != legal.as_slice() && failures.len() < 20 {
                    failures.push(format!(
                        "game {i} step {steps}, player {me} to move: real {:?}\n  copy {:?}",
                        legal,
                        d.legal().as_slice()
                    ));
                }
            }
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            steps += 1;
        }
        if failures.len() >= 20 {
            break;
        }
    }
    println!("{checked} decisions checked");
    assert!(failures.is_empty(), "{} failures:\n{}", failures.len(), failures.join("\n"));
}
