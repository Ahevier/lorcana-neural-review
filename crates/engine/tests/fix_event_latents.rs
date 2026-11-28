//! Unit event_latents (known issue D17): a damage event that met two damage replacements uses up
//! both, even when one of them is gone by the time the engine would ask which one applies. Rules
//! references are to references/rules-2026-10.txt; the cards' current text governs (1.1.5).
//!
//! Lilo - Bundled Up, EXTRA LAYERS: "During each opponent's turn, the first time this character
//! would take damage, she takes no damage instead." Rapunzel - Ready for Adventure, ACT OF
//! KINDNESS: "Whenever one of your characters is chosen for Support, until the start of your next
//! turn, the next time they would be dealt damage they take no damage instead." When both can
//! replace one damage event, her player chooses one (6.5.7.2), and the event is the occasion each
//! text names (1.2.1), so it uses up both whichever is chosen (6.5.1; known issue B01, decided in
//! RULES-DECISIONS §18; the official Winterspell Q&A on Lilo - Bundled Up: "It doesn't apply to
//! damage she would take after that").
//!
//! The engine asks that choice once the operation that dealt the damage is done (lab_exec.rs
//! `ask_replacement`). If one of the two was gone by then while Lilo stayed in play, the choice was
//! dropped and the remaining replacement kept for her next damage event, though the event was its
//! occasion too. Now the remaining one is used up as the answer would have used it. No Core
//! sequence gets there (one operation damages a card at most once, and nothing between the event
//! and the ask ends a barrier or uses up EXTRA LAYERS), so these tests drive the path directly:
//! `Game::test_owe_replacement` marks the choice owed as `replace_damage` does and asks it as the
//! engine does, after the test has made one of the two unavailable.
//!
//! Known issue D23 (a), interim reading (a) of the open question B26: a Shift onto the card an
//! ability waits for ("them", 6.1.11) keeps them: the stack the shifted card joined is "them"
//! (8.10.5: the shifted character "does keep any effects that apply to that character"). Both
//! engines read it so for a plain Shift and for a Duo or Combo Shift's first base. As a Duo or
//! Combo Shift's second base (8.10.8.3, 8.10.8.4), the event's card's stack joined the first base's
//! slot and Rust looked for "them" in the vacated slot, so the answer depended on which base had the
//! lower slot (`How::Duo { a, b }`, a < b), and Python, which follows the merged stack
//! (`uid_aliases`), disagreed. A Core sequence reaches it (FRESH START during the end-of-turn bag);
//! the tests below play it. B26 stays open.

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

/// Resolve pending choices taking the first offered move that isn't a decline (the "you may" and
/// "chosen" choices of these tests are accepted).
fn accept(g: &mut Game) {
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        g.apply(m);
    }
    assert!(g.is_settled(), "did not settle");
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

/// Player 1's Rapunzel - Ready for Adventure and Lilo - Bundled Up, player 0's Big Nose - Lovesick
/// Poet (1 ¤), all ready, in player 1's turn. Rapunzel quests and Lilo is chosen for Support: ACT
/// OF KINDNESS gives her the barrier. With `lilo_quests` Lilo quests first, so she is exerted (a
/// character that can be challenged, 4.6.4). Returns the game, Lilo's slot and Big Nose's slot.
fn lilo_with_barrier(lilo_quests: bool, hand: &[u16]) -> (Game, u8, u8) {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Ready for Adventure");
    let lilo = card(&db, "Lilo - Bundled Up");
    let big_nose = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], hand], 1);
    let r = g.test_spawn(1, rapunzel, false, false).unwrap();
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    let n = g.test_spawn(0, big_nose, false, false).unwrap();
    if lilo_quests {
        g.apply(Move::Quest(l));
        settle(&mut g);
    }
    g.apply(Move::Quest(r));
    accept(&mut g);
    assert_eq!(g.test_strength(l), 2, "Lilo was chosen for Support");
    (g, l, n)
}

