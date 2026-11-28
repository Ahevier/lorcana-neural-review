//! Unit people_gonna_come_here (known issue A32): the character who sang People Gonna Come Here may
//! move to the location the song played, for free.
//!
//! People Gonna Come Here (song, cost 7): "(A character with cost 7 or more can ⟳ to sing this song
//! for free.) Play a location from your hand or discard for free. If a character sang this song,
//! you may move them to that location for free."
//!
//! - "That location" is the one the song just played (rule 6.1.11), and "them" is the character
//!   that sang it (5.4.4.2: singing is exerting a character to pay the song's alternate cost).
//! - "You may" is a choice the player makes as the effect resolves (6.1.4), one for each singer.
//! - "For free": 4.7.3.2: "If the character can be moved for the alternate cost of 'for free,' that
//!   alternate cost is immediately chosen, and the player ignores all other costs to move the
//!   character and skips directly to 4.7.4." No ink is spent; the card's text supersedes the
//!   rules' move cost (1.2.1).
//! - It is a real move: 4.7.4: "the chosen character moves to the chosen location", so what
//!   listens for a character moving there sees it.
//! - A move chooses its character and its location (4.7.1: "A player can choose only their
//!   characters to move. A player can choose only their locations to move characters to"; 4.7.3.1:
//!   "the player chooses one of their characters and one of their locations"; docs/RULES-DECISIONS.md
//!   section 17).
//!
//! Main parses the song's play instruction but not its `after_play: "singers_move"` (lab.rs
//! `parse_reveal` reads `after_play` only for "rush_end_banish"), so no move is ever offered.
//! Rules references are to references/rules-2026-10.txt; card texts are the current ones (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

