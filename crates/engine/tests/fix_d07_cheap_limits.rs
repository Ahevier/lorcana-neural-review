//! Unit d07_cheap_limits (issue D07, the cheap limits): a fixed table must never change a legal game
//! silently, and a limit a legal game can reach must not stop it. The rules set none of these limits:
//! every triggered ability whose condition is met is added to the bag (6.2.3), lasting effects last
//! as long as their duration (6.4.2, 6.1.13.3), a hand has no maximum size (7.3.3), a discard puts
//! every indicated card into the discard (7.3.4), and a "once" ability checks only whether it has
//! itself fully resolved (6.1.13.2: "If a player has two or more abilities with the same name, each
//! ability checks independently").
//!
//! - The bag, lasting-effect and payment tables count their rows in a u16 (a u8 stopped the engine
//!   at the 256th row; the bag reaches that in a legal game).
//! - The pending "pay N ⬡ less for the next …" discounts (4.3.2.3, 4.3.6) are kept inline up to 8,
//!   then on the heap: the 8-row table dropped a 9th, which a turn of a two-ink Core deck makes
//!   (1.10.1.1). They end with the turn, and so does the heap.
//! - The action queue (LIMBO_N = 4; Core needs 2) still stops loudly past its size, now naming it.
//! - `Game::from_visible` (the guest loader) refuses a pile under a permanent longer than MAX_UNDER
//!   with an Err: its faceup cards used to stop the engine in `push_under`, and a facedown count
//!   past it was cut short silently.
//! - "Discarded this way" (`Frame::disc_ser`, 4 serials) stops loudly when asked after a discard
//!   of more cards; the fifth was left out silently.
//! - Two instances of one limited activated ability on one card would share one once record
//!   (kept by place and effect): `act_effects` stops loudly when a card has them.
//!
//! The states of the loud-stop tests are synthetic (more copies than a deck holds, a changed card
//! program, a hand-built position): no Core card reaches those paths, which is why they stop
//! instead of being reworked. Rules references are to references/rules-2026-10.txt; card texts are
//! the current ones in data/allCards.json (1.1.5).

use lorcana_engine::*;
use std::collections::HashSet;
use std::sync::Arc;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("yes" to every "may").
fn settle(g: &mut Game, steps: usize) {
    for _ in 0..steps {
        if g.is_settled() {
            return;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("did not settle in {steps} steps");
}

/// Baloo - Laid-Back Bear: a character with no ability text.
fn baloo(db: &CardDb) -> u16 {
    card(db, "Baloo - Laid-Back Bear")
}

/// Player 0's play of the card in their hand, cast for its cost, if it is offered.
fn play_of(g: &Game, card: u16) -> Option<Move> {
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == card))
}

/// Player 0's play of the card in their hand, cast for its cost.
fn cast(g: &Game, card: u16) -> Move {
    play_of(g, card).expect("the card is playable")
}

/// The index in `db.lab.effects` of the `k`-th ability of `card`.
fn effect_of(db: &CardDb, card: u16, k: u16) -> u16 {
    db.lab.cards[db.cards[card as usize].lab_ix as usize].effects + k
}

/// Every op of an effect's program, nested ones included, as indexes into `db.lab.ops`.
fn program_ops(db: &CardDb, effect: u16) -> Vec<usize> {
    let fx = db.lab.effects[effect as usize];
    let mut seen = HashSet::new();
    let mut stack = vec![(fx.ops, fx.nops)];
    while let Some((at, n)) = stack.pop() {
        for k in at..at + n {
            if !seen.insert(k as usize) {
                continue;
            }
            let op = db.lab.ops[k as usize];
            if op.nchild > 0 {
                stack.push((op.child, op.nchild));
            }
            if op.else_n > 0 {
                stack.push((op.else_at, op.else_n));
            }
        }
    }
    let mut out: Vec<usize> = seen.into_iter().collect();
    out.sort_unstable();
    out
}

/// The ops of `effect`'s program whose kind is `kind` (its `Debug` name).
fn ops_named(db: &CardDb, effect: u16, kind: &str) -> Vec<usize> {
    program_ops(db, effect).into_iter().filter(|&k| format!("{:?}", db.lab.ops[k].kind) == kind).collect()
}

