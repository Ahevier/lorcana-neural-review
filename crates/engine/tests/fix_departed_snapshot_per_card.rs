//! Unit departed_snapshot_per_card (known issue D03): a departed card's facts belong to that card,
//! not to the place it left.
//!
//! Rules (references/rules-2026-10.txt):
//! - 6.7.7: "If an ability or effect needs to reference a card's characteristic from when it was in
//!   play but that card isn't in play anymore, the ability or effect references the last known
//!   detail for that characteristic from before the card left play."
//! - 7.1.6: "If a card enters any other zone from play, ... that card becomes a new card." A card
//!   that later enters and leaves the same place is a different card; its facts are its own.
//! - 6.1.11: "that" refers to the specific card mentioned earlier ("the cards that were under
//!   them" are that card's pile, "him" is that Goofy).
//! - 7.7.4.2: the active player chooses which of their triggered abilities resolves first, so
//!   abilities resolved earlier can put a new card into the freed place, and take it out of play
//!   again, while another ability of the first card still waits in the bag.
//! - 6.1.6: "another" is "any card that effect or ability doesn't originate from": Alien - True
//!   Believer's HE HAS BEEN CHOSEN never returns this card (the card it became in the discard,
//!   6.1.11.1, 7.1.6), and returns any other copy, whenever that copy entered the discard.
//!
//! Rust kept one departure snapshot per slot (`Trail::gone`, `Trail::snap`, written by
//! `note_departed`), and a new card takes the lowest free slot. When a second card entered the slot
//! and left play while the first card's ability waited, the snapshot was the second card's:
//! `departed_snap` saw another card's seq and gave None (no pile, no drop flag, no last-known ¤,
//! no "cards that were under him"), `source_card` gave u16::MAX (no "this card", and
//! `frame_source_type` then called a character's ability an action), and `zt_pool` and `rc_pool`
//! read the second card through `trail.gone`. The fix keeps the earlier card's facts
//! (`Trail::older`) while its ability waits and finds them by that card's seq. In each test the
//! second card (Olaf - Friendly Snowman, no abilities) is put into the freed place and banished by
//! test helpers while the bag waits for player 0's order choice, standing for abilities resolved
//! earlier in that order (as in fix_slot_reuse_waiting_abilities.rs). Each case without the second
//! card is the control: it behaves as before the fix (`control_*`).
//!
//! `rc_pool` also took "this card" by card id: it left out the most recent copy with that name,
//! which is this card only when no other copy entered the discard after it. Two tests pin the
//! exact card with no second card through any place: two Aliens banished together by Raging Storm,
//! and another Alien put into the discard after this one.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

/// How many copies of `name` are in player `p`'s `zone` ("hand", "discard").
fn count(g: &Game, p: usize, zone: &str, name: &str) -> usize {
    names(&player(g, p)[zone]).iter().filter(|n| n.as_str() == name).count()
}

/// How many copies of `name` player `p` has in play.
fn on_board(g: &Game, p: usize, name: &str) -> usize {
    let prefix = format!("{name}|");
    names(&player(g, p)["board"]).iter().filter(|b| b.starts_with(&prefix)).count()
}

/// Apply `m`, which must be offered now.
fn step(g: &mut Game, m: Move) {
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&m), "{m:?} is not offered: {moves:?}");
    g.apply(m);
}

/// Resolve every pending decision: each "may" is accepted, otherwise the first offered choice
/// (Decline only when nothing else is offered).
fn accept_all(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| !matches!(m, Move::Decline)).unwrap_or(moves[0]);
        g.apply(m);
    }
    panic!("did not settle");
}

