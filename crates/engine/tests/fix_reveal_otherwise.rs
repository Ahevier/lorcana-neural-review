//! Unit reveal_otherwise (known issues A11 and A12): a declined "may" on a revealed or looked-at card
//! takes "Otherwise" (decision 6, docs/RULES-DECISIONS.md section 10). Rules references are to
//! references/rules-2026-10.txt.
//!
//! Rule 1.1.4: "For the purposes of gameplay, the English cards, rules, rulings, and clarifications
//! are the official versions." The official Prophetic Vision ruling (references/attack-of-the-vine-
//! set-notes.txt lines 1285-1290), on "If it's an action card, you may play it for free. Otherwise,
//! put it on the bottom of your deck, then each opponent loses 1 lore and you gain 1 lore.": "If the
//! revealed card isn't an action card or you reveal an action card and choose not to play it, that's
//! when the lore gain and loss occur." Declining the "may" takes the "Otherwise" branch, and these
//! cards use the same construction: a declined card goes where "Otherwise" says. Rule 1.4.3: "That
//! player makes any decisions necessary for the card and its effects unless otherwise specified."
//!
//! A11: the six reveals' programs compiled their decline as `on_decline: "top"` (reveal_rules.py
//! `compile_reveal`); it is now the pattern's own "Otherwise" destination, exported to
//! data/executable.min.json (lab.rs reads it as `on_decline_bottom`). A12: lab_reveal.rs `rv_resume`
//! ended Charles Muntz - Obsessive Explorer's look on a declined Kevin (`conditional_rest`); a declined
//! Kevin now goes on to the look's top-or-bottom placement (RV_PLACE), like any card not taken.

use lorcana_engine::*;
use serde_json::Value;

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

fn player(g: &Game, p: usize) -> Value {
    g.summary()["players"][p].clone()
}

fn names(v: &Value) -> Vec<String> {
    v.as_array().unwrap().iter().map(|c| c.as_str().unwrap().to_string()).collect()
}

fn deck(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["deck"])
}

fn hand(g: &Game, p: usize) -> Vec<String> {
    names(&player(g, p)["hand"])
}

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

fn moves(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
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

const ALAN: &str = "Alan-a-Dale - Loyal Bard"; // a character card, cost 2, with Singer 4
const VISIONS: &str = "Hen Wen's Visions"; // an action card that isn't a song
const LANTERN: &str = "Lantern"; // an item card that matches none of these filters

/// A deck, top card first: `top` and then five Lanterns, so its top and bottom differ.
fn deck_with(db: &CardDb, top: &str) -> Vec<u16> {
    let mut d = vec![card(db, top)];
    d.extend(vec![card(db, LANTERN); 5]);
    d
}

fn lanterns_then(last: Option<&str>) -> Vec<String> {
    let mut v = vec![LANTERN.to_string(); 5];
    v.extend(last.map(|s| s.to_string()));
    v
}

/// Resolve until a revealed card's take-or-decline choice (its first move is `Decline`) or until the
/// game settles. Each "you may reveal" (a yes/no, `[Choose(1), Decline]`) is accepted: declining it
/// is unit declined_reveal's question, not this one.
fn to_choice(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let ms = moves(g);
        if ms[0] == Move::Decline {
            return;
        }
        g.apply(if ms == [Move::Choose(1), Move::Decline] { Move::Choose(1) } else { ms[0] });
    }
    panic!("never reached the choice");
}

/// The three outcomes of one "If it's [kind], you may [take or play] it. Otherwise, put it on the
/// bottom of your deck." for player 0. `start(top)` sets the game up with `top` on player 0's deck
/// and triggers the ability; `took` checks a taken card.
fn check_otherwise(start: &dyn Fn(&str) -> Game, hit: &str, miss: &str, took: &dyn Fn(&Game)) {
    let mut g = start(hit);
    to_choice(&mut g);
    assert!(!g.is_settled(), "a take-or-decline choice for {hit}");
    assert_eq!(g.to_move(), 0, "the ability's player decides (1.4.3)");
    let ms = moves(&g);
    assert_eq!(ms[0], Move::Decline, "\"you may\" (6.1.4): the take can be declined: {ms:?}");
    let take = ms[1];
    let mut declined = g.clone();
    declined.apply(Move::Decline);
    settle(&mut declined);
    assert_eq!(deck(&declined, 0), lanterns_then(Some(hit)), "decision 6: a declined {hit} takes \"Otherwise\", the bottom");
    g.apply(take);
    settle(&mut g);
    took(&g);
    assert_eq!(deck(&g, 0), lanterns_then(None));
    let mut g = start(miss);
    to_choice(&mut g);
    assert!(g.is_settled(), "no take is offered for {miss}: {:?}", moves(&g));
    assert_eq!(deck(&g, 0), lanterns_then(Some(miss)), "\"Otherwise\": {miss} goes to the bottom");
}