/// D17, the barrier gone: in player 0's turn Lilo - Bundled Up (exerted, EXTRA LAYERS unused this
/// turn) has no damage barrier when the owed choice would be asked, so only EXTRA LAYERS is left to
/// choose. The event that met both was "the first time this character would take damage" this
/// turn (1.2.1, 6.5.1), so EXTRA LAYERS is used up: Big Nose - Lovesick Poet's challenge later that
/// turn deals her its 1 damage. The engine used to drop the choice and keep EXTRA LAYERS, which
/// then replaced that challenge's damage (she ended with 0).
#[test]
fn d17_the_barrier_gone_before_the_ask_extra_layers_is_used_up() {
    let db = db();
    let lilo = card(&db, "Lilo - Bundled Up");
    let big_nose = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let l = g.test_spawn(1, lilo, true, false).unwrap();
    let n = g.test_spawn(0, big_nose, false, false).unwrap();
    assert_eq!(g.to_move(), 0, "player 0's turn: an opponent's turn for Lilo");
    assert!(!g.test_owe_replacement(l), "only EXTRA LAYERS is left: nothing to choose between");
    assert!(g.is_settled(), "no Pending::Replacement is asked");
    g.apply(Move::Challenge { attacker: n, defender: l });
    settle(&mut g);
    assert_eq!(g.test_damage_of(l), 1, "EXTRA LAYERS was used up by the event that met both replacements");
}

/// D17, EXTRA LAYERS gone: in player 1's own turn Lilo - Bundled Up has Rapunzel - Ready for
/// Adventure's barrier, and EXTRA LAYERS can't apply ("During each opponent's turn") when the owed
/// choice would be asked, so only the barrier is left. The event that met both was "the next time
/// they would be dealt damage" (1.2.1, 6.5.1), so the barrier is used up: Piercing Attack ("Deal 2
/// damage to chosen character.") then deals her 2 damage and banishes her (2 ⛉). The engine used to
/// drop the choice and keep the barrier, which then replaced Piercing Attack's damage.
#[test]
fn d17_extra_layers_gone_before_the_ask_the_barrier_is_used_up() {
    let db = db();
    let piercing = card(&db, "Piercing Attack");
    let (mut g, l, _) = lilo_with_barrier(false, &[piercing]);
    assert_eq!(g.to_move(), 1, "Lilo's own turn: EXTRA LAYERS can't apply");
    assert!(!g.test_owe_replacement(l), "only the barrier is left: nothing to choose between");
    assert!(g.is_settled(), "no Pending::Replacement is asked");
    g.test_ink(1, 2);
    play(&mut g, piercing);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert!(!g.test_in_play(l), "the barrier was used up: Piercing Attack's 2 damage banishes her");
}

/// Control (the choice the path above leaves out): in player 0's turn Lilo - Bundled Up has the
/// barrier and EXTRA LAYERS unused, so the owed choice is asked of her player (6.5.7.2), as it is
/// after a real challenge (fix_replacement_occasion_spent.rs). Choosing the barrier uses up both:
/// Big Nose - Lovesick Poet's challenge then deals her its 1 damage.
#[test]
fn d17_control_with_both_left_the_choice_is_asked() {
    let (mut g, l, n) = lilo_with_barrier(true, &[]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    assert!(g.test_owe_replacement(l), "both replacements can still apply: the choice is asked");
    assert_eq!(g.to_move(), 1, "Lilo's player chooses");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)]);
    g.apply(Move::Choose(1));
    settle(&mut g);
    g.apply(Move::Challenge { attacker: n, defender: l });
    settle(&mut g);
    assert_eq!(g.test_damage_of(l), 1, "both were used up by the event");
}

const PAIR: &str = "Rapunzel & Flynn Rider - Unlikely Pair"; // FRESH START
const STITCH: &str = "Stitch - Rock Star"; // ADORING FANS
const MEEKO: &str = "Meeko - Skittish Scrounger"; // BOTTOMLESS PIT
const MICKEY: &str = "Mickey Mouse - True Friend"; // cost 3, no ability
const GHOST_HUNTER: &str = "Minnie Mouse - Ghost Hunter"; // cost 2, Detective, SEARCH THE SHADOWS
const DUO: &str = "Mickey Mouse & Minnie Mouse - Adventuring Duo"; // Duo Shift 0
const SPACER: &str = "Dash Parr - Dodgeball Dynamo"; // cost 1, Evasive only

