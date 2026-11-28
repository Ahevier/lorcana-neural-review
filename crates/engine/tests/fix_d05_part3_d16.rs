//! Unit d05_part3_d16 (known issues D05, part (3) of its recognise, and D16): latent paths where a
//! card's slot is read for the card itself after that card left play and a new card took the slot.
//!
//! Rules (references/rules-2026-10.txt):
//! - 7.1.6: "If a card enters any other zone from play, ... that card becomes a new card."
//! - 6.1.6: "another"/"other" "refers to any card that effect or ability doesn't originate from".
//! - 6.7.7: an ability that needs a characteristic of a card that isn't in play anymore uses "the
//!   last known detail for that characteristic from before the card left play".
//! - 7.7.4.2: the active player chooses which of their triggered abilities resolves first, so a
//!   card can leave play, and a new card take its slot (`free_slot`), while an ability waits.
//! - 8.13.1: Support "means 'Whenever this character quests, you may add this character's ¤ to
//!   another chosen character's ¤ this turn.'"
//! - 6.2.7.1: a floating triggered ability exists for its duration; "whenever the condition ... is
//!   met, an instance of that triggered ability is added to the bag".
//! - 5.1.1.6, 8.10.5: a card on top of another doesn't gain its text.
//!
//! No Core sequence reaches these paths (known-issues D05 (3), D16): the tests put the new card into
//! the slot with the test helpers (`test_banish`, `test_spawn`) while the ability waits, or use a
//! copy of the card database whose edit each test names.

use std::sync::Arc;

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Apply `m`, which must be offered now.
fn step(g: &mut Game, m: Move) {
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&m), "{m:?} is not offered: {moves:?}");
    g.apply(m);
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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

// ---- D16 and D05 (3), first site: a native ability's program is its own card's. ----

/// Taran - Pig Keeper (5 ¤) has printed Support and FOLLOW THE PIG ("Whenever this character
/// quests, you may return a character card named Hen Wen from your discard to your hand"). He
/// quests; both wait in the bag (7.7.4.2) and he leaves play. Support still resolves (only Vanish
/// leaves the bag with its card, 8.14.2) and adds his last known 5 ¤ (8.13.1, 6.7.7): Tod - All
/// Alone (2 ¤) has 7. `resolve_bag_index` took Support's program from `ctx_card` (0 for a quest,
/// another card's abilities) once the slot was empty, so Support did nothing.
#[test]
fn d16_printed_support_resolves_after_the_supporter_left_play() {
    let db = db();
    let taran = card(&db, "Taran - Pig Keeper");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, taran, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    g.apply(Move::Quest(s));
    // The bag holds FOLLOW THE PIG, then Support.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)]);
    g.test_banish(s);
    assert_eq!(g.test_card_at(s), None, "Taran left play before his Support resolved");
    step(&mut g, Move::Choose(1));
    // Support: another chosen character (Tod, the only character), or nobody.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline], "Support asks for its character");
    step(&mut g, Move::Choose(0));
    settle(&mut g);
    assert_eq!(g.test_strength(t), 7, "Tod gets Taran's last known 5 ¤ (6.7.7)");
}

/// The same, with a new card in Taran's place: Kevin - Flightless Bird (1 ¤, no Support) is put
/// into the slot Taran left. Support is still Taran's (his program, 7.1.6: Kevin is a new card
/// with his own abilities), Kevin is another character (6.1.6) and gets Taran's last known 5 ¤,
/// not his own 1. `resolve_bag_index` took the program from the card in the slot, Kevin, who has
/// no native ability, so Support did nothing.
#[test]
fn d16_printed_support_resolves_after_a_new_card_took_the_supporters_place() {
    let db = db();
    let taran = card(&db, "Taran - Pig Keeper");
    let tod = card(&db, "Tod - All Alone");
    let kevin = card(&db, "Kevin - Flightless Bird");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, taran, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    g.apply(Move::Quest(s));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)]);
    g.test_banish(s);
    let k = g.test_spawn(0, kevin, false, false).unwrap();
    assert_eq!(k, s, "Kevin is in the place Taran left");
    step(&mut g, Move::Choose(1));
    // Support: Kevin (choice 0) or Tod (choice 1), or nobody.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1), Move::Decline], "Kevin is offered");
    step(&mut g, Move::Choose(0));
    settle(&mut g);
    assert_eq!(g.test_strength(k), 6, "Kevin gets Taran's last known 5 ¤, not his own 1");
    assert_eq!(g.test_strength(t), 2, "Tod is unchanged");
}