fn in_hand(name: &'static str) -> impl Fn(&Game) {
    move |g: &Game| assert_eq!(hand(g, 0), vec![name.to_string()], "taken into the hand")
}

/// Abby Park - Intense Fan, DREAM COME TRUE: "When you play this character, reveal the top card of
/// your deck. If it's a character card with Singer or a song card, you may put it into your hand.
/// Otherwise, put it on the bottom of your deck." Decision 6 (1.1.4, the Prophetic Vision ruling).
#[test]
fn abby_park_intense_fan_declined_singer_goes_to_the_bottom() {
    let db = db();
    let abby = card(&db, "Abby Park - Intense Fan");
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_of(card(&db, LANTERN))], [&[abby], &[]], 0);
        g.test_ink(0, 4);
        play(&mut g, abby);
        g
    };
    check_otherwise(&start, ALAN, VISIONS, &in_hand(ALAN));
}

/// Belle - Reflective Writer, CITY ADVENTURES: "When you play this character, reveal the top card of
/// your deck. If it's an item card named Belle's City Guide or an action card, you may put it into
/// your hand. Otherwise, put it on the bottom of your deck." Decision 6 (1.1.4).
#[test]
fn belle_reflective_writer_declined_action_goes_to_the_bottom() {
    let db = db();
    let belle = card(&db, "Belle - Reflective Writer");
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_of(card(&db, LANTERN))], [&[belle], &[]], 0);
        g.test_ink(0, 2);
        play(&mut g, belle);
        g
    };
    check_otherwise(&start, VISIONS, ALAN, &in_hand(VISIONS));
}

/// John Smith's Compass, YOUR PATH: "At the end of your turn, if none of your characters challenged
/// this turn, reveal the top card of your deck. If it's a character card with cost 3 or less or named
/// Pocahontas, you may put it into your hand. Otherwise, put it on the bottom of your deck."
/// Decision 6 (1.1.4).
#[test]
fn john_smiths_compass_declined_character_goes_to_the_bottom() {
    let db = db();
    let compass = card(&db, "John Smith's Compass");
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_of(card(&db, LANTERN))], [&[], &[]], 0);
        g.test_spawn(0, compass, false, false).unwrap();
        g.apply(Move::EndTurn);
        g
    };
    check_otherwise(&start, ALAN, VISIONS, &in_hand(ALAN));
}

/// Monterey Jack - Watchful Ranger, BIRD'S-EYE VIEW: "When you play this character, you may reveal the
/// top card of your deck. If it's a character card, you may put it into your hand. Otherwise, put it
/// on the bottom of your deck." The reveal accepted, the take declined: decision 6 (1.1.4).
#[test]
fn monterey_jack_watchful_ranger_declined_character_goes_to_the_bottom() {
    let db = db();
    let jack = card(&db, "Monterey Jack - Watchful Ranger");
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_of(card(&db, LANTERN))], [&[jack], &[]], 0);
        g.test_ink(0, 3);
        play(&mut g, jack);
        g
    };
    check_otherwise(&start, ALAN, VISIONS, &in_hand(ALAN));
}

/// Simba - King in the Making, TIMELY ALLIANCE: "Whenever you put a card under this character, you
/// may reveal the top card of your deck. If it's a character card, you may play that character for
/// free and they enter play exerted. Otherwise, put it on the bottom of your deck." Boost puts the top
/// card under him; the reveal accepted, the play declined: decision 6 (1.1.4).
#[test]
fn simba_king_in_the_making_declined_free_play_goes_to_the_bottom() {
    let db = db();
    let simba = card(&db, "Simba - King in the Making");
    let lantern = card(&db, LANTERN);
    let start = |top: &str| {
        let mut d0 = vec![lantern]; // Boost puts this Lantern under Simba
        d0.extend(deck_with(&db, top));
        let mut g = Game::from_setup(db.clone(), [&d0, &deck_of(lantern)], [&[], &[]], 0);
        g.test_ink(0, 3);
        let s = g.test_spawn(0, simba, false, false).unwrap();
        g.apply(Move::Boost(s));
        g
    };
    let played = |g: &Game| {
        assert!(board_has(g, 0, &format!("{ALAN}|X|")), "played for free, exerted: {:?}", names(&player(g, 0)["board"]));
        assert!(hand(g, 0).is_empty());
    };
    check_otherwise(&start, ALAN, VISIONS, &played);
}

