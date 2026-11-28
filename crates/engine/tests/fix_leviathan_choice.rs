//! Unit leviathan_choice (known issue A25). The Leviathan - Guardian of Atlantis, IT'S A MACHINE!:
//! "When you play this character, if 2 or more cards were put into your discard this turn, you may
//! banish any number of chosen opposing characters with total ¤ 10 or less." Rules references are
//! to references/rules-2026-10.txt; the cards' current text governs (1.1.5, 1.2.1).
//!
//! - The text: a choice of any number of opposing characters (none included; 6.1.3: "'Up to'
//!   includes 0 as a legal choice"), all "chosen", whose total ¤ is 10 or less; then they are
//!   banished.
//! - 6.6.2: "If a character has a negative ¤, it ... counts as having a Strength of 0 except for the
//!   purpose of applying modifiers to determine its ¤." (The Wilds Unknown release notes Q&A on this
//!   card says the same: "You'll use the current ¤ values of the characters", a current ¤ below 0
//!   "considered to be 0 for this calculation".)
//! - 8.15.1, Ward: "Your opponents can't choose this card when resolving an effect."
//! - 6.7.3, Example A: John Smith - Undaunted Protector's DO YOUR WORST, "Opponents must choose this
//!   character for actions and abilities if able", binds the opponent's choice.
//! - 7.4.3: cards that leave play together "see" each other leave; 6.7.2.3: the instruction is
//!   performed in full, on all the chosen characters at once.
//! - 1.9.2: damage counters are placed by dealing, putting or moving damage. This text banishes:
//!   it places none.
//! - 6.2.4: the "if" is checked as the ability resolves; if it's false, the ability resolves with no
//!   effect.
//!
//! On main, accepting the "may" offers no real choice. `lab_step` sends the op to `ensure_target`,
//! which pauses on a placeholder single pick (`Pending::Slots`, `lab_pick_targets`) of any opposing
//! character, Ward included, with no finish, John Smith's requirement not applied and the pick not
//! noted as chosen. Whatever is picked, `OpKind::DamageBanishGroup` (lab_exec.rs `apply_lab`) puts
//! 1 damage on every opposing character and banishes, one at a time, the ones that damage makes
//! lethal. lab.rs `parse_op` never reads the op's `budget`. So every test but the control fails at
//! its first offer: main offers `Choose(slot)` for every opposing character and no `Decline`.
//!
//! The choice is expected the way the engine's other group choices offer theirs (lab_reveal.rs
//! `DG_CHOICE`, `PC_CHOICE`; Python `damage_choices`: `vm_damage_finish`, `vm_damage_choose`):
//! `Move::Choose(slot)` picks a character and `Move::Decline` finishes. Each set is offered once,
//! picked in ascending slot order (the canonical order of `required_group_choices`). The offers are
//! compared as sets. The fix: lab_reveal.rs `lab_budget_banish` (stage `BB_CHOICE`, its offers
//! `bb_choices`), which `lab_step` runs before any target is asked for; lab.rs `parse_op` now reads
//! the op's `budget`.

use lorcana_engine::*;
use serde_json::Value;

const LEVIATHAN: &str = "The Leviathan - Guardian of Atlantis";
const CALLAGHAN: &str = "Abigail Callaghan - Seasoned Test Pilot"; // 7 ¤
const CHEF: &str = "The Irate Chef - Meat Hut Cook"; // 5 ¤
const ABUELITA: &str = "Abuelita - Loving Grandmother"; // 3 ¤
const GEESE: &str = "Abigail & Amelia - Gossiping Geese"; // 2 ¤
const ALADDIN: &str = "Aladdin - Prince Ali"; // 2 ¤, Ward
const BIG_NOSE: &str = "Big Nose - Lovesick Poet"; // 1 ¤
const BAGHEERA: &str = "Bagheera - Cautious Explorer"; // 4 ¤
const JOHN: &str = "John Smith - Undaunted Protector"; // 3 ¤, DO YOUR WORST
const BELLE: &str = "Belle - Snowfield Strategist"; // 2 ¤, WINTER STOCKPILE

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Resolve pending choices: each scripted move when it is offered, in order; otherwise the first
/// legal move. Every scripted move must have been used.
fn drive(g: &mut Game, script: &[Move]) {
    let mut k = 0;
    for _ in 0..96 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        if k < script.len() && moves.contains(&script[k]) {
            g.apply(script[k]);
            k += 1;
        } else {
            g.apply(moves[0]);
        }
    }
    assert!(g.is_settled(), "did not settle");
    assert_eq!(k, script.len(), "a scripted choice was never offered");
}

