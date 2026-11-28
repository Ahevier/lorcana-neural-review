//! Unit port-A31 (known issue A31): a card does not see its own play. A card is "played" once its
//! total cost is paid, and only then enters play (rule 4.3.3); abilities normally apply only when
//! their source is in play (1.6.1). The one exception for the card's own play is a triggered
//! ability that reads "When [The Player] play(s) this [Card Type]" (4.3.4.1), and the card's own
//! text when it names its play ("Whenever you play this or another ...", 1.2.1). A card a Shift
//! covers is in play and still sees the play of the card put on it (4.3.4.2). Rules references are
//! to references/rules-2026-10.txt.

use lorcana_engine::*;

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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// Play `card` from the hand by its Shift, onto the character in `onto`.
fn shift_from_hand(g: &mut Game, card: u16, onto: u8) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Shift { onto: o, .. } } if *o == onto && g.hand_card(me, *hand) == card))
        .expect("the card can shift");
    g.apply(m);
}

/// Sing the song `card` from the hand with the character in `singer` alone.
fn sing_from_hand(g: &mut Game, card: u16, singer: u8) {
    let me = g.to_move();
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Sing { a, b: 255, c: 255 } } if *a == singer && g.hand_card(me, *hand) == card))
        .expect("the character can sing the song");
    g.apply(m);
}

/// The strength of every card in play, added up.
fn total_strength(g: &Game) -> i32 {
    (0..MAX_SLOTS as u8).filter(|s| g.test_card_at(*s).is_some()).map(|s| g.test_strength(s) as i32).sum()
}

