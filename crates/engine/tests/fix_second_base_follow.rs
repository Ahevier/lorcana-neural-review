//! Unit second_base_follow (follow-up of D23 (a)): an ability waiting in the bag whose source is a
//! card of a Duo or Combo Shift's second base follows that card into the merged stack, as one of
//! the first base already does. Rules references are to references/rules-2026-10.txt; the cards'
//! current text governs (1.1.5).
//!
//! A Duo Shift puts its card "on top of the two characters" (8.10.8.3, Combo Shift 8.10.8.4: "stack
//! them in any order"), and the shifted character "does keep any effects that apply to that
//! character" (8.10.5). Whether "this character" of an ability that waited while its card was
//! covered is the stack is the open question B26; both engines read it (a), the stack, and the
//! main session confirmed that interim reading for Alex (`stack_read`). Rust kept it for the first
//! base, whose slot the stack keeps, but `absorb_stack` empties the second base's slot, and an
//! ability waiting with a card of the second base as its source stayed there and found no card.
//! The answer depended on which base had the lower slot (`How::Duo { a, b }`, a < b); Python follows
//! the merged stack in either order (`uid_aliases`). Both sequences below are Core.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// Resolve what is pending, taking the first move that isn't a decline: the first waiting ability,
/// yes to a "you may", the first card offered (ALL BY DESIGN asks whether to look at the inkwell,
/// then which card to return, `[Decline, Choose(0), …]`).
fn settle_taking(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
}

/// Resolve what is pending, saying yes to every "you may" and otherwise taking the first legal move.
fn settle_accepting(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(if moves == [Move::Choose(1), Move::Decline] { Move::Choose(1) } else { moves[0] });
    }
    panic!("did not settle");
}

fn zone_len(g: &Game, p: usize, zone: &str) -> usize {
    g.summary()["players"][p][zone].as_array().unwrap().len()
}

fn in_zone(g: &Game, p: usize, zone: &str, name: &str) -> bool {
    g.summary()["players"][p][zone].as_array().unwrap().iter().any(|c| c.as_str() == Some(name))
}

/// The bag choices player 0 has now (7.7.4.2): every legal move is a `Choose` of a bag item.
fn bag_choices(g: &Game) -> Vec<Move> {
    assert!(!g.is_settled() && g.to_move() == 0, "expected a bag choice");
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.iter().all(|m| matches!(m, Move::Choose(_))), "expected a bag choice, got {moves:?}");
    moves
}

/// The first bag choice for which `pick` holds once it is made (each is tried on a copy).
fn first_bag_choice_where(g: &Game, what: &str, pick: impl Fn(&Game) -> bool) -> Move {
    bag_choices(g)
        .into_iter()
        .find(|&m| {
            let mut h = g.clone();
            h.apply(m);
            pick(&h)
        })
        .unwrap_or_else(|| panic!("no bag choice is {what}"))
}

/// Says yes to a "you may" (`Choose(1)` of `[Choose(1), Decline]`) on a copy, then checks it.
fn accept_then(h: &Game, check: &dyn Fn(&Game) -> bool) -> bool {
    let mut h = h.clone();
    if h.legal().as_slice() != [Move::Choose(1), Move::Decline] {
        return false;
    }
    h.apply(Move::Choose(1));
    check(&h)
}

const PAIR: &str = "Rapunzel & Flynn Rider - Unlikely Pair"; // FRESH START
const MEEKO: &str = "Meeko - Skittish Scrounger"; // BOTTOMLESS PIT
const DUO: &str = "Mickey Mouse & Minnie Mouse - Adventuring Duo"; // Duo Shift 0
const SPACER: &str = "Dash Parr - Dodgeball Dynamo"; // cost 1, Evasive only
const INKCASTER: &str = "Mystical Inkcaster";
const TRUE_FRIEND: &str = "Mickey Mouse - True Friend"; // cost 3, no ability
const SKATER: &str = "Minnie Mouse - Spinning Skater"; // cost 2, no ability
const BEST_IN_TOWN: &str = "Mickey Mouse - Best in Town"; // HOT DOG!
const VISIONARY: &str = "Minnie Mouse - Urban Visionary"; // ALL BY DESIGN

