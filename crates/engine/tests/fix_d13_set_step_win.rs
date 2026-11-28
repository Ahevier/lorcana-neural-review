//! Unit d13_set_step_win (known issue D13, item 2): a player who reaches 20 lore from their
//! locations in the Set step doesn't win before that step's triggered abilities start resolving.
//!
//! The rules, references/rules-2026-10.txt (definitions first):
//! - Glossary, "game state check": "This check occurs at the end of each step, after each action or
//!   ability is finished resolving, and after each effect in the bag is finished resolving (see 1.8,
//!   'Game State Check')."
//! - 1.8.1: "The game checks for the listed conditions at the end of every step of the Start-of-Turn
//!   Phase, after the Challenge Declaration and Challenge Damage steps (see 4.6.4 through 4.6.6),
//!   after every turn action is completed (see 4.1.5), after all effects from an action or ability
//!   resolve, and when the turn ends." 1.8.1.1: "If a player has 20 or more lore, that player wins
//!   the game." 1.8.5: "Conditions are met only when the game state check occurs."
//! - 3.2.2.2: "The active player gains lore from locations they have in play with a ◊
//!   characteristic. This isn't a triggered ability and doesn't use the bag." 3.2.2.3: "The active
//!   player resolves any triggered abilities in the bag that were added during the Set step or the
//!   Ready step." (3.2.1.4: "Triggered abilities that happen 'at the start of your turn' ... are added
//!   to the bag but don't yet resolve.")
//! - 6.7.5: "A game state check occurs after all effects of an action or ability resolve (see
//!   1.8.1)." 7.7.4.2: the active player "choose[s] any one of their triggered effects and fully
//!   resolve[s] it"; 7.7.4.3: "After the effect has resolved and the game state check has completed,
//!   the bag checks to see if there are any other triggered abilities remaining in the bag".
//!
//! So: the location lore of 3.2.2.2 is none of 1.8.1's occasions (not an action or ability, not a
//! turn action, not the end of a step), and no check follows it. 3.2.2.3 is still the Set step. The
//! first check after the lore is the one after the first triggered ability resolves (6.7.5, 7.7.4.3,
//! the glossary), or the one at the end of the Set step when the bag holds none. At that check
//! 1.8.1.1 applies: the active player wins, and the bag's other abilities never resolve.
//!
//! Rust used to run `game_state_check` at the top of `advance_inner`'s next pass, right after
//! `do_set` (Phase::Set) and before `step_bag`, so the win came before the bag's first decision.
//! Now the Set step goes from `do_set` straight to `step_bag` when the bag isn't empty.
//!
//! Cards (current text, data/allCards.json): Camilo Madrigal - Prankster, MANY FORMS: "At the start
//! of your turn, you may choose one: • This character gets +1 ◊ this turn. • This character gains
//! Challenger +2 this turn." Agrabah - Marketplace: a location with 2 ◊ and no text. Marshmallow -
//! Cranky Climber, ICY BLAST: "Whenever this character quests, each opponent can't ready more than 1
//! of their characters at the start of their next turn." Abigail & Amelia - Gossiping Geese: a
//! character with no text. Hen Wen's Visions only fills the decks.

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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn camilo(db: &CardDb) -> u16 {
    card(db, "Camilo Madrigal - Prankster")
}

/// Player 0 has `cards` and Agrabah - Marketplace (2 ◊) in play and `lore` lore. Player 0 ends
/// their turn, player 1 ends theirs, and player 0's next turn starts: the Ready step, then the Set
/// step gains Agrabah's 2 lore (3.2.2.2). Returns at the first decision of that turn, or wherever
/// the engine stopped (a win, the Main Phase).
fn at_set_step(db: &std::sync::Arc<CardDb>, cards: &[u16], lore: i16) -> Game {
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    for c in cards {
        g.test_spawn(0, *c, false, false).unwrap();
    }
    g.test_spawn(0, card(db, "Agrabah - Marketplace"), false, false).unwrap();
    g.test_lore(0, lore);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!((g.active(), g.lore(0)), (1, lore), "player 1's turn, player 0 still at {lore}");
    g.apply(Move::EndTurn);
    g
}

fn hand_len(g: &Game, p: usize) -> usize {
    g.summary()["players"][p]["hand"].as_array().unwrap().len()
}

/// Camilo Madrigal - Prankster's lore value per copy player 0 has in play, sorted.
fn camilo_lore(g: &Game) -> Vec<String> {
    camilo_lore_of(g, 0)
}

/// Camilo Madrigal - Prankster's lore value per copy `player` has in play, sorted (from the board
/// summary, `l<n>`).
fn camilo_lore_of(g: &Game, player: usize) -> Vec<String> {
    let mut v: Vec<String> = g.summary()["players"][player]["board"]
        .as_array()
        .unwrap()
        .iter()
        .map(|b| b.as_str().unwrap().to_string())
        .filter(|b| b.starts_with("Camilo Madrigal - Prankster|"))
        .map(|b| b.rsplit('l').next().unwrap().to_string())
        .collect();
    v.sort();
    v
}

