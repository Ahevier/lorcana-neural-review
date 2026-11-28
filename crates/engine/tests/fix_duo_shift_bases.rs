//! Unit duo_shift_bases (KNOWN-ISSUES A34, and D02 parts (2) and (3)): a two-base Duo Shift or
//! Combo Shift. Rules references are to references/rules-2026-10.txt; card texts are the current
//! ones in data/allCards.json (1.1.5).
//!
//! Duo Shift: "put this card on top of the two characters that each share one of the names of this
//! character" (8.10.8.3); Combo Shift's two-base option is that same operation (8.10.8.4). Neither
//! rule says where the shifted character is. The official Takara Tomy card Q&A (updated
//! 2026-09-02; references/takara-tomy-shift-locations-2026-11-14.txt, applied in
//! references/RULES_OPEN_QUESTIONS.md section 6; an official ruling, 1.1.4) does: Sulley & Boo -
//! Scare Buddies shifted onto a Sulley at a location and a Boo at none enters at that location or
//! at no location, its controller's choice; onto bases at two different locations it enters at
//! either one; and "this is not treated as a character moving to another location". Table: L1 and
//! none: L1 or none; L1 and L2: either; both at L1: L1; neither: none. 8.10.8.4 makes the same hold
//! for Mickey Mouse & Minnie Mouse - Adventuring Duo and Dash Parr & Violet Parr - Super Siblings.
//!
//! The shifted character "does keep any effects that apply to that character when the shifted
//! character enters play" (8.10.5), for a two-base shift both characters' effects, and keeps both
//! bases' damage (8.10.6). A floating triggered ability (6.2.7.1) tied to "they" is about the
//! character the effect applied to, which is now the shifted character.
//!
//! Rust (game.rs `legal_shifts`, `do_play_inner` How::Duo, `duo_onto`) offered one move per pair of
//! bases (`How::Duo { a, b }`, a < b) and kept slot a's position, with no choice; `absorb_stack`
//! empties slot b, and `absorb_effects` carried no floating ability bound to slot b (they died with
//! the slot's card, `float_live`) and no `sing_bonus_turn`. What doesn't pass is the base's text
//! (8.10.5: the shifted character "doesn't gain the text of the character it's put on top of"):
//! a loaded position's restriction that comes from a base's own text stays behind.
//!
//! Now the `How::Duo` move is unchanged and the position is its own decision once the stack is made
//! (`Pending::DuoAt`, only when the two positions differ): `Choose(l)` for the location in slot
//! `l`, `Choose(255)` for no location, no location first, then the locations by slot; then the
//! character enters play there, its entry and "played" observers after the choice. Until the
//! answer the stack is at no location (it hasn't entered play), so nothing that runs before the
//! answer sees it at a base's position it may not take: a play instruction settles keywords then
//! (8.1.2), and a location's "while here" keyword used to end a timed one carried from the second
//! base for good, even when the stack then entered at the other position.

use lorcana_engine::*;
use serde_json::Value;
use std::collections::BTreeSet;

/// A location with a "moved" trigger and no limit: NEW ARRIVAL "Whenever you move a character
/// here, put the top card of your deck under this location facedown." (move cost 1). Its pile
/// counts the "moved" events of characters moving there.
const L1: &str = "Graveyard of Christmas Future - Lonely Resting Place";
/// A location with no text (move cost 1).
const L2: &str = "Zootopia - Tundratown";
/// The summary's position of a character at no location.
const NOWHERE: &str = "-";

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("yes" to every "may").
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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Take the scripted moves when they are offered and the first legal move otherwise.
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

fn activate(g: &mut Game, slot: u8) {
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
        .expect("the ability can be activated");
    g.apply(m);
}

fn legal(g: &Game, m: Move) -> bool {
    g.legal().as_slice().contains(&m)
}

fn hand_len(g: &Game, p: usize) -> usize {
    names(&player(g, p)["hand"]).len()
}

fn hand_index(g: &Game, card: u16) -> u8 {
    let me = g.to_move();
    (0..hand_len(g, me as usize) as u8).find(|h| g.hand_card(me, *h) == card).expect("card in hand")
}

/// Player 0's summary board line of the permanent `name`
/// ("name|R/X|dry/new|dmgN|at:L|underN|sNwNlN"), if it is in play.
fn line(g: &Game, name: &str) -> Option<String> {
    names(&player(g, 0)["board"]).into_iter().find(|b| b.split('|').next() == Some(name))
}

fn field(line: &str, k: usize) -> String {
    line.split('|').nth(k).unwrap().to_string()
}

/// Where the permanent of `line` is: its location's name, or "-" at none.
fn at_of(line: &str) -> String {
    field(line, 4).trim_start_matches("at:").to_string()
}

/// How many cards are under player 0's permanent `name` (0 when it isn't in play).
fn pile(g: &Game, name: &str) -> String {
    line(g, name).map(|l| field(&l, 5)).unwrap_or_else(|| "under0".into())
}

/// Every settled game reachable from `g` by answering its pending decisions in every legal way.
/// A settled game is its own only leaf.
fn leaves(g: &Game, depth: usize) -> Vec<Game> {
    if g.is_settled() {
        return vec![g.clone()];
    }
    assert!(depth < 16, "the decisions did not settle");
    let mut out = Vec::new();
    for m in g.legal().as_slice().iter().copied() {
        let mut h = g.clone();
        h.apply(m);
        out.extend(leaves(&h, depth + 1));
    }
    out
}

/// The two-base shift (`How::Duo`) of `card` from the hand onto the characters in `x` and `y`.
fn duo_move(g: &Game, card: u16, x: u8, y: u8) -> Move {
    let me = g.to_move();
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| {
            matches!(m, Move::Play { hand, how: How::Duo { a, b } }
                if g.hand_card(me, *hand) == card && ((*a, *b) == (x, y) || (*a, *b) == (y, x)))
        })
        .expect("the two-base shift is offered")
}

/// The Q&A's table: the positions the shifted character may enter at, from its bases' positions.
fn table(at: [Option<&str>; 2]) -> BTreeSet<String> {
    let set = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<BTreeSet<String>>();
    match at {
        [None, None] => set(&[NOWHERE]),
        [Some(x), None] | [None, Some(x)] => set(&[x, NOWHERE]),
        [Some(x), Some(y)] => set(&[x, y]),
    }
}