/// `Game::test_at` for a character at no location.
const NOWHERE: u8 = 255;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Resolve pending choices by always taking the first legal move (a yes/no's first move is yes).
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

/// The hand index of `card` for player 0.
fn hand_index(g: &Game, card: u16) -> u8 {
    (0..g.hand_len(0)).find(|i| g.hand_card(0, *i) == card).expect("the card is in hand")
}

/// Player 0 sings `song` with the character in `singer` (rule 5.4.4.2).
fn sing(g: &mut Game, song: u16, singer: u8) {
    let m = Move::Play { hand: hand_index(g, song), how: How::Sing { a: singer, b: 255, c: 255 } };
    assert!(g.legal().as_slice().contains(&m), "the singer can sing the song: {:?}", g.legal().as_slice());
    g.apply(m);
}

/// Player 0 plays `song` paying its ink cost.
fn cast(g: &mut Game, song: u16) {
    let m = Move::Play { hand: hand_index(g, song), how: How::Cast { exerted: false } };
    assert!(g.legal().as_slice().contains(&m), "the song can be paid with ink: {:?}", g.legal().as_slice());
    g.apply(m);
}

/// Take the first legal move (the only location there is to play) until `location` is in play;
/// its slot.
fn until_in_play(g: &mut Game, location: u16) -> u8 {
    for _ in 0..32 {
        if let Some(s) = (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(location)) {
            return s;
        }
        assert!(!g.is_settled(), "the song ended without playing the location");
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("the location never entered play");
}

/// Each legal answer to the pending decision, applied to a copy of the game and settled.
fn answers(g: &Game) -> Vec<Game> {
    g.legal()
        .as_slice()
        .iter()
        .map(|m| {
            let mut c = g.clone();
            c.apply(*m);
            settle(&mut c);
            c
        })
        .collect()
}

/// The summary entry of player 0's permanent named `name` (one in play).
fn board_entry(g: &Game, name: &str) -> String {
    let board: Value = g.summary()["players"][0]["board"].clone();
    let rows: Vec<String> = board
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r.as_str().unwrap().to_string())
        .filter(|r| r.starts_with(&format!("{name}|")))
        .collect();
    assert_eq!(rows.len(), 1, "one {name} in play: {rows:?}");
    rows[0].clone()
}

/// The ◊ of player 0's permanent named `name`, as the summary shows it (`…|l<lore>`).
fn lore_of(g: &Game, name: &str) -> i64 {
    let row = board_entry(g, name);
    row.rsplit_once('l').and_then(|(_, n)| n.parse().ok()).unwrap_or_else(|| panic!("no lore in {row}"))
}

/// The slots noted as chosen this turn.
fn chosen_slots(g: &Game) -> Vec<u8> {
    g.test_chosen_this_turn().iter().map(|(s, _)| *s).collect()
}

/// 1. Captain Hook - Concerned Captain (cost 8) sings People Gonna Come Here, and Paradise Falls -
/// Exotic Destination (move cost 2; QUITE A SIGHT: "While you have a character here, this location
/// gets +3 ◊") is played from the hand. Once it is in play, "you may move them to that location for
/// free" is a yes/no for Hook (6.1.4; "that location", 6.1.11). Yes: Hook, still exerted from
/// singing, is at Paradise Falls, no ink is spent (4.7.3.2, 1.2.1), Paradise Falls has 1 + 3 ◊,
/// and the move chooses Hook and Paradise Falls (4.7.1, 4.7.3.1; RULES-DECISIONS section 17). No:
/// Hook is at no location and nothing is chosen. A second Captain Hook that didn't sing is never
/// offered a move ("them" is the singer). Main ends the song once the location is played: no move
/// is offered (lab.rs `parse_reveal` ignores `after_play: "singers_move"`).
#[test]
fn hook_sings_and_may_move_to_the_location_played_from_the_hand_for_free() {
    let db = db();
    let song = card(&db, "People Gonna Come Here");
    let falls = card(&db, "Paradise Falls - Exotic Destination");
    let hook = card(&db, "Captain Hook - Concerned Captain");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, falls], &[]], 0);
    // 4 ink, enough to pay Paradise Falls's move cost of 2 if the move weren't free.
    g.test_ink(0, 4);
    let h = g.test_spawn(0, hook, false, false).unwrap();
    let other = g.test_spawn(0, hook, false, false).unwrap();
    sing(&mut g, song, h);
    assert!(g.test_exerted(h), "Hook exerted to sing the song (5.4.4.2)");
    let pf = until_in_play(&mut g, falls);
    assert!(
        !g.is_settled(),
        "Hook sang People Gonna Come Here: \"you may move them to that location for free\" is offered once Paradise Falls is in play (6.1.4, 6.1.11); none was offered"
    );
    let moves = g.legal().as_slice().to_vec();
    assert_eq!(moves.len(), 2, "a yes/no for Hook, the one singer, and nothing for the Hook that didn't sing: {moves:?}");
    let outs = answers(&g);
    let yes = outs.iter().find(|c| c.test_at(h) == pf).expect("one answer moves Hook to Paradise Falls");
    let no = outs.iter().find(|c| c.test_at(h) == NOWHERE).expect("the other leaves Hook at no location");

    assert!(yes.test_exerted(h), "yes: moving doesn't ready Hook; he stays exerted from singing");
    assert_eq!(yes.ink_ready(0), 4, "yes: \"for free\": no ink is spent to move (4.7.3.2, 1.2.1)");
    assert_eq!(lore_of(yes, "Paradise Falls - Exotic Destination"), 4, "yes: QUITE A SIGHT: 1 + 3 ◊ with Hook there");
    assert_eq!(yes.test_at(other), NOWHERE, "yes: the Hook that didn't sing doesn't move");
    let notes = chosen_slots(yes);
    assert_eq!(notes.iter().filter(|s| **s == h).count(), 1, "yes: the move chooses Hook (4.7.1, 4.7.3.1): {notes:?}");
    assert_eq!(notes.iter().filter(|s| **s == pf).count(), 1, "yes: the move chooses Paradise Falls (4.7.1, 4.7.3.1): {notes:?}");
    assert_eq!(notes.len(), 2, "yes: nothing else is chosen (singing and \"play a location\" choose nothing): {notes:?}");

    assert!(no.test_exerted(h), "no: Hook stays exerted");
    assert_eq!(no.ink_ready(0), 4, "no: no ink spent");
    assert_eq!(lore_of(no, "Paradise Falls - Exotic Destination"), 1, "no: nobody at Paradise Falls, 1 ◊");
    assert_eq!(no.test_at(other), NOWHERE, "no: the Hook that didn't sing doesn't move");
    assert!(chosen_slots(no).is_empty(), "no: nothing moved, nothing is chosen: {:?}", chosen_slots(no));
}