/// Control: Taran's Support resolves while he is still in play: Tod gets his 5 ¤, as before.
#[test]
fn control_printed_support_from_a_supporter_still_in_play() {
    let db = db();
    let taran = card(&db, "Taran - Pig Keeper");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, taran, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    g.apply(Move::Quest(s));
    step(&mut g, Move::Choose(1));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline]);
    step(&mut g, Move::Choose(0));
    settle(&mut g);
    assert_eq!(g.test_card_at(s), Some(taran));
    assert_eq!(g.test_strength(t), 7, "Tod gets Taran's 5 ¤");
}

// ---- D05 (3), second site: a static's own card is the card in its slot. ----

/// A copy of the database gives Woody - Waiting for a Friend (a vanilla Toy) Pizza Planet -
/// Spaceport's YOU ARE CLEAR TO ENTER made global and "other": "Your other Toy characters can move
/// to locations for free" (no Core card has a `move_payment` static with "other"). Arthur -
/// Merlin's Assistant's MAGICAL TRAVEL waits on its "may"; Arthur leaves play and Woody is put
/// into his slot. Woody's static leaves Woody out (6.1.6: he is the card it originates from), so
/// moving him to Zootopia - Tundratown costs its 1 ⬡, while Buzz Lightyear - Space Ranger, one of
/// his other Toy characters, moves for free. `lab_move_cost` judged Woody's "other" against the
/// resolving ability's card (Arthur, `live_src`), so Woody's own static reached him too.
#[test]
fn d05_3_a_new_cards_own_static_is_about_itself_while_an_ability_resolves() {
    let mut copy = (*db()).clone();
    let pizza = card(&copy, "Pizza Planet - Spaceport");
    let woody = card(&copy, "Woody - Waiting for a Friend");
    let plab = copy.lab.cards[copy.cards[pizza as usize].lab_ix as usize];
    let st_ix = (plab.statics..plab.statics + plab.n_statics as u16)
        .find(|&i| copy.lab.statics[i as usize].kind == 10)
        .expect("YOU ARE CLEAR TO ENTER is a move_payment static");
    let mut st = copy.lab.statics[st_ix as usize];
    assert_eq!(st.scope, 0, "the location's own static");
    assert_ne!(st.filt, 0, "it has a Toy filter");
    let mut filt = copy.lab.filts[st.filt as usize];
    assert_eq!(filt.other, 0);
    filt.other = 1;
    copy.lab.filts.push(filt);
    st.filt = (copy.lab.filts.len() - 1) as u16;
    st.scope = 1;
    copy.lab.statics.push(st);
    let wix = copy.cards[woody as usize].lab_ix as usize;
    assert_eq!(copy.lab.cards[wix].n_statics, 0, "Woody - Waiting for a Friend has no static");
    copy.lab.cards[wix].statics = (copy.lab.statics.len() - 1) as u16;
    copy.lab.cards[wix].n_statics = 1;
    let db = Arc::new(copy);

    let arthur = card(&db, "Arthur - Merlin's Assistant");
    let tundra = card(&db, "Zootopia - Tundratown");
    let buzz = card(&db, "Buzz Lightyear - Space Ranger");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[arthur], &[]], 0);
    g.test_ink(0, 3);
    let loc = g.test_spawn(0, tundra, false, false).unwrap();
    let b = g.test_spawn(0, buzz, false, false).unwrap();
    play(&mut g, arthur);
    let a = slot_of(&g, arthur);
    assert!(!g.is_settled() && g.legal().as_slice().contains(&Move::Decline), "MAGICAL TRAVEL waits on its may");
    g.test_banish(a);
    let w = g.test_spawn(0, woody, false, false).unwrap();
    assert_eq!(w, a, "Woody is in the place Arthur left");
    assert_eq!(g.test_move_cost(0, b, loc), 0, "Buzz is one of Woody's other Toy characters: free");
    assert_eq!(g.test_move_cost(0, w, loc), 1, "Woody's own static leaves him out: Tundratown's 1 ⬡");
    // Control: with no ability resolving, the same.
    settle(&mut g);
    assert_eq!(g.test_card_at(w), Some(woody));
    assert_eq!(g.test_move_cost(0, b, loc), 0);
    assert_eq!(g.test_move_cost(0, w, loc), 1);
}

