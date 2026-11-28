//! Unit shift_limit_records (known issues D01, D02 part (1), and D07's 16-row limit table): a card
//! shifted onto another copy of itself has its own "once" / "twice" during your turn uses, and every
//! use of a limited ability in a turn is tracked.
//!
//! Rule 6.1.13.2 (Once): "The ability checks to see if it has fully resolved previously. If it has,
//! it resolves with no effect. If a player has two or more abilities with the same name, each
//! ability checks independently." Rule 8.10.5: "The shifted character doesn't gain the text of the
//! character it's put on top of (e.g., an activated ability), but it does keep any effects that
//! apply to that character when the shifted character enters play." Rule 5.1.1.6: a card on top
//! "doesn't gain the text of any card under it". So the base's own ability has resolved, not the
//! Shift card's: the Shift card's ability of the same name checks only its own resolutions. The
//! rules set no limit on how many limited abilities a game tracks.
//!
//! The same holds for an ability that waits in the bag while a card is shifted onto its card: it is
//! still that card's ability, and "when the triggered ability resolves from the bag, it checks to
//! see if this effect has already resolved this turn" (6.1.13.2, the Taffyta Muttonfudge example),
//! that card's resolutions, not the new top card's.
//!
//! Rules references are to references/rules-2026-10.txt; card texts are the current ones in
//! data/allCards.json (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

/// The board lines of player `p` (`summary`: "name|R or X|dry|dmgN|at:..|underN|sNwNlN").
fn board(g: &Game, p: usize) -> Vec<String> {
    player(g, p)["board"].as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

/// How many of player `p`'s permanents named `name` have a board line containing `part`.
fn count_with(g: &Game, p: usize, name: &str, part: &str) -> usize {
    let prefix = format!("{name}|");
    board(g, p).iter().filter(|b| b.starts_with(&prefix) && b.contains(part)).count()
}

/// Plays until settled, accepting every "may" (the first move that isn't Decline).
fn accept_all(g: &mut Game) {
    for _ in 0..256 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
}

/// Plays until settled, taking the scripted moves in order as they are offered and otherwise the
/// first move that isn't Decline (so every "may" is accepted).
fn drive(g: &mut Game, script: &[Move]) {
    let mut k = 0;
    for _ in 0..256 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        if k < script.len() && moves.contains(&script[k]) {
            g.apply(script[k]);
            k += 1;
        } else {
            g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
        }
    }
    assert!(g.is_settled(), "did not settle");
    assert_eq!(k, script.len(), "a scripted choice was never offered");
}

/// Cast `card` from the hand for its ink cost (the move must be legal).
fn play(g: &mut Game, card: u16) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == card))
        .expect("the card is playable for its ink cost");
    g.apply(m);
}

/// Shift `card` from the hand onto the character in `onto` (Temporary Shift included).
fn shift_onto(g: &mut Game, card: u16, onto: u8) {
    let me = g.to_move();
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|mv| matches!(mv, Move::Play { hand, how: How::Shift { onto: o, .. } } if *o == onto && g.hand_card(me, *hand) == card))
        .expect("the card can shift onto that character");
    g.apply(shift);
}

/// The character in `singer` sings the song `song` from the hand alone (the move must be legal).
fn sing(g: &mut Game, song: u16, singer: u8) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Sing { a, b: 255, c: 255 } } if *a == singer && g.hand_card(me, *hand) == song))
        .expect("the character can sing the song");
    g.apply(m);
}

// ---------------------------------------------------------------------------------------------
// D01: Tod - Knows All the Tricks (Shift 5)
// ---------------------------------------------------------------------------------------------

/// Rahr! ("Chosen character gets +3 ¤ this turn.", an action that chooses a character) from the
/// hand chooses the exerted Tod - Knows All the Tricks in `t`. True if IMPRESSIVE LEAPS readied
/// him; then he quests, exerting again, so the next ready is seen too.
fn rahr_readies(g: &mut Game, rahr: u16, t: u8) -> bool {
    assert!(g.test_exerted(t), "Tod is exerted before Rahr! chooses him");
    play(g, rahr);
    drive(g, &[Move::Choose(t as u16)]);
    let readied = !g.test_exerted(t);
    if readied {
        g.apply(Move::Quest(t));
        accept_all(g);
        assert!(g.test_exerted(t), "Tod quested (exerted)");
    }
    readied
}

/// Tod - Knows All the Tricks in play, exerted; in hand two Rahr! and the cards named in `hand`,
/// with `ink` ink besides the two Rahr!'s. The two Rahr! choose Tod and IMPRESSIVE LEAPS readies
/// him each time (he quests in between, so each ready is seen). Returns the game and his place.
fn tod_leapt_twice_with(hand: &[&str], ink: u8) -> (Game, u8) {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let rahr = card(&db, "Rahr!");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut cards = vec![rahr, rahr];
    cards.extend(hand.iter().map(|n| card(&db, n)));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&cards, &[]], 0);
    g.test_ink(0, 2 + ink);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    for n in 1..=2 {
        assert!(rahr_readies(&mut g, rahr, t), "IMPRESSIVE LEAPS readied Tod after Rahr! #{n} chose him");
    }
    (g, t)
}