fn hand_len(g: &Game, p: usize) -> usize {
    g.summary()["players"][p]["hand"].as_array().unwrap().len()
}

fn in_discard(g: &Game, p: usize, name: &str) -> bool {
    g.summary()["players"][p]["discard"].as_array().unwrap().iter().any(|c| c.as_str() == Some(name))
}

/// The bag choices player 0 has now (7.7.4.2): every legal move is a `Choose` of a bag item.
fn bag_choices(g: &Game) -> Vec<Move> {
    assert!(!g.is_settled() && g.to_move() == 0, "expected a bag choice");
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.iter().all(|m| matches!(m, Move::Choose(_))), "expected a bag choice, got {moves:?}");
    moves
}

/// The first bag choice for which `pick` holds once it is made (each is tried on a copy). Two
/// copies of one card's ability (the two BOTTOMLESS PITs) are alike, so the first one is taken.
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

/// The D23 (a) Core sequence, in player 0's End-of-Turn Phase. In play: Rapunzel & Flynn Rider -
/// Unlikely Pair (FRESH START: "During your turn, whenever you discard a character card, you may
/// play that character from your discard. (You pay all costs.)"), Stitch - Rock Star (ADORING FANS:
/// "Whenever you play a character with cost 2 or less, you may exert them to draw a card."), two
/// exerted Meeko - Skittish Scrounger (BOTTOMLESS PIT: "At the end of your turn, if this character
/// is exerted, choose and discard a card or banish him.") and Mickey Mouse - True Friend; in hand
/// Minnie Mouse - Ghost Hunter (cost 2) and Mickey Mouse & Minnie Mouse - Adventuring Duo (Duo Shift
/// 0: "on top of two of your characters, one named Mickey Mouse and one named Minnie Mouse"); 2 ink.
/// (1) A BOTTOMLESS PIT discards Ghost Hunter, and FRESH START plays her back for 2: ADORING FANS
/// waits with her as "them". (2) The other BOTTOMLESS PIT discards the Duo, and FRESH START shifts it
/// onto Mickey Mouse and Ghost Hunter (8.10.8.3). Returns the game before ADORING FANS resolves, the
/// stack's slot (the first base's), and Mickey's and Ghost Hunter's slots. Ghost Hunter takes the
/// lowest free slot as she enters play; with `ghost_lower` a slot below Mickey's is freed first
/// (a Dash Parr - Dodgeball Dynamo put there and banished), so she is the first base.
fn adoring_fans_across_a_duo_shift(ghost_lower: bool) -> (Game, u8, u8, u8) {
    let db = db();
    let (ghost, duo) = (card(&db, GHOST_HUNTER), card(&db, DUO));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ghost, duo], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    g.test_spawn(0, card(&db, STITCH), false, false).unwrap();
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    let spacer = ghost_lower.then(|| g.test_spawn(0, card(&db, SPACER), false, false).unwrap());
    let mickey = g.test_spawn(0, card(&db, MICKEY), false, false).unwrap();
    if let Some(s) = spacer {
        g.test_banish(s);
        settle(&mut g);
    }
    assert!(g.is_settled() && g.to_move() == 0);
    g.apply(Move::EndTurn);
    // (1) A BOTTOMLESS PIT asks for the card to discard from the two in hand (declining banishes
    // Meeko): Ghost Hunter.
    let pit = first_bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Choose(1), Move::Decline]);
    g.apply(pit);
    let at = (0..2u16).find(|&i| g.hand_card(0, i as u8) == ghost).expect("Ghost Hunter is in hand");
    g.apply(Move::Choose(at));
    assert!(in_discard(&g, 0, GHOST_HUNTER), "BOTTOMLESS PIT discarded Ghost Hunter");
    // FRESH START: yes, and play her from the discard (the only way 2 ink allows).
    let fresh = first_bag_choice_where(&g, "FRESH START", |h| accept_then(h, &|h| h.legal().as_slice() == [Move::Choose(0)]));
    g.apply(fresh);
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
    let minnie = (0..MAX_SLOTS as u8).find(|&s| g.test_card_at(s) == Some(ghost)).expect("Ghost Hunter is in play");
    assert_eq!(minnie < mickey, ghost_lower, "Ghost Hunter's slot against Mickey's");
    // (2) The other BOTTOMLESS PIT discards the Duo (the one card left in hand).
    let pit = first_bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Decline] && hand_len(h, 0) == 1);
    g.apply(pit);
    g.apply(Move::Choose(0));
    assert!(in_discard(&g, 0, DUO), "BOTTOMLESS PIT discarded the Duo");
    // FRESH START: yes, and Duo-shift it onto Mickey Mouse and Ghost Hunter (Duo Shift 0).
    let fresh = first_bag_choice_where(&g, "FRESH START", |h| accept_then(h, &|h| h.legal().as_slice() == [Move::Choose(0)]));
    g.apply(fresh);
    g.apply(Move::Choose(1));
    g.apply(Move::Choose(0));
    let stack = mickey.min(minnie);
    assert_eq!(g.test_card_at(stack), Some(duo), "the Duo is on top of both bases, in the first base's slot");
    assert!(!g.test_in_play(mickey.max(minnie)), "the second base's stack joined the first base's (8.10.8.3)");
    assert!(!g.test_exerted(stack), "both bases were ready, so the Duo entered ready (8.10.4.2)");
    assert_eq!(hand_len(&g, 0), 0);
    (g, stack, mickey, minnie)
}