// ---- D05 (3), third site: a floating ability is its own card's, not its slot's. ----

/// The floating ability Yama - Notorious Criminal's KEEP 'EM COMING makes ("Whenever one of your
/// characters challenges another character this turn, get 1 ink drop"), in a copy of the database
/// made a "this character" listener: "Whenever this character challenges ...". Yama makes it and
/// leaves play; Tod - All Alone is put into his slot and challenges. Tod is a new card (7.1.6), not
/// the card the ability came from, so it doesn't trigger (6.2.7.1). The float's source was a bare
/// slot, so Tod's challenge was taken for Yama's. Control: Yama's own challenge triggers it.
#[test]
fn d05_3_a_floating_ability_never_listens_to_a_new_card_in_its_cards_slot() {
    let mut copy = (*db()).clone();
    let yama = card(&copy, "Yama - Notorious Criminal");
    let ylab = copy.lab.cards[copy.cards[yama as usize].lab_ix as usize];
    let eff = copy.lab.effects[ylab.effects as usize];
    let spawn = (eff.ops..eff.ops + eff.nops)
        .map(|i| copy.lab.ops[i as usize])
        .find(|op| format!("{:?}", op.kind) == "SpawnTrigger")
        .expect("KEEP 'EM COMING makes a floating ability");
    let float = copy.lab.reveals[spawn.ext as usize].spawn_eff as usize;
    assert_eq!((copy.lab.effects[float].listen.self_only, copy.lab.effects[float].listen.other), (0, 0));
    copy.lab.effects[float].listen.self_only = 1;
    let db = Arc::new(copy);

    let tod = card(&db, "Tod - All Alone");
    let kevin = card(&db, "Kevin - Flightless Bird");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 6);
    let y = g.test_spawn(0, yama, false, false).unwrap();
    let d = g.test_spawn(1, kevin, true, false).unwrap();
    activate(&mut g, y);
    settle(&mut g);
    assert_eq!(g.ink_drops(0), 0);

    let mut control = g.clone();
    control.apply(Move::Challenge { attacker: y, defender: d });
    settle(&mut control);
    assert_eq!(control.ink_drops(0), 1, "control: Yama's own challenge triggers it");

    g.test_banish(y);
    let t = g.test_spawn(0, tod, false, false).unwrap();
    assert_eq!(t, y, "Tod is in the place Yama left");
    g.apply(Move::Challenge { attacker: t, defender: d });
    settle(&mut g);
    assert_eq!(g.ink_drops(0), 0, "Tod is not the character the floating ability is about");
}