/// The original-position pairs of the Q&A's table, each with the located base in either slot.
const PAIRS: [[Option<&str>; 2]; 6] = [
    [Some(L1), None],
    [None, Some(L1)],
    [Some(L1), Some(L2)],
    [Some(L2), Some(L1)],
    [Some(L1), Some(L1)],
    [None, None],
];

/// Ink left after the play: a move cost paid for the position would show here.
const SPARE: u8 = 2;

/// Player 0 with locations L1 and L2, `first` and then `second` in play (so `first` is in the
/// lower slot: `How::Duo`'s `a`), each with 1 damage and moved to its position in `at`, and
/// `cost` + 2 ready ink. Returns the game and the two bases' slots.
fn set_up(db: &std::sync::Arc<CardDb>, hand: &[u16], cost: u8, first: u16, second: u16, at: [Option<&str>; 2]) -> (Game, u8, u8) {
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
    let moves = at.iter().filter(|a| a.is_some()).count() as u8;
    g.test_ink(0, cost + SPARE + moves);
    let l1 = g.test_spawn(0, card(db, L1), false, false).unwrap();
    let l2 = g.test_spawn(0, card(db, L2), false, false).unwrap();
    let b1 = g.test_spawn(0, first, false, false).unwrap();
    let b2 = g.test_spawn(0, second, false, false).unwrap();
    assert!(b1 < b2, "setup: the first base is in the lower slot");
    for (b, place) in [(b1, at[0]), (b2, at[1])] {
        g.test_damage(b, 1);
        if let Some(name) = place {
            let l = if name == L1 { l1 } else { l2 };
            let before = pile(&g, L1);
            g.apply(Move::Relocate { character: b, location: l });
            settle(&mut g);
            assert_eq!(g.test_at(b), l, "setup: the base moved to {name}");
            if name == L1 {
                assert_ne!(pile(&g, L1), before, "setup: moving a character to {L1} puts a card under it (NEW ARRIVAL)");
            }
        }
    }
    assert_eq!(player(&g, 0)["ready_ink"], cost + SPARE, "setup: the moves were paid");
    (g, b1, b2)
}

/// Check every settled outcome (`leaves`) in which `duo_name` is in play on both bases against
/// the Q&A's table for `at`. Returns what is wrong, if anything.
fn check_positions(label: &str, before: &Game, outcomes: &[Game], duo_name: &str, at: [Option<&str>; 2]) -> Vec<String> {
    let mut errs = Vec::new();
    let pile_before = pile(before, L1);
    let mut seen = Vec::new();
    for leaf in outcomes {
        let Some(l) = line(leaf, duo_name) else { continue };
        if field(&l, 5) != "under2" {
            continue; // a one-base shift (Combo Shift's other option, or an instruction's)
        }
        seen.push(at_of(&l));
        // 8.10.6: both bases' damage (1 each).
        if field(&l, 3) != "dmg2" {
            errs.push(format!("{label}: the stack doesn't keep both bases' damage (8.10.6): {l}"));
        }
        // Q&A: "not treated as a character moving to another location": no "moved" event (L1's
        // NEW ARRIVAL would put a card under it) and no move cost.
        if pile(leaf, L1) != pile_before {
            errs.push(format!("{label}: entering at {L1} was a \"moved\" event (NEW ARRIVAL fired): {l}"));
        }
        if player(leaf, 0)["ready_ink"] != SPARE {
            errs.push(format!("{label}: a move cost was paid for the position: ready ink {} (want {SPARE})", player(leaf, 0)["ready_ink"]));
        }
    }
    let want = table(at);
    let got: BTreeSet<String> = seen.iter().cloned().collect();
    if got != want {
        errs.push(format!("{label}: the shifted character can enter at {got:?}; the Q&A's table gives {want:?}"));
    } else if seen.len() != want.len() {
        errs.push(format!(
            "{label}: {} outcomes for {} positions (one option per position, independent of stack order): {seen:?}",
            seen.len(),
            want.len()
        ));
    }
    errs
}

/// Every pair of original positions of the table, with the located base in either slot and the
/// two names in either slot: a two-base shift of `duo` (paying `cost`) from the hand.
fn hand_cases(duo_name: &str, cost: u8, x_name: &str, y_name: &str) -> Vec<String> {
    let db = db();
    let duo = card(&db, duo_name);
    let (x, y) = (card(&db, x_name), card(&db, y_name));
    let mut errs = Vec::new();
    for (first, second) in [(x, y), (y, x)] {
        for at in PAIRS {
            let label = format!(
                "{} (lower slot) at {:?}, {} (higher slot) at {:?}",
                db.cards[first as usize].full_name, at[0], db.cards[second as usize].full_name, at[1]
            );
            let (g, b1, b2) = set_up(&db, &[duo], cost, first, second, at);
            let mut h = g.clone();
            h.apply(duo_move(&g, duo, b1, b2));
            errs.extend(check_positions(&label, &g, &leaves(&h, 0), duo_name, at));
        }
    }
    errs
}

/// Sulley & Boo - Scare Buddies: "Combo Shift 4 ⬡ (You may pay 4 ⬡ to play this on top of one of
/// your characters named Sulley, one named Boo, or one of each.)" Onto Sulley - Strategic Scarer
/// and Boo - Human Child: the official Q&A (1.1.4) lets the controller choose the position from the
/// table, whichever slot each base is in; it is no move (no "moved" event, no move cost); the stack
/// keeps both bases' damage (8.10.6). Rust kept the lower slot's position, with no choice.
#[test]
fn a34_sulley_and_boo_combo_shift_enters_at_either_bases_position() {
    let errs = hand_cases("Sulley & Boo - Scare Buddies", 4, "Sulley - Strategic Scarer", "Boo - Human Child");
    assert!(errs.is_empty(), "{} problems:\n{}", errs.len(), errs.join("\n"));
}

