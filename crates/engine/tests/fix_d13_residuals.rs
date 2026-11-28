//! Unit d13_residuals (known issue D13): the residuals its recognise lists and the tests its
//! status lists as untested in both engines.
//!
//! Rules (references/rules-2026-10.txt; card texts are the current ones in data/allCards.json,
//! 1.1.5):
//! - 1.8.1.4, second clause: "A character or location banished as a result of taking damage from a
//!   character in a challenge since the last game state check or as a result of taking damage from
//!   a character's ability since the last game state check is considered banished by that
//!   character." 1.9.3: "A character or location takes damage whenever damage is placed on it, by
//!   any means." Whether that covers the counters an "enters play with N damage" effect puts on
//!   "as the card is played but before the card is put into play" (6.7.9; the card is no
//!   character yet, 5.3.1), or the damage paid as an activated ability's cost before the ability
//!   is activated (4.4.3.4, 4.4.4; 6.3.1 "[Cost] — [Effect]"), the text doesn't decide: an open
//!   question (the unit's review). Both engines keep main's behaviour there, no credit, and the
//!   tests below pin it.
//! - 4.6.1: "A character declared by a player to challenge is the challenging character." 4.6.2:
//!   only the two combatants are "in the challenge". 4.6.9: a combatant removed from the challenge
//!   ends it; Example B (Cheshire Cat - Not All There, "When this character is challenged and
//!   banished, banish the challenging character").
//! - 6.1.6: "another" refers to a card the ability doesn't originate from.
//! - 6.7.7: a characteristic of a card that has left play is its last known one. 7.1.6: a card
//!   that leaves play and comes back is a new card.
//! - 1.5.3: "A cost must be paid in full."
//!
//! The Python side is rules_tests/test_d13_residuals.py.

