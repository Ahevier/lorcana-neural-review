//! Unit morph_shift_variants (issue A35): Morph - Little Imitator, ADVANCED MIMICRY: "You can shift
//! any character on top of this character. (This includes all Shift variants.)" The card's text
//! supersedes the Shift rules (1.2.1), and the six variants "are Shift abilities and follow all rules
//! for the Shift keyword" (8.10.8). The Attack of the Vine release notes (1.1.4;
//! references/attack-of-the-vine-set-notes.txt): "regardless of what Shift variant it is, Morph is a
//! legal choice for them to shift on top of"; Posey - Vampire Potato may shift onto him "even though
//! his name isn't the same and he isn't an item"; and for Duo Shift "Morph himself still only counts
//! as one character". Rust refused [Classification], Temporary [Classification] and Potato Shifts
//! onto him (game.rs `legal_shifts` tested only the classification or an item named Potato) and
//! never took him as a base of a Duo Shift or of Combo Shift's two-base option (`duo_match` read
//! printed names only). Rules references are to references/rules-2026-10.txt; card text is the
//! cards' current text (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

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

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

/// The Shifts (onto one base or two) offered now for the hand card `card` of the player to move.
fn shifts_of(g: &Game, card: u16) -> Vec<How> {
    let me = g.to_move();
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match *m {
            Move::Play { hand, how: how @ (How::Shift { .. } | How::Duo { .. }) } if g.hand_card(me, hand) == card => Some(how),
            _ => None,
        })
        .collect()
}

/// Play the hand card `card` the way `how` says.
fn play_how(g: &mut Game, card: u16, how: How) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: h } if *h == how && g.hand_card(me, *hand) == card))
        .unwrap_or_else(|| panic!("{how:?} is offered"));
    g.apply(m);
}

/// The Duo move onto two slots (the engine lists each pair once, lower slot first).
fn duo(x: u8, y: u8) -> How {
    How::Duo { a: x.min(y), b: x.max(y) }
}