/// Mickey Mouse & Minnie Mouse - Adventuring Duo: "Duo Shift 0 ⬡ (You may pay 0 ⬡ to play this on
/// top of two of your characters, one named Mickey Mouse and one named Minnie Mouse.)" The Q&A's
/// two-base operation is Duo Shift's (8.10.8.3, 8.10.8.4): the same table onto Mickey Mouse - True
/// Friend and Minnie Mouse - Spinning Skater.
#[test]
fn a34_adventuring_duo_shift_enters_at_either_bases_position() {
    let errs =
        hand_cases("Mickey Mouse & Minnie Mouse - Adventuring Duo", 0, "Mickey Mouse - True Friend", "Minnie Mouse - Spinning Skater");
    assert!(errs.is_empty(), "{} problems:\n{}", errs.len(), errs.join("\n"));
}

/// Dash Parr & Violet Parr - Super Siblings: "Combo Shift 6 ⬡ (You may pay 6 ⬡ to play this on top
/// of one of your characters named Dash Parr, one named Violet Parr, or one of each.)" The same
/// table onto Dash Parr - Super Speedy and Violet Parr - Force Field Practice (8.10.8.4).
#[test]
fn a34_dash_and_violet_combo_shift_enters_at_either_bases_position() {
    let errs = hand_cases("Dash Parr & Violet Parr - Super Siblings", 6, "Dash Parr - Super Speedy", "Violet Parr - Force Field Practice");
    assert!(errs.is_empty(), "{} problems:\n{}", errs.len(), errs.join("\n"));
}

/// Metamorphosis: "Shift a character from your discard for free." The Q&A's ruling holds for
/// "paid, free and instructed Shift" alike (RULES_OPEN_QUESTIONS.md section 6): the play
/// instruction's two-base shift of Sulley & Boo - Scare Buddies (lab_reveal.rs `pr_execute`) offers
/// the same positions. Only Metamorphosis' 3 ⬡ is paid (6.1.7).
#[test]
fn a34_metamorphosis_two_base_shift_enters_at_either_bases_position() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let duo_name = "Sulley & Boo - Scare Buddies";
    let duo = card(&db, duo_name);
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let mut errs = Vec::new();
    for at in PAIRS {
        let label = format!("Metamorphosis: Sulley (lower slot) at {:?}, Boo (higher slot) at {:?}", at[0], at[1]);
        let (mut g, _, _) = set_up(&db, &[meta], 3, sulley, boo, at);
        g.test_discard(0, duo);
        let before = g.clone();
        play(&mut g, meta);
        errs.extend(check_positions(&label, &before, &leaves(&g, 0), duo_name, at));
    }
    assert!(errs.is_empty(), "{} problems:\n{}", errs.len(), errs.join("\n"));
}

/// Medallion Weights, DISCIPLINE AND STRENGTH: "⟳, 2 ⬡ — Chosen character gets +2 ¤ this turn.
/// Whenever they challenge another character this turn, you may draw a card." The floating triggered
/// ability (6.2.7.1) is tied to "they", the chosen base; after the two-base Combo Shift of Sulley &
/// Boo - Scare Buddies the shifted character keeps "any effects that apply to that character"
/// (8.10.5), so its challenge offers "you may draw a card" whichever base was chosen. On the base in
/// the higher slot (the slot the shift empties) the float stayed with the emptied slot and died.
/// The +2 ¤ was already kept (a check that passes before and after the fix); both bases are at no
/// location, so there is no position to choose.
#[test]
fn d02_medallion_weights_float_on_either_base_passes_to_the_shifted_character() {
    let db = db();
    let weights = card(&db, "Medallion Weights");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut errs = Vec::new();
    for chosen_second in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[combo], &[]], 0);
        g.test_ink(0, 2 + 4);
        let mw = g.test_spawn(0, weights, false, false).unwrap();
        let s = g.test_spawn(0, sulley, false, false).unwrap();
        let b = g.test_spawn(0, boo, false, false).unwrap();
        let foe = g.test_spawn(1, boo, true, false).unwrap();
        let t = if chosen_second { b } else { s };
        let label = if chosen_second { "Boo (higher slot) chosen" } else { "Sulley (lower slot) chosen" };
        activate(&mut g, mw);
        drive(&mut g, &[Move::Choose(t as u16)]);
        g.apply(duo_move(&g, combo, s, b));
        settle(&mut g);
        let d = slot_of(&g, combo);
        assert_eq!(pile(&g, "Sulley & Boo - Scare Buddies"), "under2", "{label}: setup: shifted onto both");
        assert_eq!(g.test_strength(d), 6 + 2, "{label}: the +2 ¤ is kept (8.10.5)");
        let hand = hand_len(&g, 0);
        g.apply(Move::Challenge { attacker: d, defender: foe });
        settle(&mut g);
        assert!(!g.test_in_play(foe), "{label}: setup: the challenge banished the defender");
        if hand_len(&g, 0) != hand + 1 {
            errs.push(format!("{label}: the shifted character challenged and no card was drawn (6.2.7.1, 8.10.5)"));
        }
    }
    assert!(errs.is_empty(), "{}", errs.join("\n"));
}

/// Next Stop, Olympus: "Ready chosen character. They can't quest for the rest of this turn. The
/// next time they challenge another character this turn, gain 1 lore." Chosen: one base of Sulley &
/// Boo - Scare Buddies' two-base Combo Shift. The shifted character keeps the effects (8.10.5): it
/// can't quest (kept on main too), and its challenge gains 1 lore (the floating ability, 6.2.7.1).
/// On the base in the higher slot the float died with the emptied slot.
#[test]
fn d02_next_stop_olympus_float_on_either_base_passes_to_the_shifted_character() {
    let db = db();
    let next_stop = card(&db, "Next Stop, Olympus");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut errs = Vec::new();
    for chosen_second in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[next_stop, combo], &[]], 0);
        g.test_ink(0, 2 + 4);
        let s = g.test_spawn(0, sulley, !chosen_second, false).unwrap();
        let b = g.test_spawn(0, boo, chosen_second, false).unwrap();
        let foe = g.test_spawn(1, boo, true, false).unwrap();
        let t = if chosen_second { b } else { s };
        let label = if chosen_second { "Boo (higher slot) chosen" } else { "Sulley (lower slot) chosen" };
        play(&mut g, next_stop);
        drive(&mut g, &[Move::Choose(t as u16)]);
        assert!(!g.test_exerted(t), "{label}: setup: the chosen base was readied");
        g.apply(duo_move(&g, combo, s, b));
        settle(&mut g);
        let d = slot_of(&g, combo);
        assert_eq!(pile(&g, "Sulley & Boo - Scare Buddies"), "under2", "{label}: setup: shifted onto both");
        assert!(!legal(&g, Move::Quest(d)), "{label}: \"They can't quest for the rest of this turn\" is kept (8.10.5)");
        let lore = g.lore(0);
        g.apply(Move::Challenge { attacker: d, defender: foe });
        settle(&mut g);
        assert!(!g.test_in_play(foe), "{label}: setup: the challenge banished the defender");
        if g.lore(0) != lore + 1 {
            errs.push(format!("{label}: the shifted character challenged and gained {} lore, not 1 (6.2.7.1, 8.10.5)", g.lore(0) - lore));
        }
    }
    assert!(errs.is_empty(), "{}", errs.join("\n"));
}