// ---------------------------------------------------------------------------------------------
// The row counts of the bag, lasting-effect and payment tables (u8 -> u16)
// ---------------------------------------------------------------------------------------------

/// D07, the bag's count (6.2.3: "When an ability's trigger condition is met, it's added to the bag
/// to be resolved"; 7.4.3: abilities triggered by cards leaving play "see" the other cards leaving
/// with their source; 1.7.2). A board two Core decks can make (1.10.1.1: at most two ink types, at
/// most 4 cards of one full name; the decks themselves are draw filler here), 32 characters:
/// - the active player (Amber/Ruby) has four each of David Xanatos - Charismatic Leader ("During
///   your turn, whenever one of your characters is banished, draw a card"), Babyhead - Leader of
///   Sid's Toys ("During your turn, whenever one of your other characters is banished, draw a
///   card"), The Headless Horseman - Terror of Sleepy Hollow ("During your turn, whenever an
///   opposing character is banished, each of your characters gets +1 ¤ this turn") and Mickey Mouse
///   - True Friend (no text), and Raging Storm in hand;
/// - the other player (Emerald/Sapphire) has four each of Donald Duck - Fred Honeywell ("During
///   opponents' turns, whenever one of your other characters is banished, you may draw a card"),
///   Belle - Snowfield Strategist ("Whenever one of your characters is banished, you may put that
///   card from your discard into your inkwell facedown and exerted"), Baloo - Laid-Back Bear and Big
///   Nose - Lovesick Poet (no text).
/// Raging Storm ("Banish all characters.") banishes all 32: 4×16 + 4×15 + 4×16 = 188 abilities of
/// the active player's and 4×15 + 4×16 = 124 of the other's, 312 in the bag. Each of the active
/// player's is a move (`Move::Choose`, its place in the bag), places past 255 included, and choosing
/// one there resolves that one; then the bag resolves to the end. The bag counted its rows in a u8
/// and stopped the engine at the 256th.
#[test]
fn raging_storm_on_a_two_ink_board_puts_312_abilities_in_the_bag() {
    let db = db();
    let storm = card(&db, "Raging Storm");
    let filler = baloo(&db);
    let active = ["David Xanatos - Charismatic Leader", "Babyhead - Leader of Sid's Toys", "The Headless Horseman - Terror of Sleepy Hollow", "Mickey Mouse - True Friend"];
    let other = ["Donald Duck - Fred Honeywell", "Belle - Snowfield Strategist", "Baloo - Laid-Back Bear", "Big Nose - Lovesick Poet"];
    let deck = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[storm], &[]], 0);
    for (player, names) in [(0u8, active), (1, other)] {
        for name in names {
            let c = card(&db, name);
            for _ in 0..4 {
                g.test_spawn(player, c, false, false).unwrap();
            }
        }
    }
    g.test_ink(0, 8);
    g.apply(cast(&g, storm));
    assert_eq!(g.test_bag_len(), 312, "every triggered ability waits in the bag");
    let mine: Vec<u16> = g.legal().as_slice().iter().filter_map(|m| if let Move::Choose(i) = m { Some(*i) } else { None }).collect();
    assert_eq!(mine.len(), 188, "each of the active player's abilities is a move");
    let last = *mine.iter().max().unwrap();
    assert!(last > 255, "the active player's abilities sit past the 255th place too (last {last})");
    g.apply(Move::Choose(last));
    assert_eq!(g.test_bag_len(), 311, "choosing the one at place {last} resolves that one");
    settle(&mut g, 4 * 312);
    assert_eq!(g.test_bag_len(), 0, "the whole bag has resolved");
    assert_eq!(g.outcome(), Outcome::Ongoing);
    let summary = g.summary();
    for p in 0..2 {
        assert_eq!(summary["players"][p]["board"].as_array().unwrap().len(), 0, "Raging Storm banished every character");
    }
}