use std::sync::Arc;

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Settle the position, accepting every "you may" (the first move that isn't `Decline`).
fn settle_accepting(g: &mut Game) {
    for _ in 0..96 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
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

/// The slot `card` occupies in play, if any.
fn slot_of(g: &Game, card: u16) -> Option<u8> {
    (0..MAX_SLOTS as u8).find(|&s| g.test_card_at(s) == Some(card))
}

/// The first lab effect of `name` (its catalog index).
fn effect_ix(db: &CardDb, name: &str, k: usize) -> usize {
    let c = card(db, name);
    db.lab.cards[db.cards[c as usize].lab_ix as usize].effects as usize + k
}

/// A copy of the card database in which the triggered ability `k` of `name` triggers as Captain
/// Hook - Conniving Pirate's does: "Whenever this character challenges another character" (its
/// `listen`, copied whole). The ability's own text (its operations, "may", limit) is unchanged.
/// No Core combatant's ability damages the other combatant, or itself, during its own player's
/// challenge, so these synthetic triggers are how such a banish is reached.
fn on_challenges(db: &CardDb, name: &str, k: usize) -> CardDb {
    let mut copy = db.clone();
    let hook = effect_ix(&copy, "Captain Hook - Conniving Pirate", 0);
    let target = effect_ix(&copy, name, k);
    copy.lab.effects[target].listen = copy.lab.effects[hook].listen;
    copy
}

// ---- (1, Python) "the challenging character" is the challenger, not the banisher ----

/// Kuzco - Temperamental Emperor, NO TOUCHY!: "When this character is challenged and banished, you
/// may banish the challenging character." Robin Hood - Champion of Sherwood challenges Kuzco; while
/// Merida - Gifted Archer's FIERCE PROTECTION waits ("While this character is exerted, whenever an
/// opposing character challenges, you may deal 1 damage to the challenging character"), Kuzco is
/// banished by a cause no character is credited with (the test helper). He was banished in the
/// challenge as the challenged character (4.6.9 Example B), and "the challenging character" is
/// Robin (4.6.1), whoever banished Kuzco: NO TOUCHY! banishes Robin. Rust already did this
/// (`challenge_other`); Python looked the challenger up through the banisher (`by_uid`), None
/// here, and banished nobody. This pins the two engines together.
#[test]
fn d13_no_touchy_banishes_the_challenging_character_whatever_banished_kuzco() {
    let db = db();
    let robin = card(&db, "Robin Hood - Champion of Sherwood");
    let kuzco = card(&db, "Kuzco - Temperamental Emperor");
    let merida = card(&db, "Merida - Gifted Archer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, robin, false, false).unwrap();
    let k = g.test_spawn(1, kuzco, true, false).unwrap();
    let m = g.test_spawn(1, merida, true, false).unwrap();
    g.apply(Move::Challenge { attacker: r, defender: k });
    assert!(!g.is_settled() && g.to_move() == 1, "FIERCE PROTECTION's \"may\" waits");
    g.test_banish(k);
    settle_accepting(&mut g);
    assert!(!g.test_in_play(k));
    assert!(g.test_in_play(m));
    assert!(!g.test_in_play(r), "NO TOUCHY! banished the challenging character (4.6.1, 4.6.9 Example B)");
}

/// Goofy - Emerald Champion, EVEN THE SCORE: "Whenever one of your other Emerald characters is
/// challenged and banished, banish the challenging character." Robin Hood - Champion of Sherwood
/// challenges Merida - Gifted Archer (Emerald); while her FIERCE PROTECTION waits, she is banished
/// by a cause no character is credited with. EVEN THE SCORE banishes Robin, the challenging
/// character, as for Kuzco above.
#[test]
fn d13_even_the_score_banishes_the_challenging_character_whatever_banished_merida() {
    let db = db();
    let robin = card(&db, "Robin Hood - Champion of Sherwood");
    let goofy = card(&db, "Goofy - Emerald Champion");
    let merida = card(&db, "Merida - Gifted Archer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, robin, false, false).unwrap();
    let go = g.test_spawn(1, goofy, false, false).unwrap();
    let m = g.test_spawn(1, merida, true, false).unwrap();
    g.apply(Move::Challenge { attacker: r, defender: m });
    assert!(!g.is_settled() && g.to_move() == 1, "FIERCE PROTECTION's \"may\" waits");
    g.test_banish(m);
    settle_accepting(&mut g);
    assert!(g.test_in_play(go));
    assert!(!g.test_in_play(r), "EVEN THE SCORE banished the challenging character");
}

/// The Core path to the same banish: Boo - Energetic Child (Rush), KID-TASTROPHE!: "Whenever this
/// character challenges another character with 3 ¤ or less, banish that character. (No damage is
/// dealt in that challenge.)" Boo challenges Kuzco - Temperamental Emperor (2 ¤): KID-TASTROPHE!
/// banishes him in the challenge, and no character is credited with that banish (B23: only damage
/// makes a banisher, 1.8.1.4). NO TOUCHY! ("When this character is challenged and banished, you may
/// banish the challenging character") banishes Boo, the challenging character (4.6.1). Rust did
/// this already; Python main banished nobody (it looked the challenger up through the banisher,
/// None here), so the engines disagreed on this Core sequence. This pins Rust.
#[test]
fn d13_kid_tastrophe_then_no_touchy_banishes_boo() {
    let db = db();
    let boo = card(&db, "Boo - Energetic Child");
    let kuzco = card(&db, "Kuzco - Temperamental Emperor");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, boo, false, false).unwrap();
    let k = g.test_spawn(1, kuzco, true, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: k });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(k), "KID-TASTROPHE! banished Kuzco in the challenge");
    assert!(!g.test_in_play(b), "NO TOUCHY! banished Boo, the challenging character (4.6.1)");
}

/// The same Core path for Goofy - Emerald Champion's EVEN THE SCORE ("Whenever one of your other
/// Emerald characters is challenged and banished, banish the challenging character."): Boo -
/// Energetic Child challenges Mickey Mouse - Steamboat Pilot (Emerald, 3 ¤, no text) beside Goofy;
/// KID-TASTROPHE! banishes Mickey with no credit, and EVEN THE SCORE banishes Boo. Python main
/// banished nobody here either. This pins Rust.
#[test]
fn d13_kid_tastrophe_then_even_the_score_banishes_boo() {
    let db = db();
    let boo = card(&db, "Boo - Energetic Child");
    let goofy = card(&db, "Goofy - Emerald Champion");
    let mickey = card(&db, "Mickey Mouse - Steamboat Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, boo, false, false).unwrap();
    let go = g.test_spawn(1, goofy, false, false).unwrap();
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: m });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(m), "KID-TASTROPHE! banished Mickey in the challenge");
    assert!(g.test_in_play(go));
    assert!(!g.test_in_play(b), "EVEN THE SCORE banished Boo, the challenging character");
}

