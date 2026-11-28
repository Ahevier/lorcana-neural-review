//! Unit a09_mode_source_left (known issue A09, its one residual): a "choose one" mode on "this
//! character" after this character has left play.
//!
//! Cards (their current text, rule 1.1.5, in data/allCards.json); the only Core "choose one"
//! programs with a mode on the ability's own card (`self_op`), found by walking every `branch` and
//! `choice_mode` program in data/executable.min.json:
//! - Tramp - Quick on His Feet, GIVE CHASE: "When you play this character, choose one: • Exert
//!   chosen character with 1 ¤ or less. • This character gains Rush this turn."
//! - Camilo Madrigal - Prankster, MANY FORMS: "At the start of your turn, you may choose one: • This
//!   character gets +1 ◊ this turn. • This character gains Challenger +2 this turn."
//! - Mrs. Incredible - Super Stretchy, FLEXIBLE THINKING: "At the start of your turn, you may choose
//!   one: • This character gains Evasive until the start of your next turn. • This character gets
//!   +1 ◊ this turn."
//! - The Robot Queen, MAJOR MALFUNCTION: "Whenever you play a character, you may pay 1 ⬡ and banish
//!   this item to deal 2 damage to chosen character." (Tramp has 2 ⛉.) Coconut Basket, CONSIDER THE
//!   COCONUT: "Whenever you play a character, you may remove up to 2 damage from chosen character."
//!
//! Rules (references/rules-2026-10.txt):
//! - 7.7.3.1 and 7.7.4.2: abilities that trigger together wait in the bag and the active player
//!   chooses which of theirs resolves first, so one can banish Tramp before GIVE CHASE resolves.
//! - 7.1.6: "If a card enters any other zone from play, ... that card becomes a new card." An
//!   instruction on "this character" then has no card to act on and doesn't happen (6.1.1,
//!   6.1.11.1); a card put into its place since is another card. Both engines already run the
//!   instruction so (Rust `lab_step`'s `SelfOp`, engine cff77af, A50; Python finds no card by uid).
//! - 6.1.5.2: "If the effect is '[A] or [B],' the player is required to choose [A] or [B] ... If [A]
//!   can't be chosen, then [B] has to be chosen, and vice versa." Decision 4
//!   (docs/RULES-DECISIONS.md section 8): a mode can't be chosen only when it can't be done at all,
//!   and with no mode open the effect resolves with no effect (1.7.7: "If no legal choices exist,
//!   then the effect resolves with no effect").
//!
//! So with the card gone, a mode on "this character" can't be chosen. Both engines offered it
//! (Rust `lab_part_open` sent `SelfOp` to `lab_target_open`, which counted it open; Python
//! `_mode_target_open` likewise): with Tramp gone and a character of 1 ¤ or less in play, the
//! player could take the Rush mode, do nothing, and spare that character.
//!
//! Not changed here: whether a "you may" whose instruction can't be done is still offered is open
//! question B28; MANY FORMS' and FLEXIBLE THINKING's "you may" stays offered as before.

use lorcana_engine::*;
use std::sync::Arc;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Apply `m` once it is checked to be legal (`Game::apply` doesn't check).
fn step(g: &mut Game, m: Move) {
    let moves = legal(g);
    assert!(moves.contains(&m), "{m:?} isn't legal here: {moves:?}");
    g.apply(m);
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(db: &CardDb) -> Vec<u16> {
    vec![card(db, "Hen Wen's Visions"); 40]
}

/// Cast `c` from the hand of the player to move, for its ink cost.
fn play(g: &mut Game, c: u16) {
    let me = g.to_move();
    let m = legal(g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { hand: i, how: How::Cast { exerted: false } } if g.hand_card(me, *i) == c))
        .expect("the card can be cast");
    g.apply(m);
}

/// Player 0's board rows (`name|R or X|dry|dmg|at|under|s w l`), sorted.
fn board(g: &Game) -> Vec<String> {
    g.summary()["players"][0]["board"].as_array().unwrap().iter().map(|b| b.as_str().unwrap().to_string()).collect()
}

/// Player 0 plays Tramp - Quick on His Feet (2 ⬡) with The Robot Queen in play and 1 ⬡ left, and
/// `foe` (if any) in play for player 1. GIVE CHASE and MAJOR MALFUNCTION wait in the bag (7.7.3.1);
/// Tramp's player resolves MAJOR MALFUNCTION first (7.7.4.2), pays 1 ⬡, banishes The Robot Queen and
/// deals 2 damage to Tramp, who is banished (2 ⛉). Returns the game as GIVE CHASE resolves, and the
/// place in play Tramp left.
fn give_chase_after_the_robot_queen(db: &Arc<CardDb>, foe: Option<u16>) -> (Game, u8) {
    let tramp = card(db, "Tramp - Quick on His Feet");
    let queen = card(db, "The Robot Queen");
    let deck = deck_of(db);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tramp], &[]], 0);
    g.test_ink(0, 3);
    let q = g.test_spawn(0, queen, false, false).unwrap();
    if let Some(f) = foe {
        g.test_spawn(1, f, false, false).unwrap();
    }
    play(&mut g, tramp);
    let t = slot_of(&g, tramp);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "two abilities wait in the bag; his player orders them");
    step(&mut g, Move::Choose(0));
    assert_eq!(legal(&g), vec![Move::Choose(1), Move::Decline], "MAJOR MALFUNCTION resolves first: its \"may\"");
    step(&mut g, Move::Choose(1));
    step(&mut g, Move::Choose(t as u16));
    assert!(!g.test_in_play(t) && g.test_card_at(t).is_none(), "2 damage banished Tramp (2 ⛉); his place is empty");
    assert!(!g.test_in_play(q), "The Robot Queen banished itself to deal the damage");
    (g, t)
}