/// D07, the lasting-effect table's count (6.4.2: a static ability from a resolved effect generally
/// has a duration; 6.1.13.3: an "until" effect applies up to the moment it names; the rules set no
/// limit on how many are in force). 300 rows of "+1 ¤" on Baloo - Laid-Back Bear all apply. The
/// table counted its rows in a u8 and stopped the engine at the 256th.
#[test]
fn a_256th_lasting_effect_row_is_kept() {
    let db = db();
    let filler = baloo(&db);
    let deck = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let slot = g.test_spawn(0, filler, false, false).unwrap();
    let base = g.test_strength(slot);
    for _ in 0..300 {
        g.add_referee_effect(Some(slot), 0, 0, 1, 0, 0, true, 0, 0, 0, None);
    }
    assert_eq!(g.test_strength(slot), base + 300, "all 300 rows apply");
}

/// D07, the payment table's count (7.3.3: "There's no maximum hand size"; the referee quotes each
/// hand card, `quote_payment`). After 299 other quotes this turn, a 300th prices Tadashi Hamada -
/// Making Waves (cost 5) at 1 ⬡, and with one ink it is playable. The table counted its rows in a
/// u8 and stopped the engine at the 256th quote.
#[test]
fn a_256th_quoted_payment_is_kept() {
    let db = db();
    let tadashi = card(&db, "Tadashi Hamada - Making Waves");
    let deck = vec![baloo(&db); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tadashi], &[]], 0);
    for i in 0..299u32 {
        g.quote_payment(1, (i % 60) as u8, tadashi, i % 120 >= 60, 9);
    }
    g.quote_payment(0, 0, tadashi, false, 1);
    g.test_ink(0, 1);
    assert!(
        g.legal().as_slice().contains(&Move::Play { hand: 0, how: How::Cast { exerted: false } }),
        "the 300th quote applies: Tadashi costs 1 ⬡"
    );
}

// ---------------------------------------------------------------------------------------------
// The discount table (`Game::reductions`): 8 rows inline, then on the heap
// ---------------------------------------------------------------------------------------------