/// Morph - Little Imitator takes the [Classification] Shift of The Madrigal Family - Every
/// Generation ("Madrigal Shift 3 ⬡") and of The Vine - Towering Stalk ("Floodborn Shift 7 ⬡"), the
/// Temporary [Classification] Shift of Sun Yee - Red Panda Spirit ("Temporary Red Panda Shift 2 ⬡")
/// and the Potato Shift of Posey - Vampire Potato ("Potato Shift 5 ⬡"), though he is no Madrigal,
/// Floodborn or Red Panda and no item named Potato (1.2.1, 8.10.8, 8.10.8.1, 8.10.8.5, 8.10.8.6;
/// the release notes' Morph and Posey questions, 1.1.4). Each is paid at its own Shift cost,
/// "instead of their ink cost" (8.10.1), and the shifted character is dry on the dry Morph (8.10.4).
/// Sun Yee keeps her delayed triggered ability onto Morph (8.10.8.5, 8.10.9): at the end of the
/// turn only she returns to the hand. On main none of these Shifts was offered.
#[test]
fn morph_takes_classification_temporary_and_potato_shifts() {
    let db = db();
    let morph = card(&db, "Morph - Little Imitator");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (name, cost) in [
        ("The Madrigal Family - Every Generation", 3u8),
        ("The Vine - Towering Stalk", 7),
        ("Sun Yee - Red Panda Spirit", 2),
        ("Posey - Vampire Potato", 5),
    ] {
        let c = card(&db, name);
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[c], &[]], 0);
        g.test_ink(0, 9);
        let m = g.test_spawn(0, morph, false, false).unwrap();
        let onto = How::Shift { onto: m, exerted: false };
        assert_eq!(shifts_of(&g, c), vec![onto], "{name}: one Shift, onto Morph");
        play_how(&mut g, c, onto);
        settle(&mut g);
        assert!(board_has(&g, 0, &format!("{name}|R|dry|dmg0|at:-|under1")), "{name}: {:?}", player(&g, 0)["board"]);
        assert_eq!(player(&g, 0)["ready_ink"], 9 - cost as u64, "{name}: its Shift cost, not its ink cost (8.10.1)");
        if name.starts_with("Sun Yee") {
            g.apply(Move::EndTurn);
            settle(&mut g);
            assert_eq!(g.test_card_at(m), Some(morph), "only Sun Yee went back to the hand; Morph stays");
            assert!(names(&player(&g, 0)["hand"]).iter().any(|h| h.as_str() == name), "{:?}", player(&g, 0)["hand"]);
        }

        // The variant's own cost: one ink short of it, no Shift.
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[c], &[]], 0);
        g.test_ink(0, cost - 1);
        g.test_spawn(0, morph, false, false).unwrap();
        assert!(shifts_of(&g, c).is_empty(), "{name}: {} ink can't pay Shift {cost}", cost - 1);

        // Only your own Morph: "on top of another character you have in play" (8.10.8.1).
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[c], &[]], 0);
        g.test_ink(0, 9);
        g.test_spawn(1, morph, false, false).unwrap();
        assert!(shifts_of(&g, c).is_empty(), "{name}: an opposing Morph is no base");
    }
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo: "Duo Shift 0 ⬡ (You may pay 0 ⬡ to play this on
/// top of two of your characters, one named Mickey Mouse and one named Minnie Mouse.)" (8.10.8.3).
/// Morph - Little Imitator is a legal choice for either name, as one of the two characters: the
/// release notes (1.1.4), "While you can shift onto Morph and another character with Duo Shift,
/// Morph himself still only counts as one character", and "Can I shift a character with Duo Shift
/// onto only one Morph? A: No." So Morph with a Minnie Mouse (Morph for Mickey Mouse) or with a
/// Mickey Mouse (Morph for Minnie Mouse) takes the Duo Shift; Morph alone, Morph with a character
/// of neither name, and an opposing Morph don't. On main `duo_match` read printed names only.
#[test]
fn morph_is_one_base_of_a_duo_shift() {
    let db = db();
    let morph = card(&db, "Morph - Little Imitator");
    let pair = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let neither = card(&db, "Li Shang - Seasoned Strategist");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let start = || {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pair], &[]], 0);
        g.test_ink(0, 9);
        g
    };

    // Morph and Minnie Mouse: one character with both under it, for Duo Shift 0.
    let mut g = start();
    let m = g.test_spawn(0, morph, false, false).unwrap();
    let n = g.test_spawn(0, minnie, false, false).unwrap();
    assert_eq!(shifts_of(&g, pair), vec![duo(m, n)], "Morph stands for Mickey Mouse");
    play_how(&mut g, pair, duo(m, n));
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["board"]).len(), 1, "{:?}", player(&g, 0)["board"]);
    assert!(
        board_has(&g, 0, "Mickey Mouse & Minnie Mouse - Adventuring Duo|R|dry|dmg0|at:-|under2"),
        "{:?}",
        player(&g, 0)["board"]
    );
    assert_eq!(player(&g, 0)["ready_ink"], 9, "Duo Shift 0");

    // A Mickey Mouse first, then Morph: Morph stands for Minnie Mouse.
    let mut g = start();
    let k = g.test_spawn(0, mickey, false, false).unwrap();
    let m = g.test_spawn(0, morph, false, false).unwrap();
    assert_eq!(shifts_of(&g, pair), vec![duo(k, m)], "Morph stands for Minnie Mouse");

    // Morph alone is one character; Li Shang is neither Mickey Mouse nor Minnie Mouse.
    let mut g = start();
    g.test_spawn(0, morph, false, false).unwrap();
    assert!(shifts_of(&g, pair).is_empty(), "one Morph is one character");
    g.test_spawn(0, neither, false, false).unwrap();
    assert!(shifts_of(&g, pair).is_empty(), "Li Shang - Seasoned Strategist has neither name");

    // "two of your characters": an opposing Morph is no base.
    let mut g = start();
    g.test_spawn(1, morph, false, false).unwrap();
    g.test_spawn(0, minnie, false, false).unwrap();
    assert!(shifts_of(&g, pair).is_empty(), "an opposing Morph is no base");
}