/// Tramp - Quick on His Feet's GIVE CHASE after The Robot Queen banished him, with Big Nose - Lovesick
/// Poet (1 ¤) in play: "This character gains Rush this turn" can't be done at all (7.1.6, 6.1.1), so
/// the exert has to be chosen (6.1.5.2; decision 4) and Big Nose is exerted. Both modes used to be
/// offered, and the Rush mode did nothing, sparing Big Nose. This is a legal sequence of a real game.
#[test]
fn give_chase_after_the_robot_queen_banished_tramp_has_to_exert() {
    let db = db();
    let nose = card(&db, "Big Nose - Lovesick Poet");
    let (mut g, _) = give_chase_after_the_robot_queen(&db, Some(nose));
    let n = slot_of(&g, nose);
    assert_eq!(
        legal(&g),
        vec![Move::Choose(0)],
        "GIVE CHASE (Tramp - Quick on His Feet) after The Robot Queen banished him: \"This character gains \
         Rush this turn\" can't be done at all (7.1.6, 6.1.1), so \"Exert chosen character with 1 ¤ or less\" \
         has to be chosen (6.1.5.2; decision 4)"
    );
    step(&mut g, Move::Choose(0));
    step(&mut g, Move::Choose(n as u16));
    assert!(g.is_settled());
    assert!(g.test_exerted(n), "Big Nose - Lovesick Poet was exerted");
}

/// The same with no character of 1 ¤ or less in play: neither mode can be done at all, so GIVE CHASE
/// resolves with no effect (1.7.7) and offers nothing. The Rush mode used to be offered alone.
#[test]
fn give_chase_with_tramp_gone_and_nothing_to_exert_resolves_with_no_effect() {
    let db = db();
    let (g, t) = give_chase_after_the_robot_queen(&db, None);
    assert!(
        g.is_settled(),
        "GIVE CHASE with Tramp gone and no character of 1 ¤ or less: no mode can be chosen, so it resolves \
         with no effect (1.7.7); offered: {:?}",
        legal(&g)
    );
    assert!(g.test_card_at(t).is_none());
}

/// The bag index of GIVE CHASE: its first decision is the "choose one", which never offers `Decline`;
/// CONSIDER THE COCONUT's "you may" always does.
fn give_chase_index(g: &Game) -> u16 {
    legal(g)
        .into_iter()
        .filter_map(|m| if let Move::Choose(k) = m { Some(k) } else { None })
        .find(|&k| {
            let mut o = g.clone();
            o.apply(Move::Choose(k));
            !legal(&o).contains(&Move::Decline)
        })
        .expect("GIVE CHASE waits in the bag")
}

/// Constructed: Tramp is played with Coconut Basket in play, so GIVE CHASE and CONSIDER THE COCONUT
/// wait in the bag; Tramp is banished while they wait and Minnie Mouse - Curious Adventurer is put
/// into the place he left. Minnie isn't "this character": Tramp became a new card when he left play
/// (7.1.6). So the Rush mode still can't be done at all, and only the exert is offered: an empty
/// place and a refilled one are the same (`live_src`).
#[test]
fn give_chase_a_card_put_into_tramps_place_is_not_this_character() {
    let db = db();
    let tramp = card(&db, "Tramp - Quick on His Feet");
    let basket = card(&db, "Coconut Basket");
    let nose = card(&db, "Big Nose - Lovesick Poet");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let deck = deck_of(&db);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tramp], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, basket, false, false).unwrap();
    let n = g.test_spawn(1, nose, false, false).unwrap();
    play(&mut g, tramp);
    let t = slot_of(&g, tramp);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "GIVE CHASE and CONSIDER THE COCONUT wait in the bag");
    g.test_banish(t);
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    assert_eq!(m, t, "Minnie takes the place Tramp left");
    let k = give_chase_index(&g);
    step(&mut g, Move::Choose(k));
    assert_eq!(
        legal(&g),
        vec![Move::Choose(0)],
        "GIVE CHASE (Tramp - Quick on His Feet) with another card in his place: the Rush mode is on \
         \"this character\", who has left play (7.1.6), so only the exert can be chosen (6.1.5.2)"
    );
    step(&mut g, Move::Choose(0));
    step(&mut g, Move::Choose(n as u16));
    if legal(&g).contains(&Move::Decline) {
        g.apply(Move::Decline); // CONSIDER THE COCONUT: nothing to heal.
    }
    assert!(g.is_settled());
    assert!(g.test_exerted(n), "Big Nose - Lovesick Poet was exerted");
    assert!(!g.test_exerted(m), "Minnie (2 ¤) isn't touched");
}