/// FRESH START, chosen while `waiting` holds, then yes, then its one play: the Duo Shift onto both
/// bases (`Choose(0)`, the only play the ink allows).
fn fresh_start_duo(g: &mut Game, waiting: impl Fn(&Game) -> bool) {
    let fresh = first_bag_choice_where(g, "FRESH START", |h| waiting(h) && accept_then(h, &|h| h.legal().as_slice() == [Move::Choose(0)]));
    g.apply(fresh);
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
}

/// Case 1, Mystical Inkcaster's SPECIAL SUMMONS ("⟳, 3 ⬡ — Play a character with cost 5 or less for
/// free. They gain Rush. At the end of your turn, banish them."). In play: Rapunzel & Flynn Rider -
/// Unlikely Pair, an exerted Meeko - Skittish Scrounger, Mystical Inkcaster and Minnie Mouse -
/// Spinning Skater; in hand Mickey Mouse - True Friend and Mickey Mouse & Minnie Mouse - Adventuring
/// Duo; 3 ink. SPECIAL SUMMONS plays Mickey. At the end of the turn the banish waits (its source is
/// Mickey's place); BOTTOMLESS PIT discards the Duo and FRESH START Duo-shifts it onto Minnie and
/// Mickey. Mickey takes the lowest free slot as he enters play; with `mickey_lower` a slot below
/// Minnie's is freed first (a Dash Parr - Dodgeball Dynamo put there and banished), so he is the
/// first base. Returns the game before the banish resolves and the stack's slot.
fn inkcaster_then_duo(mickey_lower: bool) -> (Game, u8) {
    let db = db();
    let (mickey_card, duo) = (card(&db, TRUE_FRIEND), card(&db, DUO));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey_card, duo], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    let inkcaster = g.test_spawn(0, card(&db, INKCASTER), false, false).unwrap();
    let spacer = mickey_lower.then(|| g.test_spawn(0, card(&db, SPACER), false, false).unwrap());
    let minnie = g.test_spawn(0, card(&db, SKATER), false, false).unwrap();
    if let Some(s) = spacer {
        g.test_banish(s);
        settle(&mut g);
    }
    assert!(g.is_settled() && g.to_move() == 0);
    let special = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == inkcaster))
        .expect("SPECIAL SUMMONS is offered");
    g.apply(special);
    // Play Mickey from the hand: the answer that puts him in play (each is tried on a copy).
    while !g.is_settled() {
        let moves = g.legal().as_slice().to_vec();
        let m = moves
            .iter()
            .copied()
            .find(|&m| {
                let mut h = g.clone();
                h.apply(m);
                settle(&mut h);
                (0..MAX_SLOTS as u8).any(|s| h.test_card_at(s) == Some(mickey_card))
            })
            .expect("an answer plays Mickey");
        g.apply(m);
    }
    let mickey = (0..MAX_SLOTS as u8).find(|&s| g.test_card_at(s) == Some(mickey_card)).expect("Mickey is in play");
    assert_eq!(mickey < minnie, mickey_lower, "Mickey's slot against Minnie's");
    assert_eq!(zone_len(&g, 0, "hand"), 1, "only the Duo is left in hand");
    g.apply(Move::EndTurn);
    // BOTTOMLESS PIT discards the Duo (the one card in hand; declining banishes Meeko).
    let pit = first_bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Decline]);
    g.apply(pit);
    g.apply(Move::Choose(0));
    assert!(in_zone(&g, 0, "discard", DUO), "BOTTOMLESS PIT discarded the Duo");
    // FRESH START while the banish still waits (Mickey still in play), onto Mickey and Minnie. The
    // banish is then the one ability left, and Rust resolves a player's last waiting ability at
    // once, inside the same move.
    fresh_start_duo(&mut g, |h| h.test_in_play(mickey));
    let _ = duo;
    (g, mickey.min(minnie))
}