/// Resolve every pending decision, declining whatever can be declined.
fn decline_all(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = if moves.contains(&Move::Decline) { Move::Decline } else { moves[0] };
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

/// While an ability of the card that left `slot` waits in the bag, a new character of player 0's
/// (Olaf - Friendly Snowman) is put into that place with the top `under` cards of player 0's deck
/// under it, and is banished: a second card leaves play from the same place (7.1.6: a new card,
/// with facts of its own).
fn second_card_through(g: &mut Game, slot: u8, under: u8) {
    let olaf = card(&g.db, "Olaf - Friendly Snowman");
    let m = g.test_spawn(0, olaf, false, false).unwrap();
    assert_eq!(m, slot, "the new character takes the place the first card left");
    g.test_put_under(m, under);
    g.test_banish(m);
    assert!(!g.test_in_play(m), "the new character left play too");
}

/// Sulley & Boo - Scare Buddies (player 0, 6 ¤ 5 ⛉) with two Lilo - Making a Wish under them
/// challenges Maui - Demigod (8 ¤ 8 ⛉) and is banished, with Babyhead - Leader of Sid's Toys in
/// play, so THE POWER OF FRIENDSHIP and REPLACEMENT PARTS ("During your turn, whenever one of your
/// other characters is banished, draw a card") wait for player 0's order. With `second`, a new
/// character with two Mickey Mouse - True Friend under it enters Sulley & Boo's place and is
/// banished first; its pile goes to the same discard.
fn sulley_and_boo(second: bool) -> Game {
    let db = db();
    let sulley = card(&db, "Sulley & Boo - Scare Buddies");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let maui = card(&db, "Maui - Demigod");
    let lilo = card(&db, "Lilo - Making a Wish");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    // Player 0's deck, top first: Sulley & Boo's pile, then the new character's pile.
    let mut d0 = vec![lilo, lilo, mickey, mickey];
    d0.extend(deck_of(filler));
    let d1 = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&[], &[]], 0);
    let s = g.test_spawn(0, sulley, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, maui, true, false).unwrap();
    g.test_put_under(s, 2);
    g.apply(Move::Challenge { attacker: s, defender: foe });
    assert!(!g.test_in_play(s), "Sulley & Boo are banished in the challenge");
    assert_eq!(count(&g, 0, "discard", "Lilo - Making a Wish"), 2, "the cards under them went to the discard (5.1.1.7)");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "THE POWER OF FRIENDSHIP and REPLACEMENT PARTS wait");
    if second {
        second_card_through(&mut g, s, 2);
        assert_eq!(count(&g, 0, "discard", "Mickey Mouse - True Friend"), 2, "the new character's pile went to the discard");
    }
    accept_all(&mut g);
    g
}

/// Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished, if any
/// of the cards that were under them are character cards, you may play those characters from your
/// discard for free." "Those characters" are the cards that were under Sulley & Boo (6.1.11,
/// 6.7.7): the two Lilos are played, and the new card's pile (two Mickeys) stays in the discard
/// (7.1.6). Rust offered nothing: the snapshot of the place was the new card's, so `pr_under_left`
/// (through `departed_snap`) found no pile.
#[test]
fn power_of_friendship_plays_sulley_and_boos_own_pile_after_a_second_card_left_their_place() {
    let g = sulley_and_boo(true);
    assert_eq!(on_board(&g, 0, "Lilo - Making a Wish"), 2, "both cards that were under Sulley & Boo are played (6.1.11, 6.7.7)");
    assert_eq!(count(&g, 0, "discard", "Lilo - Making a Wish"), 0);
    assert_eq!(on_board(&g, 0, "Mickey Mouse - True Friend"), 0, "the new card's pile was never under Sulley & Boo (7.1.6)");
    assert_eq!(count(&g, 0, "discard", "Mickey Mouse - True Friend"), 2);
}

/// Goofy - Ghost of Jacob Marley (player 0, 4 ¤ 4 ⛉) with 2 cards under him challenges Maui -
/// Demigod and is banished, with Babyhead in play (GRAVE OUTCOME and REPLACEMENT PARTS wait); with
/// `second`, a new character with 1 card under it enters his place and is banished first. Player 1
/// holds 4 cards.
fn goofy(second: bool) -> Game {
    let db = db();
    let goofy = card(&db, "Goofy - Ghost of Jacob Marley");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let maui = card(&db, "Maui - Demigod");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[filler, filler, filler, filler]], 0);
    let s = g.test_spawn(0, goofy, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, maui, true, false).unwrap();
    g.test_put_under(s, 2);
    g.apply(Move::Challenge { attacker: s, defender: foe });
    assert!(!g.test_in_play(s), "Goofy is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "GRAVE OUTCOME and REPLACEMENT PARTS wait");
    if second {
        second_card_through(&mut g, s, 1);
    }
    accept_all(&mut g);
    g
}