// ---- (1) no credit for damage from an "enters play with damage" static (main's behaviour) ----

/// Let's Get Dangerous: "Each player shuffles their deck and then reveals the top card. Each player
/// who reveals a character card may play that character for free. ..." Player 0 plays it with
/// `top0` on top of their deck and plays that character; player 1 (whose deck is Simba - Scrappy
/// Cub) is then asked about theirs (6.7.6: the active player's part first). Returns the game at
/// player 1's decision and the slot of player 0's character.
fn lets_get_dangerous(db: &Arc<CardDb>, top0: u16, board1: &[u16]) -> (Game, u8) {
    let lgd = card(db, "Let's Get Dangerous");
    let deck0 = deck_of(top0);
    let deck1 = deck_of(card(db, "Simba - Scrappy Cub"));
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[lgd], &[]], 0);
    g.test_ink(0, 4);
    for &c in board1 {
        g.test_spawn(1, c, false, false).unwrap();
    }
    play(&mut g, lgd);
    for _ in 0..16 {
        if g.is_settled() || g.to_move() == 1 {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    assert!(!g.is_settled() && g.to_move() == 1, "player 1's part of Let's Get Dangerous waits");
    let s = slot_of(&g, top0).expect("player 0 played the revealed character");
    (g, s)
}

/// Current behaviour, pinned pending the open question (is entering with damage "taking damage",
/// 1.9.3, 6.7.9?): main's behaviour, no credit. Lady Tremaine - Scornful Snob, HARSH CRITIQUE:
/// "Opposing characters with Singer enter play with 1 damage." Héctor Rivera - Street Musician
/// (Singer 2, 1 ⛉) enters play for player 0 with that damage; no character is credited with it
/// (1.8.1.4), and the game state check after the action banishes him. No reader could see a credit:
/// Héctor is in no challenge (4.6.2).
#[test]
fn d13_current_behaviour_harsh_critique_entry_damage_credits_nobody() {
    let db = db();
    let hector = card(&db, "Héctor Rivera - Street Musician");
    let tremaine = card(&db, "Lady Tremaine - Scornful Snob");
    let (mut g, h) = lets_get_dangerous(&db, hector, &[tremaine]);
    let t = slot_of(&g, tremaine).unwrap();
    assert!(g.test_in_play(t));
    assert_eq!(g.test_damage_of(h), 1, "HARSH CRITIQUE");
    assert_eq!(g.test_hurt_by(h), None, "no credit (main's behaviour; open question)");
    settle_accepting(&mut g);
    assert_eq!(slot_of(&g, hector), None, "the game state check after the action banished him");
}

/// Current behaviour, pinned pending the same open question: main's behaviour, no credit. Mulan -
/// Injured Soldier, BATTLE WOUND: "This character enters play with 2 damage." No character is
/// credited with it; "another" (6.1.6) would keep any "banishes another character" ability from
/// reading her own credit anyway.
#[test]
fn d13_current_behaviour_battle_wound_credits_nobody() {
    let db = db();
    let mulan = card(&db, "Mulan - Injured Soldier");
    let (g, s) = lets_get_dangerous(&db, mulan, &[]);
    assert_eq!(g.test_damage_of(s), 2, "BATTLE WOUND");
    assert_eq!(g.test_hurt_by(s), None, "no credit (main's behaviour; open question)");
}

// ---- (1) no credit for a cost's damage (main's behaviour) ----

/// Current behaviour, pinned pending the open question (is damage paid as an activated ability's
/// cost "from a character's ability", 1.8.1.4? It is paid before the ability is activated, 4.4.3.4,
/// 4.4.4; the ability is "[Cost] — [Effect]", 6.3.1): main's behaviour, no credit. Shere Khan -
/// Fierce and Furious' WILD RAGE ("1 ⬡, Deal 1 damage to this character — Ready this character.
/// ...") is the Core cost of this kind, and its effect asks nothing, so the check that ends the
/// activation comes at once. In a copy of the database Elsa - Snow Queen's FREEZE ("⟳ — Exert
/// chosen opposing character.") also costs "Deal 1 damage to this character" (WILD RAGE's cost
/// record): while its choice waits, she has taken the damage and nobody is credited with it.
#[test]
fn d13_current_behaviour_a_damage_cost_credits_nobody() {
    let base = db();
    let mut copy = (*base).clone();
    let khan = effect_ix(&copy, "Shere Khan - Fierce and Furious", 0);
    assert_eq!(copy.lab.effects[khan].cost_extra, 4, "WILD RAGE costs damage to this character");
    let freeze = effect_ix(&copy, "Elsa - Snow Queen", 0);
    assert_eq!(copy.lab.effects[freeze].cost_extra, 0);
    copy.lab.effects[freeze].cost_extra = 4;
    copy.lab.effects[freeze].cost_amt = 1;
    let db = Arc::new(copy);
    let elsa = card(&db, "Elsa - Snow Queen");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let e = g.test_spawn(0, elsa, false, false).unwrap();
    g.test_spawn(1, flounder, false, false).unwrap();
    g.test_spawn(1, flounder, false, false).unwrap();
    let act = *g
        .legal()
        .as_slice()
        .iter()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == e))
        .expect("FREEZE can be used");
    g.apply(act);
    assert!(!g.is_settled(), "FREEZE's choice waits");
    assert_eq!(g.test_damage_of(e), 1, "the cost's damage");
    assert_eq!(g.test_hurt_by(e), None, "no credit (main's behaviour; open question)");
    settle_accepting(&mut g);
    assert!(g.test_in_play(e));
}