fn play(g: &mut Game, card: u16) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == card))
        .expect("the card is playable");
    g.apply(m);
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn discard_names(g: &Game, p: usize) -> Vec<String> {
    player(g, p)["discard"].as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

/// The moves offered now: finish (`Decline`) first, then the picks in slot order, then anything
/// else, so that two offers compare as sets.
fn offered(g: &Game) -> Vec<Move> {
    let mut v = g.legal().as_slice().to_vec();
    v.sort_by_key(|m| match m {
        Move::Decline => -1,
        Move::Choose(s) => *s as i32,
        _ => 100_000,
    });
    v
}

/// The offer the rules call for: finishing if `finish`, and a pick of each of `slots`.
fn offer(finish: bool, slots: &[u8]) -> Vec<Move> {
    let mut picks = slots.to_vec();
    picks.sort();
    let mut v = if finish { vec![Move::Decline] } else { Vec::new() };
    v.extend(picks.iter().map(|s| Move::Choose(*s as u16)));
    v
}

/// The damage on each of `slots` (0 for an empty slot): shown when an offer differs, since main
/// damages every opposing character instead of offering a choice.
fn damage(g: &Game, slots: &[u8]) -> Vec<(u8, u8)> {
    slots.iter().map(|s| (*s, g.test_damage_of(*s))).collect()
}

/// Player 0, in their first main phase, holds The Leviathan - Guardian of Atlantis (and `hand`)
/// with 10 + `extra_ink` ready ink. Player 1 has the characters `foes` in play, ready, spawned in
/// that order (so in ascending slots, returned in that order). Then `into_discard` vanilla
/// characters of player 0's are banished, each putting 1 card into their discard this turn
/// (IT'S A MACHINE!'s "if").
fn table(foes: &[&str], into_discard: usize, hand: &[&str], extra_ink: u8) -> (Game, Vec<u8>) {
    let db = db();
    let mut hand0 = vec![card(&db, LEVIATHAN)];
    hand0.extend(hand.iter().map(|n| card(&db, n)));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand0, &[]], 0);
    g.test_ink(0, 10 + extra_ink);
    let slots: Vec<u8> = foes.iter().map(|n| g.test_spawn(1, card(&db, n), false, false).unwrap()).collect();
    let olaf = card(&db, "Olaf - Friendly Snowman");
    for _ in 0..into_discard {
        let s = g.test_spawn(0, olaf, false, false).unwrap();
        g.test_banish(s);
    }
    assert!(g.is_settled());
    assert_eq!(g.test_discard_len(0) as usize, into_discard, "cards put into player 0's discard this turn");
    assert!(slots.windows(2).all(|w| w[0] < w[1]), "the foes are in ascending slots");
    (g, slots)
}

/// Play The Leviathan (paid) and accept IT'S A MACHINE!'s "you may" (6.1.4).
fn play_and_accept(g: &mut Game) {
    let lev = card(&db(), LEVIATHAN);
    play(g, lev);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "IT'S A MACHINE!'s \"may\" is offered (6.1.4)");
    g.apply(Move::Choose(1));
}