/// Goofy - Ghost of Jacob Marley, GRAVE OUTCOME: "When this character is banished, each opponent
/// chooses and discards a card for each card that was under him." "Him" is that Goofy (6.1.11):
/// 2 cards were under him (6.7.7, `departed_state`), so player 1 discards 2, not the new card's 1.
/// Rust discarded none: `departed_state` gave None for the new card's snapshot.
#[test]
fn grave_outcome_counts_the_cards_that_were_under_goofy_after_a_second_card_left_his_place() {
    let g = goofy(true);
    assert_eq!(g.hand_len(1), 2, "2 cards were under him: player 1 discards 2 of 4 (6.1.11, 6.7.7)");
    assert_eq!(g.test_discard_len(1), 2);
}

/// A Madam Mim - Resourceful Trickster is in play (her BAUBLE GAME: "Once during your turn,
/// whenever you remove an ink drop, draw a card"); player 0 plays a second one with 7 ink and 1
/// ink drop (she costs 8, so the drop is removed to play her). BAUBLE GAME and the new Mim's UPPER
/// HAND wait for player 0's order; the new Mim is banished first, and with `second` a new
/// character enters her place and is banished too. Returns the game and the new Mim's place.
fn madam_mim(second: bool) -> (Game, u8) {
    let db = db();
    let mim = card(&db, "Madam Mim - Resourceful Trickster");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mim], &[]], 0);
    let first = g.test_spawn(0, mim, false, false).unwrap();
    g.test_ink(0, 7);
    g.test_drops(0, 1);
    play(&mut g, mim);
    let m = (0..MAX_SLOTS as u8).find(|s| *s != first && g.test_card_at(*s) == Some(mim)).expect("the new Mim is in play");
    assert_eq!(player(&g, 0)["drops"], 0, "the ink drop was removed to play her");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "BAUBLE GAME and UPPER HAND wait");
    g.test_banish(m);
    assert!(!g.test_in_play(m), "the new Mim left play before UPPER HAND resolved");
    if second {
        second_card_through(&mut g, m, 0);
    }
    accept_all(&mut g);
    (g, m)
}

/// Madam Mim - Resourceful Trickster, UPPER HAND: "When you play this character, if you removed an
/// ink drop to play her, draw 2 cards." The "if" is checked as the ability resolves (6.2.4) against
/// her, the card it names (6.1.11); how she was played stays true of her after she left play, and
/// the new card was never played with a drop (7.1.6). Hand: 0 after playing her, +1 (BAUBLE GAME),
/// +2 (UPPER HAND). Rust drew only BAUBLE GAME's card: the drop flag (`SNAP_DROP`) was read from
/// the new card's snapshot, and `departed_snap` gave None.
#[test]
fn upper_hand_still_draws_after_a_second_card_left_madam_mims_place() {
    let (g, _) = madam_mim(true);
    assert_eq!(g.hand_len(0), 3, "BAUBLE GAME draws 1 and UPPER HAND draws 2 (6.2.4, 6.1.11, 7.1.6)");
}