/// `tod_leapt_twice_with` holding a third Rahr! and, if `second_tod`, a second Tod - Knows All the
/// Tricks, with ink for both (Rahr! 1, Shift 5).
fn tod_leapt_twice(second_tod: bool) -> (Game, u16, u16, u8) {
    let db = db();
    let (tod, rahr) = (card(&db, "Tod - Knows All the Tricks"), card(&db, "Rahr!"));
    let hand: &[&str] = if second_tod { &["Rahr!", "Tod - Knows All the Tricks"] } else { &["Rahr!"] };
    let (g, t) = tod_leapt_twice_with(hand, 6);
    (g, tod, rahr, t)
}

/// Tod - Knows All the Tricks, IMPRESSIVE LEAPS: "Twice during your turn, whenever this character
/// is chosen for an action or an item's ability, you may ready him." The first Tod has used it twice
/// this turn. A second Tod - Knows All the Tricks is shifted onto him (Shift 5, rule 8.10.1); it
/// enters exerted (8.10.2). Its IMPRESSIVE LEAPS is its own ability, which has never resolved: the
/// first Tod's resolutions are of the first card's text, which the Shift card doesn't gain (8.10.5,
/// 5.1.1.6), and each ability of the same name checks independently (6.1.13.2). So when a third
/// Rahr! chooses the new Tod, IMPRESSIVE LEAPS readies him.
///
/// Now (main): limit records are keyed by slot and effect index (lab_exec.rs `lim_used`,
/// `lim_record`), and `shift_onto` (game.rs) keeps the slot, so the new card inherits the first
/// card's two uses and IMPRESSIVE LEAPS resolves with no effect.
#[test]
fn d01_tod_shifted_onto_a_tod_that_leapt_twice_leaps_with_his_own_impressive_leaps() {
    let (mut g, tod, rahr, t) = tod_leapt_twice(true);
    shift_onto(&mut g, tod, t);
    accept_all(&mut g);
    assert_eq!(slot_of(&g, tod), t, "the second Tod is on top of the first");
    assert_eq!(
        count_with(&g, 0, "Tod - Knows All the Tricks", "|under1|"),
        1,
        "one card (the first Tod) is under the second: {:?}",
        board(&g, 0)
    );
    assert!(g.test_exerted(t), "shifted onto an exerted Tod, the new Tod enters exerted (8.10.2)");

    play(&mut g, rahr);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(
        !g.test_exerted(t),
        "IMPRESSIVE LEAPS (Tod - Knows All the Tricks): the shifted Tod's own ability has never resolved \
         this turn (6.1.13.2: each ability checks independently; 8.10.5 and 5.1.1.6: he doesn't gain the \
         text of the Tod under him), so Rahr! choosing him readies him"
    );
}

/// Control (passes before and after the fix): without a Shift, the same Tod - Knows All the Tricks
/// chosen a third time this turn doesn't ready: IMPRESSIVE LEAPS has fully resolved twice, so it
/// resolves with no effect (6.1.13.2, "Twice during your turn"). Guards against a fix that stops
/// counting uses.
#[test]
fn control_tod_chosen_a_third_time_without_a_shift_stays_exerted() {
    let (mut g, _tod, rahr, t) = tod_leapt_twice(false);
    play(&mut g, rahr);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(g.test_exerted(t), "IMPRESSIVE LEAPS resolved twice already this turn: no third ready (6.1.13.2)");
}

/// Visiting Christmas Past: "Put any number of cards from under your characters and locations into
/// your inkwell facedown and exerted." The first Tod - Knows All the Tricks has used IMPRESSIVE
/// LEAPS twice this turn. A second Tod is shifted onto him (Shift 5), and Rahr! readies the second
/// Tod with his own first use (6.1.13.2, 8.10.5, 5.1.1.6). Then Visiting Christmas Past puts the
/// first Tod from under the second into the inkwell: that card changed zones and became a new card
/// (7.1.6), and its uses went with it. The Tod on top never changed zones and is the same card, with
/// his one use: Rahr! readies him once more, and a third time not ("Twice during your turn"). This
/// pins the bookkeeping of a covered card taken from under a character (game.rs `remove_under`):
/// its uses leave with it, and the top card keeps exactly its own.
///
/// Now (main): the slot-and-effect key gives the Tod on top the first Tod's two uses, so the first
/// Rahr! after the Shift doesn't ready him.
#[test]
fn d01_first_tod_inked_from_under_the_second_takes_only_his_own_uses() {
    let db = db();
    let (tod, rahr, past) = (card(&db, "Tod - Knows All the Tricks"), card(&db, "Rahr!"), card(&db, "Visiting Christmas Past"));
    // Shift 5, Visiting Christmas Past 3, three more Rahr! 1 each.
    let (mut g, t) =
        tod_leapt_twice_with(&["Tod - Knows All the Tricks", "Visiting Christmas Past", "Rahr!", "Rahr!", "Rahr!"], 5 + 3 + 3);
    shift_onto(&mut g, tod, t);
    accept_all(&mut g);
    assert_eq!(count_with(&g, 0, "Tod - Knows All the Tricks", "|under1|"), 1, "{:?}", board(&g, 0));
    assert!(
        rahr_readies(&mut g, rahr, t),
        "IMPRESSIVE LEAPS (Tod - Knows All the Tricks): the shifted Tod's own ability has never resolved \
         this turn (6.1.13.2, 8.10.5, 5.1.1.6), so Rahr! readies him"
    );
    let ink = g.ink_total(0);
    play(&mut g, past);
    let picks: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))).collect();
    assert_eq!(picks.len(), 1, "the first Tod is the one card under the second: {:?}", g.legal().as_slice());
    g.apply(picks[0]);
    accept_all(&mut g);
    assert_eq!(g.ink_total(0), ink + 1, "Visiting Christmas Past put the first Tod into the inkwell");
    assert_eq!(count_with(&g, 0, "Tod - Knows All the Tricks", "|under0|"), 1, "{:?}", board(&g, 0));
    assert!(
        rahr_readies(&mut g, rahr, t),
        "IMPRESSIVE LEAPS (Tod - Knows All the Tricks): the Tod on top has used it once this turn; the first \
         Tod's two uses left the stack with him (7.1.6), so Rahr! readies him (6.1.13.2)"
    );
    assert!(
        !rahr_readies(&mut g, rahr, t),
        "the Tod on top has now used IMPRESSIVE LEAPS twice this turn, his use before Visiting Christmas Past \
         included: no third ready (6.1.13.2)"
    );
}