/// Mike Wazowski - Heroic Climber, FIND A FRIEND: "When you play this character and whenever he
/// quests, each player reveals the top card of their deck. If it's a character card, they may put it
/// into their hand. Otherwise, put it on the bottom of their deck." Each player decides for their own
/// card ("they may", 1.4.3); a declined one takes "Otherwise": decision 6 (1.1.4).
#[test]
fn mike_wazowski_heroic_climber_each_declined_character_goes_to_its_players_bottom() {
    let db = db();
    let mike = card(&db, "Mike Wazowski - Heroic Climber");
    let start = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_with(&db, top)], [&[mike], &[]], 0);
        g.test_ink(0, 2);
        play(&mut g, mike);
        g
    };
    for (take0, take1) in [(false, false), (true, false), (false, true)] {
        let mut g = start(ALAN);
        for (p, take) in [(0u8, take0), (1u8, take1)] {
            to_choice(&mut g);
            assert_eq!(g.to_move(), p, "each player decides for their own card");
            assert_eq!(moves(&g), vec![Move::Decline, Move::Choose(0)]);
            g.apply(if take { Move::Choose(0) } else { Move::Decline });
        }
        settle(&mut g);
        for (p, take) in [(0usize, take0), (1usize, take1)] {
            let want_hand: Vec<String> = if take { vec![ALAN.to_string()] } else { vec![] };
            assert_eq!(hand(&g, p), want_hand, "player {p}");
            assert_eq!(deck(&g, p), lanterns_then(if take { None } else { Some(ALAN) }), "player {p}: a declined character goes to the bottom");
        }
    }
    let mut g = start(VISIONS);
    settle(&mut g);
    for p in 0..2 {
        assert_eq!(deck(&g, p), lanterns_then(Some(VISIONS)));
    }
}

/// Charles Muntz - Obsessive Explorer, FIND THAT BIRD!: "Whenever this character quests, look at the
/// top card of your deck. If it's a character card named Kevin, you may reveal it and put it into your
/// hand to gain 3 lore. Otherwise, put it on either the top or the bottom of your deck." A declined
/// Kevin takes "Otherwise" (decision 6, 1.1.4): his player chooses the top or the bottom (1.4.3) and
/// gains no 3 lore. The look used to end with Kevin on top. A card not named Kevin (already right,
/// kept) has no take and gets the same choice.
#[test]
fn charles_muntz_declined_kevin_goes_on_either_the_top_or_the_bottom() {
    let db = db();
    let muntz = card(&db, "Charles Muntz - Obsessive Explorer");
    let kevin = "Kevin - Flightless Bird";
    let quest = |top: &str| {
        let mut g = Game::from_setup(db.clone(), [&deck_with(&db, top), &deck_of(card(&db, LANTERN))], [&[], &[]], 0);
        let s = g.test_spawn(0, muntz, false, false).unwrap();
        g.apply(Move::Quest(s));
        g
    };
    let mut g = quest(kevin);
    let quested = g.lore(0);
    assert_eq!(moves(&g), vec![Move::Choose(0), Move::Decline], "Kevin may be revealed and taken, or not");
    let mut taken = g.clone();
    taken.apply(Move::Choose(0));
    settle(&mut taken);
    assert_eq!(hand(&taken, 0), vec![kevin.to_string()]);
    assert_eq!(taken.lore(0), quested + 3, "\"to gain 3 lore\"");
    g.apply(Move::Decline);
    assert!(!g.is_settled(), "the declined Kevin still has to be put on the top or the bottom");
    assert_eq!(g.to_move(), 0, "his player chooses (1.4.3)");
    assert_eq!(moves(&g), vec![Move::Choose(0), Move::Choose(1)], "decision 6: either the top or the bottom");
    let mut top = g.clone();
    top.apply(Move::Choose(0));
    settle(&mut top);
    assert_eq!(deck(&top, 0)[0], kevin);
    g.apply(Move::Choose(1));
    settle(&mut g);
    let mut want = lanterns_then(None);
    want.push(kevin.to_string());
    assert_eq!(deck(&g, 0), want, "on the bottom");
    assert!(hand(&g, 0).is_empty());
    assert_eq!(g.lore(0), quested, "no 3 lore: Kevin wasn't taken");
    // Not Kevin: nothing to take, and the same top-or-bottom choice.
    let mut g = quest(VISIONS);
    assert_eq!(moves(&g), vec![Move::Decline], "nothing to take");
    g.apply(Move::Decline);
    assert_eq!(moves(&g), vec![Move::Choose(0), Move::Choose(1)]);
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(deck(&g, 0), lanterns_then(Some(VISIONS)));
}