/// Ancestral Guitar, FROM THE HEART: "⟳, 1 ⬡ — Chosen character gains Singer and counts as having
/// +2 cost to sing songs this turn." Chosen: one base of Sulley & Boo - Scare Buddies' two-base
/// Combo Shift. The shifted character (cost 6) keeps the effect (8.10.5), so it counts as cost 8
/// to sing and can sing People Gonna Come Here ("A character with cost 7 or more can ⟳ to sing this
/// song for free.", 8.11.3), which it can't without the +2. On the base in the higher slot the
/// bonus (`sing_bonus_turn`) stayed on the emptied slot, lost.
#[test]
fn d02_ancestral_guitar_sing_bonus_on_either_base_passes_to_the_shifted_character() {
    let db = db();
    let guitar = card(&db, "Ancestral Guitar");
    let song = card(&db, "People Gonna Come Here");
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut errs = Vec::new();

    // Control: with no bonus the shifted character (cost 6) can't sing the cost-7 song.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[combo, song], &[]], 0);
    g.test_ink(0, 4);
    let s = g.test_spawn(0, sulley, false, false).unwrap();
    let b = g.test_spawn(0, boo, false, false).unwrap();
    g.apply(duo_move(&g, combo, s, b));
    settle(&mut g);
    let d = slot_of(&g, combo);
    let sing = Move::Play { hand: hand_index(&g, song), how: How::Sing { a: d, b: 255, c: 255 } };
    assert!(!legal(&g, sing), "control: cost 6 doesn't sing a cost-7 song");

    for chosen_second in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[combo, song], &[]], 0);
        g.test_ink(0, 1 + 4);
        let gt = g.test_spawn(0, guitar, false, false).unwrap();
        let s = g.test_spawn(0, sulley, false, false).unwrap();
        let b = g.test_spawn(0, boo, false, false).unwrap();
        let t = if chosen_second { b } else { s };
        let label = if chosen_second { "Boo (higher slot) chosen" } else { "Sulley (lower slot) chosen" };
        activate(&mut g, gt);
        drive(&mut g, &[Move::Choose(t as u16)]);
        g.apply(duo_move(&g, combo, s, b));
        settle(&mut g);
        let d = slot_of(&g, combo);
        assert_eq!(pile(&g, "Sulley & Boo - Scare Buddies"), "under2", "{label}: setup: shifted onto both");
        let sing = Move::Play { hand: hand_index(&g, song), how: How::Sing { a: d, b: 255, c: 255 } };
        if !legal(&g, sing) {
            errs.push(format!("{label}: the shifted character can't sing People Gonna Come Here: the +2 to sing was lost (8.10.5, 8.11.3)"));
        }
    }
    assert!(errs.is_empty(), "{}", errs.join("\n"));
}

/// The position as a decision (A34). After Sulley & Boo - Scare Buddies' two-base Combo Shift onto
/// bases at different positions its player chooses where it enters, with one `Choose` per position
/// the Q&A's table allows (1.1.4): `Choose(l)` for the location in slot `l`, `Choose(255)` for no
/// location, the same moves whichever slot each base is in (no location first, then the locations
/// by slot). A position must be chosen: there is no `Decline`, and a `Decline` or a position neither
/// base had is no answer. Each answer puts the stack at that position, and the game goes on. Bases
/// at the same position ask nothing: the card is put on top of both (8.10.8.3). Rust asked nothing.
#[test]
fn a34_the_position_is_one_choose_per_position_and_must_be_answered() {
    let db = db();
    let duo_name = "Sulley & Boo - Scare Buddies";
    let duo = card(&db, duo_name);
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let mut errs = Vec::new();
    for (first, second) in [(sulley, boo), (boo, sulley)] {
        for at in PAIRS {
            let label = format!(
                "{} (lower slot) at {:?}, {} (higher slot) at {:?}",
                db.cards[first as usize].full_name, at[0], db.cards[second as usize].full_name, at[1]
            );
            let (g, b1, b2) = set_up(&db, &[duo], 4, first, second, at);
            let (l1, l2) = (slot_of(&g, card(&db, L1)) as u16, slot_of(&g, card(&db, L2)) as u16);
            let code = |p: Option<&str>| match p {
                None => 255u16,
                Some(n) if n == L1 => l1,
                Some(_) => l2,
            };
            let name = |c: u16| if c == 255 { NOWHERE } else if c == l1 { L1 } else { L2 };
            let mut h = g.clone();
            h.apply(duo_move(&g, duo, b1, b2));
            if at[0] == at[1] {
                if !h.is_settled() {
                    errs.push(format!("{label}: a decision follows the play ({:?}), but both bases are at {:?}", h.legal().as_slice(), at[0]));
                }
                continue;
            }
            let mut want = vec![code(at[0]), code(at[1])];
            want.sort_by_key(|&c| (c != 255, c));
            let want: Vec<Move> = want.into_iter().map(Move::Choose).collect();
            if h.is_settled() || h.to_move() != 0 || h.legal().as_slice() != want.as_slice() {
                errs.push(format!(
                    "{label}: after the play, player {} to move with {:?} (settled: {}); the Q&A's positions are {want:?}, player 0's choice",
                    h.to_move(),
                    h.legal().as_slice(),
                    h.is_settled()
                ));
                continue;
            }
            let other = [255u16, l1, l2].into_iter().find(|c| !want.contains(&Move::Choose(*c))).unwrap();
            for bad in [Move::Decline, Move::Choose(other)] {
                let mut x = h.clone();
                x.apply(bad);
                if x.is_settled() || x.legal().as_slice() != want.as_slice() {
                    errs.push(format!("{label}: {bad:?} was taken as an answer ({:?} left)", x.legal().as_slice()));
                }
            }
            for m in &want {
                let Move::Choose(c) = *m else { unreachable!() };
                let mut x = h.clone();
                x.apply(*m);
                let got = line(&x, duo_name).map(|l| at_of(&l));
                if !x.is_settled() || got.as_deref() != Some(name(c)) {
                    errs.push(format!("{label}: {m:?} left the stack at {got:?} (settled: {}); want {}", x.is_settled(), name(c)));
                }
            }
        }
    }
    assert!(errs.is_empty(), "{} problems:\n{}", errs.len(), errs.join("\n"));
}