/// Come Out and Fight!: "Put all cards from under chosen character, item, or location on the bottom
/// of their player's deck in a random order. Draw a card." The first Tod - Knows All the Tricks has
/// used IMPRESSIVE LEAPS twice this turn. A second Tod is shifted onto him (Shift 5), and Rahr!
/// readies the second Tod with his own first use (6.1.13.2, 8.10.5, 5.1.1.6). Come Out and Fight!
/// chooses the second Tod: the first Tod goes to the deck, a new card (7.1.6), with its uses, and
/// being chosen for an action triggers the second Tod's IMPRESSIVE LEAPS, his second use: it readies
/// him. A last Rahr! doesn't ("Twice during your turn"). This pins the bookkeeping when every card
/// leaves the pile (game.rs `take_all_under`): the top card keeps exactly its own uses.
///
/// Now (main): the slot-and-effect key gives the Tod on top the first Tod's two uses, so the first
/// Rahr! after the Shift doesn't ready him.
#[test]
fn d01_tod_whose_pile_went_to_the_deck_keeps_only_his_own_uses() {
    let db = db();
    let (tod, rahr, fight) = (card(&db, "Tod - Knows All the Tricks"), card(&db, "Rahr!"), card(&db, "Come Out and Fight!"));
    // Shift 5, Come Out and Fight! 2, two more Rahr! 1 each.
    let (mut g, t) =
        tod_leapt_twice_with(&["Tod - Knows All the Tricks", "Come Out and Fight!", "Rahr!", "Rahr!"], 5 + 2 + 2);
    shift_onto(&mut g, tod, t);
    accept_all(&mut g);
    assert!(g.test_exerted(t), "shifted onto an exerted Tod, the new Tod enters exerted (8.10.2)");
    assert!(
        rahr_readies(&mut g, rahr, t),
        "IMPRESSIVE LEAPS (Tod - Knows All the Tricks): the shifted Tod's own ability has never resolved \
         this turn (6.1.13.2, 8.10.5, 5.1.1.6), so Rahr! readies him"
    );
    let deck = g.deck_len(0);
    play(&mut g, fight);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert_eq!(count_with(&g, 0, "Tod - Knows All the Tricks", "|under0|"), 1, "{:?}", board(&g, 0));
    assert_eq!(g.deck_len(0), deck, "the first Tod went to the bottom of the deck, and a card was drawn");
    assert!(
        !g.test_exerted(t),
        "IMPRESSIVE LEAPS (Tod - Knows All the Tricks): Come Out and Fight! chose the Tod on top, who has used \
         it once this turn; the first Tod's two uses left the stack with him (7.1.6), so it readies him (6.1.13.2)"
    );
    g.apply(Move::Quest(t));
    accept_all(&mut g);
    assert!(
        !rahr_readies(&mut g, rahr, t),
        "the Tod on top has now used IMPRESSIVE LEAPS twice this turn, his use before Come Out and Fight! \
         included: no third ready (6.1.13.2)"
    );
}

// ---------------------------------------------------------------------------------------------
// D01: Meilin Lee - Popular Red Panda (Temporary Shift 3)
// ---------------------------------------------------------------------------------------------