/// The instance a floating ability puts in the bag is about its own card (`Frame::src_seq`). In a
/// copy of the database, KEEP 'EM COMING's floating ability banishes "him" instead (the op of Abu -
/// Wise Sultan's RULER FOR A DAY, "banish him"). Yama makes it and leaves play; Tod - All Alone is
/// put into his slot and challenges, which triggers it (Tod is one of your characters). "Him" is
/// Yama, who is gone: nothing is banished (7.1.6). `push_bag` took the `Perm::seq` of the card in
/// the slot, Tod, so he was banished as "him". Control: with Yama in play, his own challenge
/// banishes him.
#[test]
fn d05_3_a_floating_abilitys_instance_is_about_its_own_card() {
    let mut copy = (*db()).clone();
    let yama = card(&copy, "Yama - Notorious Criminal");
    let ylab = copy.lab.cards[copy.cards[yama as usize].lab_ix as usize];
    let eff = copy.lab.effects[ylab.effects as usize];
    let spawn = (eff.ops..eff.ops + eff.nops)
        .map(|i| copy.lab.ops[i as usize])
        .find(|op| format!("{:?}", op.kind) == "SpawnTrigger")
        .expect("KEEP 'EM COMING makes a floating ability");
    let float = copy.lab.reveals[spawn.ext as usize].spawn_eff as usize;
    let banish_him = copy.lab.ops.iter().copied().find(|op| format!("{:?}", op.kind) == "BanishSource").expect("a banish-him op");
    let fe = copy.lab.effects[float];
    assert_eq!(fe.nops, 1, "the floating ability has one op");
    copy.lab.ops[fe.ops as usize] = banish_him;
    let db = Arc::new(copy);

    let tod = card(&db, "Tod - All Alone");
    let kevin = card(&db, "Kevin - Flightless Bird");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 6);
    let y = g.test_spawn(0, yama, false, false).unwrap();
    let d = g.test_spawn(1, kevin, true, false).unwrap();
    activate(&mut g, y);
    settle(&mut g);

    let mut control = g.clone();
    control.apply(Move::Challenge { attacker: y, defender: d });
    settle(&mut control);
    assert_eq!(control.test_card_at(y), None, "control: Yama's own challenge banishes him");

    g.test_banish(y);
    let t = g.test_spawn(0, tod, false, false).unwrap();
    assert_eq!(t, y, "Tod is in the place Yama left");
    g.apply(Move::Challenge { attacker: t, defender: d });
    settle(&mut g);
    assert_eq!(g.test_card_at(t), Some(tod), "Tod is not 'him': he stays in play");
}

// ---- D05 (3), sites 4 and 5: which card of a stack a history row is about. ----
//
// No Core sequence reaches these (searched; see the unit report): the Core "another" / "this
// character" history readers are the Travelers' and Lady Tremaine - Sinister Socialite's quest
// abilities, the two Judy Hopps' play abilities and Willie the Giant's static. No ability a quest of
// theirs triggers can Shift onto them (the instructions that Shift as they resolve are Syndrome -
// Out for Revenge's, Rapunzel & Flynn Rider - Unlikely Pair's FRESH START and Metamorphosis); a play
// ability can wait while a Shift lands (Coconut Basket's trigger, then FRESH START after a discard),
// but there the old reading and the interim one gave the same count. The tests shift with
// `test_shift_onto` while the ability waits, as those instructions would.

fn ink_count(g: &Game, p: usize) -> i64 {
    g.summary()["players"][p]["ink"].as_i64().unwrap()
}

/// Site 5, the interim reading (a): an ability whose card had a card shifted onto it while it
/// waited reads "this character" as the stack (the main session's choice for Alex, consistent with
/// B26; an open question, not a ruling). Judy Hopps - Day Camp Instructor's LEND A PAW: "When you
/// play this character, if you played another character this turn, you may put the top card of
/// your deck into your inkwell facedown and exerted." She is played; LEND A PAW waits with Coconut
/// Basket's ability ("Whenever you play a character, you may remove up to 2 damage from chosen
/// character", 7.7.4.2), and Judy Hopps - Always Vigilant is shifted onto her. Both plays are this
/// character's, the stack's, so no other character was played: no card is inked. The old reading
/// took the top card for the source and counted Day Camp Instructor's own play as another
/// character's: a card was inked. Control: a character played before her is another character.
#[test]
fn d05_3_site5_a_covered_cards_ability_reads_this_character_as_the_stack() {
    let db = db();
    let instructor = card(&db, "Judy Hopps - Day Camp Instructor");
    let vigilant = card(&db, "Judy Hopps - Always Vigilant");
    let basket = card(&db, "Coconut Basket");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for earlier in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[instructor, tod], &[]], 0);
        g.test_ink(0, 6);
        g.test_spawn(0, basket, false, false).unwrap();
        if earlier {
            play(&mut g, tod);
            settle(&mut g);
        }
        play(&mut g, instructor);
        let a = slot_of(&g, instructor);
        assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)], "LEND A PAW and Coconut Basket's ability wait");
        g.test_shift_onto(0, vigilant, a);
        assert_eq!(g.test_card_at(a), Some(vigilant), "Always Vigilant is on top of Day Camp Instructor");
        settle(&mut g);
        assert_eq!(ink_count(&g, 0), 6 + earlier as i64, "earlier {earlier}: a card is inked only for another character played");
    }
}

