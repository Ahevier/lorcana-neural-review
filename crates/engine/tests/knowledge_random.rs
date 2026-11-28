//! Unit knowledge_v1 (docs/KNOWLEDGE.md), tests 2 and 6 at scale: random games with decks drawn
//! from the whole Core pool, `know_audit()` after every step, and `redeal_known` checked as it goes.
//!
//! Principle 3: a fact or float the real cards contradict is a bug. These games must find none.
//! `KNOW_GAMES` sets how many games each test plays (the defaults are below).

mod knowledge_common;

use knowledge_common::*;
use lorcana_engine::*;

fn games(default: usize) -> usize {
    std::env::var("KNOW_GAMES").ok().and_then(|v| v.parse().ok()).unwrap_or(default)
}

/// How much knowledge a game exercised, summed over its steps.
#[derive(Default, Debug)]
struct Seen {
    steps: usize,
    deck_facts: usize,
    hand_facts: usize,
    ink_facts: usize,
    /// Facts on facedown cards under permanents and in a Play zone out of play.
    under_facts: usize,
    rest_facts: usize,
    floats: usize,
    /// Floats that may be under a permanent or in a Play zone out of play.
    under_floats: usize,
    /// Facedown cards nobody knows, under permanents (the re-deal deals them).
    unknown_under: usize,
}

fn tally(g: &Game, seen: &mut Seen) {
    for v in 0..2u8 {
        for p in 0..2u8 {
            seen.deck_facts += (0..g.deck_len(p)).filter(|t| g.know_deck_fact(v, p, *t).is_some()).count();
            seen.hand_facts += g.know_hand_facts(v, p).len();
            seen.ink_facts += g.know_ink_facts(v, p).len();
            seen.under_facts += g.know_under_facts(v, p).len();
            seen.rest_facts += g.know_rest_facts(v, p).len();
            seen.floats += g.know_floats(v, p).len();
            seen.under_floats += g.know_floats(v, p).iter().filter(|(_, m)| m & (KNOW_UNDER | KNOW_REST) != 0).count();
        }
    }
    for p in 0..2u8 {
        seen.unknown_under += (0..g.test_hidden_cards(p)[3].len()).filter(|&k| g.test_facedown_knowers(p, k) == 0).count();
    }
}

/// Test 6: a re-deal for `v` keeps every card `v` knows where `v` knows it, fits every float, never
/// touches `v`'s own hand, keeps every zone's size and each player's hidden cards, and changes no
/// public card.
fn check_redeal(g: &Game, v: u8, seed: u64) -> Result<(), String> {
    let mut rng = Rng::new(seed);
    let d = g.redeal_known(v, &mut rng);
    if d.know_errors() != 0 {
        return Err(format!("redeal for {v} found {} errors", d.know_errors()));
    }
    if d.know_tracking() {
        return Err("a re-dealt copy must have tracking off".into());
    }
    if public_view(&d) != public_view(g) {
        return Err("the re-deal changed public information".into());
    }
    if d.test_hand_with_sers(v) != g.test_hand_with_sers(v) {
        return Err(format!("the re-deal touched viewer {v}'s own hand"));
    }
    for p in 0..2u8 {
        let (a, b) = (g.test_hidden_cards(p), d.test_hidden_cards(p));
        for z in 0..5 {
            if a[z].len() != b[z].len() {
                return Err(format!("player {p} zone {z} size {} became {}", a[z].len(), b[z].len()));
            }
        }
        let mut pa: Vec<u16> = a.concat();
        let mut pb: Vec<u16> = b.concat();
        pa.sort_unstable();
        pb.sort_unstable();
        if pa != pb {
            return Err(format!("player {p}'s hidden cards changed"));
        }
        for t in 0..g.deck_len(p) {
            if let Some(c) = g.know_deck_fact(v, p, t) {
                let n = b[1].len();
                if b[1][n - 1 - t as usize] != c {
                    return Err(format!("deck fact {t} from the top of player {p}'s deck moved"));
                }
            }
        }
        if let Some(top) = g.know_visible_top(p) {
            if d.know_visible_top(p) != Some(top) {
                return Err(format!("player {p}'s faceup top card moved"));
            }
        }
        // Every hand and inkwell card the viewer knows stays at its real position (a move names a
        // position), a hand card with its discard trip; a dealt hand card has none.
        let (gh, dh) = (g.test_hand_with_sers(p), d.test_hand_with_sers(p));
        for i in 0..g.hand_len(p) {
            match g.know_hand_fact(v, p, i) {
                Some(c) if dh[i as usize] != (c, gh[i as usize].1) => {
                    return Err(format!("hand fact {i} of player {p}'s hand moved: {:?} became {:?}", gh[i as usize], dh[i as usize]))
                }
                None if p != v && dh[i as usize].1 != 0 => return Err(format!("dealt hand card {i} of player {p} kept a discard trip")),
                _ => {}
            }
        }
        for i in 0..g.ink_total(p) {
            if let Some(c) = g.know_ink_fact(v, p, i) {
                if b[2][i as usize] != c {
                    return Err(format!("inkwell fact {i} of player {p}'s inkwell moved"));
                }
            }
        }
        // Every facedown card the viewer knows stays where it is: under the same permanent at the same place, or in
        // the same place of the Play zone out of play.
        for (slot, index, c) in g.know_under_facts(v, p) {
            if d.search_under(slot).get(index as usize) != Some(&(c, true)) {
                return Err(format!("the facedown card {c} known under slot {slot} index {index} moved: {:?}", d.search_under(slot)));
            }
        }
        for (index, c) in g.know_rest_facts(v, p) {
            if d.test_play_rest(p).get(index as usize) != Some(&(c, true)) {
                return Err(format!("the facedown card {c} known at play_rest {index} of player {p} moved"));
            }
        }
    }
    let misfit = g.know_fits(&d, v);
    if misfit != 0 {
        return Err(format!("the re-deal for {v} contradicts {misfit} of what {v} knows"));
    }
    Ok(())
}