/// Babyhead - Leader of Sid's Toys, TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a
/// card, chosen character gets +2 ¤ this turn." Mickey Mouse & Minnie Mouse - Adventuring Duo ("Duo
/// Shift 0 ⬡") onto Mickey Mouse - True Friend at L1 and Minnie Mouse - Spinning Skater at none is a
/// card played paying 0 ⬡ (1.5.5, 8.10.8.3) at either position its player chooses (the Q&A, 1.1.4):
/// its "played" event comes after the choice and is still a play that paid 0, so TIGHTEN THE BOLTS
/// triggers, and its chosen character (the stack) gets +2 ¤, for both positions.
#[test]
fn a34_after_the_position_the_play_still_paid_0_babyhead() {
    let db = db();
    let duo_name = "Mickey Mouse & Minnie Mouse - Adventuring Duo";
    let duo = card(&db, duo_name);
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let (mickey, minnie) = (card(&db, "Mickey Mouse - True Friend"), card(&db, "Minnie Mouse - Spinning Skater"));
    let at = [Some(L1), None];
    let mut errs = Vec::new();
    let mut seen = BTreeSet::new();
    for k in 0..2 {
        let (mut g, b1, b2) = set_up(&db, &[duo], 0, mickey, minnie, at);
        g.test_spawn(0, babyhead, false, false).unwrap();
        g.apply(duo_move(&g, duo, b1, b2));
        // The position comes first, before the play's "played" event: no location, or L1.
        let moves = vec![Move::Choose(255), Move::Choose(slot_of(&g, card(&db, L1)) as u16)];
        if g.is_settled() || g.legal().as_slice() != moves.as_slice() {
            errs.push(format!("no position is asked after the play: {:?} (settled: {}); want {moves:?}", g.legal().as_slice(), g.is_settled()));
            break;
        }
        g.apply(moves[k]);
        let d = slot_of(&g, duo);
        let place = line(&g, duo_name).map(|l| at_of(&l)).unwrap_or_default();
        // TIGHTEN THE BOLTS: its chosen character is the stack.
        let offered = !g.is_settled() && g.legal().as_slice().contains(&Move::Choose(d as u16));
        if !offered {
            errs.push(format!("at {place}: TIGHTEN THE BOLTS didn't trigger for a play that paid 0 ⬡ ({:?})", g.legal().as_slice()));
            continue;
        }
        drive(&mut g, &[Move::Choose(d as u16)]);
        if g.test_strength(d) != 5 + 2 {
            errs.push(format!("at {place}: the stack has {} ¤, not 5 + 2", g.test_strength(d)));
        }
        seen.insert(place);
    }
    if errs.is_empty() && seen != table(at) {
        errs.push(format!("TIGHTEN THE BOLTS resolved at {seen:?}; the Q&A's positions are {:?}", table(at)));
    }
    assert!(errs.is_empty(), "{}", errs.join("\n"));
}

/// Rule 1.13.1.2: with an ink drop the player chooses how much of Sulley & Boo - Scare Buddies'
/// Combo Shift 4 ⬡ it pays (`Pending::Drops`); the position is still chosen (the Q&A, 1.1.4). Onto
/// Sulley - Strategic Scarer at L1 and Boo - Human Child at none, every split reaches every position
/// of the table, and each pays 4 ⬡ in all.
#[test]
fn a34_an_ink_drop_split_and_the_position_are_both_chosen() {
    let db = db();
    let duo_name = "Sulley & Boo - Scare Buddies";
    let duo = card(&db, duo_name);
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let at = [Some(L1), None];
    let (mut g, b1, b2) = set_up(&db, &[duo], 4, sulley, boo, at);
    g.test_drops(0, 1);
    let mut h = g.clone();
    h.apply(duo_move(&g, duo, b1, b2));
    let mut seen = BTreeSet::new();
    for leaf in leaves(&h, 0) {
        let Some(l) = line(&leaf, duo_name) else { continue };
        let p = player(&leaf, 0);
        let (ready, drops) = (p["ready_ink"].as_u64().unwrap(), p["drops"].as_u64().unwrap());
        assert_eq!(ready + drops, SPARE as u64 + 1, "4 ⬡ paid in all at {}: {ready} ready ink and {drops} drops left", at_of(&l));
        seen.insert((drops, at_of(&l)));
    }
    let want: BTreeSet<(u64, String)> = [0u64, 1].into_iter().flat_map(|d| table(at).into_iter().map(move |p| (d, p))).collect();
    assert_eq!(seen, want, "(drops left, position) reached");
}