/// Babyhead - Leader of Sid's Toys, TIGHTEN THE BOLTS: "Whenever you pay 2 ⬡ or less to play a
/// card, chosen character gets +2 ¤ this turn." Jessie - Lively Cowgirl, YODEL-AY-HEE-HOO! (the
/// same trigger; "chosen opposing character gets -1 ¤ until the start of your next turn") and Buzz
/// Lightyear - On the Way, WORLD'S GREATEST TOY ("Whenever you pay 2 ⬡ or less to play a
/// character, deal 1 damage to chosen opposing damaged character"). Each fired for its own play at
/// a discount, and Babyhead for his own free play: not in play when it was played (rules 1.6.1,
/// 4.3.3; 4.3.4.1 excepts only "When you play this ..."), so no. Each still fires for the next card
/// paid 2 or less. Philoctetes - No-Nonsense Instructor's "Whenever you play a Hero character"
/// still sees another Hero.
#[test]
fn own_play_whenever_you_pay_2_or_less_misses_the_cards_own_play() {
    let db = db();
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let jessie = card(&db, "Jessie - Lively Cowgirl");
    let buzz = card(&db, "Buzz Lightyear - On the Way");
    let akood = card(&db, "Akood et Emuti");
    let call = card(&db, "When You Need Help, Just Call");
    let lantern = card(&db, "Lantern");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    // Babyhead paid 2 after Akood et Emuti ("You pay 2 ⬡ less for the next character you play this turn").
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[akood, babyhead, baloo], &[]], 0);
    g.test_ink(0, 7);
    g.test_spawn(1, foe, false, false).unwrap();
    play(&mut g, akood);
    settle(&mut g);
    play(&mut g, babyhead);
    assert_eq!(g.ink_ready(0), 2, "Babyhead was paid 2");
    assert!(g.is_settled(), "no TIGHTEN THE BOLTS for his own play: {:?}", g.legal().as_slice());
    let b = slot_of(&g, babyhead);
    let strength = g.test_strength(b);
    play(&mut g, baloo);
    assert!(!g.is_settled(), "Baloo paid 2: TIGHTEN THE BOLTS");
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert_eq!(g.test_strength(b), strength + 2, "chosen Babyhead gets +2 ¤");

    // Babyhead played for free (When You Need Help, Just Call): still not for his own play.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[call, babyhead], &[]], 0);
    g.test_ink(0, 3);
    let f = g.test_spawn(1, foe, false, false).unwrap();
    let foe_strength = g.test_strength(f);
    play(&mut g, call);
    settle(&mut g);
    let b = slot_of(&g, babyhead);
    assert_eq!(g.ink_ready(0), 0, "only the song was paid");
    assert_eq!(g.test_strength(b), db.cards[babyhead as usize].strength as i16, "Babyhead got no +2 ¤ from his own play");
    assert_eq!(g.test_strength(f), foe_strength, "and neither did anyone else");

    // Jessie paid 2 after Lantern ("⟳ — You pay 1 ⬡ less for the next character you play this turn").
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[jessie, baloo], &[]], 0);
    g.test_ink(0, 4);
    let l = g.test_spawn(0, lantern, false, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    g.apply(activations_of(&g, l)[0]);
    settle(&mut g);
    play(&mut g, jessie);
    assert_eq!(g.ink_ready(0), 2, "Jessie was paid 2");
    assert!(g.is_settled(), "no YODEL-AY-HEE-HOO! for her own play: {:?}", g.legal().as_slice());
    let foe_strength = g.test_strength(f);
    play(&mut g, baloo);
    settle(&mut g);
    assert_eq!(g.test_strength(f), foe_strength - 1, "Baloo paid 2: the opposing character gets -1 ¤");

    // Buzz paid 2 after Lantern, with a damaged opposing character to choose.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[buzz, baloo], &[]], 0);
    g.test_ink(0, 4);
    let l = g.test_spawn(0, lantern, false, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    g.test_damage(f, 1);
    g.apply(activations_of(&g, l)[0]);
    settle(&mut g);
    play(&mut g, buzz);
    assert_eq!(g.ink_ready(0), 2, "Buzz was paid 2");
    assert!(g.is_settled(), "no WORLD'S GREATEST TOY for his own play: {:?}", g.legal().as_slice());
    assert_eq!(g.test_damage_of(f), 1);
    play(&mut g, baloo);
    settle(&mut g);
    assert_eq!(g.test_damage_of(f), 2, "Baloo paid 2: 1 damage to the damaged opposing character");

    // Philoctetes - No-Nonsense Instructor, SHAMELESS PROMOTER: "Whenever you play a Hero
    // character, gain 1 lore." He is no Hero; Jessie, a Hero paid 3, gives 1 lore.
    let phil = card(&db, "Philoctetes - No-Nonsense Instructor");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[phil, jessie], &[]], 0);
    g.test_ink(0, 7);
    play(&mut g, phil);
    settle(&mut g);
    assert_eq!(g.lore(0), 0, "his own play");
    play(&mut g, jessie);
    settle(&mut g);
    assert_eq!(g.lore(0), 1, "another Hero played");
}