/// 1. Two cards were put into the player's discard this turn; The Leviathan is played and its
/// "may" accepted. Opposing: Abigail Callaghan - Seasoned Test Pilot (7 ¤), The Irate Chef - Meat
/// Hut Cook (5), Abuelita - Loving Grandmother (3), Abigail & Amelia - Gossiping Geese (2), Aladdin
/// - Prince Ali (2, Ward) and Big Nose - Lovesick Poet (1). Finishing and each opposing character
/// but Aladdin are offered (the text; Ward, 8.15.1); after Callaghan only the later ones within the
/// 3 ¤ left, after the Geese only the later ones within the 1 ¤ left. Finishing banishes Callaghan
/// and the Geese, both chosen (Flynn Rider - High-Climbing Rogue's WE CAN WORK THIS OUT listens for
/// that), and places no damage counter on anyone (1.9.2). Aladdin is never offered.
/// Main offers a placeholder pick of all six, Aladdin included, with no finish; whatever is picked,
/// 1 damage goes on all six and nothing is noted as chosen.
#[test]
fn leviathan_offers_the_choosable_opposing_characters_within_10_strength_and_banishes_the_chosen() {
    let (mut g, s) = table(&[CALLAGHAN, CHEF, ABUELITA, GEESE, ALADDIN, BIG_NOSE], 2, &[], 0);
    let &[callaghan, chef, abuelita, geese, aladdin, big_nose] = &s[..] else { unreachable!() };
    play_and_accept(&mut g);
    assert_eq!(
        offered(&g),
        offer(true, &[callaghan, chef, abuelita, geese, big_nose]),
        "any number of chosen opposing characters, none with Ward (8.15.1); damage now {:?}",
        damage(&g, &s)
    );
    g.apply(Move::Choose(callaghan as u16));
    assert_eq!(offered(&g), offer(true, &[abuelita, geese, big_nose]), "7 ¤ chosen: 3 ¤ left");
    g.apply(Move::Choose(geese as u16));
    assert_eq!(offered(&g), offer(true, &[big_nose]), "9 ¤ chosen: 1 ¤ left; Aladdin has Ward");
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    assert!(!g.test_in_play(callaghan) && !g.test_in_play(geese), "the chosen characters are banished");
    let mut gone = discard_names(&g, 1);
    gone.sort();
    assert_eq!(gone, vec![GEESE.to_string(), CALLAGHAN.to_string()], "into their player's discard");
    for x in [chef, abuelita, aladdin, big_nose] {
        assert!(g.test_in_play(x), "slot {x} wasn't chosen");
    }
    let lev = (0..MAX_SLOTS as u8).find(|t| g.test_card_at(*t) == Some(card(&db(), LEVIATHAN))).expect("The Leviathan is in play");
    for x in [chef, abuelita, aladdin, big_nose, lev] {
        assert_eq!(g.test_damage_of(x), 0, "a banish places no damage counter (1.9.2): slot {x}");
    }
    let mut chosen: Vec<u8> = g.test_chosen_this_turn().iter().map(|(t, _)| *t).collect();
    chosen.sort();
    chosen.dedup();
    assert_eq!(chosen, vec![callaghan, geese], "the banished characters were chosen; nothing else was");
}

/// 2. "Total ¤ 10 or less".
/// - Three opposing Bagheera - Cautious Explorer (4 ¤ each): after two are chosen (8 ¤) the third
///   doesn't fit, so only finishing is offered; the third stays, undamaged.
/// - Eleven opposing Big Nose - Lovesick Poet (1 ¤ each): "any number" has no cap but the total,
///   so ten can be chosen (exactly 10 is "10 or less"), more than the 8 picks `Frame::sel` holds;
///   then only finishing is offered. The ten leave play, the eleventh stays.
#[test]
fn leviathan_total_strength_is_10_or_less() {
    let (mut g, s) = table(&[BAGHEERA, BAGHEERA, BAGHEERA], 2, &[], 0);
    let &[a, b, c] = &s[..] else { unreachable!() };
    play_and_accept(&mut g);
    assert_eq!(offered(&g), offer(true, &[a, b, c]), "damage now {:?}", damage(&g, &s));
    g.apply(Move::Choose(a as u16));
    assert_eq!(offered(&g), offer(true, &[b, c]), "4 ¤ chosen: 6 ¤ left");
    g.apply(Move::Choose(b as u16));
    assert_eq!(offered(&g), offer(true, &[]), "8 ¤ chosen: a third 4-¤ character would make 12");
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    assert!(!g.test_in_play(a) && !g.test_in_play(b), "the two chosen are banished");
    assert!(g.test_in_play(c), "the third stays");
    assert_eq!(g.test_damage_of(c), 0, "no damage (1.9.2)");

    let (mut g, s) = table(&[BIG_NOSE; 11], 2, &[], 0);
    play_and_accept(&mut g);
    for k in 0..10 {
        assert_eq!(offered(&g), offer(true, &s[k..]), "{k} ¤ chosen, {} ¤ left; damage now {:?}", 10 - k, damage(&g, &s));
        g.apply(Move::Choose(s[k] as u16));
    }
    assert_eq!(offered(&g), offer(true, &[]), "10 ¤ chosen: the eleventh doesn't fit");
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    for x in &s[..10] {
        assert!(!g.test_in_play(*x), "all ten chosen are banished: slot {x}");
    }
    assert!(g.test_in_play(s[10]), "the eleventh stays");
    assert_eq!(g.test_damage_of(s[10]), 0, "no damage (1.9.2)");
    assert_eq!(discard_names(&g, 1).len(), 10, "ten cards into their player's discard");
}