/// The two-Yama sequence (review of dfd3baa, must-fix): a floating ability's own card that left
/// play keeps its facts while the float can still trigger (6.7.7, `departure_read`), so they count
/// among the departures kept (`note_departed`'s bound). Two Yama - Notorious Criminal each make KEEP
/// 'EM COMING ("Whenever one of your characters challenges another character this turn, get 1 ink
/// drop"); each leaves play, and a character is put into each one's place and leaves play again,
/// all in one turn. The engine stopped there ("D03: 2 earlier departures kept"). Both floating
/// abilities still trigger: a challenge gets 2 ink drops (6.2.7.1).
#[test]
fn d05_3_two_float_sources_leave_and_their_places_are_refilled() {
    let db = db();
    let yama = card(&db, "Yama - Notorious Criminal");
    let tod = card(&db, "Tod - All Alone");
    let kevin = card(&db, "Kevin - Flightless Bird");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 12);
    let a = g.test_spawn(0, yama, false, false).unwrap();
    let b = g.test_spawn(0, yama, false, false).unwrap();
    activate(&mut g, a);
    settle(&mut g);
    activate(&mut g, b);
    settle(&mut g);
    g.test_banish(a);
    let t = g.test_spawn(0, tod, false, false).unwrap();
    assert_eq!(t, a, "Tod is in the place the first Yama left");
    g.test_banish(t);
    g.test_banish(b);
    let t0 = g.test_spawn(0, tod, false, false).unwrap();
    let t1 = g.test_spawn(0, tod, false, false).unwrap();
    assert_eq!((t0, t1), (a, b), "Tods fill both places");
    g.test_banish(t1);
    settle(&mut g);
    let d = g.test_spawn(1, kevin, true, false).unwrap();
    g.apply(Move::Challenge { attacker: t0, defender: d });
    settle(&mut g);
    assert_eq!(g.ink_drops(0), 2, "both floating abilities trigger");
}

/// Site 4. Meilin Lee - Popular Red Panda quests; a copy of her is Temporary-shifted onto her and
/// returns to the hand (8.10.8.5), so she is on top again, the same card that never left play
/// (5.1.1.5), and the copy is a new card in the hand (7.1.6). She is readied and quests again. The
/// copy's rows are a card's that has left play, so they are neither hers nor "this character's",
/// whichever reading applies to a Shift onto her (7.1.6): "another character played this turn" is
/// the copy's play: 1; "another character quested this turn" is none, both quests are hers: 0;
/// "this character was played this turn": no: 0. Marks were kept per card id, so her rows after the
/// return took the copy's mark: the copy's play was left out as hers and her first quest counted as
/// another's; and "this character" counted every row of the stack, the copy's play too.
#[test]
fn d05_3_site4_rows_before_and_after_a_temporary_return_are_told_apart() {
    let db = db();
    let popular = card(&db, "Meilin Lee - Popular Red Panda");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, popular, false, false).unwrap();
    g.apply(Move::Quest(a));
    settle(&mut g);
    g.test_shift_onto(0, popular, a);
    settle(&mut g);
    assert_eq!(g.test_history_count(a, "played", true, false), 0, "before the return: the copy on top played, her play is none");
    g.test_temporary_return_now(a);
    settle(&mut g);
    assert_eq!(g.test_card_at(a), Some(popular), "she is on top again");
    assert_eq!(g.hand_len(0), 1, "the copy is in the hand");
    g.test_ready(a);
    g.apply(Move::Quest(a));
    settle(&mut g);
    assert_eq!(g.test_history_count(a, "played", true, false), 1, "another character played: the copy");
    assert_eq!(g.test_history_count(a, "quested", true, false), 0, "another character quested: none, both quests are hers");
    assert_eq!(g.test_history_count(a, "played", false, true), 0, "this character played this turn: no");
    assert_eq!(g.test_history_count(a, "quested", false, true), 2, "this character quested twice");
}