/// Player 0, with no ink, makes ten pending discounts in a turn a Core deck of two inks can play
/// (1.10.1.1: Amber/Ruby, at most 4 cards of one full name; the decks are draw filler):
/// - four Lanterns (BIRTHDAY LIGHTS), three Pluto - Friendly Pooch (GOOD DOG) and two Hamm - Piggy
///   Bank (LOOSE CHANGE) each use "⟳ — You pay 1 ⬡ less for the next character you play this turn":
///   nine rows, the ninth past the 8 kept inline;
/// - then Aurora - Holding Court quests (ROYAL WELCOME: "Whenever this character quests, you pay 1 ⬡
///   less for the next Princess or Queen character you play this turn"): a tenth row.
/// Player 0's hand is `hand`. Returns the game.
fn ten_discounts(db: &Arc<CardDb>, hand: &[u16]) -> Game {
    let deck = vec![baloo(db); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
    let mut sources = Vec::new();
    for (name, copies) in [("Lantern", 4), ("Pluto - Friendly Pooch", 3), ("Hamm - Piggy Bank", 2)] {
        let c = card(db, name);
        for _ in 0..copies {
            sources.push((name, g.test_spawn(0, c, false, false).unwrap()));
        }
    }
    let aurora = g.test_spawn(0, card(db, "Aurora - Holding Court"), false, false).unwrap();
    assert_eq!(g.ink_ready(0), 0, "no ink");
    for (name, slot) in sources {
        assert_eq!(g.test_usable_lab_abilities(slot).len(), 1, "{name} has its ⟳ discount ability to use");
        g.apply(Move::Activate { slot, ability: 160 });
        settle(&mut g, 16);
        assert!(g.test_exerted(slot), "{name} is exerted to use it");
    }
    let lore = g.lore(0);
    g.apply(Move::Quest(aurora));
    settle(&mut g, 16);
    assert!(g.lore(0) > lore, "Aurora - Holding Court quested");
    g
}

/// D07, the discount table (4.3.2.3: "The total cost is the ink cost or alternate cost plus any
/// payment modifiers"; 4.3.6: a payment modifier for "the next [Card Type] you play" applies to the
/// next card of that type played within its duration, and one for a classification to the next card
/// with that classification, "even if other cards of the same type are played before it";
/// 6.1.13.4: "this turn"). After the ten discounts of `ten_discounts`, Ming Lee - Giant Red Panda
/// (cost 9) is played for 0 ⬡ and uses up all nine character discounts, the ninth included: Pluto -
/// Friendly Pooch (cost 1) is then not playable. Aurora's discount isn't for her and still waits:
/// The Queen - Regal Monarch (cost 1, a Queen) is then playable for 0 ⬡. The 8-row table dropped the
/// 9th and 10th discounts: Ming Lee cost 1 ⬡ and couldn't be played.
#[test]
fn nine_next_character_discounts_all_apply_and_a_queens_discount_waits() {
    let db = db();
    let ming = card(&db, "Ming Lee - Giant Red Panda");
    let queen = card(&db, "The Queen - Regal Monarch");
    let pluto = card(&db, "Pluto - Friendly Pooch");
    let mut g = ten_discounts(&db, &[ming, queen, pluto]);
    let play = play_of(&g, ming).expect("nine discounts: Ming Lee - Giant Red Panda costs 0 ⬡");
    g.apply(play);
    settle(&mut g, 16);
    let board = g.summary()["players"][0]["board"].clone();
    assert!(
        board.as_array().unwrap().iter().any(|e| e.as_str().unwrap().starts_with("Ming Lee - Giant Red Panda|")),
        "Ming Lee is in play"
    );
    assert!(play_of(&g, pluto).is_none(), "Ming Lee used up all nine character discounts, the ninth too: Pluto costs 1 ⬡");
    assert!(play_of(&g, queen).is_some(), "Aurora's discount still waits: The Queen - Regal Monarch costs 0 ⬡");
}

/// D07, the discount table at the end of a turn that spilled it (6.1.13.4: "this turn" ends with
/// the turn). After `ten_discounts` and Ming Lee - Giant Red Panda for 0 ⬡, the turn ends with
/// Aurora's discount unused. At player 0's next turn none of that turn's discounts is pending: with
/// no ink The Queen - Regal Monarch (cost 1) isn't playable, and after one Lantern's discount
/// another Ming Lee costs 8 ⬡ (not playable with 7 ink, playable with 8). The heap the table spilled
/// to goes with the turn.
#[test]
fn a_spilled_turns_discounts_end_with_the_turn() {
    let db = db();
    let ming = card(&db, "Ming Lee - Giant Red Panda");
    let queen = card(&db, "The Queen - Regal Monarch");
    let mut g = ten_discounts(&db, &[ming, ming, queen]);
    g.apply(play_of(&g, ming).expect("nine discounts: Ming Lee - Giant Red Panda costs 0 ⬡"));
    settle(&mut g, 16);
    for _ in 0..2 {
        g.apply(Move::EndTurn);
        settle(&mut g, 64);
    }
    assert_eq!((g.active(), g.outcome()), (0, Outcome::Ongoing), "player 0's next turn");
    assert_eq!(g.ink_ready(0), 0, "no ink");
    assert!(play_of(&g, queen).is_none(), "Aurora's discount ended with last turn: The Queen costs 1 ⬡");
    let lantern = card(&db, "Lantern");
    let slot = (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(lantern)).expect("a Lantern in play");
    g.apply(Move::Activate { slot, ability: 160 });
    settle(&mut g, 16);
    g.test_ink(0, 7);
    assert!(play_of(&g, ming).is_none(), "one discount: Ming Lee costs 8 ⬡, more than 7 ink");
    g.test_ink(0, 8);
    assert!(play_of(&g, ming).is_some(), "one discount: Ming Lee costs 8 ⬡");
}

/// D07, the discount table through the guest loader (`load_reduction`, Python's `payment_modifier`
/// rows): nine "pay 1 ⬡ less for the next character you play this turn" rows all load, and Ming Lee
/// - Giant Red Panda (cost 9) costs 0 ⬡. The ninth row used to be refused (false), and Ming Lee cost
/// 1 ⬡.
#[test]
fn the_loader_keeps_a_ninth_discount_row() {
    let db = db();
    let ming = card(&db, "Ming Lee - Giant Red Panda");
    let scout = card(&db, "Scout Ahead");
    let deck = vec![baloo(&db); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ming, scout], &[]], 0);
    for k in 1..=9 {
        assert!(g.load_reduction(0, 1, false, &[ming], &[ming, scout]), "discount row {k} loads");
    }
    assert!(play_of(&g, ming).is_some(), "nine discounts: Ming Lee - Giant Red Panda costs 0 ⬡");
    assert!(play_of(&g, scout).is_none(), "the rows are for characters: Scout Ahead still costs 1 ⬡");
}