/// MANY FORMS' "you may": the move that accepts (anything but `Decline`).
fn accept(g: &Game) -> Move {
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Decline), "a 'you may' decision: {moves:?}");
    *moves.iter().find(|m| **m != Move::Decline).unwrap()
}

/// 3.2.2.2 then 3.2.2.3, with 1.8.1's check only after the ability resolves (6.7.5, 7.7.4.3).
/// Camilo Madrigal - Prankster's MANY FORMS waits in the bag when Agrabah - Marketplace's 2 lore
/// take player 0 from 18 to 20 in the Set step. The game isn't won yet: player 0 is asked MANY
/// FORMS' "you may choose one" exactly as when no win is in reach (16 lore). They choose "+1 ◊
/// this turn"; once the ability has resolved, the check finds 20 lore and player 0 wins (1.8.1.1),
/// before the Draw step (3.2.3). Rust used to declare the win right after the lore, with MANY FORMS
/// left in the bag.
#[test]
fn many_forms_is_asked_before_a_set_step_lore_win() {
    let db = db();
    let mut reference = at_set_step(&db, &[camilo(&db)], 16);
    let mut g = at_set_step(&db, &[camilo(&db)], 18);
    assert_eq!(reference.outcome(), Outcome::Ongoing);
    assert_eq!(g.lore(0), 20, "Agrabah - Marketplace's 2 lore were gained in the Set step (3.2.2.2)");
    assert_eq!(
        g.outcome(),
        Outcome::Ongoing,
        "no game state check follows the location lore (1.8.1): MANY FORMS resolves first (3.2.2.3)"
    );
    assert_eq!(g.to_move(), 0);
    assert_eq!(
        g.legal().as_slice(),
        reference.legal().as_slice(),
        "the decision is MANY FORMS' 'you may choose one', as with no win in reach"
    );
    // "You may": yes; then the first bullet, "This character gets +1 ◊ this turn."
    for game in [&mut reference, &mut g] {
        let yes = accept(game);
        game.apply(yes);
        assert_eq!(game.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "choose one of the two bullets");
        game.apply(Move::Choose(0));
    }
    assert!(reference.is_settled() && reference.outcome() == Outcome::Ongoing, "with 18 lore the turn goes on");
    assert_eq!(hand_len(&reference, 0), 1, "to the Draw step: the moves above were all of MANY FORMS");
    assert_eq!(
        g.outcome(),
        Outcome::Win(0),
        "the game state check after the ability resolved (6.7.5, 7.7.4.3) finds 20 lore (1.8.1.1)"
    );
    assert_eq!(camilo_lore(&g), vec!["2"], "MANY FORMS resolved (+1 ◊ this turn) before the win");
    assert_eq!(hand_len(&g, 0), 0, "the game ended in the Set step: no Draw step (3.2.3)");
}

/// The check comes after the FIRST of the Set step's triggered abilities, not before them and not
/// after all of them: 7.7.4.2, the active player chooses one of their triggered abilities and fully
/// resolves it; 7.7.4.3, "After the effect has resolved and the game state check has completed,
/// the bag checks to see if there are any other triggered abilities remaining"; 1.8.1.1 ends the
/// game at that check. Two Camilo Madrigal - Prankster, so two MANY FORMS wait in the bag when
/// Agrabah - Marketplace's lore takes player 0 to 20: player 0 is first asked which resolves first
/// (the bag order, as with no win in reach), then that one's "you may choose one"; once it has
/// resolved, player 0 wins and the other MANY FORMS never resolves. Rust used to declare the win
/// before the bag order was asked.
#[test]
fn the_win_comes_after_the_first_set_step_ability_resolves() {
    let db = db();
    let two = [camilo(&db), camilo(&db)];
    let mut reference = at_set_step(&db, &two, 16);
    let mut g = at_set_step(&db, &two, 18);
    assert_eq!(g.lore(0), 20, "Agrabah - Marketplace's 2 lore were gained in the Set step (3.2.2.2)");
    assert_eq!(g.outcome(), Outcome::Ongoing, "no game state check before the bag resolves (1.8.1, 3.2.2.3)");
    assert_eq!(g.to_move(), 0);
    assert_eq!(
        g.legal().as_slice(),
        reference.legal().as_slice(),
        "player 0 chooses which MANY FORMS resolves first (7.7.4.2), as with no win in reach"
    );
    assert_eq!(g.legal().as_slice().len(), 2, "two abilities to order");
    // The first in the bag; "you may": yes; "+1 ◊ this turn".
    for game in [&mut reference, &mut g] {
        let first = game.legal().as_slice()[0];
        game.apply(first);
        let yes = accept(game);
        game.apply(yes);
        game.apply(Move::Choose(0));
    }
    assert_eq!(reference.outcome(), Outcome::Ongoing);
    assert!(
        reference.legal().as_slice().contains(&Move::Decline),
        "with 18 lore the other MANY FORMS is asked next: the moves above were all of the first one"
    );
    assert_eq!(camilo_lore(&reference), vec!["1", "2"]);
    assert_eq!(
        g.outcome(),
        Outcome::Win(0),
        "the game state check after the first ability resolved (6.7.5, 7.7.4.3) finds 20 lore (1.8.1.1)"
    );
    assert_eq!(camilo_lore(&g), vec!["1", "2"], "only the first MANY FORMS resolved");
    assert_eq!(hand_len(&g, 0), 0, "the game ended in the Set step: no Draw step (3.2.3)");
}