/// Meilin Lee - Popular Red Panda (cost 6) in play, ready and dry; in hand two Magnificent,
/// Marvelous (song, cost 4: "Gain 2 lore. Draw a card."), Fan the Flames ("Ready chosen character.
/// They can't quest for the rest of this turn.") and `extra` (a second Meilin Lee or nothing).
/// She sings the first song: 2 lore, and KARAOKE QUEEN ("Once during your turn, whenever this
/// character sings a song, gain 3 lore.") 3 more.
fn meilin_sang_once(extra: &[&str]) -> (Game, u16, u16, u16, u8) {
    let db = db();
    let meilin = card(&db, "Meilin Lee - Popular Red Panda");
    let song = card(&db, "Magnificent, Marvelous");
    let fan = card(&db, "Fan the Flames");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut hand = vec![song, song, fan];
    hand.extend(extra.iter().map(|n| card(&db, n)));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    g.test_ink(0, 4); // Temporary Shift 3 and Fan the Flames 1
    let m = g.test_spawn(0, meilin, false, false).unwrap();
    sing(&mut g, song, m);
    accept_all(&mut g);
    assert_eq!(g.lore(0), 5, "the song's 2 lore and KARAOKE QUEEN's 3");
    assert!(g.test_exerted(m), "she exerted to sing");
    (g, meilin, song, fan, m)
}

/// Meilin Lee - Popular Red Panda, KARAOKE QUEEN: "Once during your turn, whenever this character
/// sings a song, gain 3 lore." The first Meilin Lee has sung (KARAOKE QUEEN resolved once). A second
/// Meilin Lee - Popular Red Panda is Temporary-shifted onto her (Temporary Shift 3, rule 8.10.8.5),
/// entering exerted (8.10.2) and dry (8.10.4); Fan the Flames readies her, and she sings the second
/// song (8.10.5: the card under her was dry). Her KARAOKE QUEEN is her own ability, which has never
/// resolved (6.1.13.2, 8.10.5, 5.1.1.6): she gains 3 lore with the song's 2.
///
/// Now (main): the slot-and-effect key carries the first card's use to the new card, so KARAOKE
/// QUEEN resolves with no effect (lore 7, not 10).
#[test]
fn d01_meilin_lee_temporary_shifted_onto_a_meilin_lee_that_sang_gains_karaoke_queen_lore() {
    let (mut g, meilin, song, fan, m) = meilin_sang_once(&["Meilin Lee - Popular Red Panda"]);
    shift_onto(&mut g, meilin, m);
    accept_all(&mut g);
    assert_eq!(slot_of(&g, meilin), m, "the second Meilin Lee is on top of the first");
    assert_eq!(count_with(&g, 0, "Meilin Lee - Popular Red Panda", "|under1|"), 1, "{:?}", board(&g, 0));
    play(&mut g, fan);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert!(!g.test_exerted(m), "Fan the Flames readied the shifted Meilin Lee");
    sing(&mut g, song, m);
    accept_all(&mut g);
    assert_eq!(
        g.lore(0),
        10,
        "KARAOKE QUEEN (Meilin Lee - Popular Red Panda): the shifted Meilin Lee's own ability has never \
         resolved this turn (6.1.13.2: each ability checks independently; 8.10.5, 5.1.1.6), so her song \
         gains 2 lore and 3 more (5 + 5)"
    );
}

/// Control (passes before and after the fix): the same Meilin Lee - Popular Red Panda singing twice
/// in a turn gains KARAOKE QUEEN's 3 lore only once ("Once during your turn", 6.1.13.2): Fan the
/// Flames readies her and the second song gains its own 2 lore only.
#[test]
fn control_meilin_lee_singing_twice_in_a_turn_gains_karaoke_queen_lore_once() {
    let (mut g, _meilin, song, fan, m) = meilin_sang_once(&[]);
    play(&mut g, fan);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert!(!g.test_exerted(m), "Fan the Flames readied her");
    sing(&mut g, song, m);
    accept_all(&mut g);
    assert_eq!(g.lore(0), 7, "the second song's 2 lore; KARAOKE QUEEN already resolved this turn (6.1.13.2)");
}

// ---------------------------------------------------------------------------------------------
// D01 through the position loader (`mark_loaded_ability` / `mark_loaded_prevention`, which write
// the same records as `loaded_ability` / `loaded_prevention` in lab_exec.rs)
// ---------------------------------------------------------------------------------------------

/// The referee's `used_this_turn` says Meilin Lee - Popular Red Panda's KARAOKE QUEEN (her limited
/// ability 0) has fully resolved once this turn; she is ready and dry. A second Meilin Lee - Popular
/// Red Panda is Temporary-shifted onto her (8.10.8.5), entering ready (8.10.2) and dry (8.10.4), and
/// sings Magnificent, Marvelous. The loaded use is the first card's; the new card's KARAOKE QUEEN
/// has never resolved (6.1.13.2, 8.10.5, 5.1.1.6): 2 lore and 3 more.
///
/// Now (main): `loaded_ability` writes the record under the slot-and-effect key, which the new card
/// reads as its own (lore 2, not 5). The fix's new key must be the one the loader writes.
#[test]
fn d01_loaded_karaoke_queen_use_belongs_to_the_card_it_was_loaded_for() {
    let db = db();
    let meilin = card(&db, "Meilin Lee - Popular Red Panda");
    let song = card(&db, "Magnificent, Marvelous");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, meilin], &[]], 0);
    g.test_ink(0, 3); // Temporary Shift 3
    let m = g.test_spawn(0, meilin, false, false).unwrap();
    assert!(g.mark_loaded_ability(m, 0, 1), "KARAOKE QUEEN is Meilin Lee's limited ability 0");
    shift_onto(&mut g, meilin, m);
    accept_all(&mut g);
    assert_eq!(slot_of(&g, meilin), m, "the second Meilin Lee is on top of the first");
    assert!(!g.test_exerted(m), "shifted onto a ready Meilin Lee, she enters ready (8.10.2)");
    sing(&mut g, song, m);
    accept_all(&mut g);
    assert_eq!(
        g.lore(0),
        5,
        "KARAOKE QUEEN (Meilin Lee - Popular Red Panda): the use loaded for the card under her is not \
         hers (6.1.13.2, 8.10.5, 5.1.1.6), so her song gains 2 lore and 3 more"
    );
}