/// HeiHei - Persistent Presence (player 0) challenges Mickey Mouse - Inquisitive Explorer and is
/// banished, with Babyhead in play (HE'S BACK! and REPLACEMENT PARTS wait); with `second`, a new
/// character enters his place and is banished first: it is in the same discard as HeiHei.
fn heihei(second: bool) -> Game {
    let db = db();
    let heihei = card(&db, "HeiHei - Persistent Presence");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let explorer = card(&db, "Mickey Mouse - Inquisitive Explorer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, heihei, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let d = g.test_spawn(1, explorer, true, false).unwrap();
    g.apply(Move::Challenge { attacker: h, defender: d });
    assert!(!g.test_in_play(h), "HeiHei is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "HE'S BACK! and REPLACEMENT PARTS wait");
    if second {
        second_card_through(&mut g, h, 0);
        assert_eq!(count(&g, 0, "discard", "Olaf - Friendly Snowman"), 1);
    }
    accept_all(&mut g);
    g
}

/// HeiHei - Persistent Presence, HE'S BACK!: "When this character is banished in a challenge,
/// return this card from your discard to your hand." "This card" is HeiHei, in the discard
/// (7.1.6): he returns, and the new card that left his place stays in the discard. HeiHei's
/// program is `zone_source_return`, so this pins `lab_source_return` (`source_card` and
/// `source_ser`, by the ability's `Frame::src_seq`). Rust returned nothing: `source_card` gave
/// u16::MAX once the place's snapshot was the new card's, and `source_ser` gave 0.
#[test]
fn hes_back_returns_heihei_after_a_second_card_left_his_place() {
    let g = heihei(true);
    assert_eq!(count(&g, 0, "hand", "HeiHei - Persistent Presence"), 1, "this card returns to its player's hand (7.1.6)");
    assert_eq!(count(&g, 0, "discard", "HeiHei - Persistent Presence"), 0);
    assert_eq!(count(&g, 0, "hand", "Olaf - Friendly Snowman"), 0, "the new card is not 'this card'");
    assert_eq!(count(&g, 0, "discard", "Olaf - Friendly Snowman"), 1);
}

/// Tinker Bell - Giant Fairy (player 0, 4 ¤ 5 ⛉, already 4 damage) challenges Minnie Mouse -
/// Curious Adventurer (2 ¤ 2 ⛉) and both are banished, with Babyhead and Merida - Formidable
/// Archer in play and Maui - Demigod (8 ⛉) opposing, outside the challenge (PUNY PIRATE! and
/// REPLACEMENT PARTS wait); with `second`, a new character enters Tinker Bell's place and is
/// banished first. PUNY PIRATE! is accepted and Maui, the only opposing character, is chosen.
/// Returns the game and Maui's place.
fn puny_pirate(second: bool) -> (Game, u8) {
    let db = db();
    let tink = card(&db, "Tinker Bell - Giant Fairy");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let merida = card(&db, "Merida - Formidable Archer");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, tink, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    g.test_spawn(0, merida, false, false).unwrap();
    let d = g.test_spawn(1, minnie, true, false).unwrap();
    let foe = g.test_spawn(1, maui, false, false).unwrap();
    g.test_damage(s, 4);
    g.apply(Move::Challenge { attacker: s, defender: d });
    assert!(!g.test_in_play(s) && !g.test_in_play(d), "both are banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "PUNY PIRATE! and REPLACEMENT PARTS wait");
    if second {
        second_card_through(&mut g, s, 0);
    }
    accept_all(&mut g);
    (g, foe)
}

/// Tinker Bell - Giant Fairy, PUNY PIRATE!: "During your turn, whenever this character banishes
/// another character in a challenge, you may deal 2 damage to chosen opposing character." Merida -
/// Formidable Archer, STEADY AIM: "Whenever one of your actions deals damage to an opposing
/// character, deal 2 damage to that character." The 2 damage is dealt by PUNY PIRATE!, an ability
/// of Tinker Bell, a character card: "The source of an ability is normally the card or effect that
/// generates it" (1.6.1), and "Action cards don't have abilities" (6.1.1.2), so this damage is
/// never one of your actions dealing it, and the new card that left her place afterwards is not
/// its source (7.1.6). STEADY AIM doesn't trigger and Maui has 2 damage. Rust dealt 2 more:
/// `source_card` gave u16::MAX once the place's snapshot was the new card's, and
/// `frame_source_type` maps u16::MAX to an action, so `note_dealt` reported action damage.
#[test]
fn steady_aim_ignores_a_departed_characters_damage_after_a_second_card_left_its_place() {
    let (g, foe) = puny_pirate(true);
    assert_eq!(g.test_damage_of(foe), 2, "2 from PUNY PIRATE!, none from STEADY AIM (a character's ability dealt it)");
}

/// Genie - Supportive Friend (3 ¤) has Support from Ranger Plane's AIR SUPPORT ("Your characters
/// gain Support.") and quests: THREE WISHES and Support wait for player 0's order (7.7.4.2). He
/// leaves play before Support resolves; with `second`, a new character enters his place and leaves
/// too (D03's double departure from one place). Support resolves first onto Tod - All Alone (2 ¤),
/// then THREE WISHES is declined. Returns the game and Tod's place.
fn support(second: bool) -> (Game, u8) {
    let db = db();
    let genie = card(&db, "Genie - Supportive Friend");
    let plane = card(&db, "Ranger Plane");
    let tod = card(&db, "Tod - All Alone");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    g.test_spawn(0, plane, false, false).unwrap();
    let t = g.test_spawn(0, tod, false, false).unwrap();
    g.apply(Move::Quest(s));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "THREE WISHES and Support wait");
    g.test_banish(s);
    assert!(!g.test_in_play(s), "Genie left play before his Support resolved");
    if second {
        second_card_through(&mut g, s, 0);
    }
    // Support first: Tod is the only other character.
    step(&mut g, Move::Choose(1));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline], "Support offers Tod");
    step(&mut g, Move::Choose(0));
    decline_all(&mut g);
    (g, t)
}