/// Control for the stack convention: Mickey Mouse - Brave Little Prince shifted onto Mickey Mouse -
/// Experienced Traveler, who quested first. For the card on top, "this character" still counts the
/// rows the stack kept from the card it was shifted onto (the Traveler's quest), and "another"
/// still leaves out only its own play.
#[test]
fn control_the_top_card_keeps_the_stacks_rows() {
    let db = db();
    let traveler = card(&db, "Mickey Mouse - Experienced Traveler");
    let prince = card(&db, "Mickey Mouse - Brave Little Prince");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, traveler, false, false).unwrap();
    g.apply(Move::Quest(a));
    settle(&mut g);
    g.test_shift_onto(0, prince, a);
    settle(&mut g);
    assert_eq!(g.test_history_count(a, "quested", false, true), 1, "the stack's quest is the top card's too");
    assert_eq!(g.test_history_count(a, "played", false, true), 1, "its own play");
    assert_eq!(g.test_history_count(a, "played", true, false), 0, "no other character played");
}

/// `stack_read()` is the one switch for site 5's reading: `live_src` (every "this card / this
/// character" read of a resolving ability) asks it as well as `hist_count`. Arthur - Merlin's
/// Assistant's MAGICAL TRAVEL waits on its "may", and a card is shifted onto him (the test helper
/// checks no name). Under reading (a), today's, the stack is still his card: live. Under reading
/// (b) the card on top covers him and he isn't in play (5.1.1.8): not live. Before the Shift he is
/// live under both.
#[test]
fn d05_3_stack_read_is_live_srcs_switch_too() {
    let db = db();
    let arthur = card(&db, "Arthur - Merlin's Assistant");
    let tundra = card(&db, "Zootopia - Tundratown");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[arthur], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, tundra, false, false).unwrap();
    play(&mut g, arthur);
    let a = slot_of(&g, arthur);
    assert!(!g.is_settled() && g.legal().as_slice().contains(&Move::Decline), "MAGICAL TRAVEL waits on its may");
    assert_eq!((g.test_live_src_with(a, true), g.test_live_src_with(a, false)), (true, true), "his own card, not covered");
    g.test_shift_onto(0, tod, a);
    assert_eq!(g.test_card_at(a), Some(tod), "a card is on top of Arthur");
    assert!(g.test_live_src_with(a, true), "reading (a): the stack is his card");
    assert!(!g.test_live_src_with(a, false), "reading (b): the covered card isn't in play");
}

/// `begin_lab_from`'s condition check names the ability's own card (`Frame::src_lim`), under either
/// reading of a Shift. Judy Hopps - Day Camp Instructor is played with no other character; LEND A
/// PAW ("When you play this character, if you played another character this turn, you may put the
/// top card of your deck into your inkwell facedown and exerted") and Coconut Basket's CONSIDER THE
/// COCONUT wait, and either resolves first (7.7.4.2). Her play is her own (6.1.6): no card is inked.
/// The check used to keep the last frame's name: with Coconut Basket's ability resolved first, her
/// play read as another character's and a card was inked.
#[test]
fn d05_3_the_condition_check_names_the_abilitys_own_card() {
    let db = db();
    let instructor = card(&db, "Judy Hopps - Day Camp Instructor");
    let basket = card(&db, "Coconut Basket");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for first in [Move::Choose(0), Move::Choose(1)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[instructor], &[]], 0);
        g.test_ink(0, 6);
        g.test_spawn(0, basket, false, false).unwrap();
        play(&mut g, instructor);
        assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)], "LEND A PAW and CONSIDER THE COCONUT wait");
        step(&mut g, first);
        settle(&mut g);
        assert_eq!(ink_count(&g, 0), 6, "{first:?} first: no other character was played, nothing is inked");
    }
}