/// Control: with nothing in the bag, the check at the end of the Set step (1.8.1: "at the end of
/// every step of the Start-of-Turn Phase") finds the 20 lore Agrabah - Marketplace gave player 0
/// (3.2.2.2), and player 0 wins at once (1.8.1.1), before the Draw step (3.2.3). It passes before
/// and after the fix.
#[test]
fn with_nothing_in_the_bag_a_set_step_lore_win_comes_at_once() {
    let db = db();
    let g = at_set_step(&db, &[], 18);
    assert_eq!(g.lore(0), 20);
    assert_eq!(g.outcome(), Outcome::Win(0), "the check at the end of the Set step (1.8.1, 1.8.1.1)");
    assert_eq!(hand_len(&g, 0), 0, "no Draw step (3.2.3)");
}

/// The same when the Ready step ends with a capped readying's last choice (`pick_ready_cap`).
/// Marshmallow - Cranky Climber, ICY BLAST: "Whenever this character quests, each opponent can't
/// ready more than 1 of their characters at the start of their next turn." Player 1 has Camilo
/// Madrigal - Prankster, Agrabah - Marketplace and two exerted Abigail & Amelia - Gossiping Geese
/// (no text), and chooses which goose readies (3.2.1.1). The check at the end of the Ready step
/// (1.8.1) finds 18 lore; then the Set step's lore takes player 1 to 20 (3.2.2.2), and MANY FORMS
/// is asked (3.2.2.3), as with no win in reach (16 lore). Once it has resolved, the check finds 20
/// lore and player 1 wins (6.7.5, 7.7.4.3, 1.8.1.1), before the Draw step (3.2.3).
#[test]
fn after_a_capped_readying_many_forms_is_asked_before_the_win() {
    let db = db();
    let start = |lore: i16| {
        let deck = deck_of(card(&db, "Hen Wen's Visions"));
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let marshmallow = g.test_spawn(0, card(&db, "Marshmallow - Cranky Climber"), false, false).unwrap();
        g.test_spawn(1, camilo(&db), false, false).unwrap();
        g.test_spawn(1, card(&db, "Agrabah - Marketplace"), false, false).unwrap();
        let geese = card(&db, "Abigail & Amelia - Gossiping Geese");
        let goose = g.test_spawn(1, geese, true, false).unwrap();
        let other = g.test_spawn(1, geese, true, false).unwrap();
        g.test_lore(1, lore);
        g.apply(Move::Quest(marshmallow));
        settle(&mut g);
        g.apply(Move::EndTurn);
        assert_eq!((g.active(), g.to_move(), g.lore(1)), (1, 1, lore), "player 1 chooses which goose readies");
        assert_eq!(g.legal().as_slice(), &[Move::Choose(goose as u16), Move::Choose(other as u16)], "ICY BLAST's cap");
        g.apply(Move::Choose(goose as u16));
        g
    };
    let mut reference = start(16);
    let mut g = start(18);
    assert_eq!(reference.outcome(), Outcome::Ongoing);
    assert_eq!(g.lore(1), 20, "Agrabah - Marketplace's 2 lore were gained in the Set step (3.2.2.2)");
    assert_eq!(
        g.outcome(),
        Outcome::Ongoing,
        "no game state check follows the location lore (1.8.1): MANY FORMS resolves first (3.2.2.3)"
    );
    assert_eq!(g.to_move(), 1);
    assert_eq!(
        g.legal().as_slice(),
        reference.legal().as_slice(),
        "the decision is MANY FORMS' 'you may choose one', as with no win in reach"
    );
    // "You may": yes; then the first bullet, "This character gets +1 ◊ this turn."
    for game in [&mut reference, &mut g] {
        let yes = accept(game);
        game.apply(yes);
        assert_eq!(game.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "choose one of the two bullets");
        game.apply(Move::Choose(0));
    }
    assert!(reference.is_settled() && reference.outcome() == Outcome::Ongoing, "with 18 lore the turn goes on");
    assert_eq!(hand_len(&reference, 1), 1, "to the Draw step: the moves above were all of MANY FORMS");
    assert_eq!(
        g.outcome(),
        Outcome::Win(1),
        "the game state check after the ability resolved (6.7.5, 7.7.4.3) finds 20 lore (1.8.1.1)"
    );
    assert_eq!(camilo_lore_of(&g, 1), vec!["2"], "MANY FORMS resolved (+1 ◊ this turn) before the win");
    assert_eq!(hand_len(&g, 1), 0, "the game ended in the Set step: no Draw step (3.2.3)");
}