/// D23 (a): Ghost Hunter, the card ADORING FANS waits for, entered play after Mickey Mouse, so her
/// slot is the higher one and the Duo Shift takes her stack as its second base. "Them" is the stack
/// she is now in (interim reading (a) of B26, as for the first base and a plain Shift: 8.10.5), so
/// saying yes exerts the Duo and draws a card, as Python does. Rust looked for her in the vacated
/// slot, found no card, and exerted and drew nothing.
#[test]
fn d23a_them_absorbed_as_the_duo_shifts_second_base_is_the_merged_stack() {
    let (mut g, stack, mickey, minnie) = adoring_fans_across_a_duo_shift(false);
    assert!(minnie > mickey, "Ghost Hunter is the second base");
    assert_eq!(g.test_lim_abs(), (1, false), "one card kept by name, the one ADORING FANS waits for, inline");
    settle_accepting(&mut g);
    assert!(g.test_exerted(stack), "ADORING FANS exerted the Duo stack, the stack Ghost Hunter is in");
    assert_eq!(hand_len(&g, 0), 1, "and its player drew a card");
}

/// Control: with a slot below Mickey Mouse's free, Ghost Hunter takes it and is the Duo Shift's
/// first base. "Them" is the stack she is in, as before this unit: ADORING FANS exerts the Duo and
/// draws a card. The two orders now give the same answer.
#[test]
fn d23a_control_them_as_the_duo_shifts_first_base_is_the_merged_stack() {
    let (mut g, stack, mickey, minnie) = adoring_fans_across_a_duo_shift(true);
    assert!(minnie < mickey, "Ghost Hunter is the first base");
    assert_eq!(g.test_lim_abs(), (0, false), "no ability waits for a card of the second base (Mickey Mouse)");
    settle_accepting(&mut g);
    assert!(g.test_exerted(stack), "ADORING FANS exerted the Duo stack, the stack Ghost Hunter is in");
    assert_eq!(hand_len(&g, 0), 1, "and its player drew a card");
}