/// Boo - In Disguise, YOU'RE SAFE NOW: "While you have an exerted character named Sulley in play,
/// this character can't be challenged." A loaded position (`Game::from_visible`) gives Boo that
/// restriction as the referee reports it (`SeenPermanent::restricted`, "from its card text and from
/// effects on it": planner/GUEST_PROTOCOL.md), beside an exerted Sulley - Strategic Scarer. Sulley &
/// Boo - Scare Buddies' two-base Combo Shift onto both: the shifted character "doesn't gain the text
/// of the character it's put on top of" (8.10.5), so the opponent can challenge it (it entered
/// exerted, 8.10.2). Boo is the second base (the higher slot, which the shift empties), where its
/// restriction stays behind, as on main; carried to the stack (`Perm::ref_lock`), it would make the
/// stack unchallengeable for the rest of the game. A guard, so it passes on main. (The first base's
/// slot keeps its loaded restrictions through any Shift: a separate loader issue, not this one.)
#[test]
fn d02_a_loaded_restriction_from_the_second_bases_text_stays_behind() {
    let db = db();
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - In Disguise"));
    let foe_card = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck = vec![combo, sulley, boo, foe_card];
    deck.extend(std::iter::repeat(filler).take(36));
    let character = |card, uid, ready, strength, restricted| SeenPermanent {
        uid,
        card,
        ready,
        dry: true,
        damage: 0,
        strength,
        willpower: 3,
        lore: 1,
        location: None,
        under: Vec::new(),
        facedown: 0,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted,
    };
    let seat = |hand: Vec<u16>, board| SeenPlayer {
        lore: 0,
        ink: 4,
        ready_ink: 4,
        ink_drops: 0,
        inked_this_turn: 0,
        hand_size: hand.len() as u8,
        hand,
        hand_hidden: false,
        deck_size: 20,
        discard: Vec::new(),
        board,
        public_top: None,
    };
    let mine = seat(vec![combo], vec![character(sulley, 4, false, 4, 0), character(boo, 5, false, 1, RESTRICT_BE_CHALLENGED)]);
    let theirs = seat(Vec::new(), vec![character(foe_card, 6, true, 3, 0)]);
    let (mut g, map) = Game::from_visible(db.clone(), 0, 0, 0, 12, [deck.clone(), deck.clone()], [mine, theirs], 3).unwrap();
    let (s, b, foe) = (map[&4], map[&5], map[&6]);
    assert!(s < b, "setup: Sulley is in the lower slot");
    let mut look = g.clone();
    look.test_main(1);
    assert!(legal(&look, Move::Challenge { attacker: foe, defender: s }), "setup: the opponent can challenge the exerted Sulley");
    assert!(!legal(&look, Move::Challenge { attacker: foe, defender: b }), "setup: the opponent can't challenge Boo - In Disguise");
    g.apply(duo_move(&g, combo, s, b));
    settle(&mut g);
    let d = slot_of(&g, combo);
    assert_eq!(pile(&g, "Sulley & Boo - Scare Buddies"), "under2", "setup: shifted onto both");
    assert!(g.test_exerted(d), "setup: the shifted character entered exerted (8.10.2)");
    g.test_main(1);
    assert!(
        legal(&g, Move::Challenge { attacker: foe, defender: d }),
        "the opponent can't challenge the shifted character: Boo - In Disguise's YOU'RE SAFE NOW, loaded on the second base, \
         passed to it, although it doesn't gain the text of the characters it's put on top of (8.10.5)"
    );
}

/// The position decision (`Pending::DuoAt`, the Q&A's choice, 1.1.4) for a stack that is no longer
/// in play. No path does this: what runs between the play and the answer (in a play instruction,
/// the rest of its op and run_lab's keyword settling) removes no character from play. So the test
/// banishes Sulley & Boo - Scare Buddies directly (`test_banish`) while its position is asked, its
/// bases at Graveyard of Christmas Future - Lonely Resting Place and at none. The answer ends the
/// decision and the game goes on; refused because the slot is empty, every answer would leave the
/// same decision open and a driver answering it forever.
#[test]
fn a34_a_position_answer_for_a_stack_no_longer_in_play_ends_the_decision() {
    let db = db();
    let duo = card(&db, "Sulley & Boo - Scare Buddies");
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let (mut g, b1, b2) = set_up(&db, &[duo], 4, sulley, boo, [Some(L1), None]);
    g.apply(duo_move(&g, duo, b1, b2));
    let asked = vec![Move::Choose(255), Move::Choose(slot_of(&g, card(&db, L1)) as u16)];
    assert!(!g.is_settled() && g.legal().as_slice() == asked.as_slice(), "setup: the position is asked: {:?}", g.legal().as_slice());
    let d = slot_of(&g, duo);
    g.test_banish(d);
    assert!(!g.test_in_play(d), "setup: the stack left play");
    g.apply(asked[0]);
    assert!(
        g.is_settled() || g.legal().as_slice() != asked.as_slice(),
        "the answer was refused: the position is still asked for a stack no longer in play"
    );
    settle(&mut g);
}

/// THE DISTANT REACHES: "Characters get +1 ¤ and gain Evasive while here." (move cost 1)
const BEANSTALK: &str = "The Beanstalk - Onward and Upward";
/// OUTDOOR SKILLS: "While this character is at a location, all characters at that location get
/// +1 ◊ and gain Evasive."
const CARL: &str = "Carl Fredricksen & Russell - Intrepid Explorers";
const SCARE_BUDDIES: &str = "Sulley & Boo - Scare Buddies";

/// Gyro-Evac's TAKE HER UP ("⟳, 1 ⬡ — Chosen character of yours gains Evasive until the start of
/// your next turn.") on the character in `t`: of the item's activations, the one that gives `t`
/// Evasive (CRASH LANDING, "Each player loses 2 lore", chooses nothing).
fn take_her_up(g: &mut Game, gyro: u8, t: u8) {
    let acts: Vec<Move> =
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == gyro)).collect();
    for m in acts {
        let mut h = g.clone();
        h.apply(m);
        let mut chose = false;
        for _ in 0..16 {
            if h.is_settled() {
                break;
            }
            let moves = h.legal().as_slice().to_vec();
            if moves.contains(&Move::Choose(t as u16)) {
                h.apply(Move::Choose(t as u16));
                chose = true;
            } else {
                h.apply(moves[0]);
            }
        }
        if chose && h.is_settled() && h.test_evasive(t) && h.lore(0) == g.lore(0) {
            *g = h;
            return;
        }
    }
    panic!("setup: Gyro-Evac's TAKE HER UP isn't offered on the character in slot {t}");
}