// ---- (1, Rust) the native legacy damage path ----

/// Scar - Heartless Hunter (not a Core card, so run by the native compiler: Instr
/// DamageYoursThenOther, the legacy `damage()` path), TEETH AND AMBITIONS: "When you play this
/// character, deal 2 damage to chosen character of yours to deal 2 damage to another chosen
/// character." While the second choice waits, the character of his player that took the first 2
/// damage is credited to Scar (1.8.1.4), as the lab's damage is. Nobody was.
#[test]
fn d13_native_damage_credits_the_character_whose_ability_deals_it() {
    let db = db();
    let scar = card(&db, "Scar - Heartless Hunter");
    assert!(db.cards[scar as usize].implemented && db.cards[scar as usize].lab_ix == u16::MAX, "Scar runs natively");
    let robin = card(&db, "Robin Hood - Champion of Sherwood");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scar], &[]], 0);
    g.test_ink(0, 9);
    let r = g.test_spawn(0, robin, false, false).unwrap();
    g.test_spawn(1, robin, false, false).unwrap();
    play(&mut g, scar);
    let s = slot_of(&g, scar).unwrap();
    for _ in 0..8 {
        if g.test_damage_of(r) > 0 || g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let pick = if moves.contains(&Move::Choose(r as u16)) { Move::Choose(r as u16) } else { moves[0] };
        g.apply(pick);
    }
    assert_eq!(g.test_damage_of(r), 2, "the first 2 damage went to Robin Hood");
    assert!(!g.is_settled(), "the second choice waits");
    assert_eq!(g.test_hurt_by(r), Some(s), "Scar's ability put the damage on him (1.8.1.4)");
}

// ---- Untested in both engines (D13 status): the moved-damage credit, "another", ERODING WINDS ----