// ---------------------------------------------------------------------------------------------
// The action queue (LIMBO_N): a loud stop that names its limit
// ---------------------------------------------------------------------------------------------

/// D07, the action queue (6.7.8, 6.7.8.1: an action played while an effect resolves waits in the
/// Play zone behind it). Core needs 2 places: no Core effect plays more than one action. In this
/// synthetic catalog Scout Ahead's effect is four copies of Buzz Lightyear - Providing Cover's "play
/// an action with cost 2 or less for free" (from hand): Scout Ahead and the three Hen Wen's Visions
/// it plays fill the queue's 4 places, and the fourth play stops the engine, naming the limit. It
/// stopped before too, with a message that didn't say which limit.
#[test]
#[should_panic(expected = "LIMBO_N = 4")]
fn an_effect_playing_four_actions_stops_naming_the_queue_limit() {
    let mut cdb = (*db()).clone();
    let buzz = card(&cdb, "Buzz Lightyear - Providing Cover");
    let scout = card(&cdb, "Scout Ahead");
    let visions = card(&cdb, "Hen Wen's Visions");
    let play_free = ops_named(&cdb, effect_of(&cdb, buzz, 0), "PlayFree");
    assert!(!play_free.is_empty(), "Buzz Lightyear - Providing Cover plays an action for free");
    let start = cdb.lab.ops.len();
    for _ in 0..4 {
        let op = cdb.lab.ops[play_free[0]];
        cdb.lab.ops.push(op);
    }
    let e = effect_of(&cdb, scout, 0) as usize;
    cdb.lab.effects[e].ops = start as u16;
    cdb.lab.effects[e].nops = 4;
    cdb.lab.effects[e].cond = 0;
    let db = Arc::new(cdb);
    let deck = vec![baloo(&db); 40];
    let hand = [scout, visions, visions, visions, visions];
    let mut g = Game::from_setup(db, [&deck, &deck], [&hand, &[]], 0);
    g.test_ink(0, 5);
    g.apply(cast(&g, scout));
    settle(&mut g, 64);
}

// ---------------------------------------------------------------------------------------------
// The guest loader: a pile longer than MAX_UNDER is an Err, not a panic or a silent cut
// ---------------------------------------------------------------------------------------------

/// Player 0 with one Baloo - Laid-Back Bear in play carrying `faceup` known cards and `facedown`
/// hidden ones under it; player 1 with nothing. Both decklists are 60 Baloos.
fn load_pile(faceup: usize, facedown: u8) -> Result<Game, String> {
    let db = db();
    let filler = baloo(&db);
    let permanent = SeenPermanent {
        uid: 7,
        card: filler,
        ready: true,
        dry: true,
        damage: 0,
        strength: 2,
        willpower: 4,
        lore: 1,
        location: None,
        under: vec![filler; faceup],
        facedown,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted: 0,
    };
    let seat = |board: Vec<SeenPermanent>| SeenPlayer {
        lore: 0,
        ink: 0,
        ready_ink: 0,
        ink_drops: 0,
        inked_this_turn: 0,
        hand: Vec::new(),
        hand_hidden: false,
        hand_size: 0,
        deck_size: 0,
        discard: Vec::new(),
        board,
        public_top: None,
    };
    let deck = vec![filler; 60];
    Game::from_visible(db, 0, 0, 0, 3, [deck.clone(), deck], [seat(vec![permanent]), seat(Vec::new())], 1).map(|(g, _)| g)
}

/// The number of cards under player 0's Baloo, from the summary ("name|R|dry|dmg0|at:-|under17|…").
fn pile_of(g: &Game) -> usize {
    let board = g.summary()["players"][0]["board"].clone();
    let entry = board.as_array().unwrap()[0].as_str().unwrap().to_string();
    entry.split('|').find(|f| f.starts_with("under")).unwrap()["under".len()..].parse().unwrap()
}