/// Guard for the position loader's writers (passes before and after the fix): a loaded use is read
/// back for the card it was loaded for. KARAOKE QUEEN loaded as used once: Meilin Lee - Popular Red
/// Panda's song gains only its own 2 lore (6.1.13.2). Lilo - Bundled Up's EXTRA LAYERS (her
/// first-damage static 0, "the first time this character would take damage") loaded as used once
/// this turn: the next damage this opponent's turn is dealt, and Fire the Cannons! banishes her.
#[test]
fn control_loaded_uses_are_read_back_for_the_same_card() {
    let db = db();
    let meilin = card(&db, "Meilin Lee - Popular Red Panda");
    let song = card(&db, "Magnificent, Marvelous");
    let lilo = card(&db, "Lilo - Bundled Up");
    let cannons = card(&db, "Fire the Cannons!");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let m = g.test_spawn(0, meilin, false, false).unwrap();
    assert!(g.mark_loaded_ability(m, 0, 1), "KARAOKE QUEEN is Meilin Lee's limited ability 0");
    sing(&mut g, song, m);
    accept_all(&mut g);
    assert_eq!(g.lore(0), 2, "KARAOKE QUEEN was loaded as resolved this turn: only the song's 2 lore");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons], &[]], 0);
    g.test_ink(0, 1);
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    assert!(g.mark_loaded_prevention(l, 0, 1), "EXTRA LAYERS is Lilo's first-damage static 0");
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert!(!g.test_in_play(l), "EXTRA LAYERS was loaded as used this turn: Fire the Cannons! banishes Lilo");
}

/// The lockstep harness keeps one position per fingerprint (`Game::fingerprint`, whose
/// `trail_key` holds this turn's uses of limited abilities). KARAOKE QUEEN (Meilin Lee - Popular
/// Red Panda: "Once during your turn, whenever this character sings a song, gain 3 lore.") used
/// once by the Meilin Lee under a Temporary-shifted Meilin Lee, or by the Meilin Lee on top: the
/// same board, but two positions. In the first the top card's own KARAOKE QUEEN can still resolve
/// this turn, in the second it can't (6.1.13.2, 8.10.5, 5.1.1.6). Their fingerprints differ.
///
/// Now (main): both uses are one slot-and-effect record, so the two positions share a fingerprint.
#[test]
fn d01_fingerprint_tells_whose_karaoke_queen_use_it_was() {
    let db = db();
    let meilin = card(&db, "Meilin Lee - Popular Red Panda");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let build = |base_used: bool| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[meilin], &[]], 0);
        g.test_ink(0, 3); // Temporary Shift 3
        let m = g.test_spawn(0, meilin, false, false).unwrap();
        if base_used {
            assert!(g.mark_loaded_ability(m, 0, 1), "KARAOKE QUEEN is Meilin Lee's limited ability 0");
        }
        shift_onto(&mut g, meilin, m);
        accept_all(&mut g);
        assert_eq!(slot_of(&g, meilin), m, "the second Meilin Lee is on top of the first");
        if !base_used {
            assert!(g.mark_loaded_ability(m, 0, 1), "KARAOKE QUEEN is Meilin Lee's limited ability 0");
        }
        g
    };
    let (base_used, top_used) = (build(true), build(false));
    assert_eq!(base_used.summary(), top_used.summary(), "the same board");
    assert_ne!(
        base_used.fingerprint(),
        top_used.fingerprint(),
        "KARAOKE QUEEN used by the covered Meilin Lee or by the one on top: two positions (6.1.13.2, 8.10.5)"
    );
}

// ---------------------------------------------------------------------------------------------
// D07: every use of a limited ability in a turn is tracked (the 16-row limit table)
// ---------------------------------------------------------------------------------------------

