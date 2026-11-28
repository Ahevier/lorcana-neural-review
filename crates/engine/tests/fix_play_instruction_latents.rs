//! Unit play_instruction_latents (known issues D18, D19 and D20): engine paths around playing a
//! card through a play permission or a play instruction (lab_reveal.rs `pr_options`,
//! `pr_execute`, `lab_play_rule`, `play_from_zone`; game.rs `begin_action`, `duo_onto`,
//! `choose_duo_at`). Rules references are to references/rules-2026-10.txt; card texts are the
//! current ones in data/allCards.json (1.1.5).
//!
//! - D18: a card played from the discard through a permission or an instruction is announced as
//!   leaving the discard with no card (this turn's history row named card 0). No Core reader asks
//!   which card left (Anna - Soothing Sister's UNUSUAL TRANSFORMATION, The Horned King -
//!   Triumphant Ghoul's GRAND MACHINATIONS and Kristoff - Icy Explorer's STROKE OF LUCK only ask
//!   whether one did), so it is latent; the row now names the card, as the other discard exits
//!   in this path do.
//! - D19: cards our catalog doesn't run (no lab program; no Core card) on lab paths: Remember Me's
//!   name lock now reads every name of the card (5.2.6), and a card with a native effect played
//!   while another effect resolves stops the engine instead of replacing that effect.
//! - D20: latent play-instruction paths. Most need a card no Core card is, so the tests below edit
//!   a copy of the card database, as each test says.

use std::sync::Arc;

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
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

/// Resolve pending choices taking a `Choose` whenever one is offered (the first one).
fn settle_choosing(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| matches!(m, Move::Choose(_))).unwrap_or(moves[0]);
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

fn legal(g: &Game, m: Move) -> bool {
    g.legal().as_slice().contains(&m)
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

/// Player 0's summary board line of the permanent `name` ("name|R/X|dry/new|dmgN|at:L|underN|…").
fn line(g: &Game, name: &str) -> Option<String> {
    names(&player(g, 0)["board"]).into_iter().find(|b| b.split('|').next() == Some(name))
}

/// The moves that play `card` (any copy) from the discard through a permission.
fn plays_from_discard(g: &Game, card: u16) -> Vec<Move> {
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .filter(|m| matches!(m, Move::PlayRule { zone: 1, index, perm, .. } if g.play_rule_card(0, 1, *index, *perm) == Some(card)))
        .collect()
}

/// Whether a copy of `card` in player 0's hand can be played (cast) from there.
fn castable_from_hand(g: &Game, card: u16) -> bool {
    g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == card))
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

/// The `RevealSpec` index of the first op of kind `kind` (its `Debug` name) in `card`'s program,
/// nested blocks included.
fn spec_of(db: &CardDb, card: u16, kind: &str) -> usize {
    let lab = db.lab.cards[db.cards[card as usize].lab_ix as usize];
    for e in 0..lab.n_effects as usize {
        let eff = db.lab.effects[lab.effects as usize + e];
        let mut todo = vec![(eff.ops, eff.nops)];
        while let Some((at, n)) = todo.pop() {
            for i in at..at + n {
                let op = db.lab.ops[i as usize];
                if format!("{:?}", op.kind) == kind {
                    return op.ext as usize;
                }
                todo.push((op.child, op.nchild));
                todo.push((op.else_at, op.else_n));
            }
        }
    }
    panic!("{} has no {kind} op", db.cards[card as usize].full_name);
}

// ---- D18: the history row of a card played from the discard names it (6.1.11, 7.1.6). ----

/// D18. The Horned King - Merciless Master, CAULDRON'S POWER: "While this character is exerted,
/// you may play characters from your discard. If you do, they enter play exerted. (You pay all
/// costs.)" Abuelita - Loving Grandmother played from the discard through it leaves the discard
/// (Python `_emit(s, 'discard_left', owner, card=cid)`): this turn's history row is about her. It
/// named card 0 (the permission plays through `play_from_zone` -> `pr_execute`).
#[test]
fn d18_a_permission_play_from_the_discard_records_the_card_that_left() {
    let db = db();
    let king = card(&db, "The Horned King - Merciless Master");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, king, true, false).unwrap();
    g.test_discard(0, abuelita);
    assert!(g.test_discard_left_this_turn().is_empty(), "setup: nothing left a discard yet");
    let play = plays_from_discard(&g, abuelita);
    assert!(!play.is_empty(), "setup: CAULDRON'S POWER lets her be played from the discard");
    g.apply(play[0]);
    settle(&mut g);
    assert!(line(&g, "Abuelita - Loving Grandmother").is_some(), "she was played from the discard");
    assert_eq!(g.test_discard_left_this_turn(), vec![(0, abuelita)], "the history row names the card that left the discard");
}