/// D07, `Game::from_visible` (the guest loader; MAX_UNDER, 5.1.1.5-5.1.1.7: no rule limits a pile,
/// and a legal pile holds only its player's other cards). The largest legal pile loads: 19 faceup
/// and 40 facedown cards under a Baloo, the other 59 cards of its player's 60-card decklist. A pile
/// of 61 is refused with an Err: 61 faceup cards used to stop the engine (`push_under`'s assert),
/// and 61 facedown, or 30 faceup and 31 facedown, loaded silently as a pile of 59.
#[test]
fn the_loader_refuses_a_pile_longer_than_max_under() {
    let g = load_pile(19, 40).unwrap_or_else(|e| panic!("the largest legal pile loads: {e}"));
    assert_eq!(pile_of(&g), 59, "every card of the pile is under the Baloo");
    for (faceup, facedown) in [(61usize, 0u8), (0, 61), (30, 31)] {
        match load_pile(faceup, facedown) {
            Ok(g) => panic!("a pile of {faceup} faceup and {facedown} facedown cards loaded as a pile of {}", pile_of(&g)),
            Err(e) => assert!(e.contains("MAX_UNDER"), "the refusal names the limit: {e}"),
        }
    }
}

// ---------------------------------------------------------------------------------------------
// "Discarded this way" (Frame::disc_ser): a loud stop past the 4 serials the frame keeps
// ---------------------------------------------------------------------------------------------

/// A catalog in which Tiana - Party Hostess's IDEAL VENUE ("When you play this character, you may
/// draw 2 cards, then choose and discard a card. If you discarded a location card this way, you may
/// play it from your discard for free.") discards 5 cards. With `keep_if` false, the play's "if"
/// (6.7.2.1; `BOUND_DISCARDED`) is taken out, so the play itself reads which cards were discarded
/// this way (`pr_exact_ok`).
fn tiana_discarding_five(keep_if: bool) -> (Game, u16) {
    let mut cdb = (*db()).clone();
    let tiana = card(&cdb, "Tiana - Party Hostess");
    let e = effect_of(&cdb, tiana, 0);
    let discard = ops_named(&cdb, e, "Discard");
    assert_eq!(discard.len(), 1, "IDEAL VENUE discards once");
    cdb.lab.ops[discard[0]].amount = 5;
    cdb.lab.ops[discard[0]].qty = 0;
    if !keep_if {
        let gated: Vec<usize> = ops_named(&cdb, e, "Optional").into_iter().filter(|&k| cdb.lab.ops[k].pred != 0).collect();
        assert_eq!(gated.len(), 1, "the play from the discard has its \"if\"");
        cdb.lab.ops[gated[0]].pred = 0;
    }
    let db = Arc::new(cdb);
    let location = card(&db, "Motunui - Island Paradise");
    let deck = vec![baloo(&db); 40];
    let hand = [tiana, location, location, location, location, location];
    let mut g = Game::from_setup(db, [&deck, &deck], [&hand, &[]], 0);
    g.test_ink(0, 7);
    (g, tiana)
}

/// D07, `Frame::disc_ser` read by the play's "if" (6.7.2.1, 6.1.16.2; `BOUND_DISCARDED`). After IDEAL
/// VENUE, in this synthetic catalog, discards 5 cards (Motunui - Island Paradise among them; 7.3.4:
/// all 5 are discarded this way), "If you discarded a location card this way" is asked: the frame
/// keeps 4 serials, so the engine stops, naming the limit. The fifth card used to be left out of
/// "this way" silently.
#[test]
#[should_panic(expected = "\"discarded this way\" after a discard of 5 cards")]
fn the_if_after_a_five_card_discard_stops_naming_the_limit() {
    let (mut g, tiana) = tiana_discarding_five(true);
    g.apply(cast(&g, tiana));
    settle(&mut g, 64);
}

/// D07, `Frame::disc_ser` read by the play itself (`pr_exact_ok`, Python `instances_context_field:
/// discarded_cards`): with the "if" taken out, "you may play it from your discard for free" offers
/// only the cards discarded this way, and after a discard of 5 it stops the engine, naming the
/// limit.
#[test]
#[should_panic(expected = "\"discarded this way\" after a discard of 5 cards")]
fn the_play_after_a_five_card_discard_stops_naming_the_limit() {
    let (mut g, tiana) = tiana_discarding_five(false);
    g.apply(cast(&g, tiana));
    settle(&mut g, 64);
}