/// A copy of the database where Yama - Notorious Criminal's KEEP 'EM COMING makes a floating ability
/// that listens to a card entering a discard pile (a cardless event: the card isn't in play), with
/// no filter, as "this character" (`self_only`) or "other" (`other`). The Torn Corner's listener
/// gives the event bits.
fn yama_discard_float(self_only: u8, other: u8) -> Arc<CardDb> {
    let mut copy = (*db()).clone();
    let torn = card(&copy, "The Torn Corner");
    let tlab = copy.lab.cards[copy.cards[torn as usize].lab_ix as usize];
    let bits = (0..tlab.n_effects as u16)
        .map(|i| copy.lab.effects[(tlab.effects + i) as usize].listen.bits)
        .find(|b| *b != 0)
        .expect("The Torn Corner listens to a card entering its discard");
    let yama = card(&copy, "Yama - Notorious Criminal");
    let ylab = copy.lab.cards[copy.cards[yama as usize].lab_ix as usize];
    let eff = copy.lab.effects[ylab.effects as usize];
    let spawn = (eff.ops..eff.ops + eff.nops)
        .map(|i| copy.lab.ops[i as usize])
        .find(|op| format!("{:?}", op.kind) == "SpawnTrigger")
        .expect("KEEP 'EM COMING makes a floating ability");
    let float = copy.lab.reveals[spawn.ext as usize].spawn_eff as usize;
    let l = &mut copy.lab.effects[float].listen;
    l.bits = bits;
    l.side = 0;
    l.self_only = self_only;
    l.other = other;
    l.filt = 0;
    l.other_type = 0;
    l.has_other = 0;
    l.other_filt = 0;
    Arc::new(copy)
}

/// Yama with the float, Tod - All Alone beside him and Captain Hook - Concerned Captain (9/9, no text)
/// exerted across the table. If `yama_leaves`, Yama is banished first (his own card enters the
/// discard: a cardless event). Then Tod challenges Captain Hook and is banished, so his card enters
/// the discard too, and the bag resolves what waits. The ink drops the float gave.
fn yama_float_drops(db: &Arc<CardDb>, yama_leaves: bool) -> u8 {
    let yama = card(db, "Yama - Notorious Criminal");
    let tod = card(db, "Tod - All Alone");
    let hook = card(db, "Captain Hook - Concerned Captain");
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 6);
    let y = g.test_spawn(0, yama, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    let d = g.test_spawn(1, hook, true, false).unwrap();
    activate(&mut g, y);
    settle(&mut g);
    if yama_leaves {
        g.test_banish(y);
    }
    g.apply(Move::Challenge { attacker: t, defender: d });
    settle(&mut g);
    assert_eq!(g.test_card_at(t), None, "Tod was banished in the challenge");
    assert_eq!(g.test_card_at(d), Some(hook), "Captain Hook stays");
    g.ink_drops(0)
}

/// `queue_floats`' `listen_ok_not_self` (review of dfd3baa, should-fix 1, done there). Rule 7.1.6:
/// once the floating ability's own card has left play, no event is that card's. Its "this
/// character" listener reads its card as no slot (EMPTY), and a card entering a discard has no slot
/// either; `listen_ok` reads EMPTY = EMPTY as the same card (as a card's own "this card" listener in
/// the discard needs), so the float triggered: on Yama's own card entering the discard and on Tod's.
/// It triggers on neither. Control: while Yama is in play, Tod's card entering the discard isn't his.
#[test]
fn d05_3_a_departed_floats_this_character_listener_ignores_a_cardless_event() {
    let db = yama_discard_float(1, 0);
    assert_eq!(yama_float_drops(&db, false), 0, "control: Tod's card isn't Yama's");
    assert_eq!(yama_float_drops(&db, true), 0, "Yama gone: no event is his");
}

/// The mirror case, as the engine reads it today (recorded as latent: no Core float has an "other"
/// listener). While Yama is in play, Tod's card entering the discard is another card's: the float
/// triggers. Once Yama has left play, the same EMPTY = EMPTY reading takes a cardless event for his,
/// so his "other" listener rejects it.
#[test]
fn d05_3_a_departed_floats_other_listener_rejects_a_cardless_event_today() {
    let db = yama_discard_float(0, 1);
    assert_eq!(yama_float_drops(&db, false), 1, "Yama in play: Tod's card is another card");
    assert_eq!(yama_float_drops(&db, true), 0, "Yama gone: rejected, as recorded");
}
