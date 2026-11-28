//! Unit d05_occupancy_reads (D05, the rest: the occupancy-only reads of a source slot, and the
//! lasting permission tied to an item's slot): a card put into the slot of a card that left play is
//! a new card, never "this card", and it is one of the "other" cards.
//!
//! Rules (references/rules-2026-10.txt):
//! - 7.1.6: "If a card enters any other zone from play, all gained effects, damage, and other
//!   gained characteristics are removed, and that card becomes a new card."
//! - 6.1.6: "another"/"other" "refers to any card that effect or ability doesn't originate from".
//! - 6.1.11, 6.1.11.1: "that" card is the specific card the text named; once it has changed zones,
//!   the part of the effect looking for it there fails.
//! - 6.1.5.1: "[A] to [B]": "If [A] can't be completely performed, the effect can't continue in
//!   sequence."
//! - 7.7.4.2: the active player chooses which of their triggered abilities resolves first, so a
//!   card can leave play, and another card take its slot, while an ability of the first waits.
//! - 4.7.1, 4.7.3.1: a move chooses the character that moves and the location.
//!
//! Rust keeps a card in play by its slot and gives a new card of either player the lowest free
//! slot (`free_slot`). The bag remembers the source's `Perm::seq` (`Frame::src_seq`, `live_src`,
//! c7520cb); the sites pinned here read the source slot by occupancy alone. Each test runs its
//! control first: the same sequence with the slot left alone.
//!
//! The common sequence: the card's ability and a second ability both wait in the bag
//! (`legal() == [Choose(0), Choose(1)]`); the card leaves play (`test_banish`) and a new card is
//! put into play (`test_spawn`), taking the same slot; then the bag resolves. The Black Cauldron's
//! case is a lasting permission instead: no ability waits, the item's slot is refilled the same
//! turn.

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("may" is accepted, an optional
/// "up to 1 other" is declined, a pick takes the lowest slot), and return every decision offered.
fn settle(g: &mut Game) -> Vec<Vec<Move>> {
    settle_taking(g, &[], Move::Decline)
}

/// `settle`, except that a decision offering exactly `when` is answered with `take`.
fn settle_taking(g: &mut Game, when: &[Move], take: Move) -> Vec<Vec<Move>> {
    let mut seen = Vec::new();
    for _ in 0..64 {
        if g.is_settled() {
            return seen;
        }
        let l = g.legal().as_slice().to_vec();
        g.apply(if l.as_slice() == when { take } else { l[0] });
        seen.push(l);
    }
    panic!("did not settle");
}

/// The first decision of each waiting ability, taking the bag in either order (`Choose(0)` or
/// `Choose(1)` first), on copies of `g`.
fn first_decisions(g: &Game) -> Vec<Vec<Move>> {
    TWO_WAIT
        .iter()
        .map(|m| {
            let mut h = g.clone();
            h.apply(*m);
            h.legal().as_slice().to_vec()
        })
        .collect()
}

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

/// The board entry (`summary`) of the card named `name` on player `p`'s board.
fn entry(g: &Game, p: usize, name: &str) -> String {
    let board = names(&player(g, p)["board"]);
    board.iter().find(|b| b.starts_with(&format!("{name}|"))).cloned().unwrap_or_else(|| panic!("{name} is not on the board: {board:?}"))
}

/// The number of cards under that card (the entry's `underN`).
fn under_of(g: &Game, p: usize, name: &str) -> usize {
    let e = entry(g, p, name);
    let field = e.split('|').find(|f| f.starts_with("under")).expect("an under field");
    field["under".len()..].parse().unwrap()
}

/// That card's ◊ now (the entry's last field, `s…w…l…`).
fn lore_of(g: &Game, p: usize, name: &str) -> i64 {
    let e = entry(g, p, name);
    let last = e.split('|').last().unwrap();
    last[last.rfind('l').unwrap() + 1..].parse().unwrap()
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

const TWO_WAIT: &[Move] = &[Move::Choose(0), Move::Choose(1)];

/// lab_reveal.rs `mv_characters` (`mv_self`). Arthur - Merlin's Assistant, MAGICAL TRAVEL: "When
/// you play this character, you may move him to a location for free."
///
/// Arthur is played with Coconut Basket in play (CONSIDER THE COCONUT: "Whenever you play a
/// character, you may remove up to 2 damage from chosen character"), so both abilities wait for
/// player 0's choice (7.7.4.2). Arthur leaves play and Mickey Mouse - True Friend (player 0's) is
/// put into his slot first. "Him" is Arthur, who left play (7.1.6): accepting moves no character,
/// and Mickey stays where he is. Rust moved the card in Arthur's slot to Zootopia - Tundratown.
/// With the slot left alone, Arthur moves there. Colonel Hathi - On the March and Chief Bogo -
/// Police Commissioner ("move him to one of your locations for free") take the same path.
#[test]
fn magical_travel_does_not_move_a_card_put_in_arthurs_slot() {
    let mickey = card(&db(), "Mickey Mouse - True Friend");
    let (mut g, a, loc) = magical_travel(None);
    settle(&mut g);
    assert_eq!(g.test_at(a), loc, "MAGICAL TRAVEL moves Arthur to the location");
    let (mut g, a, loc) = magical_travel(Some(0));
    settle(&mut g);
    assert_eq!(g.test_card_at(a), Some(mickey));
    assert_ne!(g.test_at(a), loc, "'him' is Arthur, who left play: Mickey is not moved");
    assert!(entry(&g, 0, "Mickey Mouse - True Friend").contains("|at:-|"), "{}", entry(&g, 0, "Mickey Mouse - True Friend"));
}

/// MAGICAL TRAVEL waiting with CONSIDER THE COCONUT (Zootopia - Tundratown and Coconut Basket in
/// play, Arthur played). With `refill`, Arthur leaves play and player `refill`'s Mickey Mouse - True
/// Friend takes his slot. Returns the game with both abilities waiting, Arthur's slot and the
/// location's.
fn magical_travel(refill: Option<u8>) -> (Game, u8, u8) {
    let db = db();
    let arthur = card(&db, "Arthur - Merlin's Assistant");
    let coconut = card(&db, "Coconut Basket");
    let town = card(&db, "Zootopia - Tundratown");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[arthur], &[]], 0);
    g.test_ink(0, 3);
    let loc = g.test_spawn(0, town, false, false).unwrap();
    g.test_spawn(0, coconut, false, false).unwrap();
    play(&mut g, arthur);
    let a = slot_of(&g, arthur);
    assert_eq!(g.legal().as_slice(), TWO_WAIT, "MAGICAL TRAVEL and CONSIDER THE COCONUT wait");
    if let Some(p) = refill {
        g.test_banish(a);
        let m = g.test_spawn(p, mickey, false, false).unwrap();
        assert_eq!(m, a, "the new character takes the slot Arthur left");
    }
    (g, a, loc)
}