// ---------------------------------------------------------------------------------------------
// The once records (6.1.13.2): two instances of one limited activated ability on one card stop
// ---------------------------------------------------------------------------------------------

/// A catalog in which Dumbo - Ninth Wonder of the Universe's MAKING HISTORY ("Your other characters
/// with Evasive gain “⟳, 1 ⬡ — Draw a card and gain 1 lore.”") gives a once-per-turn ability. Returns
/// the catalog, Dumbo, and the given ability's effect index.
fn limited_making_history() -> (Arc<CardDb>, u16, u16) {
    let mut cdb = (*db()).clone();
    let dumbo = card(&cdb, "Dumbo - Ninth Wonder of the Universe");
    let lc = cdb.lab.cards[cdb.cards[dumbo as usize].lab_ix as usize];
    let st = (0..lc.n_statics as usize)
        .map(|i| cdb.lab.statics[lc.statics as usize + i])
        .find(|s| s.kind == 1 && s.n_eff > 0)
        .expect("MAKING HISTORY gives an ability");
    assert_eq!(cdb.lab.effects[st.eff as usize].limit, 0, "as printed, the ability has no limit");
    cdb.lab.effects[st.eff as usize].limit = 1;
    (Arc::new(cdb), dumbo, st.eff)
}

/// D07, the once records (6.1.13.2: "If a player has two or more abilities with the same name, each
/// ability checks independently"). In this synthetic catalog MAKING HISTORY's ability is limited to
/// once per turn; with two Dumbos in play, Archimedes - Has Had Enough (Evasive) has two instances
/// of it. The once records are kept by place and effect, so the two would share one record and
/// using either would spend both: listing the moves stops the engine, naming the limit, instead.
#[test]
#[should_panic(expected = "two instances of one limited activated ability")]
fn two_instances_of_one_limited_ability_on_a_card_stop_loudly() {
    let (db, dumbo, _) = limited_making_history();
    let archimedes = card(&db, "Archimedes - Has Had Enough");
    let deck = vec![baloo(&db); 40];
    let mut g = Game::from_setup(db, [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, dumbo, false, false).unwrap();
    g.test_spawn(0, dumbo, false, false).unwrap();
    g.test_spawn(0, archimedes, false, false).unwrap();
    let _ = g.legal();
}

/// The loud stop above is only for two instances on one card: with one Dumbo, Archimedes - Has Had
/// Enough has one instance of the (synthetic) once-per-turn ability, its use spends it for the turn,
/// and readying him doesn't offer it again (6.1.13.2); two Dumbos alone each have one instance, the
/// other's.
#[test]
fn one_instance_of_a_given_limited_ability_is_spent_by_its_use() {
    let (db, dumbo, given) = limited_making_history();
    let archimedes = card(&db, "Archimedes - Has Had Enough");
    let deck = vec![baloo(&db); 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, dumbo, false, false).unwrap();
    let a = g.test_spawn(0, archimedes, false, false).unwrap();
    let usable = g.test_usable_lab_abilities(a);
    assert_eq!(usable.iter().filter(|e| **e == given).count(), 1, "one instance of the given ability");
    let i = usable.iter().position(|e| *e == given).unwrap();
    g.apply(Move::Activate { slot: a, ability: 160 + i as u8 });
    settle(&mut g, 16);
    g.test_ready(a);
    assert!(!g.test_usable_lab_abilities(a).contains(&given), "used once this turn, it isn't offered again");

    let mut two = Game::from_setup(db, [&deck, &deck], [&[], &[]], 0);
    two.test_ink(0, 5);
    let d1 = two.test_spawn(0, dumbo, false, false).unwrap();
    let d2 = two.test_spawn(0, dumbo, false, false).unwrap();
    let _ = two.legal();
    for d in [d1, d2] {
        assert_eq!(two.test_usable_lab_abilities(d).iter().filter(|e| **e == given).count(), 1, "each Dumbo has the other's");
    }
}