/// Player 0 with The Beanstalk - Onward and Upward, Zootopia - Tundratown and Gyro-Evac in play,
/// then each card of `cast`, in that order (so in rising slots), moved to its position (a location's
/// name, or None for no location). With `evac` = Some(k), Gyro-Evac's TAKE HER UP has given the k-th
/// card of `cast` Evasive until the start of player 0's next turn. `hand` in hand, `discard` in the
/// discard, `top` on top of player 0's deck (top first), and `ink` ready ink left once the moves and
/// TAKE HER UP are paid. Returns the game and the slots of `cast`.
fn beanstalk_set_up(
    db: &std::sync::Arc<CardDb>,
    hand: &[u16],
    discard: &[u16],
    top: &[u16],
    ink: u8,
    cast: &[(u16, Option<&str>)],
    evac: Option<usize>,
) -> (Game, Vec<u8>) {
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mine: Vec<u16> = top.iter().copied().chain(deck.iter().copied()).take(deck.len()).collect();
    let mut g = Game::from_setup(db.clone(), [&mine, &deck], [hand, &[]], 0);
    let moves = cast.iter().filter(|(_, at)| at.is_some()).count() as u8;
    g.test_ink(0, ink + moves + evac.is_some() as u8);
    let stalk = g.test_spawn(0, card(db, BEANSTALK), false, false).unwrap();
    let tundra = g.test_spawn(0, card(db, L2), false, false).unwrap();
    let gyro = g.test_spawn(0, card(db, "Gyro-Evac"), false, false).unwrap();
    let slots: Vec<u8> = cast.iter().map(|(c, _)| g.test_spawn(0, *c, false, false).unwrap()).collect();
    for (&s, &(_, at)) in slots.iter().zip(cast) {
        if let Some(name) = at {
            let l = if name == BEANSTALK { stalk } else { tundra };
            g.apply(Move::Relocate { character: s, location: l });
            settle(&mut g);
            assert_eq!(g.test_at(s), l, "setup: moved to {name}");
        }
    }
    if let Some(k) = evac {
        assert!(!g.test_evasive(slots[k]), "setup: no Evasive before TAKE HER UP");
        take_her_up(&mut g, gyro, slots[k]);
    }
    for &c in discard {
        g.test_discard(0, c);
    }
    assert_eq!(player(&g, 0)["ready_ink"], ink, "setup: the moves and TAKE HER UP were paid");
    (g, slots)
}

/// Every settled outcome (`leaves`) in which Sulley & Boo - Scare Buddies is on both bases: where it
/// is ("-" for no location), whether it has Evasive, and its ¤. Sorted.
fn stack_outcomes(outcomes: &[Game], duo: u16) -> Vec<(String, bool, i16)> {
    let mut out = Vec::new();
    for leaf in outcomes {
        let Some(l) = line(leaf, SCARE_BUDDIES) else { continue };
        if field(&l, 5) != "under2" {
            continue; // a one-base shift (Combo Shift's other option, or an instruction's)
        }
        let d = slot_of(leaf, duo);
        out.push((at_of(&l), leaf.test_evasive(d), leaf.test_strength(d)));
    }
    out.sort();
    out
}

/// The Beanstalk - Onward and Upward, THE DISTANT REACHES: "Characters get +1 ¤ and gain Evasive
/// while here." Gyro-Evac, TAKE HER UP: "⟳, 1 ⬡ — Chosen character of yours gains Evasive until the
/// start of your next turn." Metamorphosis: "Shift a character from your discard for free." Sulley -
/// Strategic Scarer at The Beanstalk (the lower slot) and Boo - Human Child at no location (the
/// higher slot), with TAKE HER UP's Evasive; Metamorphosis' two-base shift of Sulley & Boo - Scare
/// Buddies, which enters at no location, Boo's original position (the Q&A, 1.1.4). The shifted
/// character keeps the effects that applied to Boo (8.10.5), so it has Evasive until the start of
/// player 0's next turn. It entered at no location and was not moved ("not treated as a character
/// moving to another location"): it was never at The Beanstalk, so no effect ever gave it Evasive
/// twice and 8.1.2 ended nothing. Kept at the lower slot's location (The Beanstalk) while its
/// position was asked, the stack was there when the play instruction settled keywords (run_lab,
/// after the play op): THE DISTANT REACHES' Evasive outlasted Boo's (8.1.2), and Boo's ceased to
/// exist for good, whatever position was then chosen. The same with Boo at Zootopia - Tundratown
/// (two locations), and with Carl Fredricksen & Russell - Intrepid Explorers' OUTDOOR SKILLS
/// ("While this character is at a location, all characters at that location get +1 ◊ and gain
/// Evasive") at Tundratown with Sulley instead of The Beanstalk. At The Beanstalk it has THE
/// DISTANT REACHES' +1 ¤ and Evasive. The same through the other kind of play instruction: Dash
/// Parr - Super Fast's FOLLOW ME! ("Whenever this character quests, you may reveal the top card of
/// your deck. If you do, you may play it. ... (You pay all costs.)") playing Sulley & Boo from the
/// top of the deck. Controls, right even with the stack kept at the lower slot's position: from the
/// hand (nothing settles before the answer), and with the slots swapped (Boo in the lower slot, so
/// that position is no location). Main offered only the lower slot's position.
#[test]
fn a34_metamorphosis_entering_at_the_second_bases_position_keeps_its_timed_evasive() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let duo = card(&db, SCARE_BUDDIES);
    let (sulley, boo, carl) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"), card(&db, CARL));
    let dash = card(&db, "Dash Parr - Super Fast");
    #[derive(Clone, Copy, PartialEq)]
    enum Path {
        Hand,
        Metamorphosis,
        FollowMe,
    }
    // (label, how it is played, the cast, the TAKE HER UP target in it, the bases' indices in the
    // cast, the outcomes (position, Evasive, ¤) the rules give).
    type Case<'a> = (&'a str, Path, Vec<(u16, Option<&'a str>)>, usize, [usize; 2], Vec<(String, bool, i16)>);
    let o = |at: &str, evasive: bool, strength: i16| (at.to_string(), evasive, strength);
    let cases: Vec<Case<'_>> = vec![
        (
            "Metamorphosis: Sulley (lower slot) at The Beanstalk, Boo (higher slot, TAKE HER UP) at none",
            Path::Metamorphosis,
            vec![(sulley, Some(BEANSTALK)), (boo, None)],
            1,
            [0, 1],
            vec![o(NOWHERE, true, 6), o(BEANSTALK, true, 6 + 1)],
        ),
        (
            "Metamorphosis: Sulley (lower slot) at The Beanstalk, Boo (higher slot, TAKE HER UP) at Tundratown",
            Path::Metamorphosis,
            vec![(sulley, Some(BEANSTALK)), (boo, Some(L2))],
            1,
            [0, 1],
            vec![o(BEANSTALK, true, 6 + 1), o(L2, true, 6)],
        ),
        (
            "Metamorphosis: Carl & Russell and Sulley (lower slot) at Tundratown, Boo (higher slot, TAKE HER UP) at none",
            Path::Metamorphosis,
            vec![(carl, Some(L2)), (sulley, Some(L2)), (boo, None)],
            2,
            [1, 2],
            vec![o(NOWHERE, true, 6), o(L2, true, 6)],
        ),
        (
            "FOLLOW ME!: Sulley (lower slot) at The Beanstalk, Boo (higher slot, TAKE HER UP) at none",
            Path::FollowMe,
            vec![(dash, None), (sulley, Some(BEANSTALK)), (boo, None)],
            2,
            [1, 2],
            vec![o(NOWHERE, true, 6), o(BEANSTALK, true, 6 + 1)],
        ),
        (
            "control, from the hand: Sulley (lower slot) at The Beanstalk, Boo (higher slot, TAKE HER UP) at none",
            Path::Hand,
            vec![(sulley, Some(BEANSTALK)), (boo, None)],
            1,
            [0, 1],
            vec![o(NOWHERE, true, 6), o(BEANSTALK, true, 6 + 1)],
        ),
        (
            "control, slots swapped: Boo (lower slot, TAKE HER UP) at none, Sulley (higher slot) at The Beanstalk",
            Path::Metamorphosis,
            vec![(boo, None), (sulley, Some(BEANSTALK))],
            0,
            [0, 1],
            vec![o(NOWHERE, true, 6), o(BEANSTALK, true, 6 + 1)],
        ),
    ];
    let mut errs = Vec::new();
    for (label, path, cast, evac, bases, mut want) in cases {
        want.sort();
        let outcomes = match path {
            Path::Hand => {
                let (g, slots) = beanstalk_set_up(&db, &[duo], &[], &[], 4 + SPARE, &cast, Some(evac));
                let mut h = g.clone();
                h.apply(duo_move(&g, duo, slots[bases[0]], slots[bases[1]]));
                leaves(&h, 0)
            }
            Path::Metamorphosis => {
                let (mut g, _) = beanstalk_set_up(&db, &[meta], &[duo], &[], 3 + SPARE, &cast, Some(evac));
                play(&mut g, meta);
                leaves(&g, 0)
            }
            Path::FollowMe => {
                // Dash Parr - Super Fast is the first card of the cast; Sulley & Boo is on top of the deck.
                let (mut g, slots) = beanstalk_set_up(&db, &[], &[], &[duo], 4 + SPARE, &cast, Some(evac));
                assert!(legal(&g, Move::Quest(slots[0])), "setup: Dash Parr - Super Fast can quest");
                g.apply(Move::Quest(slots[0]));
                leaves(&g, 0)
            }
        };
        let got = stack_outcomes(&outcomes, duo);
        if got != want {
            errs.push(format!("{label}: (position, Evasive, ¤) reached {got:?}; the rules give {want:?}"));
        }
    }
    assert!(errs.is_empty(), "{} problems (8.10.5, 8.1.2, the Q&A):\n{}", errs.len(), errs.join("\n"));
}