/// Bookkeeping, not a rule: a two-base Duo Shift with no ability waiting for a card of its second
/// base keeps no name for that base's cards (`Trail::lim_abs` has no row and stays inline), so
/// cloning the game afterwards allocates nothing for it (search clones `Game` constantly). In player
/// 0's Main Phase, Mickey Mouse & Minnie Mouse - Adventuring Duo is Duo-shifted from the hand onto
/// Mickey Mouse - True Friend and Minnie Mouse - Spinning Skater (8.10.8.3).
#[test]
fn d23a_a_duo_shift_with_no_ability_waiting_keeps_no_names() {
    let db = db();
    let duo = card(&db, DUO);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo], &[]], 0);
    let mickey = g.test_spawn(0, card(&db, MICKEY), false, false).unwrap();
    let minnie = g.test_spawn(0, card(&db, "Minnie Mouse - Spinning Skater"), false, false).unwrap();
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Duo { .. } } if g.hand_card(0, *hand) == duo))
        .expect("the Duo Shift is offered");
    g.apply(shift);
    settle(&mut g);
    assert_eq!(g.test_card_at(mickey.min(minnie)), Some(duo), "the Duo is on top of both bases");
    assert!(!g.test_in_play(mickey.max(minnie)), "the second base's stack joined the first base's");
    assert_eq!(g.test_lim_abs(), (0, false), "no row: nothing waits for a card of the second base");
}

/// The latent limit `absorb_slot_limits` stops on (unit event_latents, found while fixing D23 (a)):
/// a Temporary Shift card's return ("At the end of your turn, if this card is in play, ... return
/// only that card to your hand", 8.10.8.5) waits in the end-of-turn bag when a Duo or Combo Shift
/// takes its stack as the second base. The card is still in play, in the merged stack, so it must
/// still return (the official Attack of the Vine ruling, 1.1.4); this engine would look for it in
/// the vacated slot and lose the return, so it stops, naming the limit. No Core Temporary Shift
/// card can be in a Duo or Combo base's stack, so this test edits a copy of the card database:
/// Mickey Mouse - Brave Little Prince's Shift becomes a Temporary Shift. It is shifted onto Mickey
/// Mouse - True Friend (the higher slot); at the end of the turn BOTTOMLESS PIT discards Mickey
/// Mouse & Minnie Mouse - Adventuring Duo and FRESH START Duo-shifts it onto Minnie Mouse -
/// Spinning Skater and that stack while its return waits.
#[test]
#[should_panic(expected = "would lose the return")]
fn d23a_a_waiting_temporary_return_in_the_second_base_stops_loudly() {
    let mut copy = (*db()).clone();
    let prince = card(&copy, "Mickey Mouse - Brave Little Prince");
    assert_eq!(copy.cards[prince as usize].kw.shift, ShiftKind::Name);
    copy.cards[prince as usize].kw.shift = ShiftKind::Temporary;
    let db = std::sync::Arc::new(copy);
    let duo = card(&db, DUO);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[prince, duo], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, card(&db, PAIR), false, false).unwrap();
    g.test_spawn(0, card(&db, MEEKO), true, false).unwrap();
    let minnie = g.test_spawn(0, card(&db, "Minnie Mouse - Spinning Skater"), false, false).unwrap();
    let mickey = g.test_spawn(0, card(&db, MICKEY), false, false).unwrap();
    assert!(minnie < mickey, "the Mickey Mouse stack will be the second base");
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Shift { onto, .. } } if *onto == mickey && g.hand_card(0, *hand) == prince))
        .expect("Brave Little Prince can shift onto Mickey Mouse");
    g.apply(shift);
    settle(&mut g);
    assert_eq!(g.test_card_at(mickey), Some(prince));
    g.apply(Move::EndTurn);
    // BOTTOMLESS PIT discards the Duo (the one card in hand) while the Temporary return waits.
    let pit = first_bag_choice_where(&g, "BOTTOMLESS PIT", |h| h.legal().as_slice() == [Move::Choose(0), Move::Decline] && hand_len(h, 0) == 1);
    g.apply(pit);
    g.apply(Move::Choose(0));
    assert!(in_discard(&g, 0, DUO), "BOTTOMLESS PIT discarded the Duo");
    // FRESH START, chosen while the return still waits (Brave Little Prince still on its stack).
    let fresh = first_bag_choice_where(&g, "FRESH START", |h| {
        h.test_card_at(mickey) == Some(prince) && accept_then(h, &|h| h.legal().as_slice() == [Move::Choose(0)])
    });
    g.apply(fresh);
    g.apply(Move::Choose(1));
    // The Duo Shift onto Spinning Skater (first base) and the Brave Little Prince stack (second).
    g.apply(Move::Choose(0));
}
