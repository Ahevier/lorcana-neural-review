//! Unit a49_duo_shift_permissions (KNOWN-ISSUES A49): a permission to play characters from the
//! discard or from under an item offers the two-base Duo Shift and Combo Shift too. Rules
//! references are to references/rules-2026-10.txt; card texts are the current ones in
//! data/allCards.json (1.1.5).
//!
//! The permissions (card text supersedes 4.3.2's "Cards can normally be played only from a
//! player's hand", 1.2.1):
//! - The Horned King - Merciless Master, CAULDRON'S POWER: "While this character is exerted, you
//!   may play characters from your discard. If you do, they enter play exerted. (You pay all
//!   costs.)"
//! - Remember Me: "For the rest of this turn, you may play characters from your discard. If you do,
//!   they enter play exerted and you can't play characters with the same name as characters you
//!   played this way this turn."
//! - The Black Cauldron, RISE AND JOIN ME!: "This turn, you may play characters from under this
//!   item."
//!
//! None of them changes how the card is paid: its player announces how they play it, "whether for
//! its ink cost or an alternate cost" (4.3.2.2), and "Shifting a character (see 8.10) is an
//! alternate cost" (1.5.5.2); "(You pay all costs.)" is reminder text (1.1.7). Duo Shift and Combo
//! Shift "are Shift abilities and follow all rules for the Shift keyword" (8.10.8): Duo Shift puts
//! the card "on top of the two characters that each share one of the names of this character"
//! (8.10.8.3); Combo Shift "represents two separate Shift abilities on the same card: Shift and Duo
//! Shift" (8.10.8.4). A cost must be paid in full (1.5.3). "If an effect on a shifted character
//! causes it to enter play exerted, it becomes exerted as it enters play, even if the card it was
//! on top of is ready" (8.10.3). Onto bases at different positions the official Takara Tomy Q&A
//! (1.1.4; references/takara-tomy-shift-locations-2026-11-14.txt) lets the player choose either
//! base's position: unit duo_shift_bases' `Pending::DuoAt`, reached here as from the hand.
//!
//! Rust listed only casts and one-base Shifts under a permission (lab_reveal.rs
//! `plays_as_from_hand` kept `How::Cast` and `How::Shift`), so Mickey Mouse & Minnie Mouse -
//! Adventuring Duo (Duo Shift only) couldn't be shifted from the discard or from under an item at
//! all, and Sulley & Boo - Scare Buddies and Dash Parr & Violet Parr - Super Siblings went onto one
//! base only. The `How::Duo` move carries no entry state, so a permission's "they enter play
//! exerted" is now applied as the card is played (`play_from_zone`, `duo_onto`). Python
//! (play_rules.py `extra_play_actions` -> `variant_shift_actions`; test_shift_locations.py)
//! offered these.

use lorcana_engine::*;
use serde_json::Value;