#[test]
fn random_core_games_keep_every_fact_true_and_redeals_fit() {
    let db = db();
    let pool = core_ids(&db);
    let n = games(3000);
    let mut seen = Seen::default();
    let mut failures: Vec<String> = Vec::new();
    for i in 0..n as u64 {
        let mut rng = Rng::new(0x6b6e_6f77 + i);
        let a = random_deck(&pool, &mut rng);
        let b = random_deck(&pool, &mut rng);
        let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
        let mut g = Game::begin(db.clone(), &a, &b, 40_000 + i, opening);
        let mut steps = 0usize;
        while g.outcome() == Outcome::Ongoing && steps < 3000 {
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            steps += 1;
            let bad = g.know_audit();
            if bad > 0 && failures.len() < 20 {
                failures.push(format!("game {i} step {steps} after {m:?}: {bad} errors"));
            }
            if steps % 7 == 0 {
                tally(&g, &mut seen);
                for v in 0..2u8 {
                    if let Err(e) = check_redeal(&g, v, i * 1_000 + steps as u64 + v as u64) {
                        if failures.len() < 20 {
                            failures.push(format!("game {i} step {steps}: {e}"));
                        }
                    }
                }
            }
        }
        seen.steps += steps;
        if g.know_errors() > 0 && failures.len() < 20 {
            failures.push(format!("game {i}: {} errors in all", g.know_errors()));
        }
    }
    println!("{n} games, {seen:?}");
    assert!(failures.is_empty(), "{} failures:\n{}", failures.len(), failures.join("\n"));
    // The games must actually exercise every kind of knowledge.
    assert!(seen.deck_facts > 0 && seen.hand_facts > 0 && seen.ink_facts > 0 && seen.floats > 0, "{seen:?}");
}

/// Test 2 with decks drawn from the facedown pool (knowledge_common `FACEDOWN_POOL`): cards that put cards facedown
/// under permanents (Boost, put-under), move stacks and piles into every zone, take cards from under a permanent, leave
/// a pile in a Play zone out of play, and make a deck's top card faceup (so Boost puts a known card under). Every fact on
/// a facedown card is true (`know_audit` after every step), and every sampled re-deal keeps the known facedown cards
/// where they are and deals the others (`check_redeal`).
#[test]
fn random_facedown_games_keep_every_fact_true_and_redeals_fit() {
    let db = db();
    let pool = facedown_pool(&db);
    let n = games(600);
    let mut seen = Seen::default();
    let mut failures: Vec<String> = Vec::new();
    for i in 0..n as u64 {
        let mut rng = Rng::new(0x6661_6365 + i);
        let a = random_deck(&pool, &mut rng);
        let b = random_deck(&pool, &mut rng);
        let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
        let mut g = Game::begin(db.clone(), &a, &b, 70_000 + i, opening);
        let mut steps = 0usize;
        while g.outcome() == Outcome::Ongoing && steps < 2000 {
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            steps += 1;
            let bad = g.know_audit();
            if bad > 0 && failures.len() < 20 {
                failures.push(format!("game {i} step {steps} after {m:?}: {bad} errors"));
            }
            if steps % 5 == 0 {
                tally(&g, &mut seen);
                for v in 0..2u8 {
                    if let Err(e) = check_redeal(&g, v, i * 1_000 + steps as u64 + v as u64) {
                        if failures.len() < 20 {
                            failures.push(format!("game {i} step {steps}: {e}"));
                        }
                    }
                }
            }
        }
        seen.steps += steps;
        if g.know_errors() > 0 && failures.len() < 20 {
            failures.push(format!("game {i}: {} errors in all", g.know_errors()));
        }
    }
    println!("{n} facedown-pool games, {seen:?}");
    assert!(failures.is_empty(), "{} failures:\n{}", failures.len(), failures.join("\n"));
    assert!(seen.under_facts > 100 && seen.under_floats > 100 && seen.unknown_under > 100 && seen.rest_facts + seen.under_facts > 0, "{seen:?}");
}