/// 3. John Smith - Undaunted Protector, DO YOUR WORST: "Opponents must choose this character for
/// actions and abilities if able" (6.7.3, Example A). While he can be chosen within the budget, the
/// choice can't finish without him, and a pick that would leave no room for him isn't legal.
/// - John Smith at the lowest slot: he is the only first pick (any later pick would leave him out
///   in the canonical order) and finishing isn't offered.
/// - John Smith (3 ¤) at the highest slot, after Abigail Callaghan - Seasoned Test Pilot (7 ¤) and
///   Abuelita - Loving Grandmother (3 ¤): each is a legal first pick, finishing isn't; after
///   Callaghan only John Smith is (Abuelita would fill the 3 ¤ left).
#[test]
fn leviathan_must_choose_john_smith_undaunted_protector_if_able() {
    let (mut g, s) = table(&[JOHN, CALLAGHAN, ABUELITA], 2, &[], 0);
    let &[john, callaghan, abuelita] = &s[..] else { unreachable!() };
    play_and_accept(&mut g);
    assert_eq!(offered(&g), offer(false, &[john]), "John Smith must be chosen if able; damage now {:?}", damage(&g, &s));
    g.apply(Move::Choose(john as u16));
    assert_eq!(offered(&g), offer(true, &[callaghan, abuelita]), "John Smith chosen (3 ¤): 7 ¤ left");
    g.apply(Move::Choose(callaghan as u16));
    assert_eq!(offered(&g), offer(true, &[]), "10 ¤ chosen");
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    assert!(!g.test_in_play(john) && !g.test_in_play(callaghan), "the chosen are banished");
    assert!(g.test_in_play(abuelita));
    assert_eq!(g.test_damage_of(abuelita), 0);

    let (mut g, s) = table(&[CALLAGHAN, ABUELITA, JOHN], 2, &[], 0);
    let &[callaghan, abuelita, john] = &s[..] else { unreachable!() };
    play_and_accept(&mut g);
    assert_eq!(offered(&g), offer(false, &[callaghan, abuelita, john]), "no finishing without John Smith; damage now {:?}", damage(&g, &s));
    g.apply(Move::Choose(callaghan as u16));
    assert_eq!(offered(&g), offer(false, &[john]), "7 ¤ chosen: Abuelita (3 ¤) would leave no room for John Smith (3 ¤)");
    g.apply(Move::Choose(john as u16));
    assert_eq!(offered(&g), offer(true, &[]), "10 ¤ chosen");
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    assert!(!g.test_in_play(callaghan) && !g.test_in_play(john), "the chosen are banished");
    assert!(g.test_in_play(abuelita));
    assert_eq!(g.test_damage_of(abuelita), 0);
}