/// 2. The same with Paradise Falls - Exotic Destination played from the discard ("Play a location
/// from your hand or discard for free"): "that location" is the one the song played, wherever it
/// came from (6.1.11). Hook may move there for free (6.1.4, 4.7.3.2). Main offers no move.
#[test]
fn hook_may_move_to_the_location_played_from_the_discard() {
    let db = db();
    let song = card(&db, "People Gonna Come Here");
    let falls = card(&db, "Paradise Falls - Exotic Destination");
    let hook = card(&db, "Captain Hook - Concerned Captain");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 4);
    g.test_discard(0, falls);
    let h = g.test_spawn(0, hook, false, false).unwrap();
    sing(&mut g, song, h);
    let pf = until_in_play(&mut g, falls);
    let discard: Vec<String> = g.summary()["players"][0]["discard"]
        .as_array()
        .unwrap()
        .iter()
        .map(|c| c.as_str().unwrap().to_string())
        .collect();
    assert!(!discard.contains(&"Paradise Falls - Exotic Destination".to_string()), "Paradise Falls left the discard: {discard:?}");
    assert!(
        !g.is_settled(),
        "Hook sang the song: a move to Paradise Falls, played from the discard, is offered (6.1.4, 6.1.11); none was offered"
    );
    assert_eq!(g.legal().len, 2, "a yes/no for Hook: {:?}", g.legal().as_slice());
    let outs = answers(&g);
    let yes = outs.iter().find(|c| c.test_at(h) == pf).expect("one answer moves Hook to Paradise Falls");
    assert!(outs.iter().any(|c| c.test_at(h) == NOWHERE), "the other leaves Hook at no location");
    assert!(yes.test_exerted(h), "yes: Hook stays exerted");
    assert_eq!(yes.ink_ready(0), 4, "yes: no ink is spent to move (4.7.3.2)");
    assert_eq!(lore_of(yes, "Paradise Falls - Exotic Destination"), 4, "yes: QUITE A SIGHT: 1 + 3 ◊");
}

/// 3. Control: People Gonna Come Here paid with its ink cost has no singer ("If a character sang
/// this song", 5.4.4.2): Paradise Falls - Exotic Destination is played and no move is offered, to
/// Captain Hook - Concerned Captain or anyone. (Passes on main and after the fix.)
#[test]
fn paying_ink_for_the_song_offers_no_move() {
    let db = db();
    let song = card(&db, "People Gonna Come Here");
    let falls = card(&db, "Paradise Falls - Exotic Destination");
    let hook = card(&db, "Captain Hook - Concerned Captain");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, falls], &[]], 0);
    g.test_ink(0, 9);
    let h = g.test_spawn(0, hook, false, false).unwrap();
    cast(&mut g, song);
    let pf = until_in_play(&mut g, falls);
    assert!(g.is_settled(), "nobody sang: no move is offered once Paradise Falls is in play: {:?}", g.legal().as_slice());
    assert_eq!(g.test_at(h), NOWHERE, "Hook didn't move");
    assert!(!g.test_exerted(h), "Hook didn't sing");
    assert_eq!(g.ink_ready(0), 2, "7 ink paid for the song, nothing for a move");
    assert!(g.test_in_play(pf));
}