/// Play `n` random Core games; `check` runs before every move and may report failures.
fn drive(n: usize, base: u64, mut check: impl FnMut(&Game, u64, usize, &mut Vec<String>)) -> (Vec<String>, usize) {
    let db = db();
    let pool = core_ids(&db);
    let mut failures: Vec<String> = Vec::new();
    let mut steps_all = 0usize;
    for i in 0..n as u64 {
        let mut rng = Rng::new(base + i);
        let a = random_deck(&pool, &mut rng);
        let b = random_deck(&pool, &mut rng);
        let opening = if i % 2 == 0 { Opening::Mulligan } else { Opening::Keep };
        let mut g = Game::begin(db.clone(), &a, &b, base * 3 + i, opening);
        let mut steps = 0usize;
        while g.outcome() == Outcome::Ongoing && steps < 3000 {
            check(&g, i, steps, &mut failures);
            let Some(m) = random_move(&g, &mut rng) else { break };
            g.apply(m);
            steps += 1;
        }
        steps_all += steps;
        if failures.len() >= 20 {
            break;
        }
    }
    (failures, steps_all)
}

/// Test 4 (choice independence) over random games: at every private decision (`test_private_choice`:
/// a look whose cards aren't revealed, an unrevealed card put from a hand into a deck or inkwell, a
/// card returned from an inkwell), every two answers that leave the same public position leave the
/// other player's knowledge identical. A fact must never follow a card through a choice its viewer
/// didn't see (principle 2).
#[test]
fn random_core_games_private_choices_teach_the_other_player_nothing() {
    let mut decisions = 0usize;
    let mut compared = 0usize;
    let (failures, steps) = drive(games(1500), 0x0c40_1ce0, |g, i, step, failures| {
        let Some(chooser) = g.test_private_choice() else { return };
        let other = 1 - chooser;
        decisions += 1;
        let mut groups: std::collections::HashMap<String, (String, Move)> = std::collections::HashMap::new();
        for &m in g.legal().as_slice() {
            let mut h = g.clone();
            h.apply(m);
            // The flags of an answer (top or bottom, exerted) are an action the other player sees;
            // which card it names is the private part.
            let flags = match m {
                Move::Choose(c) => c & !0xff,
                _ => 0xffff,
            };
            let key = format!("{} {flags:#x}", public_view(&h));
            let view = h.know_view(other);
            match groups.get(&key) {
                Some((seen, first)) => {
                    compared += 1;
                    if *seen != view && failures.len() < 20 {
                        failures.push(format!(
                            "game {i} step {step}: {first:?} and {m:?} look the same to player {other} but leave different knowledge\n  {seen}\n  {view}"
                        ));
                    }
                }
                None => {
                    groups.insert(key, (view, m));
                }
            }
        }
    });
    println!("{steps} steps, {decisions} private decisions, {compared} answer pairs compared");
    assert!(failures.is_empty(), "{}", failures.join("\n"));
    assert!(decisions > 100 && compared > 100, "too few private decisions exercised: {decisions} / {compared}");
}

/// Test 5 (re-deal invariance) over random games: permute the cards a viewer doesn't know (within
/// each zone, and across zones when the result still fits what the viewer knows); the re-dealt
/// copies are identical for the same RNG.
#[test]
fn random_core_games_redeals_ignore_where_unknown_cards_really_are() {
    let mut checked = [0usize; 2];
    let (failures, steps) = drive(games(1500), 0x1a7a_3f00, |g, i, step, failures| {
        if step % 5 != 0 {
            return;
        }
        for v in 0..2u8 {
            for across in [false, true] {
                let mut h = g.clone();
                let mut prng = Rng::new(i * 7_919 + step as u64 * 31 + v as u64 * 2 + across as u64);
                if !h.test_permute_unknown(v, &mut prng, across) {
                    continue;
                }
                checked[across as usize] += 1;
                let seed = i * 104_729 + step as u64;
                let a = g.redeal_known(v, &mut Rng::new(seed));
                let b = h.redeal_known(v, &mut Rng::new(seed));
                if (a.test_hidden_key(), public_view(&a)) != (b.test_hidden_key(), public_view(&b)) && failures.len() < 20 {
                    failures.push(format!("game {i} step {step} viewer {v} across {across}: the copies differ"));
                }
                if a.know_errors() + b.know_errors() != 0 && failures.len() < 20 {
                    failures.push(format!("game {i} step {step} viewer {v}: re-deal errors"));
                }
            }
        }
    });
    println!("{steps} steps, {} within-zone and {} cross-zone permutations", checked[0], checked[1]);
    assert!(failures.is_empty(), "{}", failures.join("\n"));
    assert!(checked[0] > 1000 && checked[1] > 100, "too few permutations: {checked:?}");
}