/// lab_reveal.rs `mv_characters` (`mv_self`), the slot refilled by the opponent. MAGICAL TRAVEL as
/// above, with player 1's Mickey Mouse - True Friend put into the slot Arthur left. "Him" is Arthur
/// (7.1.6), and a player can move only their own characters, to their own locations (4.7.1): the
/// opponent's Mickey is never moved to player 0's location. Rust moved him there.
#[test]
fn magical_travel_never_moves_an_opponents_character_put_in_arthurs_slot() {
    let mickey = card(&db(), "Mickey Mouse - True Friend");
    let (mut g, a, loc) = magical_travel(Some(1));
    assert_eq!(g.owner_of(a), 1, "player 1's Mickey holds the slot");
    settle(&mut g);
    assert_eq!(g.test_card_at(a), Some(mickey));
    assert_ne!(g.test_at(a), loc, "an opposing character is never moved to player 0's location (4.7.1, 7.1.6)");
    assert!(entry(&g, 1, "Mickey Mouse - True Friend").contains("|at:-|"), "{}", entry(&g, 1, "Mickey Mouse - True Friend"));
}

/// Roxanne - Concert Lover, TODAY'S THE DAY: "When you play this character, you may move her and
/// one of your other characters to the same location for free. If you do, the other character gets
/// +1 ◊ this turn." Played with Coconut Basket in play, so both wait. Slots: 0 Zootopia -
/// Tundratown, 1 Coconut Basket, then `extra` (characters already in play), then Roxanne. With
/// `fill`, Roxanne leaves play and Mickey Mouse - True Friend (player 0's) takes her slot first.
/// The bag then resolves taking the first move offered.
fn todays_the_day(fill: bool, extra: &[(u8, &str)]) -> (Game, u8, u8, Vec<Vec<Move>>) {
    let (mut g, loc, r) = todays_the_day_waiting(fill, extra);
    let seen = settle(&mut g);
    (g, loc, r, seen)
}