/// Player 0 has `cards` in play (dry); player 0 ends the turn, player 1 ends theirs, and player 0's
/// next turn starts. Returns the game at the first decision of that turn and the cards' places.
fn at_turn_start(db: &Arc<CardDb>, cards: &[u16]) -> (Game, Vec<u8>) {
    let deck = deck_of(db);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let slots = cards.iter().map(|c| g.test_spawn(0, *c, false, false).unwrap()).collect();
    g.apply(Move::EndTurn);
    while !g.is_settled() {
        let m = legal(&g)[0];
        g.apply(m);
    }
    assert_eq!(g.active(), 1);
    g.apply(Move::EndTurn);
    (g, slots)
}

/// Resolve both start-of-turn abilities, answering each "you may" with `accept`, and check that
/// accepting offers no mode: every mode of MANY FORMS and of FLEXIBLE THINKING is on "this
/// character", and the cards have left play, so neither has a mode that can be chosen and each
/// resolves with no effect (1.7.7). The "you may" itself is still offered (B28, unchanged).
fn resolve_both_with_no_mode(mut g: Game, accept: bool) -> Game {
    step(&mut g, Move::Choose(0));
    for k in 0..2 {
        assert_eq!(g.to_move(), 0);
        assert_eq!(legal(&g), vec![Move::Choose(1), Move::Decline], "ability {k}: its \"you may\" is offered (B28 unchanged)");
        g.apply(if accept { Move::Choose(1) } else { Move::Decline });
        if k == 0 {
            assert_eq!(
                legal(&g),
                vec![Move::Choose(1), Move::Decline],
                "MANY FORMS / FLEXIBLE THINKING accepted after its card left play: no mode is offered (every \
                 mode is on \"this character\", 7.1.6; 6.1.5.2, 1.7.7); the other ability's \"you may\" is next"
            );
        }
    }
    assert!(g.is_settled(), "both abilities resolved with no mode chosen; offered: {:?}", legal(&g));
    g
}

/// Camilo Madrigal - Prankster and Mrs. Incredible - Super Stretchy: MANY FORMS and FLEXIBLE
/// THINKING trigger at the start of their player's turn; both cards are banished while the
/// abilities wait in the bag (constructed). Each "you may" is still offered, but accepting offers
/// no mode and ends exactly as declining does. Both modes of each used to be offered, and did nothing.
#[test]
fn many_forms_and_flexible_thinking_offer_no_mode_once_their_cards_left_play() {
    let db = db();
    let camilo = card(&db, "Camilo Madrigal - Prankster");
    let helen = card(&db, "Mrs. Incredible - Super Stretchy");
    let (mut g, slots) = at_turn_start(&db, &[camilo, helen]);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "MANY FORMS and FLEXIBLE THINKING wait in the bag");
    for s in &slots {
        g.test_banish(*s);
    }
    let accepted = resolve_both_with_no_mode(g.clone(), true);
    let declined = resolve_both_with_no_mode(g, false);
    assert_eq!(accepted.summary(), declined.summary(), "accepting ends exactly as declining does");
}

/// The same with other characters put into the places Camilo and Mrs. Incredible left: they aren't
/// "this character" (7.1.6), so no mode is offered and neither gets +1 ◊, Challenger or Evasive.
#[test]
fn many_forms_and_flexible_thinking_ignore_cards_put_into_their_places() {
    let db = db();
    let camilo = card(&db, "Camilo Madrigal - Prankster");
    let helen = card(&db, "Mrs. Incredible - Super Stretchy");
    let minnie = card(&db, "Minnie Mouse - Curious Adventurer");
    let (mut g, slots) = at_turn_start(&db, &[camilo, helen]);
    for s in &slots {
        g.test_banish(*s);
    }
    for _ in &slots {
        let m = g.test_spawn(0, minnie, false, false).unwrap();
        assert!(slots.contains(&m), "a Minnie takes a place Camilo or Mrs. Incredible left");
    }
    let g = resolve_both_with_no_mode(g, true);
    for s in &slots {
        assert!(!g.test_evasive(*s), "no Evasive for the card in the place");
    }
    assert!(
        board(&g).iter().all(|b| b.starts_with("Minnie Mouse - Curious Adventurer|") && b.ends_with("s2w2l1")),
        "both Minnies keep 2 ¤ and 1 ◊: {:?}",
        board(&g)
    );
}