/// What still sees the card's own play. "Whenever you play this or another …" names it (Hera -
/// Created by the Vine, MYSTICAL BOON: "… this or another Floodborn character, gain 1 lore"; Fred -
/// Awesome Boss, RADICAL RESOURCES: "… this or another Super character, get 1 ink drop", also when
/// he is shifted; rule 1.2.1), as "When you play this character" does (Elsa - Ice Artisan, ENDLESS
/// WINTER: "When you play this character and whenever you play a location, you may exert chosen
/// character with 3 ¤ or less"; rule 4.3.4.1). A card covered by a Shift sees the play of the card
/// put on it (4.3.4.2): Mulan - Elite Archer, a Floodborn, shifted onto Mulan - Created by the Vine
/// fires the covered card's DEMOLISH ("Whenever you play this or another Floodborn character, you
/// may banish chosen item").
#[test]
fn own_play_this_or_another_and_a_covered_shift_base_see_the_play() {
    let db = db();
    let hera = card(&db, "Hera - Created by the Vine");
    let boss = card(&db, "Fred - Awesome Boss");
    let stomper = card(&db, "Fred - Big Stomper");
    let elsa = card(&db, "Elsa - Ice Artisan");
    let archer = card(&db, "Mulan - Elite Archer");
    let vine = card(&db, "Mulan - Created by the Vine");
    let potato = card(&db, "Potato");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hera], &[]], 0);
    g.test_ink(0, 5);
    play(&mut g, hera);
    settle(&mut g);
    assert_eq!(g.lore(0), 1, "MYSTICAL BOON for Hera's own play");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[boss], &[]], 0);
    g.test_ink(0, 4);
    let base = g.test_spawn(0, stomper, false, false).unwrap();
    shift_from_hand(&mut g, boss, base);
    settle(&mut g);
    assert_eq!(g.ink_drops(0), 1, "RADICAL RESOURCES for Fred's own play by Shift");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[elsa], &[]], 0);
    g.test_ink(0, 6);
    let f = g.test_spawn(1, baloo, false, false).unwrap();
    play(&mut g, elsa);
    assert!(!g.is_settled(), "ENDLESS WINTER for Elsa's own play");
    drive(&mut g, &[Move::Choose(1), Move::Choose(f as u16)]);
    assert!(g.test_exerted(f), "the chosen character is exerted");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[archer], &[]], 0);
    g.test_ink(0, 5);
    let base = g.test_spawn(0, vine, false, false).unwrap();
    let item = g.test_spawn(1, potato, false, false).unwrap();
    shift_from_hand(&mut g, archer, base);
    settle(&mut g);
    assert!(!g.test_in_play(item), "the covered Mulan's DEMOLISH banished the item");
}

/// Decision 8 (docs/RULES-DECISIONS.md §12, from the Wilds Unknown release notes ruling, rule
/// 1.1.4) with the own-play rule in place. TIGHTEN THE BOLTS (Babyhead - Leader of Sid's Toys:
/// "Whenever you pay 2 ⬡ or less to play a card, chosen character gets +2 ¤ this turn") counts the
/// total ink paid after payment modifiers (1.5.4, 4.3.2.3): a song sung (an alternate cost, 1.5.5.1)
/// or a card played for free (1.5.5.3) is paid 0 ⬡ and triggers it; a card paid 3 doesn't. The
/// Babyhead in play sings When You Need Help, Just Call ("If an opponent has more characters in
/// play than you, you may play a character with cost 4 or less for free") and so plays a second
/// Babyhead for free: the first sees both plays, the second doesn't see its own (1.6.1, 4.3.3).
#[test]
fn own_play_babyhead_sees_free_and_sung_plays_of_other_cards_but_not_his_own() {
    let db = db();
    let babyhead = card(&db, "Babyhead - Leader of Sid's Toys");
    let call = card(&db, "When You Need Help, Just Call");
    let akood = card(&db, "Akood et Emuti");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[call, babyhead], &[]], 0);
    let first = g.test_spawn(0, babyhead, false, false).unwrap();
    g.test_spawn(1, foe, false, false).unwrap();
    g.test_spawn(1, foe, false, false).unwrap();
    let before = total_strength(&g);
    sing_from_hand(&mut g, call, first);
    settle(&mut g);
    let played: Vec<u8> = (0..MAX_SLOTS as u8).filter(|s| g.test_card_at(*s) == Some(babyhead) && *s != first).collect();
    assert_eq!(played.len(), 1, "the second Babyhead was played for free");
    assert_eq!(g.ink_ready(0), 0, "nothing was paid");
    let base = db.cards[babyhead as usize].strength as i32;
    assert_eq!(
        total_strength(&g),
        before + base + 2 + 2,
        "two TIGHTEN THE BOLTS: the sung song and the free Babyhead, each paid 0; none for the second Babyhead's own play"
    );

    // Paid 3 (Akood et Emuti cast for its ink cost): no trigger.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[akood], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, babyhead, false, false).unwrap();
    play(&mut g, akood);
    assert_eq!(g.ink_ready(0), 0, "Akood et Emuti was paid 3");
    assert!(g.is_settled(), "no TIGHTEN THE BOLTS for a card paid 3: {:?}", g.legal().as_slice());
}