/// `todays_the_day` up to the bag, both abilities waiting: the game, the location's slot and
/// Roxanne's.
fn todays_the_day_waiting(fill: bool, extra: &[(u8, &str)]) -> (Game, u8, u8) {
    let db = db();
    let roxanne = card(&db, "Roxanne - Concert Lover");
    let coconut = card(&db, "Coconut Basket");
    let town = card(&db, "Zootopia - Tundratown");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[roxanne], &[]], 0);
    g.test_ink(0, 2);
    let loc = g.test_spawn(0, town, false, false).unwrap();
    g.test_spawn(0, coconut, false, false).unwrap();
    for (p, name) in extra {
        g.test_spawn(*p, card(&db, name), false, false).unwrap();
    }
    play(&mut g, roxanne);
    let r = slot_of(&g, roxanne);
    assert_eq!(g.legal().as_slice(), TWO_WAIT, "TODAY'S THE DAY and CONSIDER THE COCONUT wait");
    if fill {
        g.test_banish(r);
        let m = g.test_spawn(0, mickey, false, false).unwrap();
        assert_eq!(m, r, "the new character takes the slot Roxanne left");
    }
    (g, loc, r)
}

/// lab_reveal.rs `lab_move_group` (its `others` count) and `look_moves` MG_OTHER. TODAY'S THE DAY
/// with no other character of player 0's in play (player 1's Olaf - Friendly Snowman is there, so
/// CONSIDER THE COCONUT's pick never offers one character alone).
///
/// With Roxanne in play, "one of your other characters" has no candidate: no decision offers a
/// character, and Roxanne still moves (the move is incomplete, so no +1 ◊). With Mickey put into
/// her slot after she left play, Mickey is a new card (7.1.6), so he is one of "your other
/// characters" (6.1.6) and the move offers him, alone, as the other character. Rust left the card
/// in Roxanne's slot out of the other characters (and moved it as "her").
#[test]
fn todays_the_day_offers_a_card_put_in_roxannes_slot_as_the_other_character() {
    let (g, loc, r, seen) = todays_the_day(false, &[(1, "Olaf - Friendly Snowman")]);
    assert_eq!(g.test_at(r), loc, "Roxanne moves");
    assert!(!seen.iter().any(|l| l.as_slice() == [Move::Choose(r as u16)]), "no other character of player 0's to offer: {seen:?}");
    let (g, loc, r, seen) = todays_the_day(true, &[(1, "Olaf - Friendly Snowman")]);
    assert!(
        seen.iter().any(|l| l.as_slice() == [Move::Choose(r as u16)]),
        "Mickey, a new card in the slot Roxanne left, is offered as 'one of your other characters' (6.1.6, 7.1.6): {seen:?}"
    );
    assert_eq!(g.test_at(r), loc, "Mickey, picked as the other character, moves");
    assert_eq!(lore_of(&g, 0, "Mickey Mouse - True Friend"), 2, "'her' left play, so the move isn't complete: no +1 ◊");
}