/// The banish resolves on the stack Mickey is in ("banish them": the stack, interim reading (a)),
/// and the Duo's THINKING OF YOU ("If this character would be banished, put them into your inkwell
/// facedown and exerted instead") puts the stack into the inkwell.
fn assert_stack_banished(g: &Game, stack: u8) {
    assert!(!g.test_in_play(stack), "the stack Mickey is in was banished");
    for name in [DUO, TRUE_FRIEND, SKATER] {
        assert!(in_zone(g, 0, "inkwell", name), "THINKING OF YOU put {name} into the inkwell instead");
    }
}

/// Case 1 with Mickey Mouse - True Friend the second base (the higher slot, as he entered play
/// after Minnie): the banish waiting for him follows him into the stack and banishes it, as Python
/// does. Rust looked for him in the vacated slot and banished nothing.
#[test]
fn inkcaster_banish_follows_mickey_as_the_second_base() {
    let (mut g, stack) = inkcaster_then_duo(false);
    settle_accepting(&mut g);
    assert_stack_banished(&g, stack);
}

/// First-base control: Mickey Mouse - True Friend takes a slot below Minnie's and is the first
/// base, whose slot the stack keeps: the banish banishes the stack, before this unit and after.
#[test]
fn inkcaster_banish_with_mickey_the_first_base() {
    let (mut g, stack) = inkcaster_then_duo(true);
    settle_accepting(&mut g);
    assert_stack_banished(&g, stack);
}

/// Case 2, a second base's own waiting ability. In play: an exerted Meeko - Skittish Scrounger,
/// exerted Mickey Mouse - Best in Town (HOT DOG!: "At the end of your turn, if this character is
/// exerted, each player gets 1 ink drop.") and exerted Minnie Mouse - Urban Visionary (ALL BY
/// DESIGN: "At the end of your turn, if this character is exerted, you may look at the cards in your
/// inkwell and then you may return one to your hand. If you do either, exert all cards in your
/// inkwell."), and Rapunzel & Flynn Rider - Unlikely Pair; in hand the Duo and a filler; 2 cards
/// in the inkwell. At the end of the turn all three wait; BOTTOMLESS PIT discards the Duo and FRESH
/// START Duo-shifts it onto both, which enters exerted (8.10.4.2). Then HOT DOG! and ALL BY DESIGN
/// resolve: "this character" is the exerted stack. `visionary_lower` puts Urban Visionary in the
/// lower slot (the first base).
fn two_end_of_turn_abilities_across_a_duo_shift(visionary_lower: bool) -> Game {
    let db = db();
    let (duo, filler) = (card(&db, DUO), card(&db, "Hen Wen's Visions"));
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo, filler], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    let (first, second) = if visionary_lower { (VISIONARY, BEST_IN_TOWN) } else { (BEST_IN_TOWN, VISIONARY) };
    let low = g.test_spawn(0, card(&db, first), true, false).unwrap();
    let high = g.test_spawn(0, card(&db, second), true, false).unwrap();
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    g.apply(Move::EndTurn);
    // BOTTOMLESS PIT asks for the card to discard from the two in hand: the Duo.
    let pit = first_bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Choose(1), Move::Decline]);
    g.apply(pit);
    let at = (0..2u8).find(|&i| g.hand_card(0, i) == duo).expect("the Duo is in hand");
    g.apply(Move::Choose(at as u16));
    assert!(in_zone(&g, 0, "discard", DUO), "BOTTOMLESS PIT discarded the Duo");
    // FRESH START while both end-of-turn abilities still wait (both characters still in play).
    fresh_start_duo(&mut g, |h| h.test_in_play(high));
    assert_eq!(g.test_card_at(low), Some(duo), "the Duo is in the first base's slot");
    assert!(!g.test_in_play(high), "the second base's stack joined the first base's");
    assert!(g.test_exerted(low), "onto two exerted characters it entered exerted (8.10.4.2)");
    assert_eq!((g.ink_drops(0), g.ink_drops(1)), (0, 0));
    assert_eq!((zone_len(&g, 0, "inkwell"), zone_len(&g, 0, "hand")), (2, 1));
    g
}