/// Support (8.13.1): "Whenever this character quests, you may add this character's ¤ to another
/// chosen character's ¤ this turn." "This character's ¤" is Genie's last known ¤ (6.7.7), 3; the
/// new card that left his place afterwards is another card (7.1.6). Tod - All Alone gets 2 + 3.
/// Rust added 0: `source_stat` read `departed_snap`, which gave None for the new card's snapshot.
#[test]
fn support_adds_the_supporters_last_known_strength_after_a_second_card_left_its_place() {
    let (g, t) = support(true);
    assert_eq!(g.test_strength(t), 5, "Tod gets Genie's last known 3 ¤ (8.13.1, 6.7.7, 7.1.6)");
}

/// Alien - True Believer (player 0, 1 ¤ 1 ⛉) challenges Maui - Demigod and is banished, with
/// Babyhead in play (HE HAS BEEN CHOSEN and REPLACEMENT PARTS wait); with `second`, a new character
/// enters his place and is banished first. No other Alien card is in player 0's discard.
fn alien(second: bool) -> Game {
    let db = db();
    let alien = card(&db, "Alien - True Believer");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, alien, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, maui, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: foe });
    assert!(!g.test_in_play(a), "Alien is banished in the challenge");
    assert_eq!(count(&g, 0, "discard", "Alien - True Believer"), 1, "this card is in the discard");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "HE HAS BEEN CHOSEN and REPLACEMENT PARTS wait");
    if second {
        second_card_through(&mut g, a, 0);
    }
    accept_all(&mut g);
    g
}

/// Alien - True Believer, HE HAS BEEN CHOSEN: "During your turn, when this character is banished,
/// return another character card named Alien from your discard to your hand." "Another" leaves out
/// this card (6.1.6), the Alien that left play, now in the discard (7.1.6, 6.1.11.1); the new card
/// that left his place afterwards is not this card. With no other Alien in the discard nothing
/// returns. Rust returned this card itself: `rc_pool` took "this card" from `trail.gone`, which was
/// the new card once it had left the same place, so it excluded nothing.
#[test]
fn he_has_been_chosen_never_returns_this_alien_after_a_second_card_left_his_place() {
    let g = alien(true);
    assert_eq!(count(&g, 0, "hand", "Alien - True Believer"), 0, "this card is not 'another' Alien (6.1.6, 7.1.6)");
    assert_eq!(count(&g, 0, "discard", "Alien - True Believer"), 1);
}

/// How many cards are under player `p`'s `name` in play (the board summary's `under` field).
fn under_of(g: &Game, p: usize, name: &str) -> usize {
    let prefix = format!("{name}|");
    let b = names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(&prefix)).unwrap_or_else(|| panic!("no {name} in play"));
    let field = b.split('|').find_map(|f| f.strip_prefix("under")).expect("an under field");
    field.parse().unwrap()
}