/// lab_reveal.rs `mg_complete` (and the MG_OTHER options). TODAY'S THE DAY with Olaf - Friendly
/// Snowman (player 0's) in play, in a lower slot than Roxanne's (player 1's Diablo - Watchful Raven
/// is there too, so CONSIDER THE COCONUT's pick lists another set of characters).
///
/// With Roxanne in play, Olaf is the other character: both move and Olaf gets +1 ◊. With Mickey
/// put into her slot after she left play, the other characters are Olaf and Mickey (6.1.6, 7.1.6);
/// the first offered, Olaf, is taken. "Her" is Roxanne, who left play: Mickey is not moved as
/// "her", only Olaf moves, the move isn't complete, so Olaf gets no ◊ (6.1.5.1: "If you do").
/// Rust moved Mickey as "her", completing the move and giving Olaf +1 ◊.
#[test]
fn todays_the_day_does_not_move_a_card_put_in_roxannes_slot_as_her() {
    let extra: &[(u8, &str)] = &[(0, "Olaf - Friendly Snowman"), (1, "Diablo - Watchful Raven")];
    let olaf = card(&db(), "Olaf - Friendly Snowman");
    let (g, loc, r, seen) = todays_the_day(false, extra);
    let o = slot_of(&g, olaf);
    assert!(o < r, "Olaf's slot is lower than Roxanne's");
    assert!(seen.iter().any(|l| l.as_slice() == [Move::Choose(o as u16)]), "Olaf is the only other character: {seen:?}");
    assert_eq!((g.test_at(r), g.test_at(o)), (loc, loc), "Roxanne and Olaf move");
    assert_eq!(lore_of(&g, 0, "Olaf - Friendly Snowman"), 2, "the other character gets +1 ◊");
    let (g, loc, r, seen) = todays_the_day(true, extra);
    assert!(
        seen.iter().any(|l| l.as_slice() == [Move::Choose(o as u16), Move::Choose(r as u16)]),
        "the other characters are Olaf and Mickey: {seen:?}"
    );
    assert_eq!(g.test_at(o), loc, "Olaf, the other character, moves");
    assert_ne!(g.test_at(r), loc, "'her' is Roxanne, who left play: Mickey is not moved");
    assert_eq!(lore_of(&g, 0, "Olaf - Friendly Snowman"), 1, "the move isn't complete: no +1 ◊");
}

/// lab_reveal.rs `look_moves` MG_OTHER and `mg_complete`, the new card picked as the other while
/// another candidate exists. TODAY'S THE DAY as above (Olaf - Friendly Snowman in play, Mickey
/// Mouse - True Friend put into the slot Roxanne left), with Mickey picked from [Olaf, Mickey]:
/// Mickey is one of "your other characters" (6.1.6, 7.1.6), so he moves as the other character
/// and Olaf stays. "Her" left play, so the move isn't complete and Mickey gets no +1 ◊ (6.1.5.1:
/// "If you do"). Rust never offered Mickey as the other.
#[test]
fn todays_the_day_moves_a_card_put_in_roxannes_slot_picked_as_the_other_while_olaf_is_there() {
    let extra: &[(u8, &str)] = &[(0, "Olaf - Friendly Snowman"), (1, "Diablo - Watchful Raven")];
    let olaf = card(&db(), "Olaf - Friendly Snowman");
    let (mut g, loc, r) = todays_the_day_waiting(true, extra);
    let o = slot_of(&g, olaf);
    let others = [Move::Choose(o as u16), Move::Choose(r as u16)];
    let seen = settle_taking(&mut g, &others, Move::Choose(r as u16));
    assert!(seen.iter().any(|l| l.as_slice() == others), "the other characters are Olaf and Mickey: {seen:?}");
    assert_eq!(g.test_at(r), loc, "Mickey, picked as the other character, moves");
    assert_ne!(g.test_at(o), loc, "Olaf, not picked, stays");
    assert_eq!(lore_of(&g, 0, "Mickey Mouse - True Friend"), 2, "the move isn't complete: no +1 ◊ for Mickey");
    assert_eq!(lore_of(&g, 0, "Olaf - Friendly Snowman"), 1);
}