/// Both abilities did what their text says on the exerted stack: HOT DOG! gave each player an ink
/// drop, and ALL BY DESIGN returned a card from the inkwell to the hand.
fn assert_both_resolved(g: &Game) {
    assert_eq!((g.ink_drops(0), g.ink_drops(1)), (1, 1), "HOT DOG!: each player got 1 ink drop");
    assert_eq!((zone_len(g, 0, "inkwell"), zone_len(g, 0, "hand")), (1, 2), "ALL BY DESIGN returned an inkwell card to the hand");
}

/// Case 2 with Minnie Mouse - Urban Visionary the second base: ALL BY DESIGN follows her into the
/// stack, which is exerted, so it returns a card from the inkwell, as Python does (lab d4880ae).
/// Rust looked for her in the vacated slot and ALL BY DESIGN did nothing. HOT DOG! (the first
/// base's) worked before and after.
#[test]
fn all_by_design_follows_urban_visionary_as_the_second_base() {
    let mut g = two_end_of_turn_abilities_across_a_duo_shift(false);
    settle_taking(&mut g);
    assert_both_resolved(&g);
}

/// Case 2 with Mickey Mouse - Best in Town the second base: HOT DOG! follows him into the exerted
/// stack and gives each player an ink drop, as Python does. Rust gave none. ALL BY DESIGN (the
/// first base's) worked before and after.
#[test]
fn hot_dog_follows_best_in_town_as_the_second_base() {
    let mut g = two_end_of_turn_abilities_across_a_duo_shift(true);
    settle_taking(&mut g);
    assert_both_resolved(&g);
}

const PRINCESS: &str = "Minnie Mouse - Sweetheart Princess"; // ROYAL FAVOR
const PRINCE: &str = "Mickey Mouse - Brave Little Prince"; // Floodborn, 2 ¤
const VINE_ALADDIN: &str = "Aladdin - Created by the Vine"; // THE VINE PROVIDES