/// D18. Lady Tremaine - Sinister Socialite, EXPEDIENT SCHEMES: "Whenever this character quests, if
/// you've put a card under her this turn, you may play an action with cost 5 or less from your
/// discard for free, then put that action card on the bottom of your deck instead of into your
/// discard." If I Didn't Have You, played from the discard by the instruction (`lab_play_rule` ->
/// `pr_execute`), leaves the discard: the row names it. It named card 0.
#[test]
fn d18_an_instruction_play_from_the_discard_records_the_card_that_left() {
    let db = db();
    let lady = card(&db, "Lady Tremaine - Sinister Socialite");
    let song = card(&db, "If I Didn't Have You");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    g.test_discard(0, song);
    let l = g.test_spawn(0, lady, false, false).unwrap();
    g.apply(Move::Boost(l));
    settle(&mut g);
    let hand = names(&player(&g, 0)["hand"]).len();
    g.apply(Move::Quest(l));
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), hand + 2, "setup: the song was played from the discard and drew 2");
    assert_eq!(g.test_discard_left_this_turn(), vec![(0, song)], "the history row names the card that left the discard");
}

// ---- D19: cards outside the Core catalog (no lab program) on lab paths. ----

/// D19. Remember Me: "For the rest of this turn, you may play characters from your discard. If you
/// do, they enter play exerted and you can't play characters with the same name as characters you
/// played this way this turn." Basil - Practiced Detective isn't in the Core catalog (no lab
/// program, so our catalog lists no printed names for it); its name is Basil, as Basil - Tenacious
/// Mouse's is (5.2.6, 5.2.6.1). Played through Remember Me, it locks "Basil": a second copy in the
/// discard and Basil - Tenacious Mouse in hand can't be played. And played first, Basil -
/// Tenacious Mouse locks Basil - Practiced Detective. The lock recorded no name for the card
/// outside the catalog (`printed_names`) and never matched it.
#[test]
fn d19_remember_me_locks_a_name_of_a_card_outside_the_catalog() {
    let db = db();
    let remember = card(&db, "Remember Me");
    let outside = card(&db, "Basil - Practiced Detective");
    let core = card(&db, "Basil - Tenacious Mouse");
    assert_eq!(db.cards[outside as usize].lab_ix, u16::MAX, "setup: Basil - Practiced Detective has no lab program");
    assert_ne!(db.cards[core as usize].lab_ix, u16::MAX, "setup: Basil - Tenacious Mouse is a Core card");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let start = |hand: &[u16], discard: &[u16]| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
        g.test_ink(0, 10);
        for c in discard {
            g.test_discard(0, *c);
        }
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        settle(&mut g);
        assert_eq!(player(&g, 0)["ready_ink"], 4, "setup: Remember Me paid");
        g
    };

    // The card outside the catalog first.
    let mut g = start(&[remember, core], &[outside, outside]);
    assert!(castable_from_hand(&g, core), "setup: Basil - Tenacious Mouse can be played from the hand");
    let play = plays_from_discard(&g, outside);
    assert!(!play.is_empty(), "setup: Basil - Practiced Detective can be played through Remember Me");
    g.apply(play[0]);
    settle(&mut g);
    assert!(line(&g, "Basil - Practiced Detective").is_some(), "it was played from the discard");
    assert!(plays_from_discard(&g, outside).is_empty(), "the other Basil - Practiced Detective has the locked name");
    assert!(!castable_from_hand(&g, core), "Basil - Tenacious Mouse has the locked name (5.2.6.1)");
    g.audit().unwrap();

    // The Core card first.
    let mut g = start(&[remember, outside], &[core]);
    assert!(castable_from_hand(&g, outside), "setup: Basil - Practiced Detective can be played from the hand");
    let play = plays_from_discard(&g, core);
    assert!(!play.is_empty(), "setup: Basil - Tenacious Mouse can be played through Remember Me");
    g.apply(play[0]);
    settle(&mut g);
    assert!(!castable_from_hand(&g, outside), "Basil - Practiced Detective has the locked name (5.2.6.1)");
    g.audit().unwrap();
}