/// lab_reveal.rs `mg_complete`, with an optional other declined. Carl Fredricksen - On the Move,
/// MOVING PARTNER: "Whenever you play a location, you may move this character and up to 1 of your
/// other characters to that location for free."
///
/// Two Carls; Zootopia - Tundratown is played, so both MOVING PARTNERs wait. The first Carl leaves
/// play and Mickey Mouse - True Friend (player 0's) is put into his slot. Taking the first move
/// offered declines "up to 1 of your other characters". "This character" is the Carl who left play
/// (7.1.6): the departed Carl's MOVING PARTNER moves no character, and Mickey stays; the other
/// Carl's moves him. Rust moved Mickey to the location as "this character". With the slot left
/// alone, both Carls move.
#[test]
fn moving_partner_does_not_move_a_card_put_in_carls_slot() {
    let mickey = card(&db(), "Mickey Mouse - True Friend");
    for fill in [false, true] {
        let (mut g, gone, kept, loc) = moving_partner(fill);
        settle(&mut g);
        assert_eq!(g.test_at(kept), loc, "the Carl still in play moves to the location he triggered on");
        if fill {
            assert_eq!(g.test_card_at(gone), Some(mickey));
            assert_ne!(g.test_at(gone), loc, "'this character' is the Carl who left play: Mickey is not moved");
        } else {
            assert_eq!(g.test_at(gone), loc, "MOVING PARTNER moves Carl");
        }
    }
}

/// Both MOVING PARTNERs waiting: two Carl Fredricksen - On the Move in play, Zootopia - Tundratown
/// just played. With `fill`, the first Carl leaves play and Mickey Mouse - True Friend (player 0's)
/// takes his slot. Returns the game, the first Carl's slot, the second's and the location's.
fn moving_partner(fill: bool) -> (Game, u8, u8, u8) {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let town = card(&db, "Zootopia - Tundratown");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[town], &[]], 0);
    g.test_ink(0, 1);
    let gone = g.test_spawn(0, carl, false, false).unwrap();
    let kept = g.test_spawn(0, carl, false, false).unwrap();
    play(&mut g, town);
    let loc = slot_of(&g, town);
    assert_eq!(g.legal().as_slice(), TWO_WAIT, "both MOVING PARTNERs wait");
    if fill {
        g.test_banish(gone);
        let m = g.test_spawn(0, mickey, false, false).unwrap();
        assert_eq!(m, gone, "the new character takes the slot the first Carl left");
    }
    (g, gone, kept, loc)
}

/// lab_reveal.rs `look_moves` MG_OTHER and `mg_complete`, the optional other taking the new card.
/// MOVING PARTNER as above, the first Carl replaced by Mickey Mouse - True Friend. The departed
/// Carl's "up to 1 of your other characters" offers Mickey, a new card (6.1.6, 7.1.6), beside the
/// other Carl; taking Mickey moves him to the location (6.1.2: as much as can be done), while "this
/// character", the Carl who left play, moves nowhere. The other Carl's MOVING PARTNER declines its
/// other and moves him. Rust never offered Mickey as the departed Carl's other.
#[test]
fn moving_partner_can_take_a_card_put_in_carls_slot_as_the_other_character() {
    let (mut g, gone, kept, loc) = moving_partner(true);
    let options = [Move::Decline, Move::Choose(gone as u16), Move::Choose(kept as u16)];
    let seen = settle_taking(&mut g, &options, Move::Choose(gone as u16));
    assert!(seen.iter().any(|l| l.as_slice() == options), "the departed Carl's other may be Mickey or the other Carl: {seen:?}");
    assert_eq!(g.test_at(gone), loc, "Mickey, taken as the other character, moves to the location");
    assert_eq!(g.test_at(kept), loc, "the Carl still in play moves");
}