/// A location with no text (move cost 1).
const LOCATION: &str = "Zootopia - Tundratown";

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move.
fn settle(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("did not settle");
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Player 0's summary board line of the permanent `name`
/// ("name|R/X|dry/new|dmgN|at:L|underN|sNwNlN").
fn line(g: &Game, name: &str) -> String {
    names(&player(g, 0)["board"])
        .into_iter()
        .find(|b| b.split('|').next() == Some(name))
        .unwrap_or_else(|| panic!("{name} in play: {:?}", player(g, 0)["board"]))
}

/// Field `k` of a board line: 1 ready/exerted, 2 dry/new, 4 position, 5 cards under it.
fn field(line: &str, k: usize) -> &str {
    line.split('|').nth(k).unwrap()
}

/// The moves that play `card` (any copy) from `zone` (1 the discard, 2 under an item).
fn plays_of(g: &Game, zone: u8, card: u16) -> Vec<Move> {
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .filter(|m| matches!(m, Move::PlayRule { zone: z, index, perm, .. } if *z == zone && g.play_rule_card(0, zone, *index, *perm) == Some(card)))
        .collect()
}

/// The activated abilities of the permanent in `slot` that can be used now.
fn activations(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo ("Duo Shift 0 ⬡ (You may pay 0 ⬡ to play this on
/// top of two of your characters, one named Mickey Mouse and one named Minnie Mouse.)") in the
/// discard, The Horned King - Merciless Master exerted (CAULDRON'S POWER), Mickey Mouse - True
/// Friend and Minnie Mouse - Spinning Skater in play, ready and dry, and no ink. The Duo Shift is
/// offered from the discard (1.2.1, 4.3.2.2, 1.5.5.2, 8.10.8, 8.10.8.3): its cost, 0, can be paid
/// (1.5.3), its ink cost (7) can't. Played, it is one character with both bases under it, dry
/// (8.10.4), and exerted though both bases were ready: CAULDRON'S POWER's "they enter play exerted"
/// (8.10.3). Rust offered nothing.
#[test]
fn a49_horned_king_offers_the_adventuring_duo_shift_from_the_discard() {
    let db = db();
    let king = card(&db, "The Horned King - Merciless Master");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, king, true, false).unwrap();
    let mickey = g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
    let minnie = g.test_spawn(0, card(&db, "Minnie Mouse - Spinning Skater"), false, false).unwrap();
    g.test_discard(0, duo);
    let offered = plays_of(&g, 1, duo);
    assert_eq!(
        offered,
        vec![Move::PlayRule { zone: 1, index: 0, how: How::Duo { a: mickey, b: minnie }, perm: k, cost: 255 }],
        "the Duo Shift onto both, through CAULDRON'S POWER, is the one way to play it"
    );
    g.apply(offered[0]);
    settle(&mut g);
    let l = line(&g, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    assert_eq!(names(&player(&g, 0)["board"]).len(), 2, "the Horned King and the stack: {:?}", player(&g, 0)["board"]);
    assert_eq!(field(&l, 5), "under2", "both bases are under it (8.10.8.3): {l}");
    assert_eq!(field(&l, 1), "X", "they enter play exerted, over two ready bases (8.10.3): {l}");
    assert_eq!(field(&l, 2), "dry", "onto two dry bases it is dry (8.10.4): {l}");
    assert!(g.test_exerted(k), "the Horned King stays exerted");
    assert!(names(&player(&g, 0)["discard"]).is_empty(), "it left the discard");
    assert_eq!(player(&g, 0)["ready_ink"], 0);
    g.audit().unwrap();
}

/// Sulley & Boo - Scare Buddies ("Combo Shift 4 ⬡ (You may pay 4 ⬡ to play this on top of one of
/// your characters named Sulley, one named Boo, or one of each.)") in the discard, The Horned King -
/// Merciless Master exerted, Sulley - Strategic Scarer at Zootopia - Tundratown and Boo - Human Child
/// at no location, both ready, and 4 ink: all three Shifts are offered (8.10.8.4), onto Sulley, onto
/// Boo and onto both, each entering exerted; its ink cost (6) isn't. Onto both, the 4 ⬡ are paid,
/// the player chooses its position (Q&A, 1.1.4: Tundratown or no location), and the character is
/// exerted though both bases were ready: "they enter play exerted" (8.10.3). Rust offered the
/// one-base Shifts only.
#[test]
fn a49_horned_king_offers_the_combo_shift_onto_both_entering_exerted() {
    let db = db();
    let king = card(&db, "The Horned King - Merciless Master");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let place = g.test_spawn(0, card(&db, LOCATION), false, false).unwrap();
    let k = g.test_spawn(0, king, true, false).unwrap();
    let sulley = g.test_spawn(0, card(&db, "Sulley - Strategic Scarer"), false, false).unwrap();
    let boo = g.test_spawn(0, card(&db, "Boo - Human Child"), false, false).unwrap();
    g.apply(Move::Relocate { character: sulley, location: place });
    settle(&mut g);
    assert_eq!(g.test_at(sulley), place, "setup: Sulley is at the location");
    assert_eq!(player(&g, 0)["ready_ink"], 4, "setup: the move cost 1");
    g.test_discard(0, combo);
    let offered = plays_of(&g, 1, combo);
    let play = |how: How| Move::PlayRule { zone: 1, index: 0, how, perm: k, cost: 255 };
    assert_eq!(
        offered,
        vec![
            play(How::Shift { onto: sulley, exerted: true }),
            play(How::Shift { onto: boo, exerted: true }),
            play(How::Duo { a: sulley, b: boo }),
        ],
        "onto Sulley, onto Boo, and onto both (8.10.8.4)"
    );
    g.apply(play(How::Duo { a: sulley, b: boo }));
    let positions: Vec<Move> = g.legal().as_slice().to_vec();
    assert_eq!(positions, vec![Move::Choose(255), Move::Choose(place as u16)], "no location or Sulley's (Q&A, 1.1.4)");
    g.apply(Move::Choose(255));
    settle(&mut g);
    let l = line(&g, "Sulley & Boo - Scare Buddies");
    assert_eq!(field(&l, 5), "under2", "both bases are under it (8.10.8.4): {l}");
    assert_eq!(field(&l, 4), "at:-", "at no location, as chosen: {l}");
    assert_eq!(field(&l, 1), "X", "they enter play exerted, over two ready bases (8.10.3): {l}");
    assert_eq!(player(&g, 0)["ready_ink"], 0, "the Combo Shift's 4 ⬡ are paid");
    assert!(names(&player(&g, 0)["discard"]).is_empty(), "it left the discard");
    assert!(g.test_exerted(k));
    g.audit().unwrap();
}

/// The Black Cauldron's RISE AND JOIN ME! with Dash Parr & Violet Parr - Super Siblings ("Combo
/// Shift 6 ⬡ (You may pay 6 ⬡ to play this on top of one of your characters named Dash Parr, one
/// named Violet Parr, or one of each.)") under it (THE CAULDRON CALLS put it there faceup), Dash
/// Parr - Super Speedy at Zootopia - Tundratown and Violet Parr - Force Field Practice at no
/// location, both ready, and 6 ink left: onto Dash, onto Violet and onto both are offered from under
/// the item (8.10.8.4); its ink cost (8) isn't. Onto both, the 6 ⬡ are paid, the player chooses
/// Tundratown (Q&A, 1.1.4), the item has nothing under it, and the character is ready: this
/// permission doesn't exert, and neither base was exerted (8.10.4.2). Rust offered the one-base
/// Shifts only.
#[test]
fn a49_black_cauldron_offers_the_super_siblings_onto_both_from_under_the_item() {
    let db = db();
    let cauldron = card(&db, "The Black Cauldron");
    let siblings = card(&db, "Dash Parr & Violet Parr - Super Siblings");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let place = g.test_spawn(0, card(&db, LOCATION), false, false).unwrap();
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    let dash = g.test_spawn(0, card(&db, "Dash Parr - Super Speedy"), false, false).unwrap();
    let violet = g.test_spawn(0, card(&db, "Violet Parr - Force Field Practice"), false, false).unwrap();
    g.apply(Move::Relocate { character: dash, location: place });
    settle(&mut g);
    assert_eq!(g.test_at(dash), place, "setup: Dash is at the location");
    g.test_discard(0, siblings);
    g.apply(activations(&g, c)[0]);
    settle(&mut g);
    assert_eq!(field(&line(&g, "The Black Cauldron"), 5), "under1", "setup: THE CAULDRON CALLS put it under the item");
    g.test_ready(c);
    g.apply(activations(&g, c)[1]);
    settle(&mut g);
    assert_eq!(player(&g, 0)["ready_ink"], 6, "setup: the move and both abilities cost 1 each");
    let offered = plays_of(&g, 2, siblings);
    let perm = match offered.first() {
        Some(Move::PlayRule { perm, .. }) => *perm,
        _ => panic!("nothing offered from under the item"),
    };
    assert_eq!(perm & 0xC0, 0x40, "RISE AND JOIN ME!'s permission of the turn");
    let play = |how: How| Move::PlayRule { zone: 2, index: 0, how, perm, cost: 255 };
    assert_eq!(
        offered,
        vec![
            play(How::Shift { onto: dash, exerted: false }),
            play(How::Shift { onto: violet, exerted: false }),
            play(How::Duo { a: dash, b: violet }),
        ],
        "onto Dash, onto Violet, and onto both (8.10.8.4)"
    );
    g.apply(play(How::Duo { a: dash, b: violet }));
    let positions: Vec<Move> = g.legal().as_slice().to_vec();
    assert_eq!(positions, vec![Move::Choose(255), Move::Choose(place as u16)], "no location or Dash's (Q&A, 1.1.4)");
    g.apply(Move::Choose(place as u16));
    settle(&mut g);
    let l = line(&g, "Dash Parr & Violet Parr - Super Siblings");
    assert_eq!(field(&l, 5), "under2", "both bases are under it (8.10.8.4): {l}");
    assert_eq!(field(&l, 4), format!("at:{LOCATION}"), "at Tundratown, as chosen: {l}");
    assert_eq!(field(&l, 1), "R", "this permission doesn't exert, and both bases were ready: {l}");
    assert_eq!(field(&line(&g, "The Black Cauldron"), 5), "under0", "it left the item's pile");
    assert_eq!(player(&g, 0)["ready_ink"], 0, "the Combo Shift's 6 ⬡ are paid");
    g.audit().unwrap();
}

/// Remember Me (a permission of the turn, not of a card in play) with Mickey Mouse & Minnie Mouse -
/// Adventuring Duo in the discard and Mickey Mouse - True Friend and Minnie Mouse - Spinning Skater
/// in play, ready, and no ink left after the song: the Duo Shift (0 ⬡) is offered from the discard
/// through it (8.10.8.3), and the character enters play exerted ("If you do, they enter play
/// exerted", 8.10.3) over two ready bases. Rust offered nothing.
#[test]
fn a49_remember_me_offers_the_duo_shift_entering_exerted() {
    let db = db();
    let remember = card(&db, "Remember Me");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[remember], &[]], 0);
    g.test_ink(0, 6);
    let mickey = g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
    let minnie = g.test_spawn(0, card(&db, "Minnie Mouse - Spinning Skater"), false, false).unwrap();
    g.test_discard(0, duo);
    assert!(plays_of(&g, 1, duo).is_empty(), "no permission yet");
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    assert_eq!(player(&g, 0)["ready_ink"], 0, "setup: Remember Me paid");
    let offered = plays_of(&g, 1, duo);
    assert!(
        matches!(offered[..], [Move::PlayRule { zone: 1, index: 0, how: How::Duo { a, b }, perm, cost: 255 }]
            if (a, b) == (mickey, minnie) && perm & 0xC0 == 0x40),
        "the Duo Shift through Remember Me's permission: {offered:?}"
    );
    g.apply(offered[0]);
    settle(&mut g);
    let l = line(&g, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    assert_eq!(field(&l, 5), "under2", "{l}");
    assert_eq!(field(&l, 1), "X", "they enter play exerted, over two ready bases (8.10.3): {l}");
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Remember Me".to_string()], "it left the discard");
    g.audit().unwrap();
}

/// Controls (pass before and after this unit), The Horned King - Merciless Master exerted:
/// - Only one base for each: with Sulley - Strategic Scarer and Mickey Mouse - True Friend in play
///   and 4 ink, Sulley & Boo - Scare Buddies is offered onto Sulley only (8.10.8.4: the Duo Shift
///   needs one of each name), and Mickey Mouse & Minnie Mouse - Adventuring Duo not at all (its Duo
///   Shift needs a Minnie Mouse too, 8.10.8.3; its ink cost, 7, can't be paid).
/// - A cost that can't be paid: with Sulley and Boo - Human Child in play and 3 ink, Sulley & Boo
///   isn't offered (1.5.3: Combo Shift 4, ink cost 6).
#[test]
fn a49_control_one_base_or_an_unpaid_cost_offers_no_two_base_shift() {
    let db = db();
    let king = card(&db, "The Horned King - Merciless Master");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 4);
    let k = g.test_spawn(0, king, true, false).unwrap();
    let sulley = g.test_spawn(0, card(&db, "Sulley - Strategic Scarer"), false, false).unwrap();
    g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
    g.test_discard(0, combo);
    g.test_discard(0, duo);
    assert_eq!(
        plays_of(&g, 1, combo),
        vec![Move::PlayRule { zone: 1, index: 0, how: How::Shift { onto: sulley, exerted: true }, perm: k, cost: 255 }],
        "onto Sulley only"
    );
    assert!(plays_of(&g, 1, duo).is_empty(), "no Minnie Mouse: no Duo Shift");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, king, true, false).unwrap();
    g.test_spawn(0, card(&db, "Sulley - Strategic Scarer"), false, false).unwrap();
    g.test_spawn(0, card(&db, "Boo - Human Child"), false, false).unwrap();
    g.test_discard(0, combo);
    assert!(plays_of(&g, 1, combo).is_empty(), "3 ink can't pay Combo Shift 4 (1.5.3): {:?}", plays_of(&g, 1, combo));
}