/// 4. A real move (4.7.4): Captain Hook - Concerned Captain sings People Gonna Come Here, which
/// plays Ring of Stones - Place of Legends (PART THE VEIL: "Once during your turn, whenever a
/// character moves here, gain 1 lore"). Moving Hook there triggers PART THE VEIL: 1 lore. Not
/// moving: no lore. Main offers no move.
#[test]
fn the_singers_move_is_a_move_that_triggers_part_the_veil() {
    let db = db();
    let song = card(&db, "People Gonna Come Here");
    let ring = card(&db, "Ring of Stones - Place of Legends");
    let hook = card(&db, "Captain Hook - Concerned Captain");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, ring], &[]], 0);
    g.test_ink(0, 4);
    let h = g.test_spawn(0, hook, false, false).unwrap();
    let lore = g.lore(0);
    sing(&mut g, song, h);
    let r = until_in_play(&mut g, ring);
    assert!(!g.is_settled(), "Hook sang the song: a move to Ring of Stones is offered (6.1.4); none was offered");
    let outs = answers(&g);
    let yes = outs.iter().find(|c| c.test_at(h) == r).expect("one answer moves Hook to Ring of Stones");
    let no = outs.iter().find(|c| c.test_at(h) == NOWHERE).expect("the other leaves Hook at no location");
    assert_eq!(yes.lore(0), lore + 1, "yes: a character moved here: PART THE VEIL gains 1 lore (4.7.4)");
    assert_eq!(no.lore(0), lore, "no: nothing moved there, no lore");
}

/// 5. The move chooses its character, for an action (4.7.1, 4.7.3.1; RULES-DECISIONS section 17):
/// Tod - Knows All the Tricks (cost 7) sings People Gonna Come Here and moves to Paradise Falls -
/// Exotic Destination. IMPRESSIVE LEAPS ("Twice during your turn, whenever this character is chosen
/// for an action or an item's ability, you may ready him") triggers, and Tod, exerted from singing,
/// readies (its "may", yes). Not moving him chooses nothing: he stays exerted. Main offers no
/// move. (The Python engine moves him but records nothing as chosen, so he stays exerted there:
/// play_rules.py `resume_play_rule`, `playrule_singer_move`.)
#[test]
fn tod_moved_by_the_song_is_chosen_for_an_action_and_may_ready() {
    let db = db();
    let song = card(&db, "People Gonna Come Here");
    let falls = card(&db, "Paradise Falls - Exotic Destination");
    let tod = card(&db, "Tod - Knows All the Tricks");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, falls], &[]], 0);
    g.test_ink(0, 4);
    let t = g.test_spawn(0, tod, false, false).unwrap();
    sing(&mut g, song, t);
    assert!(g.test_exerted(t), "Tod exerted to sing the song (5.4.4.2)");
    let pf = until_in_play(&mut g, falls);
    assert!(!g.is_settled(), "Tod sang the song: a move to Paradise Falls is offered (6.1.4); none was offered");
    let outs = answers(&g);
    let yes = outs.iter().find(|c| c.test_at(t) == pf).expect("one answer moves Tod to Paradise Falls");
    let no = outs.iter().find(|c| c.test_at(t) == NOWHERE).expect("the other leaves Tod at no location");
    let notes = chosen_slots(yes);
    assert!(notes.contains(&t) && notes.contains(&pf), "yes: the move chooses Tod and Paradise Falls (4.7.1, 4.7.3.1): {notes:?}");
    assert!(!yes.test_exerted(t), "yes: chosen for an action: IMPRESSIVE LEAPS readies him (its \"may\", yes)");
    assert!(chosen_slots(no).is_empty(), "no: nothing is chosen");
    assert!(no.test_exerted(t), "no: Tod stays exerted");
}