/// Mickey Mouse - Bob Cratchit (player 0, 3 ¤ 2 ⛉) with two Lilo - Making a Wish under him
/// challenges Maui - Demigod and is banished, with Babyhead in play (A GIVING HEART and
/// REPLACEMENT PARTS wait); with `second`, a new character with a Mickey Mouse - True Friend under
/// it enters his place and is banished first: its pile goes to the same discard. A GIVING HEART is
/// accepted and Babyhead, the only other character of player 0's, is chosen.
fn bob_cratchit(second: bool) -> Game {
    let db = db();
    let bob = card(&db, "Mickey Mouse - Bob Cratchit");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let maui = card(&db, "Maui - Demigod");
    let lilo = card(&db, "Lilo - Making a Wish");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    // Player 0's deck, top first: Bob Cratchit's pile, then the new character's pile.
    let mut d0 = vec![lilo, lilo, mickey];
    d0.extend(deck_of(filler));
    let d1 = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&[], &[]], 0);
    let s = g.test_spawn(0, bob, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, maui, true, false).unwrap();
    g.test_put_under(s, 2);
    g.apply(Move::Challenge { attacker: s, defender: foe });
    assert!(!g.test_in_play(s), "Bob Cratchit is banished in the challenge");
    assert_eq!(count(&g, 0, "discard", "Lilo - Making a Wish"), 2, "the cards under him went to the discard (5.1.1.7)");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "A GIVING HEART and REPLACEMENT PARTS wait");
    if second {
        second_card_through(&mut g, s, 1);
        assert_eq!(count(&g, 0, "discard", "Mickey Mouse - True Friend"), 1, "the new character's pile went to the discard");
    }
    accept_all(&mut g);
    g
}

/// Mickey Mouse - Bob Cratchit, A GIVING HEART: "When this character is banished in a challenge,
/// you may put all cards that were under him under another chosen character or location of yours
/// facedown." "Him" is that Bob Cratchit (6.1.11): the cards that were under him are his two
/// Lilos, now in the discard (5.1.1.7, 6.1.11.1), and they go under Babyhead; the new card's pile
/// was never under him (7.1.6) and stays in the discard. Rust put nothing anywhere:
/// `departed_in_discard` (through `departed_snap`) found no pile once the place's snapshot was the
/// new card's, so the ability did nothing.
#[test]
fn a_giving_heart_moves_the_cards_that_were_under_bob_cratchit_after_a_second_card_left_his_place() {
    let g = bob_cratchit(true);
    assert_eq!(under_of(&g, 0, "Babyhead - Leader of Sid's Toys"), 2, "the two cards that were under him (6.1.11, 6.1.11.1)");
    assert_eq!(count(&g, 0, "discard", "Lilo - Making a Wish"), 0);
    assert_eq!(count(&g, 0, "discard", "Mickey Mouse - True Friend"), 1, "the new card's pile was never under him (7.1.6)");
}

// "Another" is not this card, wherever another copy of it is (6.1.6), with no second card through
// any place. `rc_pool` used to take the most recent copy with this card's name out of the choice
// ("this card" by card id): that is this card only when it was the last of its name to enter the
// discard. It now leaves out the card this ability's own card became in the discard, by its
// discard serial (`source_ser`; 6.1.11.1, 7.1.6), as Python compares the exact card.

/// Two Alien - True Believer of player 0's (1 ¤ 1 ⛉) are in play, and player 0 plays Raging Storm
/// ("Banish all characters.") with 8 ink during their turn: both are banished together and both
/// HE HAS BEEN CHOSEN wait for player 0's order.
fn raging_storm_two_aliens() -> Game {
    let db = db();
    let alien = card(&db, "Alien - True Believer");
    let storm = card(&db, "Raging Storm");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[storm], &[]], 0);
    let a = g.test_spawn(0, alien, false, false).unwrap();
    let b = g.test_spawn(0, alien, false, false).unwrap();
    g.test_ink(0, 8);
    play(&mut g, storm);
    assert!(!g.test_in_play(a) && !g.test_in_play(b), "Raging Storm banishes both");
    assert_eq!(count(&g, 0, "discard", "Alien - True Believer"), 2, "both are in the discard");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "both HE HAS BEEN CHOSEN wait");
    g
}

/// Alien - True Believer, HE HAS BEEN CHOSEN: "During your turn, when this character is banished,
/// return another character card named Alien from your discard to your hand." Each one's "another
/// character card named Alien" is the other Alien (6.1.6: "any card that effect or ability doesn't
/// originate from"), so whichever resolves first returns the other, and the second returns the
/// first: both end in the hand. Rust ended with 1: the first one to resolve left out the last
/// Alien to enter the discard, so it returned itself or the other by that order alone, and the
/// second then left out the only Alien left.
#[test]
fn he_has_been_chosen_returns_the_other_alien_when_both_are_banished_together() {
    // (Aliens in hand, Aliens in discard) with either HE HAS BEEN CHOSEN resolving first.
    let ends: Vec<(usize, usize)> = [0, 1]
        .into_iter()
        .map(|first| {
            let mut g = raging_storm_two_aliens();
            step(&mut g, Move::Choose(first));
            accept_all(&mut g);
            (count(&g, 0, "hand", "Alien - True Believer"), count(&g, 0, "discard", "Alien - True Believer"))
        })
        .collect();
    assert_eq!(ends, vec![(2, 0), (2, 0)], "each returns the other Alien (6.1.6), in either order");
}