/// Sixteen limited abilities of player 0 fully resolve on one song, with at most 4 copies of each
/// card (a legal Constructed deck, 1.10.1.1): four each of Dopey - Drawn to Music (DISTANT MELODY:
/// "Once during your turn, whenever you play a song, this character gets +1 ◊ this turn."), Meilin
/// Lee - Ecstatic Fan (SUPER STOKED: "... get 1 ink drop."), Lady Tremaine - Scornful Snob
/// (DELICATE SENSIBILITIES: "... you may deal 1 damage to this character. If you do, draw a card.")
/// and Abby Park - Over the Top (ROCK THE MIC: "... you may ready this character. ...", exerted so
/// the ready happens). `hand` holds the song, Magnificent, Marvelous, cast for 4 ⬡ of `ink`.
fn sixteen_limited_uses(hand: &[u16], ink: u8) -> Game {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let song = card(&db, "Magnificent, Marvelous");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
    g.test_ink(0, ink);
    for (name, exerted) in [
        ("Dopey - Drawn to Music", false),
        ("Meilin Lee - Ecstatic Fan", false),
        ("Lady Tremaine - Scornful Snob", false),
        ("Abby Park - Over the Top", true),
    ] {
        let c = card(&db, name);
        for _ in 0..4 {
            g.test_spawn(0, c, exerted, false).unwrap();
        }
    }
    play(&mut g, song);
    accept_all(&mut g);
    // All sixteen fully resolved (so each is one record of this turn's uses).
    assert_eq!(count_with(&g, 0, "Dopey - Drawn to Music", "l3"), 4, "DISTANT MELODY ×4: {:?}", board(&g, 0));
    assert_eq!(player(&g, 0)["drops"], 4, "SUPER STOKED ×4");
    assert_eq!(count_with(&g, 0, "Lady Tremaine - Scornful Snob", "|dmg1|"), 4, "DELICATE SENSIBILITIES ×4: {:?}", board(&g, 0));
    assert_eq!(count_with(&g, 0, "Abby Park - Over the Top", "|R|"), 4, "ROCK THE MIC ×4: {:?}", board(&g, 0));
    g
}

/// The seventeenth use, of a static: Lilo - Bundled Up, EXTRA LAYERS: "During each opponent's turn,
/// the first time this character would take damage, she takes no damage instead." After the sixteen
/// uses above, player 0 deals damage to the opposing Lilo twice with Fire the Cannons! ("Deal 2
/// damage to chosen character."). The first is replaced by no damage; the second is not the first
/// time this turn, so she takes 2 damage and is banished (⛉ 2). The rules set no limit on how many
/// limited abilities a game tracks.
///
/// Now (main): `limit_ok` (lab_exec.rs) finds the 16-row table full and returns true without
/// recording, so the second damage is prevented too and Lilo stays in play undamaged.
#[test]
fn d07_seventeenth_limited_use_in_a_turn_is_tracked_lilo_extra_layers() {
    let db = db();
    let song = card(&db, "Magnificent, Marvelous");
    let cannons = card(&db, "Fire the Cannons!");
    let lilo = card(&db, "Lilo - Bundled Up");
    let mut g = sixteen_limited_uses(&[song, cannons, cannons], 6);
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert!(g.test_in_play(l), "EXTRA LAYERS: the first damage this turn is replaced by none");
    assert_eq!(g.test_damage_of(l), 0, "EXTRA LAYERS: no damage the first time");
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert!(
        !g.test_in_play(l),
        "EXTRA LAYERS (Lilo - Bundled Up) already replaced damage this turn, the seventeenth limited use \
         of the turn: the second Fire the Cannons! deals 2 damage and banishes her (6.1.13.2; the rules \
         set no limit on how many uses are tracked). Lilo has {} damage",
        g.test_damage_of(l)
    );
}

/// The seventeenth use, of a triggered ability: Cruella De Vil - Style Icon, OUT OF SEASON: "Once
/// during your turn, whenever a character with cost 2 or less is banished, put the top card of your
/// deck into your inkwell facedown and exerted." After the sixteen uses above, player 0 banishes two
/// opposing Stitch - New Dog (cost 1, ⛉ 2) with Fire the Cannons!. OUT OF SEASON resolves for the
/// first banish only: one card goes into the inkwell (6.1.13.2).
///
/// Now (main): `lim_record` (lab_exec.rs) finds the 16-row table full and drops the record, so
/// `lim_used` reads 0 on the second banish and OUT OF SEASON resolves again (two cards inked).
#[test]
fn d07_seventeenth_limited_use_in_a_turn_is_tracked_cruella_out_of_season() {
    let db = db();
    let song = card(&db, "Magnificent, Marvelous");
    let cannons = card(&db, "Fire the Cannons!");
    let cruella = card(&db, "Cruella De Vil - Style Icon");
    let stitch = card(&db, "Stitch - New Dog");
    let mut g = sixteen_limited_uses(&[song, cannons, cannons], 6);
    g.test_spawn(0, cruella, false, false).unwrap();
    let a = g.test_spawn(1, stitch, false, false).unwrap();
    let b = g.test_spawn(1, stitch, false, false).unwrap();
    let ink_before = g.ink_total(0);
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(a as u16)]);
    assert!(!g.test_in_play(a), "the first Stitch - New Dog is banished");
    assert_eq!(g.ink_total(0), ink_before + 1, "OUT OF SEASON put the top card into the inkwell");
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert!(!g.test_in_play(b), "the second Stitch - New Dog is banished");
    assert_eq!(
        g.ink_total(0),
        ink_before + 1,
        "OUT OF SEASON (Cruella De Vil - Style Icon) already resolved this turn, the seventeenth limited \
         use of the turn: the second banish adds no card to the inkwell (6.1.13.2; the rules set no limit \
         on how many uses are tracked)"
    );
}