/// Sulley & Boo - Scare Buddies: "Combo Shift 4 ⬡ (You may pay 4 ⬡ to play this on top of one of
/// your characters named Sulley, one named Boo, or one of each.)" Combo Shift is "two separate Shift
/// abilities on the same card: Shift and Duo Shift" (8.10.8.4), so with Morph - Little Imitator and
/// Boo - Human Child it goes onto Morph, onto Boo, or onto both (Morph as the Sulley). Dash Parr &
/// Violet Parr - Super Siblings ("Combo Shift 6 ⬡") likewise goes onto Morph and Violet Parr -
/// Force Field Practice. On main only the Shifts onto one character were offered.
#[test]
fn morph_is_one_base_of_a_combo_shift() {
    let db = db();
    let morph = card(&db, "Morph - Little Imitator");
    let buddies = card(&db, "Sulley & Boo - Scare Buddies");
    let boo = card(&db, "Boo - Human Child");
    let siblings = card(&db, "Dash Parr & Violet Parr - Super Siblings");
    let violet = card(&db, "Violet Parr - Force Field Practice");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[buddies], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, morph, false, false).unwrap();
    let b = g.test_spawn(0, boo, false, false).unwrap();
    let got = shifts_of(&g, buddies);
    let want = [How::Shift { onto: m, exerted: false }, How::Shift { onto: b, exerted: false }, duo(m, b)];
    assert!(got.len() == want.len() && want.iter().all(|w| got.contains(w)), "{got:?}");
    play_how(&mut g, buddies, duo(m, b));
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["board"]).len(), 1, "{:?}", player(&g, 0)["board"]);
    assert!(board_has(&g, 0, "Sulley & Boo - Scare Buddies|R|dry|dmg0|at:-|under2"), "{:?}", player(&g, 0)["board"]);
    assert_eq!(player(&g, 0)["ready_ink"], 5, "Combo Shift 4");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[siblings], &[]], 0);
    g.test_ink(0, 9);
    let v = g.test_spawn(0, violet, false, false).unwrap();
    let m = g.test_spawn(0, morph, false, false).unwrap();
    assert!(shifts_of(&g, siblings).contains(&duo(v, m)), "{:?}", shifts_of(&g, siblings));
}

/// Two Morph - Little Imitators are two characters, each a legal choice for either name by his own
/// ADVANCED MIMICRY, and the release notes' limit (1.1.4) is that "Morph himself still only counts
/// as one character" for the two-character requirement of Duo Shift (8.10.8.3), which two Morphs
/// meet. So Mickey Mouse & Minnie Mouse - Adventuring Duo's Duo Shift and Sulley & Boo - Scare
/// Buddies' Combo Shift (8.10.8.4) go onto both, as in Python (shift_rules.py
/// `variant_shift_bases`). On main neither was offered.
#[test]
fn two_morphs_are_the_two_bases_of_a_duo_shift() {
    let db = db();
    let morph = card(&db, "Morph - Little Imitator");
    let pair = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let buddies = card(&db, "Sulley & Boo - Scare Buddies");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pair], &[]], 0);
    g.test_ink(0, 9);
    let m1 = g.test_spawn(0, morph, false, false).unwrap();
    let m2 = g.test_spawn(0, morph, false, false).unwrap();
    assert_eq!(shifts_of(&g, pair), vec![duo(m1, m2)], "each Morph is one of the two characters");
    play_how(&mut g, pair, duo(m1, m2));
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["board"]).len(), 1, "{:?}", player(&g, 0)["board"]);
    assert!(
        board_has(&g, 0, "Mickey Mouse & Minnie Mouse - Adventuring Duo|R|dry|dmg0|at:-|under2"),
        "{:?}",
        player(&g, 0)["board"]
    );

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[buddies], &[]], 0);
    g.test_ink(0, 9);
    let m1 = g.test_spawn(0, morph, false, false).unwrap();
    let m2 = g.test_spawn(0, morph, false, false).unwrap();
    let got = shifts_of(&g, buddies);
    let want = [How::Shift { onto: m1, exerted: false }, How::Shift { onto: m2, exerted: false }, duo(m1, m2)];
    assert!(got.len() == want.len() && want.iter().all(|w| got.contains(w)), "{got:?}");
}
