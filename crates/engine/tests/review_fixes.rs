//! Fixes found by reviewing the lockstep fixes (planner/lockstep.py, engine-rs/PARITY.md) rather
//! than by the comparison itself.

use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn perm(uid: u32, card: u16, s: i16, w: i16, l: i16) -> SeenPermanent {
    SeenPermanent {
        uid,
        card,
        ready: true,
        dry: true,
        damage: 0,
        strength: s,
        willpower: w,
        lore: l,
        location: None,
        under: Vec::new(),
        facedown: 0,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted: 0,
    }
}

/// `Game::from_visible` reads the shown strength, willpower and lore of each permanent. Lore can
/// depend on live strength (Donald Duck - Ruby Champion: Ruby characters with 7 or more strength
/// get +1 lore), so lore is matched only after every strength is: Raksha shown at s7 w3 l2 (an
/// unseen +1 strength this turn) used to import as l3.
#[test]
fn from_visible_matches_lore_after_strength() {
    let db = db();
    let donald = card(&db, "Donald Duck - Ruby Champion");
    let raksha = card(&db, "Raksha - Fearless Mother");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = vec![filler; 40];
    let seat = |board: Vec<SeenPermanent>| SeenPlayer {
        lore: 0,
        ink: 0,
        ready_ink: 0,
        ink_drops: 0,
        inked_this_turn: 0,
        hand: Vec::new(),
        hand_hidden: false,
        hand_size: 0,
        deck_size: 20,
        discard: Vec::new(),
        board,
        public_top: None,
    };
    let (g, _) = Game::from_visible(
        db.clone(),
        0,
        0,
        0,
        5,
        [deck.clone(), deck],
        [seat(vec![perm(1, donald, 4, 4, 1), perm(2, raksha, 7, 3, 2)]), seat(vec![])],
        1,
    )
    .unwrap();
    let board: Vec<String> =
        g.summary()["players"][0]["board"].as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect();
    assert!(board.iter().any(|b| b.starts_with("Raksha - Fearless Mother|") && b.ends_with("|s7w3l2")), "{board:?}");
}

/// A "discarded" event names the discarded card (events.py `_emit(..., card=cid)`), so a listener
/// that tests it sees the right card. Rapunzel & Flynn Rider - Unlikely Pair: "whenever you discard
/// a character card, you may play that character from your discard". The events used to carry a
/// stale card, so the test was made against whatever card was announced last.
#[test]
fn rapunzel_and_flynn_see_which_card_was_discarded() {
    let db = db();
    let pair = card(&db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let plan = card(&db, "Dangerous Plan");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let visions = card(&db, "Hen Wen's Visions");
    let deck = vec![visions; 40];
    for (discarded, triggers) in [(visions, false), (mickey, true)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, mickey], &[]], 0);
        g.test_ink(0, 10);
        g.test_spawn(0, pair, false, false).unwrap();
        // Dangerous Plan discards at random; the hint picks the card, as in the lockstep harness.
        g.random_hint = Some(Box::new([vec![discarded], vec![]]));
        assert_eq!(g.hand_card(0, 0), plan);
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        assert_eq!(!g.is_settled(), triggers, "discarding {} {:?}", db.cards[discarded as usize].full_name, g.legal().as_slice());
    }
}

/// A Duo or Combo Shift plays the character (rules 8.10.8.3-8.10.8.4; shift_rules.py
/// `perform_variant_shift` emits "played"). Clawhauser - Safety Officer ("can't play unless you
/// played another character this turn") must be playable after Mickey Mouse & Minnie Mouse -
/// Adventuring Duo is played onto both bases. `duo_onto` used to announce no play at all.
#[test]
fn a_duo_shift_counts_as_playing_a_character() {
    let db = db();
    let clawhauser = card(&db, "Clawhauser - Safety Officer");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - Detective");
    let minnie = card(&db, "Minnie Mouse - Ghost Hunter");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[clawhauser, duo], &[]], 0);
    g.test_ink(0, 12);
    g.test_spawn(0, mickey, false, false).unwrap();
    g.test_spawn(0, minnie, false, false).unwrap();
    let claw_moves = |g: &Game| {
        g.legal().as_slice().iter().filter(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(0, *hand) == clawhauser)).count()
    };
    assert_eq!(claw_moves(&g), 0, "no character played yet");
    let duo_play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Duo { .. } } if g.hand_card(0, *hand) == duo))
        .expect("the Duo can be played onto both");
    g.apply(duo_play);
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert!(claw_moves(&g) > 0, "{:?}", g.legal().as_slice());
}

/// An action whose own effect wins the game still finishes and goes to the discard, as in Python
/// (the card leaves the Play zone after its effect, then the winner is reported). Do You Want to
/// Build A Snowman?: the opponent chooses YES, its player gains 3 lore and wins.
#[test]
fn an_action_that_wins_the_game_still_reaches_the_discard() {
    let db = db();
    let snowman = card(&db, "Do You Want to Build A Snowman?");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[snowman], &[]], 0);
    g.test_ink(0, 10);
    g.test_lore(0, 18);
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    for _ in 0..16 {
        let moves = g.legal().as_slice().to_vec();
        if moves.is_empty() || g.is_settled() {
            break;
        }
        let pick = moves.iter().copied().find(|m| *m == Move::Choose(0)).unwrap_or(moves[0]);
        g.apply(pick);
    }
    let s = g.summary();
    assert_eq!(s["winner"], 0, "{s}");
    let discard: Vec<&str> = s["players"][0]["discard"].as_array().unwrap().iter().map(|c| c.as_str().unwrap()).collect();
    assert!(discard.contains(&"Do You Want to Build A Snowman?"), "{discard:?}");
}