/// Alien - True Believer challenges Maui - Demigod and is banished (HE HAS BEEN CHOSEN and
/// Babyhead's REPLACEMENT PARTS wait); another Alien - True Believer is put into player 0's discard
/// after him, on top. Whichever ability player 0 resolves first, HE HAS BEEN CHOSEN then asks
/// which Alien to return: only the other copy (discard position 1) is "another" card (6.1.6), not
/// this card (position 0), though this card is not the last Alien to enter the discard. Rust
/// offered position 0 only, this card, and returned it.
#[test]
fn he_has_been_chosen_offers_the_other_copy_that_entered_the_discard_after_this_alien() {
    let db = db();
    let alien = card(&db, "Alien - True Believer");
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, alien, false, false).unwrap();
    g.test_spawn(0, babyhead, false, false).unwrap();
    let foe = g.test_spawn(1, maui, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: foe });
    assert!(!g.test_in_play(a), "Alien is banished in the challenge");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "HE HAS BEEN CHOSEN and REPLACEMENT PARTS wait");
    g.test_discard(0, alien);
    assert_eq!(g.test_discard_len(0), 2, "this card, then the other copy on top");
    step(&mut g, Move::Choose(0));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1)], "only the other copy is 'another' Alien (6.1.6)");
    step(&mut g, Move::Choose(1));
    accept_all(&mut g);
    assert_eq!(count(&g, 0, "hand", "Alien - True Believer"), 1);
    assert_eq!(count(&g, 0, "discard", "Alien - True Believer"), 1);
}

// Controls: with no second card through the place, each case behaves as now (the snapshot is the
// departed card's own). They pass before and after the fix, and show each setup reaches the
// ability under test.

#[test]
fn control_he_has_been_chosen_without_a_second_card() {
    let g = alien(false);
    assert_eq!(count(&g, 0, "hand", "Alien - True Believer"), 0, "this card is not 'another' Alien");
    assert_eq!(count(&g, 0, "discard", "Alien - True Believer"), 1);
}

#[test]
fn control_power_of_friendship_without_a_second_card() {
    let g = sulley_and_boo(false);
    assert_eq!(on_board(&g, 0, "Lilo - Making a Wish"), 2, "THE POWER OF FRIENDSHIP plays both Lilos");
}

#[test]
fn control_grave_outcome_without_a_second_card() {
    let g = goofy(false);
    assert_eq!(g.hand_len(1), 2, "GRAVE OUTCOME: player 1 discards 2");
}

#[test]
fn control_upper_hand_without_a_second_card() {
    let (g, _) = madam_mim(false);
    assert_eq!(g.hand_len(0), 3, "BAUBLE GAME draws 1, UPPER HAND draws 2");
}

#[test]
fn control_hes_back_without_a_second_card() {
    let g = heihei(false);
    assert_eq!(count(&g, 0, "hand", "HeiHei - Persistent Presence"), 1, "HE'S BACK! returns HeiHei");
    assert_eq!(count(&g, 0, "discard", "HeiHei - Persistent Presence"), 0);
}

#[test]
fn control_steady_aim_without_a_second_card() {
    let (g, foe) = puny_pirate(false);
    assert_eq!(g.test_damage_of(foe), 2, "PUNY PIRATE! deals 2; no STEADY AIM on a character's ability");
}

#[test]
fn control_support_without_a_second_card() {
    let (g, t) = support(false);
    assert_eq!(g.test_strength(t), 5, "Support adds Genie's last known 3 ¤");
}

#[test]
fn control_a_giving_heart_without_a_second_card() {
    let g = bob_cratchit(false);
    assert_eq!(under_of(&g, 0, "Babyhead - Leader of Sid's Toys"), 2, "A GIVING HEART moves both cards under Babyhead");
    assert_eq!(count(&g, 0, "discard", "Lilo - Making a Wish"), 0);
}