/// lab_reveal.rs `lab_put_under_each` (its pool and the Ward that follows). Scrooge McDuck -
/// Reformed Ebenezer, SPREADING JOY: "When you play this character, you may put a card from the
/// top of your deck facedown under each of your other characters. If you do, those characters gain
/// Ward until the start of your next turn."
///
/// Scrooge is played with Coconut Basket and Olaf - Friendly Snowman in play, so both abilities
/// wait. Scrooge leaves play and Mickey Mouse - True Friend (player 0's) is put into his slot first.
/// "Each of your other characters" leaves out only the card the ability comes from (6.1.6), and
/// Mickey is a new card (7.1.6): Olaf and Mickey each get a card and Ward. Rust left the card in
/// Scrooge's slot out (no card, no Ward). With the slot left alone, Olaf gets a card and Ward and
/// Scrooge gets neither.
#[test]
fn spreading_joy_reaches_a_card_put_in_scrooges_slot() {
    let db = db();
    let scrooge = card(&db, "Scrooge McDuck - Reformed Ebenezer");
    let coconut = card(&db, "Coconut Basket");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for fill in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scrooge], &[]], 0);
        g.test_ink(0, 6);
        g.test_spawn(0, coconut, false, false).unwrap();
        let o = g.test_spawn(0, olaf, false, false).unwrap();
        play(&mut g, scrooge);
        let s = slot_of(&g, scrooge);
        assert_eq!(g.legal().as_slice(), TWO_WAIT, "SPREADING JOY and CONSIDER THE COCONUT wait");
        if fill {
            g.test_banish(s);
            let m = g.test_spawn(0, mickey, false, false).unwrap();
            assert_eq!(m, s, "the new character takes the slot Scrooge left");
        }
        let deck_before = g.deck_len(0);
        settle(&mut g);
        assert_eq!(under_of(&g, 0, "Olaf - Friendly Snowman"), 1, "Olaf gets a card");
        assert!(g.test_ward(o), "Olaf gains Ward");
        if fill {
            assert_eq!(g.test_card_at(s), Some(mickey));
            assert_eq!(under_of(&g, 0, "Mickey Mouse - True Friend"), 1, "Mickey is one of the other characters: he gets a card (6.1.6, 7.1.6)");
            assert!(g.test_ward(s), "and Ward");
            assert_eq!(g.deck_len(0), deck_before - 2);
        } else {
            assert_eq!(under_of(&g, 0, "Scrooge McDuck - Reformed Ebenezer"), 0, "Scrooge is not one of his other characters");
            assert!(!g.test_ward(s));
            assert_eq!(g.deck_len(0), deck_before - 1);
        }
    }
}