/// The Beanstalk - Onward and Upward, THE DISTANT REACHES: "Characters get +1 ¤ and gain Evasive
/// while here." A location's static ability applies to the shifted character where it entered play
/// (the Q&A, 1.1.4: "choose whether Sulley & Boo enters at that location or at no location"; at two
/// locations, "it enters at either of those locations"): Sulley & Boo - Scare Buddies (6 ¤) has
/// 6 + 1 ¤ and Evasive when it enters at The Beanstalk, and 6 ¤ and no Evasive when it enters at the
/// other base's position (no location, or Zootopia - Tundratown), whichever slot each base is in,
/// from the hand and through Metamorphosis ("Shift a character from your discard for free."). Rust
/// offered only the lower slot's position. (Python: test_shift_locations.py
/// test_real_location_auras_apply_immediately_and_only_at_chosen_location.)
#[test]
fn a34_a_locations_static_applies_to_the_shifted_character_only_at_the_chosen_position() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let duo = card(&db, SCARE_BUDDIES);
    let (sulley, boo) = (card(&db, "Sulley - Strategic Scarer"), card(&db, "Boo - Human Child"));
    let pairs: [[Option<&str>; 2]; 4] =
        [[Some(BEANSTALK), None], [None, Some(BEANSTALK)], [Some(BEANSTALK), Some(L2)], [Some(L2), Some(BEANSTALK)]];
    let mut errs = Vec::new();
    for from_hand in [true, false] {
        for at in pairs {
            let label = format!(
                "{}: Sulley (lower slot) at {:?}, Boo (higher slot) at {:?}",
                if from_hand { "from the hand" } else { "Metamorphosis" },
                at[0],
                at[1]
            );
            let cast = [(sulley, at[0]), (boo, at[1])];
            let outcomes = if from_hand {
                let (g, slots) = beanstalk_set_up(&db, &[duo], &[], &[], 4 + SPARE, &cast, None);
                let mut h = g.clone();
                h.apply(duo_move(&g, duo, slots[0], slots[1]));
                leaves(&h, 0)
            } else {
                let (mut g, _) = beanstalk_set_up(&db, &[meta], &[duo], &[], 3 + SPARE, &cast, None);
                play(&mut g, meta);
                leaves(&g, 0)
            };
            let other = at.iter().find(|p| **p != Some(BEANSTALK)).unwrap().unwrap_or(NOWHERE);
            let mut want = vec![(BEANSTALK.to_string(), true, 6 + 1), (other.to_string(), false, 6)];
            want.sort();
            let got = stack_outcomes(&outcomes, duo);
            if got != want {
                errs.push(format!("{label}: (position, Evasive, ¤) reached {got:?}; want {want:?}"));
            }
        }
    }
    assert!(errs.is_empty(), "{} problems:\n{}", errs.len(), errs.join("\n"));
}