/// 4. A character at -1 ¤ counts as 0 ¤ (6.6.2; the release notes Q&A), and choosing none is legal
/// ("any number"; 6.1.3).
/// - Startle ("Chosen character gets -3 ¤ this turn") puts Abigail & Amelia - Gossiping Geese at
///   -1 ¤. With the Geese (0) and Abigail Callaghan - Seasoned Test Pilot (7) chosen, 3 ¤ are left:
///   Abuelita - Loving Grandmother (3 ¤) fits, Bagheera - Cautious Explorer (4 ¤) doesn't. Counting
///   the Geese as -1 would leave 4 ¤ and offer Bagheera.
/// - Accepting and finishing at once banishes nothing and places no damage counter.
#[test]
fn leviathan_counts_a_negative_strength_as_0_and_may_choose_none() {
    let (mut g, s) = table(&[GEESE, CALLAGHAN, ABUELITA, BAGHEERA], 2, &["Startle"], 1);
    let &[geese, callaghan, abuelita, bagheera] = &s[..] else { unreachable!() };
    play(&mut g, card(&db(), "Startle"));
    drive(&mut g, &[Move::Choose(geese as u16)]);
    assert_eq!(g.test_strength(geese), -1, "Startle: 2 - 3");
    play_and_accept(&mut g);
    assert_eq!(offered(&g), offer(true, &[geese, callaghan, abuelita, bagheera]), "damage now {:?}", damage(&g, &s));
    g.apply(Move::Choose(geese as u16));
    assert_eq!(offered(&g), offer(true, &[callaghan, abuelita, bagheera]), "the Geese count 0 ¤: 10 ¤ left");
    g.apply(Move::Choose(callaghan as u16));
    assert_eq!(offered(&g), offer(true, &[abuelita]), "0 + 7 ¤ chosen: 3 ¤ left, no room for Bagheera (4 ¤)");
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    assert!(!g.test_in_play(geese) && !g.test_in_play(callaghan), "the chosen are banished");
    for x in [abuelita, bagheera] {
        assert!(g.test_in_play(x));
        assert_eq!(g.test_damage_of(x), 0, "no damage (1.9.2): slot {x}");
    }

    let (mut g, s) = table(&[CALLAGHAN, GEESE], 2, &[], 0);
    play_and_accept(&mut g);
    assert_eq!(offered(&g), offer(true, &s), "finishing with none chosen is offered; damage now {:?}", damage(&g, &s));
    g.apply(Move::Decline);
    drive(&mut g, &[]);
    for x in s {
        assert!(g.test_in_play(x), "none chosen, none banished: slot {x}");
        assert_eq!(g.test_damage_of(x), 0, "no damage (1.9.2): slot {x}");
    }
}

/// 5. Control (6.2.4): with only 1 card put into the player's discard this turn, the "if" is false
/// as IT'S A MACHINE! resolves, so it resolves with no effect: no "may", no choice, and the opposing
/// characters stay undamaged. Main already does this (lab_exec.rs `begin_lab_from` checks the
/// condition); the test guards it through the rewrite.
#[test]
fn leviathan_does_nothing_unless_2_cards_were_put_into_the_discard_this_turn() {
    let (mut g, s) = table(&[CALLAGHAN, GEESE], 1, &[], 0);
    play(&mut g, card(&db(), LEVIATHAN));
    assert!(g.is_settled(), "the \"if\" is false: nothing is offered, {:?}", g.legal().as_slice());
    for x in s {
        assert!(g.test_in_play(x));
        assert_eq!(g.test_damage_of(x), 0, "slot {x}");
    }
}

/// 6. The chosen characters leave play together (7.4.3; 6.7.2.3). Belle - Snowfield Strategist,
/// WINTER STOCKPILE: "Whenever one of your characters is banished, you may put that card from your
/// discard into your inkwell facedown and exerted." Belle (2 ¤, the lower slot) and Abigail & Amelia
/// - Gossiping Geese (2 ¤) are chosen: banished together, Belle sees both leave, so her player
/// accepts twice and puts both cards into their inkwell. Banished one at a time in slot order, Belle
/// would be gone before the Geese and put only herself there. (Checked on main: Grab Your Bow
/// banishing both together puts 2 cards into the inkwell; two separate banishes, Belle's first,
/// put 1 and leave the Geese in the discard.)
#[test]
fn leviathan_banishes_the_chosen_characters_together() {
    let (mut g, s) = table(&[BELLE, GEESE], 2, &[], 0);
    let &[belle, geese] = &s[..] else { unreachable!() };
    let ink_before = player(&g, 1)["ink"].as_u64().unwrap();
    play_and_accept(&mut g);
    assert_eq!(offered(&g), offer(true, &[belle, geese]), "damage now {:?}", damage(&g, &s));
    g.apply(Move::Choose(belle as u16));
    assert_eq!(offered(&g), offer(true, &[geese]), "2 ¤ chosen: 8 ¤ left");
    g.apply(Move::Choose(geese as u16));
    assert_eq!(offered(&g), offer(true, &[]), "no character left to choose");
    g.apply(Move::Decline);
    // WINTER STOCKPILE's "may"s are player 1's; the first legal move accepts each.
    drive(&mut g, &[]);
    assert!(!g.test_in_play(belle) && !g.test_in_play(geese), "both banished");
    assert_eq!(
        player(&g, 1)["ink"].as_u64().unwrap(),
        ink_before + 2,
        "WINTER STOCKPILE saw both leave play together (7.4.3): Belle and the Geese go into the inkwell"
    );
    assert!(discard_names(&g, 1).is_empty(), "both cards left the discard for the inkwell");
}