/// lab_reveal.rs `lab_dpay_ready` / `lab_damage_payment` (and lab_exec.rs
/// `gate_payment_impossible`, which reads `lab_dpay_ready`). The Robot Queen, MAJOR MALFUNCTION:
/// "Whenever you play a character, you may pay 1 ⬡ and banish this item to deal 2 damage to chosen
/// character."
///
/// Olaf - Friendly Snowman is played with The Robot Queen and Coconut Basket in play, so both
/// abilities wait. The Queen leaves play and Aurelian Gyrosensor (player 0's) is put into its slot
/// first. "This item" is the Queen, which left play (7.1.6). [A] pays ⬡, so it is a cost (6.1.5),
/// to be paid in full (1.5.3); "banish this item" can't be done, which is treated as choosing not
/// to pay (6.1.4.1): in either bag order the "may" offers only declining, the Gyrosensor stays, no
/// ink is paid and no damage follows (6.1.5.1). Taking the first move offered, Rust paid 1 ⬡,
/// banished the Gyrosensor and dealt 2 damage. With the slot left alone, the "may" offers yes and
/// no, and the same moves banish the Queen and deal the damage.
#[test]
fn major_malfunction_does_not_banish_an_item_put_in_the_robot_queens_slot() {
    let gyro = card(&db(), "Aurelian Gyrosensor");
    let yes_no = vec![Move::Choose(1), Move::Decline];
    let (mut g, q) = major_malfunction(None);
    assert_eq!(first_decisions(&g), vec![yes_no.clone(), yes_no.clone()], "both 'may's offer yes and no");
    settle(&mut g);
    assert!(!g.test_in_play(q), "MAJOR MALFUNCTION banishes the Queen");
    assert_eq!(player(&g, 0)["ready_ink"].as_u64(), Some(0), "and pays 1");
    assert_eq!(g.test_dealt_this_turn().len(), 1, "and deals the damage");
    let (mut g, q) = major_malfunction(Some(0));
    let firsts = first_decisions(&g);
    assert!(
        firsts.contains(&vec![Move::Decline]) && firsts.contains(&yes_no),
        "the Queen's 'may' offers only declining, CONSIDER THE COCONUT's yes and no (6.1.5, 1.5.3, 6.1.4.1): {firsts:?}"
    );
    settle(&mut g);
    assert_eq!(g.test_card_at(q), Some(gyro), "'this item' is the Queen, which left play: the Gyrosensor stays");
    assert_eq!(player(&g, 0)["ready_ink"].as_u64(), Some(1), "nothing is paid");
    assert!(g.test_dealt_this_turn().is_empty(), "no damage follows (6.1.5.1): {:?}", g.test_dealt_this_turn());
}

/// MAJOR MALFUNCTION waiting with CONSIDER THE COCONUT (The Robot Queen and Coconut Basket in play,
/// Olaf - Friendly Snowman played, 1 ink left). With `refill`, the Queen leaves play and player
/// `refill`'s Aurelian Gyrosensor takes its slot. Returns the game and the Queen's slot.
fn major_malfunction(refill: Option<u8>) -> (Game, u8) {
    let db = db();
    let queen = card(&db, "The Robot Queen");
    let coconut = card(&db, "Coconut Basket");
    let gyro = card(&db, "Aurelian Gyrosensor");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[olaf], &[]], 0);
    g.test_ink(0, 2);
    let q = g.test_spawn(0, queen, false, false).unwrap();
    g.test_spawn(0, coconut, false, false).unwrap();
    play(&mut g, olaf);
    assert_eq!(g.legal().as_slice(), TWO_WAIT, "MAJOR MALFUNCTION and CONSIDER THE COCONUT wait");
    if let Some(p) = refill {
        g.test_banish(q);
        let it = g.test_spawn(p, gyro, false, false).unwrap();
        assert_eq!(it, q, "the new item takes the slot the Queen left");
    }
    (g, q)
}

/// lab_reveal.rs `lab_dpay_ready` / `lab_damage_payment`, the slot refilled by the opponent.
/// MAJOR MALFUNCTION as above, with player 1's Aurelian Gyrosensor put into the slot the Queen
/// left. "This item" is the Queen (7.1.6): the "may" offers only declining (6.1.5, 1.5.3, 6.1.4.1),
/// and the opponent's item is never banished; no ink is paid and no damage follows. Rust banished
/// the opponent's Gyrosensor as the payment.
#[test]
fn major_malfunction_never_banishes_an_opponents_item_put_in_the_robot_queens_slot() {
    let gyro = card(&db(), "Aurelian Gyrosensor");
    let (mut g, q) = major_malfunction(Some(1));
    assert_eq!(g.owner_of(q), 1, "player 1's Gyrosensor holds the slot");
    let firsts = first_decisions(&g);
    assert!(firsts.contains(&vec![Move::Decline]), "the Queen's 'may' offers only declining: {firsts:?}");
    settle(&mut g);
    assert_eq!(g.test_card_at(q), Some(gyro), "the opponent's Gyrosensor stays in play");
    assert_eq!(g.owner_of(q), 1);
    assert_eq!(player(&g, 0)["ready_ink"].as_u64(), Some(1), "nothing is paid");
    assert!(g.test_dealt_this_turn().is_empty(), "no damage follows: {:?}", g.test_dealt_this_turn());
}