/// Remember Me's lock after a two-base Shift: "you can't play characters with the same name as
/// characters you played this way this turn." Mickey Mouse & Minnie Mouse - Adventuring Duo has
/// three names, "Mickey Mouse & Minnie Mouse", "Mickey Mouse" and "Minnie Mouse" (5.2.6.1, 5.2.6.2
/// Example A), and a name an effect looks for "must exactly match one of the names on the card"
/// (5.2.6.1). With Remember Me cast, 4 ink left and Mickey Mouse - True Friend and Minnie Mouse -
/// Spinning Skater in play, the Duo card, Mickey Mouse - True Friend, Minnie Mouse - Curious
/// Adventurer and Flounder - Voice of Reason can each be played from the discard. Then:
/// - the Duo card shifted onto both bases through Remember Me locks both names: the Mickey Mouse and
///   the Minnie Mouse no longer can be played, Flounder still can;
/// - the other way, a Mickey Mouse or a Minnie Mouse played through Remember Me first locks the Duo
///   card, and the card with the other name can still be played.
/// Pins existing behaviour with this unit's fix in place (the reviewer's probes).
#[test]
fn a49_remember_me_locks_both_names_of_the_adventuring_duo() {
    let db = db();
    let remember = card(&db, "Remember Me");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let start = || {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[remember], &[]], 0);
        g.test_ink(0, 10);
        g.test_spawn(0, mickey, false, false).unwrap();
        g.test_spawn(0, card(&db, "Minnie Mouse - Spinning Skater"), false, false).unwrap();
        for c in [duo, mickey, minnie, flounder] {
            g.test_discard(0, c);
        }
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        settle(&mut g);
        assert_eq!(player(&g, 0)["ready_ink"], 4, "setup: Remember Me paid");
        for c in [duo, mickey, minnie, flounder] {
            assert!(!plays_of(&g, 1, c).is_empty(), "setup: {} can be played through Remember Me", db.cards[c as usize].full_name);
        }
        g
    };
    let offered = |g: &Game, c: u16| !plays_of(g, 1, c).is_empty();

    let mut g = start();
    let shift = plays_of(&g, 1, duo)
        .into_iter()
        .find(|m| matches!(m, Move::PlayRule { how: How::Duo { .. }, .. }))
        .expect("the Duo Shift through Remember Me");
    g.apply(shift);
    settle(&mut g);
    assert_eq!(field(&line(&g, "Mickey Mouse & Minnie Mouse - Adventuring Duo"), 5), "under2");
    assert!(!offered(&g, mickey), "\"Mickey Mouse\" is locked (5.2.6.1)");
    assert!(!offered(&g, minnie), "\"Minnie Mouse\" is locked (5.2.6.1)");
    assert!(offered(&g, flounder), "a character with another name is not locked");
    g.audit().unwrap();

    for (first, other) in [(mickey, minnie), (minnie, mickey)] {
        let mut g = start();
        let name = db.cards[first as usize].full_name.clone();
        g.apply(plays_of(&g, 1, first)[0]);
        settle(&mut g);
        assert!(!offered(&g, duo), "after {name}, the Duo card has that name too and is locked (5.2.6.1, 5.2.6.2)");
        assert!(offered(&g, other), "after {name}, the card with the other name is not locked");
        g.audit().unwrap();
    }
}