/// Moved damage is damage taken (1.9.2.4: moving puts the counters on the other card; 1.9.3), so a
/// character's ability that moves damage onto a card is credited with its banish (1.8.1.4). Magica
/// De Spell - Spiteful Sorceress's MYSTICAL MANIPULATION ("... you may move 1 damage counter from
/// chosen character to chosen opposing character") made to trigger as she challenges (synthetic
/// trigger, `on_challenges`): she challenges Simba - Scrappy Cub (1 ⛉) and moves 1 counter from her
/// player's Flounder - Voice of Reason to Simba. He is banished at the game state check after the
/// ability resolves, in the challenge, by her: The Sword of Hercules' HAND-TO-HAND ("During your
/// turn, whenever one of your characters banishes another character in a challenge, gain 1 lore.")
/// gains 1 lore. The challenge ends with Simba out of it (4.6.9), so she takes no damage.
#[test]
fn d13_moved_damage_credits_the_mover_with_a_banish_in_the_challenge() {
    let db = Arc::new(on_challenges(&db(), "Magica De Spell - Spiteful Sorceress", 0));
    let magica = card(&db, "Magica De Spell - Spiteful Sorceress");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let simba = card(&db, "Simba - Scrappy Cub");
    let sword = card(&db, "The Sword of Hercules");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let mg = g.test_spawn(0, magica, false, false).unwrap();
    let f = g.test_spawn(0, flounder, false, false).unwrap();
    g.test_damage(f, 1);
    g.test_spawn(0, sword, false, false).unwrap();
    let s = g.test_spawn(1, simba, true, false).unwrap();
    g.apply(Move::Challenge { attacker: mg, defender: s });
    // The "may" (a yes/no: its moves include `Decline`) is accepted; then the counter's origin,
    // Flounder, and its destination, Simba.
    let (mut origin, mut destination) = (false, false);
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let pick = if moves.contains(&Move::Decline) {
            moves.iter().copied().find(|m| *m != Move::Decline).unwrap()
        } else if !origin && moves.contains(&Move::Choose(f as u16)) {
            origin = true;
            Move::Choose(f as u16)
        } else if origin && !destination && moves.contains(&Move::Choose(s as u16)) {
            destination = true;
            Move::Choose(s as u16)
        } else {
            moves[0]
        };
        g.apply(pick);
    }
    assert!(g.is_settled() && origin && destination, "the counter's origin and destination were chosen");
    assert!(!g.test_in_play(s), "the moved counter banished Simba");
    assert_eq!(g.test_damage_of(f), 0, "it came from Flounder");
    assert_eq!(g.test_damage_of(mg), 0, "the challenge ended before the Challenge Damage step (4.6.9)");
    assert_eq!(g.lore(0), 1, "Magica banished Simba in a challenge (1.8.1.4, 1.9.3, 4.6.2): HAND-TO-HAND");
}

/// "Another" (6.1.6; its Mulan - Imperial Soldier example: "Mulan must banish a character other
/// than herself"). Lady Tremaine - Scornful Snob's DELICATE SENSIBILITIES ("... you may deal 1
/// damage to this character. If you do, draw a card.") made to trigger as she challenges
/// (`on_challenges`): with 2 damage (3 ⛉) she deals herself the third and is banished at the game
/// state check after it, in the challenge, by her own ability (1.8.1.4). She banished no other
/// character: The Sword of Hercules' HAND-TO-HAND gains nothing.
#[test]
fn d13_a_combatant_banished_by_its_own_ability_banishes_no_other_character() {
    let db = Arc::new(on_challenges(&db(), "Lady Tremaine - Scornful Snob", 0));
    let tremaine = card(&db, "Lady Tremaine - Scornful Snob");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let sword = card(&db, "The Sword of Hercules");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let t = g.test_spawn(0, tremaine, false, false).unwrap();
    g.test_damage(t, 2);
    g.test_spawn(0, sword, false, false).unwrap();
    let f = g.test_spawn(1, flounder, true, false).unwrap();
    let hand = g.hand_len(0);
    g.apply(Move::Challenge { attacker: t, defender: f });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(t), "she dealt herself the third damage");
    assert_eq!(g.hand_len(0), hand + 1, "\"If you do, draw a card\"");
    assert!(g.test_in_play(f));
    assert_eq!(g.lore(0), 0, "she banished no other character (6.1.6): no HAND-TO-HAND");
}

/// Player 0 has `cards` in play, `lore` lore and a deck of Hen Wen's Visions. Player 0 ends their
/// turn, player 1 ends theirs, and player 0's next turn starts (the Ready step, then the Set step's
/// location lore, 3.2.2.2). Returns wherever the engine stops.
fn next_turn(db: &Arc<CardDb>, cards: &[u16], lore: i16) -> Game {
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    for c in cards {
        g.test_spawn(0, *c, false, false).unwrap();
    }
    g.test_lore(0, lore);
    g.apply(Move::EndTurn);
    settle_accepting(&mut g);
    assert_eq!((g.active(), g.lore(0)), (1, lore));
    g.apply(Move::EndTurn);
    g
}