/// Case 3, granted Support (a waiting ability of the second base's that resolves outside the lab
/// path: `resolve_bag_index`'s 182 branch, `support`). In play: Minnie Mouse - Sweetheart Princess
/// (ROYAL FAVOR: "Your characters named Mickey Mouse gain Support. (Whenever they quest, you may add
/// their ¤ to another chosen character's ¤ this turn.)"), Aladdin - Created by the Vine (THE VINE
/// PROVIDES: "Whenever one of your Floodborn characters quests, you may draw a card, then choose and
/// discard a card."), Rapunzel & Flynn Rider - Unlikely Pair, Minnie Mouse - Spinning Skater and
/// Mickey Mouse - Brave Little Prince (Floodborn, 2 ¤); the Duo in hand. The Prince quests, and
/// Support and THE VINE PROVIDES wait; THE VINE PROVIDES draws and discards the Duo, and FRESH
/// START Duo-shifts it onto Spinning Skater and the Prince (Duo Shift 0). Then Support resolves for
/// the stack the Prince is in: "another chosen character" leaves out that stack (6.1.6), and "their
/// ¤" is the stack's (the Duo's 5). `prince_second`: the Prince has the higher slot (the second
/// base). Returns the game at Support's choice, the stack's slot and the Princess's slot.
fn support_across_a_duo_shift(prince_second: bool) -> (Game, u8, u8) {
    let db = db();
    let duo = card(&db, DUO);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo], &[]], 0);
    let princess = g.test_spawn(0, card(&db, PRINCESS), false, false).unwrap();
    g.test_spawn(0, card(&db, VINE_ALADDIN), false, false).unwrap();
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    let (skater, prince) = if prince_second {
        let s = g.test_spawn(0, card(&db, SKATER), false, false).unwrap();
        (s, g.test_spawn(0, card(&db, PRINCE), false, false).unwrap())
    } else {
        let p = g.test_spawn(0, card(&db, PRINCE), false, false).unwrap();
        (g.test_spawn(0, card(&db, SKATER), false, false).unwrap(), p)
    };
    assert_eq!(prince > skater, prince_second, "the Prince's slot against Spinning Skater's");
    assert_eq!(g.test_strength(prince), 2);
    g.apply(Move::Quest(prince));
    // THE VINE PROVIDES: the waiting ability that asks its "you may" (Support asks for a target).
    let vine = first_bag_choice_where(&g, "THE VINE PROVIDES", |h| h.legal().as_slice() == [Move::Choose(1), Move::Decline]);
    g.apply(vine);
    g.apply(Move::Choose(1));
    // Draw, then discard the Duo.
    let discard = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|&m| {
            let mut h = g.clone();
            h.apply(m);
            in_zone(&h, 0, "discard", DUO)
        })
        .expect("THE VINE PROVIDES can discard the Duo");
    g.apply(discard);
    assert!(in_zone(&g, 0, "discard", DUO), "THE VINE PROVIDES discarded the Duo");
    // FRESH START (yes), while Support still waits, and its Duo Shift onto Spinning Skater and the
    // Prince (the Princess is a Minnie Mouse too, so a Shift onto her and the Prince is offered).
    let stack = prince.min(skater);
    let fresh = first_bag_choice_where(&g, "FRESH START", |h| h.test_in_play(prince.max(skater)) && h.legal().as_slice() == [Move::Choose(1), Move::Decline]);
    g.apply(fresh);
    g.apply(Move::Choose(1));
    let onto = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|&m| {
            let mut h = g.clone();
            h.apply(m);
            h.test_card_at(stack) == Some(duo) && !h.test_in_play(prince.max(skater)) && h.test_in_play(princess)
        })
        .expect("a Duo Shift onto Spinning Skater and the Prince");
    g.apply(onto);
    assert_eq!(g.test_strength(stack), 5, "the stack is the Duo, 5 ¤");
    (g, stack, princess)
}

/// Support's choice leaves out the stack the Prince is in, and adds the stack's ¤ (5) to the chosen
/// character, Minnie Mouse - Sweetheart Princess.
fn assert_support_for_the_stack(mut g: Game, stack: u8, princess: u8) {
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Choose(princess as u16)), "Support offers the Princess: {moves:?}");
    assert!(!moves.contains(&Move::Choose(stack as u16)), "the stack the Prince is in isn't \"another chosen character\": {moves:?}");
    let before = g.test_strength(princess);
    g.apply(Move::Choose(princess as u16));
    settle(&mut g);
    assert_eq!(g.test_strength(princess), before + 5, "Support added the stack's ¤ (5)");
}

/// Case 3 with Mickey Mouse - Brave Little Prince the second base: his granted Support follows him
/// into the stack, as Python does. Rust offered the stack itself as "another chosen character" and
/// added his last-known ¤ (+2).
#[test]
fn granted_support_follows_the_prince_as_the_second_base() {
    let (g, stack, princess) = support_across_a_duo_shift(true);
    assert_support_for_the_stack(g, stack, princess);
}

/// Case 3 with the Prince the first base, whose slot the stack keeps: the stack isn't offered and
/// Support adds +5, before this unit and after.
#[test]
fn granted_support_with_the_prince_the_first_base() {
    let (g, stack, princess) = support_across_a_duo_shift(false);
    assert_support_for_the_stack(g, stack, princess);
}