/// Control (passes before and after the fix): while the cards are in play every mode can be chosen.
/// MANY FORMS and FLEXIBLE THINKING offer both modes once accepted; Tramp - Quick on His Feet with Big
/// Nose - Lovesick Poet in play offers both GIVE CHASE modes. Guards against a fix that closes a mode
/// on "this character" while the character is there.
#[test]
fn control_every_mode_is_offered_while_the_card_is_in_play() {
    let db = db();
    let camilo = card(&db, "Camilo Madrigal - Prankster");
    let helen = card(&db, "Mrs. Incredible - Super Stretchy");
    let (mut g, _) = at_turn_start(&db, &[camilo, helen]);
    step(&mut g, Move::Choose(0));
    step(&mut g, Move::Choose(1));
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "accepted with its card in play: both modes");
    step(&mut g, Move::Choose(0));
    step(&mut g, Move::Choose(1));
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "the other ability, its card in play: both modes");

    let tramp = card(&db, "Tramp - Quick on His Feet");
    let nose = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(&db);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tramp], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(1, nose, false, false).unwrap();
    play(&mut g, tramp);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "GIVE CHASE with Tramp in play: both modes");
    step(&mut g, Move::Choose(1));
    assert!(g.is_settled());
    assert!(g.test_keywords(slot_of(&g, tramp)) != 0, "the Rush mode gave Tramp Rush");
}

/// Every op index of `c`'s abilities, blocks included.
fn ops_of(db: &CardDb, c: u16) -> Vec<usize> {
    fn walk(db: &CardDb, at: u16, n: u16, out: &mut Vec<usize>) {
        for i in at..at + n {
            out.push(i as usize);
            let op = db.lab.ops[i as usize];
            walk(db, op.child, op.nchild, out);
            walk(db, op.else_at, op.else_n, out);
        }
    }
    let lab = db.lab.cards[db.cards[c as usize].lab_ix as usize];
    let mut out = Vec::new();
    for e in 0..lab.n_effects {
        let eff = db.lab.effects[lab.effects as usize + e as usize];
        walk(db, eff.ops, eff.nops, &mut out);
    }
    out
}

/// Latent path (no Core card reaches it): a mode on "this character" written as a "self" selector
/// (`self_only`) rather than a `self_op`. In a copy of the database, GIVE CHASE's Rush mode is
/// replaced with Lenny - Toy Binoculars' "ready this character" instruction (a `self_only`
/// selector). Once Tramp has left play the instruction has no card (`ensure_target`, 7.1.6), so the
/// mode can't be chosen and only the exert is offered; with Tramp in play both modes are.
#[test]
fn latent_a_this_character_selector_mode_is_closed_once_its_card_has_left_play() {
    let mut copy = (*db()).clone();
    let tramp = card(&copy, "Tramp - Quick on His Feet");
    let lenny = card(&copy, "Lenny - Toy Binoculars");
    let ready_self = ops_of(&copy, lenny)
        .into_iter()
        .map(|i| copy.lab.ops[i])
        .find(|op| format!("{:?}", op.kind) == "Ready" && op.sel != 0 && copy.lab.filts[op.sel as usize].self_only != 0)
        .expect("Lenny - Toy Binoculars readies \"this character\" with a self selector");
    let branch = ops_of(&copy, tramp)
        .into_iter()
        .map(|i| copy.lab.ops[i])
        .find(|op| format!("{:?}", op.kind) == "Branch")
        .expect("GIVE CHASE is a choose one");
    assert_eq!(branch.else_n, 1);
    assert_eq!(format!("{:?}", copy.lab.ops[branch.else_at as usize].kind), "SelfOp", "the Core Rush mode is a self_op");
    copy.lab.ops[branch.else_at as usize] = ready_self;
    let db = Arc::new(copy);
    let nose = card(&db, "Big Nose - Lovesick Poet");

    let (g, _) = give_chase_after_the_robot_queen(&db, Some(nose));
    assert_eq!(legal(&g), vec![Move::Choose(0)], "the \"this character\" selector mode can't be chosen once Tramp left play");

    let deck = deck_of(&db);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tramp], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(1, nose, false, false).unwrap();
    play(&mut g, tramp);
    assert_eq!(legal(&g), vec![Move::Choose(0), Move::Choose(1)], "with Tramp in play both modes can be chosen");
}