/// Remote Inklands - Desert Ruins (1 ◊), ERODING WINDS: "At the start of your turn, put the top card
/// of your deck into your discard." A mandatory ability (no "may") waiting in the bag when the Set
/// step's location lore takes player 0 from 19 to 20 (3.2.2.2): no game state check follows the
/// lore (1.8.1), so ERODING WINDS resolves first (3.2.2.3), and the check after it (6.7.5, 7.7.4.3)
/// finds 20 lore (1.8.1.1). The milled card is in the discard; the game ended in the Set step, so
/// there was no draw (3.2.3). With 17 lore the same card is milled and the turn goes on to the
/// Draw step.
#[test]
fn d13_eroding_winds_resolves_before_a_set_step_lore_win() {
    let db = db();
    let ruins = card(&db, "Remote Inklands - Desert Ruins");
    let mut reference = next_turn(&db, &[ruins], 17);
    settle_accepting(&mut reference);
    assert_eq!(reference.outcome(), Outcome::Ongoing);
    assert_eq!(reference.lore(0), 18);
    assert_eq!(reference.test_discard_len(0), 1, "ERODING WINDS milled a card");
    assert_eq!(reference.hand_len(0), 1, "the Draw step");
    let g = next_turn(&db, &[ruins], 19);
    assert_eq!(g.lore(0), 20, "the Set step's location lore (3.2.2.2)");
    assert_eq!(g.outcome(), Outcome::Win(0), "the check after ERODING WINDS resolved (6.7.5, 7.7.4.3)");
    assert_eq!(g.test_discard_len(0), 1, "ERODING WINDS resolved before the win (3.2.2.3)");
    assert_eq!(g.hand_len(0), 0, "no Draw step (3.2.3)");
}

// ---- (9, Rust) a location entering the moved-to place is another card ----

/// Touch the Sky: "Move a character of yours to a location for free. Then, draw cards equal to that
/// location's ◊." In a copy of the database two instructions go between the move and the draw:
/// Battering Ram's "Banish chosen location" and Get to Safety!'s "Play a location with cost 3 or
/// less from your discard for free". Agrabah - Marketplace (2 ◊) is moved to and banished, and
/// Zootopia - Tundratown (1 ◊) is played from the discard into the place Agrabah left. Tundratown
/// is another card (7.1.6), not "that location": the draw counts Agrabah's last known 2 ◊ (6.7.7).
/// Rust's `moved_loc` had no seq, so it read the new location in that place and drew 1.
#[test]
fn d13_9_a_location_entering_the_moved_to_place_is_not_that_location() {
    let mut copy = (*db()).clone();
    let sky = card(&copy, "Touch the Sky");
    let sky_eff = effect_ix(&copy, "Touch the Sky", 0);
    let ram_banish = copy.lab.effects[effect_ix(&copy, "Battering Ram", 1)];
    let safety = copy.lab.effects[effect_ix(&copy, "Get to Safety!", 0)];
    assert_eq!(ram_banish.nops, 1);
    let e = copy.lab.effects[sky_eff];
    assert_eq!(e.nops, 2, "Touch the Sky: the move, then the draw");
    let start = copy.lab.ops.len() as u16;
    let (mv, banish, replay, draw) = (
        copy.lab.ops[e.ops as usize],
        copy.lab.ops[ram_banish.ops as usize],
        copy.lab.ops[safety.ops as usize],
        copy.lab.ops[e.ops as usize + 1],
    );
    copy.lab.ops.extend([mv, banish, replay, draw]);
    copy.lab.effects[sky_eff].ops = start;
    copy.lab.effects[sky_eff].nops = 4;
    let db = Arc::new(copy);

    let agrabah = card(&db, "Agrabah - Marketplace");
    let tundratown = card(&db, "Zootopia - Tundratown");
    let manny = card(&db, "Headless Manhorse - Manny");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sky], &[]], 0);
    g.test_ink(0, 2);
    g.test_discard(0, tundratown);
    let m = g.test_spawn(0, manny, false, false).unwrap();
    let a = g.test_spawn(0, agrabah, false, false).unwrap();
    let hand = g.hand_len(0);
    play(&mut g, sky);
    for _ in 0..24 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        // The character and the location of the move, the location to banish, then Tundratown
        // (not Agrabah) from the discard: the move whose card is Tundratown is found by trying.
        let pick = [Move::Choose(m as u16), Move::Choose(a as u16)].into_iter().find(|x| moves.contains(x));
        let pick = pick.unwrap_or_else(|| {
            moves
                .iter()
                .copied()
                .find(|x| {
                    let mut probe = g.clone();
                    probe.apply(*x);
                    (0..MAX_SLOTS as u8).any(|s| probe.test_card_at(s) == Some(tundratown))
                })
                .unwrap_or(moves[0])
        });
        g.apply(pick);
    }
    assert!(g.is_settled());
    assert_eq!(slot_of(&g, agrabah), None, "Agrabah was banished before the draw");
    assert_eq!(slot_of(&g, tundratown), Some(a), "Tundratown entered the place Agrabah left");
    assert_eq!(g.hand_len(0), hand - 1 + 2, "Agrabah - Marketplace's last known 2 ◊, not Tundratown's 1");
}