/// The moves that play a card from under an item (`Move::PlayRule` zone 2).
fn plays_from_under(g: &Game) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::PlayRule { zone: 2, .. })).collect()
}

/// lab_reveal.rs `lab_play_permission` / `under_origin` (zone 3). The Black Cauldron: "THE CAULDRON
/// CALLS ⟳, 1 ⬡ — Put a character card from your discard under this item faceup. RISE AND JOIN ME!
/// ⟳, 1 ⬡ — This turn, you may play characters from under this item."
///
/// Control: one Cauldron puts Minnie Mouse - Curious Adventurer under itself, is readied (as an
/// effect that readies an item would), and uses RISE AND JOIN ME!: Minnie can be played from under
/// it. Refilled: the Cauldron uses RISE AND JOIN ME! and leaves play; a second Cauldron enters its
/// slot the same turn and puts Minnie under itself with THE CAULDRON CALLS. "This item" is the first
/// Cauldron, which left play (7.1.6): Minnie is under the second, a new card, so the first's
/// permission doesn't reach her and nothing can be played from under an item. Rust tied the
/// permission to the slot and the card's name and let Minnie be played. Once the second Cauldron is
/// readied and uses its own RISE AND JOIN ME!, Minnie can be played, through that permission only.
#[test]
fn rise_and_join_me_does_not_reach_a_second_cauldron_put_in_the_first_ones_slot() {
    let db = db();
    let cauldron = card(&db, "The Black Cauldron");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let activations = |g: &Game, c: u8| -> Vec<Move> {
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == c)).collect()
    };

    // Control: one Cauldron, both abilities.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    g.test_discard(0, minnie);
    g.test_ink(0, 3);
    g.apply(activations(&g, c)[0]);
    settle(&mut g);
    assert_eq!(under_of(&g, 0, "The Black Cauldron"), 1, "THE CAULDRON CALLS puts Minnie under the Cauldron");
    g.test_ready(c);
    g.apply(activations(&g, c)[1]);
    settle(&mut g);
    let plays = plays_from_under(&g);
    assert!(!plays.is_empty(), "RISE AND JOIN ME! lets Minnie be played from under the Cauldron");

    // Refilled: the first Cauldron's permission, then a second Cauldron in its slot.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let first = g.test_spawn(0, cauldron, false, false).unwrap();
    g.test_discard(0, minnie);
    g.test_ink(0, 4);
    g.apply(activations(&g, first)[1]);
    settle(&mut g);
    assert!(plays_from_under(&g).is_empty(), "nothing is under the first Cauldron");
    g.test_banish(first);
    let second = g.test_spawn(0, cauldron, false, false).unwrap();
    assert_eq!(second, first, "the second Cauldron takes the slot the first left");
    g.apply(activations(&g, second)[0]);
    settle(&mut g);
    assert_eq!(under_of(&g, 0, "The Black Cauldron"), 1, "Minnie is under the second Cauldron");
    assert!(
        plays_from_under(&g).is_empty(),
        "'this item' is the first Cauldron, which left play (7.1.6): its permission doesn't reach the second: {:?}",
        plays_from_under(&g)
    );
    g.test_ready(second);
    g.apply(activations(&g, second)[1]);
    settle(&mut g);
    let plays = plays_from_under(&g);
    assert!(!plays.is_empty(), "the second Cauldron's own RISE AND JOIN ME! lets Minnie be played");
    for m in &plays {
        assert!(
            matches!(*m, Move::PlayRule { zone: 2, index: 0, perm: 0x41, .. }),
            "through the second Cauldron's permission (row 1) only: {plays:?}"
        );
        assert_eq!(g.play_rule_card(0, 2, 0, 0x41), Some(minnie));
    }
}