// ---------------------------------------------------------------------------------------------
// D01: an ability waiting in the bag while a card is shifted onto its card is still that card's.
// The Madrigal Family - Every Generation (Madrigal Shift 3 ⬡) is played by Dash Parr - Super
// Fast's FOLLOW ME! while the base's ability waits.
// ---------------------------------------------------------------------------------------------

/// Apply `m`, which must be offered.
fn take(g: &mut Game, m: Move, what: &str) {
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&m), "{what}: {m:?} is not offered: {moves:?}");
    g.apply(m);
}

/// Player 0's Main Phase. In play: `base` (a Madrigal character, ready); Casa Madrigal - Courtyard
/// (HEALING HOME: "Whenever a character quests while here, you may remove up to 2 damage from
/// them. Then, you may remove up to 2 damage from this location."); Dash Parr - Super Fast with 2
/// damage (FOLLOW ME!: "Whenever this character quests, you may reveal the top card of your deck.
/// If you do, you may play it. Otherwise, put it into your discard. (You pay all costs.)") and
/// Mickey Mouse - True Friend (no abilities) with 1 damage, both moved to the Courtyard (1 ⬡ each).
/// The deck is all The Madrigal Family - Every Generation, and 3 ink stays ready, for its Madrigal
/// Shift (8.10.8.1). Returns the game and the places of `base`, Dash and Mickey.
fn madrigal_courtyard(base: &str) -> (Game, u8, u8, u8) {
    let db = db();
    let fam = card(&db, "The Madrigal Family - Every Generation");
    let deck = deck_of(fam);
    let other = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &other], [&[], &[]], 0);
    g.test_ink(0, 5);
    let b = g.test_spawn(0, card(&db, base), false, false).unwrap();
    let c = g.test_spawn(0, card(&db, "Casa Madrigal - Courtyard"), false, false).unwrap();
    let d = g.test_spawn(0, card(&db, "Dash Parr - Super Fast"), false, false).unwrap();
    let k = g.test_spawn(0, card(&db, "Mickey Mouse - True Friend"), false, false).unwrap();
    g.test_damage(d, 2);
    g.test_damage(k, 1);
    take(&mut g, Move::Relocate { character: d, location: c }, "Dash moves to the Courtyard");
    take(&mut g, Move::Relocate { character: k, location: c }, "Mickey moves to the Courtyard");
    assert!(g.is_settled());
    (g, b, d, k)
}

/// Mickey Mouse - True Friend quests at the Courtyard, and HEALING HOME removes his 1 damage (the
/// location has none). The abilities that removal triggers then resolve.
fn mickey_heals(g: &mut Game, k: u8) {
    take(g, Move::Quest(k), "Mickey quests");
    take(g, Move::Choose(1), "HEALING HOME: remove damage from Mickey (yes)");
    take(g, Move::Choose(1), "HEALING HOME: remove 1");
    assert_eq!(g.test_damage_of(k), 0, "HEALING HOME removed Mickey's 1 damage");
    take(g, Move::Decline, "HEALING HOME: the location has no damage");
    assert!(g.is_settled(), "everything resolved: {:?}", g.legal().as_slice());
}

/// Dash Parr - Super Fast quests at the Courtyard: HEALING HOME and FOLLOW ME! go into the bag
/// together, and their player chooses the order (7.7.4.2): HEALING HOME first. It removes Dash's 2
/// damage, which triggers `base`'s ability ("whenever you remove 1 or more damage from one of your
/// characters"). That ability waits in the bag (7.7.3.1) while FOLLOW ME! resolves, the player's
/// choice again (7.7.4.2): it reveals The Madrigal Family - Every Generation, and the player plays
/// it with Madrigal Shift onto `base` (8.10.8.1; "You pay all costs": 3 ⬡). Then the waiting
/// ability resolves. `before` reads what that ability changes (the inkwell, the hand): unchanged
/// until then.
fn dash_shifts_the_family_onto(g: &mut Game, b: u8, d: u8, before: impl Fn(&Game) -> usize) {
    let fam = card(&db(), "The Madrigal Family - Every Generation");
    let start = before(g);
    take(g, Move::Quest(d), "Dash quests");
    // The bag holds HEALING HOME (0) and FOLLOW ME! (1).
    take(g, Move::Choose(0), "HEALING HOME first (7.7.4.2)");
    take(g, Move::Choose(1), "HEALING HOME: remove damage from Dash (yes)");
    take(g, Move::Choose(2), "HEALING HOME: remove 2");
    assert_eq!(g.test_damage_of(d), 0, "HEALING HOME removed Dash's 2 damage");
    take(g, Move::Decline, "HEALING HOME: the location has no damage");
    // The bag holds FOLLOW ME! (0) and the ability the removal triggered (1).
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "two abilities wait in the bag");
    take(g, Move::Choose(0), "FOLLOW ME! before the waiting ability (7.7.4.2)");
    assert_eq!(before(g), start, "the ability the removal triggered is still waiting");
    take(g, Move::Choose(1), "FOLLOW ME!: reveal the top card (yes)");
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(0)], "FOLLOW ME!: play it with Madrigal Shift, or not");
    assert_eq!(before(g), start, "the ability the removal triggered is still waiting");
    take(g, Move::Choose(0), "FOLLOW ME!: play The Madrigal Family - Every Generation with Madrigal Shift");
    assert!(g.is_settled(), "everything resolved: {:?}", g.legal().as_slice());
    assert_eq!(g.test_card_at(b), Some(fam), "The Madrigal Family - Every Generation is on top: {:?}", board(g, 0));
    assert_eq!(
        count_with(g, 0, "The Madrigal Family - Every Generation", "|under1|"),
        1,
        "one card (the base) is under it: {:?}",
        board(g, 0)
    );
}