// ---- (5, Rust) cost atoms Rust would underpay stop the loading ----

/// A one-card lab catalog (the shape of data/executable.min.json) with one activated ability.
fn lab_catalog(cost: Value) -> String {
    serde_json::json!({"cards": [{
        "label": "Test Card - Synthetic", "type": "Character", "keywords": {},
        "effects": [{"trigger": "activate", "operations": [{"op": "draw", "amount": 1}], "optional": false, "cost": cost, "alternative": null}],
        "statics": [], "printed_names": ["Test Card"]
    }]})
    .to_string()
}

fn parse_lab(text: &str) -> LabCatalog {
    LabCatalog::parse(text, &mut Interner::new(), &mut Interner::new())
}

/// 1.5.3. "Banish 2 of your other characters — ..." (count 2): Rust pays a banish atom with one
/// chosen card, so it would be paid with one. Python `extra_cost_choices` pays 2. Synthetic: every
/// Core banish atom has count 1.
#[test]
#[should_panic(expected = "D13: a banish extra-cost atom with count")]
fn d13_5_a_banish_cost_of_two_cards_is_refused() {
    parse_lab(&lab_catalog(serde_json::json!({"extra": [{"kind": "banish", "count": 2, "other": true, "filter": {"type": "Character"}}]})));
}

/// 1.5.3. "Choose and discard 2 cards — ..." (count 2): paid with one card. Synthetic.
#[test]
#[should_panic(expected = "D13: a discard extra-cost atom with count")]
fn d13_5_a_discard_cost_of_two_cards_is_refused() {
    parse_lab(&lab_catalog(serde_json::json!({"extra": [{"kind": "discard", "count": 2, "filter": {}}]})));
}

/// 1.5.3. "Choose and discard an action card — ...": Rust's discard cost lets any hand card pay.
/// Synthetic: every Core discard atom has an empty filter.
#[test]
#[should_panic(expected = "D13: a discard extra-cost atom with a filter")]
fn d13_5_a_filtered_discard_cost_is_refused() {
    parse_lab(&lab_catalog(serde_json::json!({"extra": [{"kind": "discard", "filter": {"type": "Action"}}]})));
}

/// Control: the cost atoms Core has still load: The Claw's "Banish chosen character of yours"
/// (count 1), Jasmine - Fearless Princess's discard (no filter), Merlin's Wand's "Reveal 2 cards with
/// the same name" (a reveal, count 2), Shere Khan - Fierce and Furious' damage; and the whole Core
/// catalog loads (`db()`).
#[test]
fn d13_5_core_cost_atoms_still_load() {
    for cost in [
        serde_json::json!({"exert": true, "ink": 2, "extra": [{"kind": "banish", "count": 1, "other": false, "filter": {"type": "Character"}}]}),
        serde_json::json!({"extra": [{"kind": "discard", "filter": {}}]}),
        serde_json::json!({"exert": true, "extra": [{"kind": "reveal_name_pair", "count": 2}]}),
        serde_json::json!({"ink": 1, "extra": [{"kind": "damage", "self": true, "amount": 1}]}),
    ] {
        assert_eq!(parse_lab(&lab_catalog(cost)).effects.len(), 1);
    }
    assert!(!db().lab.effects.is_empty());
}