/// D19. Friends on the Other Side ("Draw 2 cards.") isn't in the Core catalog: its effect is the
/// native program, started as it is played. Played from the discard by Lady Tremaine - Sinister
/// Socialite's EXPEDIENT SCHEMES while that ability resolves, it replaced the resolving ability's
/// frame, whose next step then skipped the song's first instruction: nothing was drawn (the test
/// fixture of unit slot_reuse_history_and_floats). The rules have it wait in the Play zone behind
/// the resolving effect (6.7.8, 6.7.8.1), which the engine does for lab effects only, so it stops.
#[test]
#[should_panic(expected = "has no lab program (outside the Core catalog) and was played while another effect resolves")]
fn d19_a_native_action_played_while_an_ability_resolves_stops_the_engine() {
    let db = db();
    let lady = card(&db, "Lady Tremaine - Sinister Socialite");
    let song = card(&db, "Friends on the Other Side");
    assert_eq!(db.cards[song as usize].lab_ix, u16::MAX, "setup: Friends on the Other Side has no lab program");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    g.test_discard(0, song);
    let l = g.test_spawn(0, lady, false, false).unwrap();
    g.apply(Move::Boost(l));
    settle(&mut g);
    g.apply(Move::Quest(l));
    settle_choosing(&mut g);
}

// ---- D20: latent play-instruction paths. ----

/// A copy of the database in which `card`'s first `kind` op has its spec edited by `edit`.
fn edited(card_name: &str, kind: &str, edit: impl Fn(&mut RevealSpecView)) -> Arc<CardDb> {
    let mut copy = (*db()).clone();
    let c = card(&copy, card_name);
    let ext = spec_of(&copy, c, kind);
    let s = &mut copy.lab.reveals[ext];
    let mut v = RevealSpecView { free: s.pr_free, allow_shift: s.pr_allow_shift, rush_end_banish: s.pr_rush_end_banish };
    edit(&mut v);
    s.pr_free = v.free;
    s.pr_allow_shift = v.allow_shift;
    s.pr_rush_end_banish = v.rush_end_banish;
    Arc::new(copy)
}

/// The play-instruction flags these tests edit.
struct RevealSpecView {
    free: bool,
    allow_shift: bool,
    rush_end_banish: bool,
}

/// Maleficent & Diablo - Evil Incarnate, FOOLS!: "You may put 5 character cards from your discard
/// on the bottom of your deck in any order to shift this character for free." Rapunzel & Flynn
/// Rider - Unlikely Pair quests with no ink, Diablo - Watchful Raven in play and 5 other character
/// cards in the discard; CLEVER SWAP draws and discards her and FRESH START ("During your turn,
/// whenever you discard a character card, you may play that character from your discard. (You
/// pay all costs.)") is accepted (unit a36_instruction_paths' position).
fn fresh_start_with_fools(db: &Arc<CardDb>) -> Game {
    let md = card(db, "Maleficent & Diablo - Evil Incarnate");
    let pair = card(db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[md], &[]], 0);
    let r = g.test_spawn(0, pair, false, false).unwrap();
    g.test_spawn(0, card(db, "Diablo - Watchful Raven"), false, false).unwrap();
    for k in ["Abigail & Amelia - Gossiping Geese", "Pedro Madrigal - Family Patriarch", "Roz - Always Watching", "Mickey Mouse - True Friend", "Thomas O'Malley - Savvy Vagabond"] {
        g.test_discard(0, card(db, k));
    }
    g.apply(Move::Quest(r));
    g.apply(Move::Choose(1));
    assert_eq!(g.hand_card(0, 0), md);
    g.apply(Move::Choose(0));
    g.apply(Move::Choose(1));
    g
}

/// D20. After the instruction's play op, `lab_play_rule` runs its steps that read the card just
/// played. When the play still waits on its player's choice (here FOOLS!'s cost cards,
/// `Pending::ShiftCost`; also Sing Together's singers or a two-base Shift's position), the card
/// isn't in play yet: Mystical Inkcaster's "They gain Rush. At the end of your turn, banish them."
/// found no card and did nothing. No Core instruction has both (Mystical Inkcaster plays for free
/// and doesn't shift), so FRESH START gets the step in a copy of the database. The engine stops.
#[test]
#[should_panic(expected = "rush_end_banish")]
fn d20_a_step_after_the_play_while_fools_waits_stops_the_engine() {
    let db = edited("Rapunzel & Flynn Rider - Unlikely Pair", "PlayruleInstruction", |v| v.rush_end_banish = true);
    let mut g = fresh_start_with_fools(&db);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "setup: FRESH START's one way to play her is FOOLS!");
    g.apply(Move::Choose(0));
}