/// CAULDRON'S POWER's "they enter play exerted" is about the characters played through it ("you may
/// play characters from your discard. If you do, they enter play exerted."), not about every
/// character played while The Horned King - Merciless Master is exerted. With him exerted, two
/// Mickey Mouse - True Friends and two Minnie Mouse - Spinning Skaters in play, ready, and a copy of
/// Mickey Mouse & Minnie Mouse - Adventuring Duo in the discard and one in hand: the one from the
/// discard, through his permission, enters exerted (8.10.3); the one from the hand, played as from
/// the hand with no permission (4.3.2) while his permission is still in effect, enters ready onto
/// two ready bases (8.10.4.2). The permission's exerted entry reaches `duo_onto` only through a play
/// from another zone (`play_from_zone`), and doesn't outlast that play. Pins existing behaviour with
/// this unit's fix in place (the reviewer's probe).
#[test]
fn a49_a_duo_shift_from_the_hand_enters_ready_with_the_horned_king_exerted() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Spinning Skater");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo], &[]], 0);
    let k = g.test_spawn(0, card(&db, "The Horned King - Merciless Master"), true, false).unwrap();
    let m1 = g.test_spawn(0, mickey, false, false).unwrap();
    let n1 = g.test_spawn(0, minnie, false, false).unwrap();
    let m2 = g.test_spawn(0, mickey, false, false).unwrap();
    let n2 = g.test_spawn(0, minnie, false, false).unwrap();
    g.test_discard(0, duo);
    let from_discard = Move::PlayRule { zone: 1, index: 0, how: How::Duo { a: m2, b: n2 }, perm: k, cost: 255 };
    assert!(plays_of(&g, 1, duo).contains(&from_discard), "{:?}", plays_of(&g, 1, duo));
    g.apply(from_discard);
    settle(&mut g);
    assert!(g.test_exerted(m2), "through CAULDRON'S POWER it enters exerted (8.10.3)");
    let from_hand = Move::Play { hand: 0, how: How::Duo { a: m1, b: n1 } };
    assert!(g.legal().as_slice().contains(&from_hand), "the Duo Shift from the hand: {:?}", g.legal().as_slice());
    g.apply(from_hand);
    settle(&mut g);
    assert!(g.test_exerted(k), "the Horned King is still exerted: his permission is still in effect");
    assert!(!g.test_exerted(m1), "from the hand it enters ready over two ready bases (4.3.2, 8.10.4.2)");
    assert!(g.test_exerted(m2), "the stack from the discard stays exerted");
    let stacks: Vec<String> = names(&player(&g, 0)["board"])
        .into_iter()
        .filter(|b| b.starts_with("Mickey Mouse & Minnie Mouse - Adventuring Duo|"))
        .collect();
    assert_eq!(stacks.len(), 2, "two stacks: {stacks:?}");
    assert!(stacks.iter().all(|l| field(l, 5) == "under2"), "{stacks:?}");
    assert!(names(&player(&g, 0)["hand"]).is_empty() && names(&player(&g, 0)["discard"]).is_empty());
    g.audit().unwrap();
}