/// The Madrigal Family - Every Generation, FAMILY BLESSINGS: "Once during your turn, whenever you
/// remove 1 or more damage from one of your characters, put the top card of your deck into your
/// inkwell facedown and exerted." The first Madrigal Family (M1) is in play. HEALING HOME removes
/// Dash Parr - Super Fast's damage, and M1's FAMILY BLESSINGS waits in the bag while FOLLOW ME!
/// plays a second Madrigal Family (M2) with Madrigal Shift onto M1 (8.10.8.1; the bag order is the
/// player's choice, 7.7.4.2). M1's FAMILY BLESSINGS is M1's ability: it resolves as M1's first use
/// this turn and puts a card into the inkwell. M2 doesn't gain M1's text (8.10.5, 5.1.1.6): its
/// own FAMILY BLESSINGS has never resolved, and each ability of the same name checks only its own
/// resolutions (6.1.13.2). So when HEALING HOME removes Mickey Mouse - True Friend's damage later
/// this turn, M2's FAMILY BLESSINGS puts another card into the inkwell.
///
/// Now (main and the first revision): M1's waiting use is counted against whichever card is on top
/// of its place as it resolves (main keys records by place; the first revision read the place's
/// level at resolution, M2's), so M2's FAMILY BLESSINGS later resolves with no effect.
#[test]
fn d01_family_blessings_waiting_through_a_madrigal_shift_is_the_covered_cards_use() {
    let (mut g, b, d, k) = madrigal_courtyard("The Madrigal Family - Every Generation");
    let ink = g.ink_total(0);
    dash_shifts_the_family_onto(&mut g, b, d, |g| g.ink_total(0) as usize);
    assert_eq!(
        g.ink_total(0),
        ink + 1,
        "FAMILY BLESSINGS of the first Madrigal Family (now covered) resolved from the bag: its first use \
         this turn (6.1.13.2)"
    );
    mickey_heals(&mut g, k);
    assert_eq!(
        g.ink_total(0),
        ink + 2,
        "FAMILY BLESSINGS (The Madrigal Family - Every Generation): the Madrigal Family shifted on top has \
         never resolved its own (6.1.13.2: each ability checks independently; 8.10.5 and 5.1.1.6: it doesn't \
         gain the text of the card under it), so the second removal puts another card into the inkwell"
    );
}

/// Pepa Madrigal - Calm Before the Storm, SILVER LINING: "Once during your turn, whenever you
/// remove 1 or more damage from one of your characters, draw a card." HEALING HOME removes Mickey
/// Mouse - True Friend's damage first: SILVER LINING resolves and Pepa draws a card. Then HEALING
/// HOME removes Dash Parr - Super Fast's damage, and SILVER LINING waits in the bag while FOLLOW
/// ME! plays The Madrigal Family - Every Generation with Madrigal Shift onto Pepa (8.10.8.1; the
/// bag order is the player's choice, 7.7.4.2). The waiting SILVER LINING is still Pepa's ability
/// (the card on top doesn't gain or take over her text, 8.10.5, 5.1.1.6), and "it checks to see if
/// it has fully resolved previously. If it has, it resolves with no effect" (6.1.13.2): no card is
/// drawn.
///
/// Main gets this right (its record is the place's). The first revision of this fix read the
/// record of whichever card was on top of the place as the ability resolved, The Madrigal
/// Family's, found no use and drew a second card.
#[test]
fn d01_silver_lining_already_used_stays_used_when_the_madrigal_family_is_shifted_onto_pepa() {
    let (mut g, b, d, k) = madrigal_courtyard("Pepa Madrigal - Calm Before the Storm");
    let hand = g.hand_len(0);
    mickey_heals(&mut g, k);
    assert_eq!(g.hand_len(0), hand + 1, "SILVER LINING resolved once this turn: Pepa drew a card");
    dash_shifts_the_family_onto(&mut g, b, d, |g| g.hand_len(0) as usize);
    assert_eq!(
        g.hand_len(0),
        hand + 1,
        "SILVER LINING (Pepa Madrigal - Calm Before the Storm) already resolved this turn: her waiting \
         SILVER LINING resolves with no effect after The Madrigal Family is shifted onto her (6.1.13.2; 8.10.5, \
         5.1.1.6)"
    );
}