/// D20. Mystical Inkcaster, SPECIAL SUMMONS: "Play a character with cost 5 or less for free. They
/// gain Rush. At the end of your turn, banish them." "They" is the character played (6.1.11); one
/// shifted on top of its base is that character too (8.10.1). The step looked for a newly occupied
/// place, which a Shift never makes, so the shifted character got neither. Mystical Inkcaster
/// doesn't let a character be shifted, so in a copy of the database it does (`allow_shift`):
/// Mickey Mouse - Brave Little Prince shifts for free onto a drying Mickey Mouse - True Friend; the
/// stack is drying (8.10.4) and can challenge only with Rush, which it has; at the end of the
/// turn it is banished with the card under it (8.10.7).
#[test]
fn d20_rush_end_banish_reaches_a_character_shifted_by_the_instruction() {
    let db = edited("Mystical Inkcaster", "PlayruleInstruction", |v| v.allow_shift = true);
    let inkcaster = card(&db, "Mystical Inkcaster");
    let prince = card(&db, "Mickey Mouse - Brave Little Prince");
    let friend = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[prince], &[]], 0);
    g.test_ink(0, 3);
    let i = g.test_spawn(0, inkcaster, false, false).unwrap();
    let base = g.test_spawn(0, friend, false, true).unwrap();
    let foe = g.test_spawn(1, card(&db, "Aurora - Regal Princess"), true, false).unwrap();
    activate(&mut g, i);
    // The instruction's options: find the one that shifts her onto Mickey Mouse - True Friend.
    let options: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))).collect();
    let mut shifted = None;
    for m in options {
        let mut h = g.clone();
        h.apply(m);
        settle(&mut h);
        if line(&h, "Mickey Mouse - Brave Little Prince").is_some_and(|l| l.split('|').nth(5) == Some("under1")) {
            shifted = Some(h);
            break;
        }
    }
    let mut g = shifted.expect("setup: the copy's Mystical Inkcaster offers the free Shift");
    assert_eq!(slot_of(&g, prince), base, "setup: she is on top of Mickey Mouse - True Friend");
    assert_eq!(line(&g, "Mickey Mouse - Brave Little Prince").unwrap().split('|').nth(2), Some("new"), "setup: the stack is drying (8.10.4)");
    assert!(legal(&g, Move::Challenge { attacker: base, defender: foe }), "they gain Rush: the drying stack can challenge");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_card_at(base).is_none(), "at the end of the turn they are banished");
    assert_eq!(g.test_discard_len(0), 2, "with the card under it (8.10.7)");
}

/// D20. Chernabog - Unnatural Force, DARK DANCE: "you may shuffle chosen opposing character into
/// their player's deck. If you do, that player may play a character from their discard for free."
/// That player isn't the active one. In a copy of the database the play pays costs and may shift
/// (no Core instruction that pays costs resolves for a player during another player's turn), so
/// the opponent may pay Maleficent & Diablo - Evil Incarnate's FOOLS! (rules 4.3.2.2, 1.5.5). The
/// option used to be dropped silently; `Pending::ShiftCost` is paid only by the active player, so
/// the engine stops instead.
#[test]
#[should_panic(expected = "Pending::ShiftCost is paid only by the active player")]
fn d20_fools_for_a_player_other_than_the_active_one_stops_the_engine() {
    let db = edited("Chernabog - Unnatural Force", "PlayruleInstruction", |v| {
        v.free = false;
        v.allow_shift = true;
    });
    let chernabog = card(&db, "Chernabog - Unnatural Force");
    let diablo = card(&db, "Diablo - Watchful Raven");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[chernabog], &[]], 0);
    g.test_ink(0, 5);
    let a = g.test_spawn(1, diablo, false, false).unwrap();
    g.test_spawn(1, diablo, false, false).unwrap();
    g.test_discard(1, card(&db, "Maleficent & Diablo - Evil Incarnate"));
    for k in ["Abigail & Amelia - Gossiping Geese", "Pedro Madrigal - Family Patriarch", "Roz - Always Watching", "Mickey Mouse - True Friend", "Thomas O'Malley - Savvy Vagabond"] {
        g.test_discard(1, card(&db, k));
    }
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = if moves.contains(&Move::Choose(a as u16)) { Move::Choose(a as u16) } else { moves[0] };
        g.apply(m);
    }
}

/// D20. Rule 8.4.1: Boost N means "Once during your turn, you may pay N ⬡ to put the top card of
/// your deck facedown under this card"; 6.1.13.2: "once" checks whether that ability has resolved;
/// 8.10.5: the shifted character "doesn't gain the text of the character it's put on top of". A
/// two-base Combo Shift put the new card on top with the first base's Boost already used (and
/// its payment-limit counts). No Core Duo or Combo card has Boost, so in a copy of the database
/// Sulley - Strategic Scarer and Sulley & Boo - Scare Buddies have Boost 1: Sulley boosts, Sulley
/// & Boo shifts onto him and Boo - Human Child, and may boost too.
#[test]
fn d20_a_two_base_shift_has_its_own_boost() {
    let mut copy = (*db()).clone();
    let sulley = card(&copy, "Sulley - Strategic Scarer");
    let combo = card(&copy, "Sulley & Boo - Scare Buddies");
    let boo = card(&copy, "Boo - Human Child");
    copy.cards[sulley as usize].kw.boost = 1;
    copy.cards[combo as usize].kw.boost = 1;
    let db = Arc::new(copy);
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[combo], &[]], 0);
    g.test_ink(0, 6);
    let a = g.test_spawn(0, sulley, false, false).unwrap();
    let b = g.test_spawn(0, boo, false, false).unwrap();
    g.apply(Move::Boost(a));
    settle(&mut g);
    assert!(!legal(&g, Move::Boost(a)), "setup: Sulley's Boost is used this turn");
    let duo = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Duo { a: x, b: y }, .. } if (*x, *y) == (a, b) || (*x, *y) == (b, a)))
        .expect("setup: the two-base Combo Shift");
    g.apply(duo);
    settle(&mut g);
    let s = slot_of(&g, combo);
    assert_eq!(line(&g, "Sulley & Boo - Scare Buddies").unwrap().split('|').nth(5), Some("under3"), "setup: onto both, over Sulley's Boost card");
    assert!(legal(&g, Move::Boost(s)), "the new card's own Boost hasn't been used (6.1.13.2, 8.10.5)");
}

/// D20. The position decision of a two-base Shift (`Pending::DuoAt`, the official Q&A, 1.1.4) for
/// a stack that left play before the answer, its place then taken by another card (no path does
/// this; the test banishes the stack and puts a card there directly). That card is a new card
/// (7.1.6): it isn't put at the chosen location and doesn't enter play there. The answer checked
/// only that the place was occupied and gave the new card the position.
#[test]
fn d20_a_duo_position_answer_ignores_a_new_card_in_the_stacks_place() {
    let db = db();
    let combo = card(&db, "Sulley & Boo - Scare Buddies");
    let location = card(&db, "Graveyard of Christmas Future - Lonely Resting Place");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[combo], &[]], 0);
    g.test_ink(0, 6);
    let l1 = g.test_spawn(0, location, false, false).unwrap();
    let a = g.test_spawn(0, card(&db, "Sulley - Strategic Scarer"), false, false).unwrap();
    let b = g.test_spawn(0, card(&db, "Boo - Human Child"), false, false).unwrap();
    g.apply(Move::Relocate { character: a, location: l1 });
    settle(&mut g);
    assert_eq!((g.test_at(a), g.test_at(b)), (l1, 255), "setup: Sulley is at the location, Boo at none");
    let duo = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. }))
        .expect("setup: the two-base Combo Shift");
    g.apply(duo);
    let asked = vec![Move::Choose(255), Move::Choose(l1 as u16)];
    assert_eq!(g.legal().as_slice(), asked.as_slice(), "setup: its position is asked");
    let d = slot_of(&g, combo);
    g.test_banish(d);
    let newcomer = g.test_spawn(0, card(&db, "Abuelita - Loving Grandmother"), false, false).unwrap();
    assert_eq!(newcomer, d, "setup: another card is in the stack's place");
    g.apply(Move::Choose(l1 as u16));
    settle(&mut g);
    assert_eq!(g.test_at(newcomer), 255, "the new card isn't put at the location chosen for the stack");
}
