//! Differences from the Python engine found by checkpoint 2 (planner/lockstep.py: both engines
//! replay recorded games and are compared after every move), each pinned once fixed. The Python
//! engine is the reference; rules references are to references/rules-2026-10.txt.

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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// "At the start of your turn" happens once per turn (3.2.1.4). The start of turn used to be
/// announced once for every permanent its player had, so Remote Inklands milled one card per
/// permanent.
#[test]
fn start_of_turn_abilities_fire_once_per_turn() {
    let db = db();
    let inklands = card(&db, "Remote Inklands - Desert Ruins");
    let other = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, inklands, false, false).unwrap();
    g.test_spawn(0, other, false, false).unwrap();
    g.test_spawn(0, other, false, false).unwrap();
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 1, "one card milled at the start of the turn");
}

/// Pedro Madrigal - Family Patriarch: "This character enters play with 1 damage." (Python
/// `apply_entry`; entry statics with damage were ignored.)
#[test]
fn pedro_enters_play_with_one_damage() {
    let db = db();
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pedro], &[]], 0);
    g.test_ink(0, 5);
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Cast { exerted: false }, .. }))
        .expect("Pedro is playable");
    g.apply(play);
    settle(&mut g);
    assert_eq!(g.test_damage_of(slot_of(&g, pedro)), 1);
}

/// Thomas O'Malley - Savvy Vagabond: each player reveals their top card; the highest cost goes
/// to its player's hand, the rest to the bottom. All reveals used to be "take one into your hand".
#[test]
fn thomas_omalley_keeps_only_the_highest_cost() {
    let db = db();
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let big = card(&db, "Hades - King of Olympus");
    let small = card(&db, "Hen Wen's Visions");
    let mut d0 = vec![big];
    d0.extend(deck_of(small));
    let mut d1 = vec![small];
    d1.extend(deck_of(big));
    let mut g = Game::from_setup(db.clone(), [&d0, &d1], [&[], &[]], 0);
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    g.apply(Move::Quest(t));
    settle(&mut g);
    assert!(names(&player(&g, 0)["hand"]).contains(&"Hades - King of Olympus".to_string()));
    let p1 = player(&g, 1);
    assert!(names(&p1["hand"]).is_empty(), "the lower cost isn't taken");
    assert_eq!(names(&p1["deck"]).last().map(|s| s.as_str()), Some("Hen Wen's Visions"), "it goes to the bottom");
}

/// Hen Wen's Visions: "Look at the top 4 cards of your deck. Put 1 on the top of your deck and the
/// rest on the bottom." The chosen card used to go into the hand.
#[test]
fn hen_wens_visions_puts_the_chosen_card_on_top() {
    let db = db();
    let visions = card(&db, "Hen Wen's Visions");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let hades = card(&db, "Hades - King of Olympus");
    let mut d0 = vec![visions, thomas, hades, pedro];
    d0.extend(deck_of(visions));
    let mut g = Game::from_setup(db.clone(), [&d0, &d0], [&[visions], &[]], 0);
    g.test_ink(0, 5);
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. }))
        .unwrap();
    g.apply(play);
    let mut picked = false;
    for _ in 0..64 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        if !picked && moves.len() == 4 && moves.contains(&Move::Choose(2)) {
            g.apply(Move::Choose(2));
            picked = true;
        } else {
            g.apply(moves[0]);
        }
    }
    assert!(picked);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["deck"])[0], "Hades - King of Olympus");
    assert_eq!(names(&p0["hand"]).len(), 0, "nothing goes to the hand");
}

/// Zeus - Missing His Spark: "While there's a card under this character, he gets +2 ¤ and +2 ⛉."
/// Boost puts the card under him; "has a card under" used to count only Shift stacks.
#[test]
fn a_boosted_card_counts_as_under() {
    let db = db();
    let zeus = card(&db, "Zeus - Missing His Spark");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let z = g.test_spawn(0, zeus, false, false).unwrap();
    let before = g.test_strength(z);
    g.apply(Move::Boost(z));
    settle(&mut g);
    assert_eq!(g.test_strength(z), before + 2);
}

/// Duchess - Cosmopolitan Cat: "While you have a character in play with the highest cost, or tied
/// for highest cost, this character gets +1 ◊." The highest cost is over every character in play.
#[test]
fn duchess_compares_against_every_character_in_play() {
    let db = db();
    let duchess = card(&db, "Duchess - Cosmopolitan Cat");
    let hades = card(&db, "Hades - King of Olympus");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let lore = |g: &Game| -> String {
        names(&player(g, 0)["board"]).into_iter().find(|b| b.starts_with("Duchess")).unwrap().rsplit('l').next().unwrap().to_string()
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, duchess, false, false).unwrap();
    g.test_spawn(1, pedro, false, false).unwrap();
    assert_eq!(lore(&g), "1", "the opponent's character costs more");
    g.test_spawn(0, hades, false, false).unwrap();
    assert_eq!(lore(&g), "2", "now we have the highest cost");
}

/// Judy Hopps - Day Camp Instructor has Support. It was lost because another of her abilities
/// isn't one this engine compiles itself, and Support was compiled only alongside the rest.
#[test]
fn judy_hopps_keeps_support() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Day Camp Instructor");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let j = g.test_spawn(0, judy, false, false).unwrap();
    g.test_spawn(0, pedro, false, false).unwrap();
    g.apply(Move::Quest(j));
    assert!(!g.is_settled(), "Support asks whom to give the strength to");
}

/// Kevin - Flightless Bird: "Whenever this character quests, put this card on the top of your
/// deck." It used to go to the hand.
#[test]
fn kevin_goes_on_top_of_the_deck() {
    let db = db();
    let kevin = card(&db, "Kevin - Flightless Bird");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let k = g.test_spawn(0, kevin, false, false).unwrap();
    g.apply(Move::Quest(k));
    settle(&mut g);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["deck"])[0], "Kevin - Flightless Bird");
    assert!(names(&p0["hand"]).is_empty());
}

// ---- Second round (November 17 night): play rules, opponent choices, event-linked effects,
// temporary triggers, amounts, activation costs, turn history, timed restrictions. ----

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

fn board_has(g: &Game, p: usize, prefix: &str) -> bool {
    names(&player(g, p)["board"]).iter().any(|b| b.starts_with(prefix))
}

/// Metamorphosis: "Shift a character from your discard for free." It used to play the first
/// matching card from the hand.
#[test]
fn metamorphosis_shifts_from_the_discard() {
    let db = db();
    let meta = card(&db, "Metamorphosis");
    let gentleman = card(&db, "Donald Duck - Perfect Gentleman");
    let base = card(&db, "Donald Duck - Boisterous Fowl");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[meta], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, base, false, false).unwrap();
    g.test_discard(0, gentleman);
    play(&mut g, meta);
    settle(&mut g);
    let board = names(&player(&g, 0)["board"]);
    assert!(board.iter().any(|b| b.starts_with("Donald Duck - Perfect Gentleman") && b.contains("|under1|")), "{board:?}");
    assert!(!names(&player(&g, 0)["discard"]).contains(&"Donald Duck - Perfect Gentleman".to_string()));
}

/// Sid Phillips - Toy Surgeon: "… If you do, each opponent chooses and banishes one of their
/// characters." The opponent chooses one; every character used to be banished.
#[test]
fn sid_phillips_lets_the_opponent_choose_one() {
    let db = db();
    let sid = card(&db, "Sid Phillips - Toy Surgeon");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sid], &[]], 0);
    g.test_ink(0, 6);
    g.test_spawn(0, pedro, false, false).unwrap();
    g.test_spawn(1, pedro, false, false).unwrap();
    g.test_spawn(1, hades, false, false).unwrap();
    play(&mut g, sid);
    let mut opponent_chose = false;
    for _ in 0..64 {
        if g.is_settled() {
            break;
        }
        opponent_chose |= g.to_move() == 1;
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert!(opponent_chose, "the opponent makes the choice");
    assert_eq!(names(&player(&g, 1)["board"]).len(), 1, "exactly one of theirs is banished");
    assert!(!board_has(&g, 0, "Pedro Madrigal"), "ours was banished first");
}

/// Boo - Energetic Child: "Whenever this character challenges another character with 3 ¤ or less,
/// banish that character." The challenged character is banished before any damage is dealt.
#[test]
fn boo_banishes_the_character_she_challenges() {
    let db = db();
    let boo = card(&db, "Boo - Energetic Child");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, boo, false, false).unwrap();
    let d = g.test_spawn(1, pedro, true, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: d });
    settle(&mut g);
    assert!(!board_has(&g, 1, "Pedro Madrigal"), "the challenged character is banished");
    assert!(board_has(&g, 0, "Boo - Energetic Child"), "Boo survives: no damage was dealt");
}

/// Next Stop, Olympus: "Ready chosen character. … The next time they challenge another character
/// this turn, gain 1 lore." A temporary triggered ability, tied to that character, once.
#[test]
fn next_stop_olympus_rewards_the_next_challenge_once() {
    let db = db();
    let next_stop = card(&db, "Next Stop, Olympus");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[next_stop], &[]], 0);
    g.test_ink(0, 5);
    let a = g.test_spawn(0, pedro, true, false).unwrap();
    let d1 = g.test_spawn(1, pedro, true, false).unwrap();
    play(&mut g, next_stop);
    drive(&mut g, &[Move::Choose(a as u16)]);
    assert!(!g.test_exerted(a), "readied");
    let before = g.lore(0);
    g.apply(Move::Challenge { attacker: a, defender: d1 });
    settle(&mut g);
    assert_eq!(g.lore(0), before + 1, "1 lore for the next challenge");
}

/// Belle - Accomplished Mystic: "move up to 3 damage counters from chosen character to chosen
/// opposing character." Any amount up to the damage there; it used to only remove damage.
#[test]
fn belle_moves_the_chosen_amount_of_damage() {
    let db = db();
    let belle = card(&db, "Belle - Accomplished Mystic");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[belle], &[]], 0);
    g.test_ink(0, 5);
    let theirs = g.test_spawn(1, hades, false, false).unwrap();
    let ours = g.test_spawn(0, pedro, false, false).unwrap();
    g.test_damage(ours, 2);
    play(&mut g, belle);
    drive(&mut g, &[Move::Choose(ours as u16), Move::Choose(theirs as u16), Move::Choose(1)]);
    assert_eq!(g.test_damage_of(ours), 1);
    assert_eq!(g.test_damage_of(theirs), 1);
}

/// Antonio Madrigal - Animal Doctor: "you may remove up to 3 damage …"; any amount may be chosen,
/// and removing some ramps a card.
#[test]
fn antonio_removes_the_chosen_amount() {
    let db = db();
    let antonio = card(&db, "Antonio Madrigal - Animal Doctor");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[antonio], &[]], 0);
    g.test_ink(0, 5);
    let ours = g.test_spawn(0, pedro, false, false).unwrap();
    g.test_damage(ours, 2);
    let ink = g.ink_total(0);
    play(&mut g, antonio);
    drive(&mut g, &[Move::Choose(1), Move::Choose(ours as u16), Move::Choose(1)]);
    assert_eq!(g.test_damage_of(ours), 1, "removed 1 of 2");
    assert_eq!(g.ink_total(0), ink + 1, "and put a card into the inkwell");
}

/// Jasmine - Fearless Princess: "Choose and discard a card — …". The discard is a cost of using the
/// ability; it used to be required but never paid.
#[test]
fn jasmine_pays_the_discard_cost() {
    let db = db();
    let jasmine = card(&db, "Jasmine - Fearless Princess");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler], &[]], 0);
    let j = g.test_spawn(0, jasmine, false, false).unwrap();
    let act = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == j)).unwrap();
    g.apply(act);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1);
    assert_eq!(g.test_discard_len(0), 1);
}

/// Genie - Supportive Friend: "you may shuffle this card into your deck to draw 3 cards."
#[test]
fn genie_shuffles_himself_in_to_draw_three() {
    let db = db();
    let genie = card(&db, "Genie - Supportive Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, genie, false, false).unwrap();
    g.apply(Move::Quest(s));
    settle(&mut g);
    assert!(!board_has(&g, 0, "Genie"), "he went into the deck");
    assert_eq!(g.hand_len(0), 3);
    assert_eq!(g.deck_len(0) as usize, deck.len() + 1 - 3);
}

/// Time to Go!: "Banish chosen character of yours to draw 2 cards. If that character had a card under
/// them, draw 3 cards instead."
#[test]
fn time_to_go_draws_three_with_a_card_under() {
    let db = db();
    let time = card(&db, "Time to Go!");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[time], &[]], 0);
    g.test_ink(0, 5);
    let s = g.test_spawn(0, pedro, false, false).unwrap();
    g.test_put_under(s, 1);
    play(&mut g, time);
    settle(&mut g);
    assert!(!board_has(&g, 0, "Pedro Madrigal"));
    assert_eq!(g.hand_len(0), 3);
}

/// Nick Wilde - Providing Backup: "While you have another Detective character in play, this
/// character gains Support." Support granted by card text never fired.
#[test]
fn nick_wilde_gains_support_with_another_detective() {
    let db = db();
    let nick = card(&db, "Nick Wilde - Providing Backup");
    let mickey = card(&db, "Mickey Mouse - Detective");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let n = g.test_spawn(0, nick, false, false).unwrap();
    g.test_spawn(0, pedro, false, false).unwrap();
    g.apply(Move::Quest(n));
    assert!(g.is_settled(), "no Support without another Detective");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let n = g.test_spawn(0, nick, false, false).unwrap();
    g.test_spawn(0, mickey, false, false).unwrap();
    g.apply(Move::Quest(n));
    assert!(!g.is_settled(), "Support asks whom to give the strength to");
}

/// Minnie Mouse - Practical Traveler: "if you played another character this turn". The history is
/// this turn's only (it kept 64 events across turns), and "played" isn't "any event" (both read
/// event 0).
#[test]
fn played_this_turn_means_this_turn() {
    let db = db();
    let minnie = card(&db, "Minnie Mouse - Practical Traveler");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // Played last turn only: no bonus.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pedro], &[]], 0);
    g.test_ink(0, 5);
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    play(&mut g, pedro);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    let before = g.lore(0);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert_eq!(g.lore(0), before + 1, "only Minnie's own lore");
    // Played this turn: +1.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pedro], &[]], 0);
    g.test_ink(0, 5);
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    play(&mut g, pedro);
    settle(&mut g);
    let before = g.lore(0);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert_eq!(g.lore(0), before + 2, "Minnie's lore and the bonus");
}

/// Tía Victoria - Disapproving Ancestor: "chosen opposing character can't ready at the start of their
/// next turn." Timed restrictions used to end with the current turn, and "can't ready" was dropped.
#[test]
fn tia_victoria_keeps_the_target_exerted_one_turn() {
    let db = db();
    let tia = card(&db, "Tía Victoria - Disapproving Ancestor");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tia], &[]], 0);
    g.test_ink(0, 6);
    let t = g.test_spawn(1, pedro, true, false).unwrap();
    play(&mut g, tia);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_exerted(t), "it stays exerted at the start of its player's turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_exerted(t), "and readies the turn after");
}

fn count_of(v: &Value, name: &str) -> usize {
    names(v).iter().filter(|n| n.as_str() == name).count()
}

/// The Headless Horseman - Cursed Rider: "each player draws 3 cards, then discards 3 cards at
/// random. Choose an opposing character and deal 2 damage to them for each action card
/// discarded this way." Rust let one player choose one card and dealt no damage
/// (linked_rules.py `linked_random_discard`, context `discarded_action_count`).
#[test]
fn headless_horseman_discards_three_at_random_from_each_hand() {
    let db = db();
    let rider = card(&db, "The Headless Horseman - Cursed Rider");
    let action = card(&db, "Hen Wen's Visions");
    assert_eq!(db.cards[action as usize].ctype, CType::Action);
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[rider], &[]], 0);
    g.test_ink(0, 10);
    g.test_spawn(1, hades, false, false).unwrap();
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Cast { exerted: false }, .. }))
        .expect("the Horseman is playable");
    g.apply(play);
    settle(&mut g);
    let (p0, p1) = (player(&g, 0), player(&g, 1));
    assert_eq!(names(&p0["hand"]).len(), 0, "drew 3, discarded 3");
    assert_eq!(names(&p1["hand"]).len(), 0, "drew 3, discarded 3");
    assert_eq!(count_of(&p0["discard"], "Hen Wen's Visions"), 3);
    assert_eq!(count_of(&p1["discard"], "Hen Wen's Visions"), 3);
    // Six actions discarded: 12 damage banishes Hades.
    assert_eq!(count_of(&p1["discard"], "Hades - King of Olympus"), 1);
}

/// Dangerous Plan: "Draw 2 cards. Then, discard a card at random." The player used to choose
/// the card (zone_rules.py `zone_random_discard` picks it at random).
#[test]
fn dangerous_plan_discards_at_random_without_a_choice() {
    let db = db();
    let plan = card(&db, "Dangerous Plan");
    let action = card(&db, "Hen Wen's Visions");
    let deck = deck_of(action);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, action], &[]], 0);
    g.test_ink(0, 10);
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand: 0, how: How::Cast { .. } }))
        .expect("Dangerous Plan is playable");
    g.apply(play);
    assert!(g.is_settled(), "no choice of which card to discard");
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["hand"]).len(), 2);
    assert_eq!(count_of(&p0["discard"], "Hen Wen's Visions"), 1);
    assert_eq!(count_of(&p0["discard"], "Dangerous Plan"), 1);
}

/// Rule 1.13.1.2: "a player may remove any number of their ink drop counters to pay that much
/// toward any cost". With 2 ready ink and 2 drops, a cost of 3 can take 1 or 2 drops, and the
/// player chooses (engine.py `payments` lists both). Rust always spent drops first.
#[test]
fn the_player_chooses_how_many_ink_drops_to_spend() {
    let db = db();
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (choice, ready, drops) in [(0u16, 0, 1), (1, 1, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey], &[]], 0);
        g.test_ink(0, 2);
        g.test_drops(0, 2);
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "one or two drops");
        g.apply(Move::Choose(choice));
        settle(&mut g);
        slot_of(&g, mickey);
        assert_eq!(player(&g, 0)["ready_ink"], ready);
        assert_eq!(player(&g, 0)["drops"], drops);
    }
}

/// Madam Mim - Resourceful Trickster: "BAUBLE GAME Once during your turn, whenever you remove
/// an ink drop, draw a card" and "UPPER HAND When you play this character, if you removed an ink
/// drop to play her, draw 2 cards." Removing a drop was never announced (events.py `_spend`
/// emits "drop_removed" per drop) and `played_with_drop` was always false.
#[test]
fn madam_mim_sees_ink_drops_removed() {
    let db = db();
    let mim = card(&db, "Madam Mim - Resourceful Trickster");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey, mickey], &[]], 0);
    g.test_spawn(0, mim, false, false).unwrap();
    g.test_drops(0, 6);
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 2, "one card drawn, once this turn");
    let again = (0..g.hand_len(0)).find(|&h| g.hand_card(0, h) == mickey).unwrap();
    g.apply(Move::Play { hand: again, how: How::Cast { exerted: false } });
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 1, "Mickey left the hand; no second draw this turn");

    // Mim costs 8. With 7 ink the drop is needed and she draws 2; with 8 ink spending it is a choice.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mim], &[]], 0);
    g.test_ink(0, 7);
    g.test_drops(0, 1);
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 2);
    for (choice, drawn) in [(0u16, 0usize), (1, 2)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mim], &[]], 0);
        g.test_ink(0, 8);
        g.test_drops(0, 1);
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "no drop or one drop");
        g.apply(Move::Choose(choice));
        settle(&mut g);
        assert_eq!(names(&player(&g, 0)["hand"]).len(), drawn);
    }
}

fn play_rule_moves(g: &Game) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::PlayRule { .. })).collect()
}

/// The Horned King - Merciless Master: "While this character is exerted, you may play
/// characters from your discard. If you do, they enter play exerted." Rust had no way to play
/// from the discard (play_rules.py `extra_play_actions`, `zone_permission`).
#[test]
fn horned_king_plays_characters_from_the_discard_exerted() {
    let db = db();
    let king = card(&db, "The Horned King - Merciless Master");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.set_zone_cards(0, &deck, &[], Some(&[mickey]));
    g.test_ink(0, 5);
    let k = g.test_spawn(0, king, false, false).unwrap();
    assert!(play_rule_moves(&g).is_empty(), "not while the Horned King is ready");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.set_zone_cards(0, &deck, &[], Some(&[mickey]));
    g.test_ink(0, 5);
    g.test_spawn(0, king, true, false).unwrap();
    let moves = play_rule_moves(&g);
    assert_eq!(moves.len(), 1, "{moves:?}");
    g.apply(moves[0]);
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 0);
    let s = slot_of(&g, mickey);
    assert!(g.test_exerted(s), "they enter play exerted");
    assert_eq!(player(&g, 0)["ready_ink"], 2, "the play is paid for");
    let _ = k;
}

/// Remember Me: "For the rest of this turn, you may play characters from your discard. If you
/// do, they enter play exerted and you can't play characters with the same name as characters
/// you played this way this turn." (`playrule_permission` with a name lock.)
#[test]
fn remember_me_permits_one_play_per_name_from_the_discard() {
    let db = db();
    let remember = card(&db, "Remember Me");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[remember, mickey], &[]], 0);
    g.set_zone_cards(0, &deck, &[remember, mickey], Some(&[mickey]));
    g.test_ink(0, 12);
    assert!(play_rule_moves(&g).is_empty());
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    let moves = play_rule_moves(&g);
    assert_eq!(moves.len(), 1, "{moves:?}");
    g.apply(moves[0]);
    settle(&mut g);
    assert!(g.test_exerted(slot_of(&g, mickey)));
    // The same name cannot be played again this turn, from the hand either.
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { .. })), "{:?}", g.legal().as_slice());
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(play_rule_moves(&g).is_empty(), "the permission ended with the turn");
}

/// Pudge - Controls the Weather: "If you have a character named Lilo in play, you can play
/// this character for free." (`self_free` with a condition.)
#[test]
fn pudge_is_free_while_lilo_is_in_play() {
    let db = db();
    let pudge = card(&db, "Pudge - Controls the Weather");
    let lilo = card(&db, "Lilo - Rock Star");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pudge], &[]], 0);
    assert!(play_rule_moves(&g).is_empty(), "no Lilo, no ink: no play");
    g.test_spawn(0, lilo, false, false).unwrap();
    let moves = play_rule_moves(&g);
    assert!(!moves.is_empty());
    g.apply(moves[0]);
    settle(&mut g);
    slot_of(&g, pudge);
    assert_eq!(player(&g, 0)["ready_ink"], 0);
}

/// Clawhauser - Safety Officer: "You can't play this character unless you played another
/// character this turn." Python `rule_can_play` (static_rules.py) refuses the play while the
/// card's `play_unless` condition fails; the play used to be offered whenever it was affordable.
#[test]
fn clawhauser_needs_another_character_played_this_turn() {
    let db = db();
    let clawhauser = card(&db, "Clawhauser - Safety Officer");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let visions = card(&db, "Hen Wen's Visions");
    let deck = deck_of(visions);
    let offered = |g: &Game| -> usize {
        g.legal().as_slice().iter().filter(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(0, *hand) == clawhauser)).count()
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[clawhauser, visions, pedro], &[]], 0);
    g.test_ink(0, 8);
    g.test_spawn(0, pedro, false, false).unwrap();
    assert_eq!(offered(&g), 0, "a character already in play wasn't played this turn");
    play(&mut g, visions);
    settle(&mut g);
    assert_eq!(offered(&g), 0, "an action isn't a character");
    play(&mut g, pedro);
    settle(&mut g);
    assert_eq!(offered(&g), 2, "another character was played this turn: ready or exerted (Bodyguard)");
    play(&mut g, clawhauser);
    settle(&mut g);
    assert!(board_has(&g, 0, "Clawhauser - Safety Officer"));
}

/// RC - Remote-Controlled Car: "LOW BATTERIES This character can't quest or challenge unless you
/// pay 1 ⬡. (You pay this cost each time.)" The action-tax static was read but never applied: RC
/// quested and challenged for free, even with no ink (choice_rules.py `turn_action_tax`; rules
/// 4.5.1.2 and 4.6.4.3 pay the cost before the character exerts).
#[test]
fn rc_pays_one_ink_to_quest_or_challenge() {
    let db = db();
    let rc = card(&db, "RC - Remote-Controlled Car");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, rc, false, false).unwrap();
    let d = g.test_spawn(1, pedro, true, false).unwrap();
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Quest(r)), "no quest without the ink");
    assert!(!moves.contains(&Move::Challenge { attacker: r, defender: d }), "no challenge without the ink");
    g.test_ink(0, 1);
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Quest(r)) && moves.contains(&Move::Challenge { attacker: r, defender: d }));
    g.apply(Move::Quest(r));
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 0, "questing cost 1 ink");
    assert_eq!(g.lore(0), 2);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let r = g.test_spawn(0, rc, false, false).unwrap();
    let d = g.test_spawn(1, pedro, true, false).unwrap();
    g.apply(Move::Challenge { attacker: r, defender: d });
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 1, "challenging cost 1 ink");
}

/// Shere Khan - Opportunistic Tycoon: "each opponent may choose and discard a card. For each
/// opponent who doesn't, get 1 ink drop." (Python `choice_opponent_discard`.) The opponent
/// chooses, and may refuse; this ability's controller used to discard instead, with no drop.
#[test]
fn shere_khan_lets_the_opponent_discard_or_refuse() {
    let db = db();
    let khan = card(&db, "Shere Khan - Opportunistic Tycoon");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    // The opponent's answer (`None`: the first card), the moves they were offered, and the game.
    let run = |theirs: &[u16], answer: Option<Move>| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[khan, filler], theirs], 0);
        g.test_ink(0, 4);
        play(&mut g, khan);
        let mut offered = Vec::new();
        for _ in 0..64 {
            if g.is_settled() {
                break;
            }
            let moves = g.legal().as_slice().to_vec();
            if g.to_move() == 1 && offered.is_empty() {
                offered = moves.clone();
                g.apply(answer.unwrap_or(moves[0]));
            } else {
                g.apply(moves[0]);
            }
        }
        assert!(g.is_settled());
        (offered, g)
    };
    let (offered, g) = run(&[filler, filler], None);
    assert_eq!(offered, vec![Move::Choose(0), Move::Choose(1), Move::Decline], "a card of theirs, or refuse");
    assert_eq!((g.hand_len(1), g.test_discard_len(1)), (1, 1), "they discarded one");
    assert_eq!((g.hand_len(0), g.test_discard_len(0), g.ink_drops(0)), (1, 0, 0), "we keep ours, no drop");
    let (_, g) = run(&[filler, filler], Some(Move::Decline));
    assert_eq!((g.hand_len(1), g.ink_drops(0)), (2, 1), "refused: we get 1 ink drop");
    let (offered, g) = run(&[], None);
    assert_eq!(offered, vec![Move::Decline], "an empty hand can only refuse");
    assert_eq!(g.ink_drops(0), 1);
}

/// Meeko - Skittish Scrounger: "At the end of your turn, if this character is exerted, choose and
/// discard a card or banish him." (Python `choice_discard_or_banish`, choice_rules.py; Containment
/// Unit uses it too.) The choice used to do nothing at all.
#[test]
fn meeko_discards_a_card_or_is_banished() {
    let db = db();
    let meeko = card(&db, "Meeko - Skittish Scrounger");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    // Discard the chosen card: Meeko stays.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    g.test_spawn(0, meeko, true, false).unwrap();
    g.apply(Move::EndTurn);
    assert_eq!(g.to_move(), 0, "Meeko's player chooses");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Decline], "the card in hand, or banish him");
    drive(&mut g, &[Move::Choose(0)]);
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Hen Wen's Visions".to_string()]);
    assert!(board_has(&g, 0, "Meeko - Skittish Scrounger"));
    // Banish him instead: the hand is kept.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    g.test_spawn(0, meeko, true, false).unwrap();
    g.apply(Move::EndTurn);
    drive(&mut g, &[Move::Decline]);
    assert!(!board_has(&g, 0, "Meeko - Skittish Scrounger"));
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Meeko - Skittish Scrounger".to_string()]);
    assert_eq!(g.hand_len(0), 1);
    // With an empty hand, banishing him is the only choice.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, meeko, true, false).unwrap();
    g.apply(Move::EndTurn);
    assert_eq!(g.legal().as_slice(), &[Move::Decline]);
    // Ready, he does nothing.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    g.test_spawn(0, meeko, false, false).unwrap();
    g.apply(Move::EndTurn);
    assert!(g.is_settled());
    assert!(board_has(&g, 0, "Meeko - Skittish Scrounger"));
    assert_eq!(g.hand_len(0), 1);
}

/// Dash Parr - Lava Runner: "RECORD TIME This character can quest the turn he's played." The
/// `permissions` of a continuous static (Python `permitted(s,b,'quest_drying')`, durations.py)
/// were never read, so a drying character could not quest.
#[test]
fn dash_parr_quests_the_turn_he_is_played() {
    let db = db();
    let dash = card(&db, "Dash Parr - Lava Runner");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[dash, pedro], &[]], 0);
    g.test_ink(0, 10);
    play(&mut g, dash);
    settle(&mut g);
    play(&mut g, pedro);
    settle(&mut g);
    let (d, p) = (slot_of(&g, dash), slot_of(&g, pedro));
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Quest(d)), "Dash may quest while drying");
    assert!(!moves.contains(&Move::Quest(p)), "the permission is his alone");
    g.apply(Move::Quest(d));
    settle(&mut g);
    assert_eq!(g.lore(0), 2);
}

/// Mor'du - Savage Cursed Prince: "When you play this character, exert all your characters not
/// named Mor'du." and "Your characters not named Mor'du can't ready at the start of your turn."
/// The selector's `not_names` and the rule's `except_names` were ignored (engine.py `targets`,
/// static_rules.py `_rule_applies`), so Mor'du exerted himself, and the rule did nothing at all.
#[test]
fn mordu_exerts_and_roots_only_characters_not_named_mordu() {
    let db = db();
    let mordu = card(&db, "Mor'du - Savage Cursed Prince");
    let other_mordu = card(&db, "Mor'du - Wicked with Pride");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mordu], &[]], 0);
    g.test_ink(0, 5);
    let ours = g.test_spawn(0, pedro, false, false).unwrap();
    let named = g.test_spawn(0, other_mordu, false, false).unwrap();
    let theirs = g.test_spawn(1, pedro, false, false).unwrap();
    play(&mut g, mordu);
    settle(&mut g);
    let me = slot_of(&g, mordu);
    assert!(!g.test_exerted(me), "Mor'du doesn't exert himself");
    assert!(!g.test_exerted(named), "nor another character named Mor'du");
    assert!(g.test_exerted(ours), "your other characters are exerted");
    assert!(!g.test_exerted(theirs), "opposing characters aren't");
    g.apply(Move::Quest(named));
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    let foe = g.test_spawn(1, pedro, true, false).unwrap();
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_exerted(ours), "your characters not named Mor'du stay exerted at the start of your turn");
    assert!(!g.test_exerted(named), "a character named Mor'du readies");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_exerted(foe), "the opponent's characters ready at the start of their turn");
}

/// Escape Plan: "You can't play this action unless 2 or more cards were put into your discard this
/// turn." Python `rule_can_play` checks a card's own `play_unless` rule (also Clawhauser - Safety
/// Officer) before offering it; the rule was ignored, so it was always playable.
#[test]
fn escape_plan_needs_two_cards_put_into_the_discard_this_turn() {
    let db = db();
    let plan = card(&db, "Escape Plan");
    let visions = card(&db, "Hen Wen's Visions");
    let deck = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, visions, visions], &[]], 0);
    g.test_ink(0, 7);
    let offered = |g: &Game| {
        g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(0, *hand) == plan))
    };
    assert!(!offered(&g), "nothing was put into the discard yet");
    play(&mut g, visions);
    settle(&mut g);
    assert!(!offered(&g), "one card isn't enough");
    play(&mut g, visions);
    settle(&mut g);
    assert!(offered(&g), "two cards were put into the discard this turn");
}

/// Demona - Scourge of the Wyvern Clan: "each player with fewer than 3 cards in their hand draws
/// until they have 3" (Python `freeze_refill`). Every hand refill used to draw only its
/// controller, up to 7 cards.
#[test]
fn demona_refills_each_hand_below_three_to_three() {
    let db = db();
    let demona = card(&db, "Demona - Scourge of the Wyvern Clan");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[demona, filler, filler, filler], &[filler]], 0);
    g.test_ink(0, 6);
    play(&mut g, demona);
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 3, "3 cards already: no draw");
    assert_eq!(names(&player(&g, 1)["hand"]).len(), 3, "the opponent draws up to 3");
}

/// Donald Duck - Ruby Champion: "HIGH ENERGY Your other Ruby characters get +1 ¤. POWERFUL REWARD
/// Your other Ruby characters with 7 ¤ or more get +1 ◊." The filter's `minimum_stat` (Python
/// `_pr_definition_matches`, live strength) was dropped, so every other Ruby character got +1 ◊.
/// Two Donalds stack (Raksha 5 + 2 = 7 ¤, +2 ◊) and the strength test doesn't recurse.
#[test]
fn donald_duck_rewards_only_ruby_characters_with_seven_strength() {
    let db = db();
    let donald = card(&db, "Donald Duck - Ruby Champion");
    let sisu = card(&db, "Sisu - Daring Visitor");
    let raksha = card(&db, "Raksha - Fearless Mother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, donald, false, false).unwrap();
    g.test_spawn(0, sisu, false, false).unwrap();
    g.test_spawn(0, raksha, false, false).unwrap();
    let board = names(&player(&g, 0)["board"]);
    assert!(board.iter().any(|b| b.starts_with("Sisu - Daring Visitor|") && b.ends_with("|s2w1l1")), "{board:?}");
    assert!(board.iter().any(|b| b.starts_with("Raksha - Fearless Mother|") && b.ends_with("|s6w3l1")), "{board:?}");
    g.test_spawn(0, donald, false, false).unwrap();
    let board = names(&player(&g, 0)["board"]);
    assert!(board.iter().any(|b| b.starts_with("Sisu - Daring Visitor|") && b.ends_with("|s3w1l1")), "{board:?}");
    assert!(board.iter().any(|b| b.starts_with("Raksha - Fearless Mother|") && b.ends_with("|s7w3l3")), "{board:?}");
    assert_eq!(board.iter().filter(|b| b.starts_with("Donald Duck - Ruby Champion|") && b.ends_with("|s5w4l1")).count(), 2, "{board:?}");
}

/// Webby Vanderquack - Knowledge Seeker: "While you have a character or location in play with a card
/// under them, this character gets +1 ◊." A board count's `under` (a sibling of its filter, as in
/// predicate_rules.py `_pr_board`) was dropped, so Webby counted herself and always had 2 ◊.
#[test]
fn webby_needs_a_card_under_one_of_yours() {
    let db = db();
    let webby = card(&db, "Webby Vanderquack - Knowledge Seeker");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let lore = |g: &Game| -> String {
        names(&player(g, 0)["board"]).into_iter().find(|b| b.starts_with("Webby")).unwrap().rsplit('l').next().unwrap().to_string()
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, webby, false, false).unwrap();
    let ours = g.test_spawn(0, pedro, false, false).unwrap();
    assert_eq!(lore(&g), "1", "no card under anything");
    let theirs = g.test_spawn(1, pedro, false, false).unwrap();
    g.test_put_under(theirs, 1);
    assert_eq!(lore(&g), "1", "only your own characters and locations count");
    g.test_put_under(ours, 1);
    assert_eq!(lore(&g), "2", "a card under one of yours");
}

/// Goliath - Clan Leader: "At the end of each player's turn, if they have more than 2 cards in
/// their hand, they choose and discard cards until they have 2. If they have fewer than 2 cards in
/// their hand, they draw until they have 2." (Python `refill_hand`, control_rules.py.) The player
/// whose turn ended used to draw up to 7 cards.
#[test]
fn goliath_refills_each_hand_to_two() {
    let db = db();
    let goliath = card(&db, "Goliath - Clan Leader");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[pedro, filler, filler, pedro]], 0);
    g.test_spawn(0, goliath, false, false).unwrap();
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 2, "an empty hand draws up to 2");
    // The opponent drew a fifth card for their turn; at its end they choose 3 to discard.
    g.apply(Move::EndTurn);
    assert_eq!(g.to_move(), 1, "the player whose turn ended chooses");
    assert_eq!(g.legal().as_slice().len(), 3, "in hand order, each set of 3 offered once");
    drive(&mut g, &[Move::Choose(0), Move::Choose(2), Move::Choose(2)]);
    let p1 = player(&g, 1);
    assert_eq!(names(&p1["hand"]), vec!["Hen Wen's Visions"; 2]);
    assert_eq!(names(&p1["discard"]), vec!["Hen Wen's Visions", "Pedro Madrigal - Family Patriarch", "Pedro Madrigal - Family Patriarch"]);
    assert_eq!(g.deck_len(1) as usize, deck.len() - 1);
}

/// Dinner Bell: "Draw cards equal to the damage on chosen character of yours, then banish them."
/// The banish is `ref: last_target` (Python `context['target']`); it used to fall back to the
/// source, so the Bell banished itself and the chosen character stayed. With no character of
/// yours to choose, nothing is banished.
#[test]
fn dinner_bell_banishes_the_chosen_character() {
    let db = db();
    let bell = card(&db, "Dinner Bell");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let activate = |g: &mut Game, b: u8| {
        let m = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == b));
        g.apply(m.expect("the Bell can be activated"));
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let b = g.test_spawn(0, bell, false, false).unwrap();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    g.test_damage(p, 2);
    activate(&mut g, b);
    drive(&mut g, &[Move::Choose(p as u16)]);
    assert!(!board_has(&g, 0, "Pedro Madrigal"), "the chosen character is banished");
    assert!(board_has(&g, 0, "Dinner Bell"), "the Bell stays in play");
    assert_eq!(g.hand_len(0), 2, "drew one card per damage");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let b = g.test_spawn(0, bell, false, false).unwrap();
    activate(&mut g, b);
    settle(&mut g);
    assert!(board_has(&g, 0, "Dinner Bell"), "no chosen character: nothing is banished");
    assert_eq!(g.test_discard_len(0), 0);
}

/// Mrs. Incredible - Created by the Vine: "Whenever one of your Floodborn characters quests, you
/// pay 1 ⬡ less for the next character you shift this turn." A `payment_modifier` used to
/// discount the next card of any kind; Python `payment_modifiers` keeps its filter and
/// `shift_only`, so neither a character played normally nor an item gets it.
#[test]
fn shift_discount_waits_for_a_shift() {
    let db = db();
    let mrs = card(&db, "Mrs. Incredible - Created by the Vine");
    let li = card(&db, "Li Shang - Valiant Leader");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let bell = card(&db, "Dinner Bell");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pedro, bell], &[]], 0);
    g.test_ink(0, 6);
    g.test_spawn(0, mrs, false, false).unwrap();
    let l = g.test_spawn(0, li, false, false).unwrap();
    g.apply(Move::Quest(l));
    settle(&mut g);
    play(&mut g, pedro);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 4, "a character played normally pays its full 2");
    play(&mut g, bell);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 0, "an item pays its full 4");
}

/// Don Karnage - Debonair Pirate. LASTING IMPRESSION: "When you play this character, deal 1 damage
/// to each opposing character." damage_all hit every character, his own included (damage_rules.py
/// `ability_damage_rows` takes the opposing board only). SO SUAVE: "While this character is
/// exerted, each opposing damaged character gets -1 ◊." The static's "damaged" state was ignored,
/// so undamaged opposing characters lost lore too (engine.py `_continuous`).
#[test]
fn don_karnage_touches_only_opposing_and_damaged_characters() {
    let db = db();
    let don = card(&db, "Don Karnage - Debonair Pirate");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[don], &[]], 0);
    g.test_ink(0, 6);
    let ours = g.test_spawn(0, thomas, false, false).unwrap();
    let theirs = g.test_spawn(1, thomas, false, false).unwrap();
    play(&mut g, don);
    settle(&mut g);
    assert_eq!(g.test_damage_of(ours), 0, "his own characters are spared");
    assert_eq!(g.test_damage_of(slot_of(&g, don)), 0, "and so is he");
    assert_eq!(g.test_damage_of(theirs), 1, "each opposing character is dealt 1");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, don, true, false).unwrap();
    let hurt = g.test_spawn(1, thomas, false, false).unwrap();
    g.test_damage(hurt, 1);
    g.test_spawn(1, thomas, false, false).unwrap();
    let board = names(&player(&g, 1)["board"]);
    let lore = |dmg: &str| board.iter().find(|b| b.contains(dmg)).unwrap().rsplit('l').next().unwrap().to_string();
    assert_eq!(lore("|dmg1|"), "1", "the damaged one gets -1 lore");
    assert_eq!(lore("|dmg0|"), "2", "the undamaged one keeps its lore");
}

/// Madam Mim - Hummingbird: "All cards in your hand count as having ◉." The `hand_inkable` rule
/// modifier was ignored, so cards without ◉ couldn't be inked (static_rules.py adds an ink move for
/// every hand card while the active player controls the rule).
#[test]
fn madam_mim_makes_every_hand_card_inkable() {
    let db = db();
    let mim = card(&db, "Madam Mim - Hummingbird");
    let don = card(&db, "Don Karnage - Debonair Pirate");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[don], &[]], 0);
    assert!(!g.legal().as_slice().contains(&Move::Ink(0)), "Don Karnage has no ◉");
    g.test_spawn(0, mim, false, false).unwrap();
    assert!(g.legal().as_slice().contains(&Move::Ink(0)), "with Madam Mim in play he can be inked");
    let ink = g.ink_total(0);
    g.apply(Move::Ink(0));
    assert_eq!(g.ink_total(0), ink + 1);
}

/// The Cold Never Bothered Me: "… You pay 3 ⬡ less for the next location you play this turn." The
/// payment modifier's filter was ignored, so the next card of any type was cheaper (resolution.py
/// `payment_modifier`; engine.py `payment_modifiers` applies it to cards matching the filter only).
#[test]
fn a_payment_modifier_discounts_only_matching_cards() {
    let db = db();
    let song = card(&db, "The Cold Never Bothered Me");
    let don = card(&db, "Don Karnage - Debonair Pirate");
    let casa = card(&db, "Casa Madrigal - Courtyard");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, don, casa], &[]], 0);
    g.test_ink(0, 6);
    play(&mut g, song);
    settle(&mut g);
    let playable = |g: &Game, c: u16| {
        let cast = |m: &Move| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == c);
        g.legal().as_slice().iter().any(cast)
    };
    assert!(playable(&g, casa), "the location costs 4 - 3 with 3 ink left");
    assert!(!playable(&g, don), "a character still costs 6");
}

/// Lena Sabrewing - Mysterious Duck: "When you play this character, if you have a character or
/// location in play with a card under them, gain 1 lore." The count's `under` (a sibling of its
/// filter, predicate_rules.py `_pr_board`) was dropped, so Lena counted herself and always gained
/// the lore. A Boost card counts as under, as in Python's `b.under`.
#[test]
fn lena_sabrewing_needs_a_card_under_someone() {
    let db = db();
    let lena = card(&db, "Lena Sabrewing - Mysterious Duck");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[lena], &[]], 0);
    g.test_ink(0, 4);
    g.test_spawn(0, pedro, false, false).unwrap();
    play(&mut g, lena);
    settle(&mut g);
    assert_eq!(g.lore(0), 0, "no card under anyone: no lore");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[lena], &[]], 0);
    g.test_ink(0, 4);
    let s = g.test_spawn(0, pedro, false, false).unwrap();
    g.test_put_under(s, 1);
    play(&mut g, lena);
    settle(&mut g);
    assert_eq!(g.lore(0), 1, "a Boost card under Pedro: 1 lore");
}

/// Belle - Inventive Engineer: "Whenever this character quests, you pay 1 ⬡ less for the next item
/// you play this turn." The `payment_modifier` row dropped its filter, so it lowered (and was used up
/// by) any card; Python's `payment_modifiers` keeps it for matching cards only.
#[test]
fn belle_inventive_engineer_discounts_only_items() {
    let db = db();
    let belle = card(&db, "Belle - Inventive Engineer");
    let lena = card(&db, "Lena Sabrewing - Mysterious Duck");
    let bell = card(&db, "Dinner Bell");
    let fruit = card(&db, "Mrs. Hasagawa - Fruit Vendor");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let playable = |g: &Game, c: u16| {
        g.legal().as_slice().iter().any(|m| {
            matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == c)
        })
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[lena, bell, fruit], &[]], 0);
    g.test_ink(0, 3);
    let b = g.test_spawn(0, belle, false, false).unwrap();
    g.apply(Move::Quest(b));
    settle(&mut g);
    assert!(playable(&g, bell), "the 4-cost item costs 3");
    assert!(!playable(&g, lena), "a 4-cost character still costs 4");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[lena, bell, fruit], &[]], 0);
    g.test_ink(0, 5);
    let b = g.test_spawn(0, belle, false, false).unwrap();
    g.apply(Move::Quest(b));
    settle(&mut g);
    play(&mut g, fruit);
    settle(&mut g);
    assert!(playable(&g, bell), "playing a character doesn't use up the item discount");
}

/// Scrooge McDuck - On the Right Track: "chosen character with a card under them gets +1 ◊ this
/// turn." A selector's `under` is engine.py's `b.under` too, Boost cards included; it used to
/// accept Shift stacks only.
#[test]
fn scrooge_on_the_right_track_can_choose_a_boosted_character() {
    let db = db();
    let scrooge = card(&db, "Scrooge McDuck - On the Right Track");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let quest_lore = |boosted: bool| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scrooge], &[]], 0);
        g.test_ink(0, 3);
        let s = g.test_spawn(0, pedro, false, false).unwrap();
        if boosted {
            g.test_put_under(s, 1);
        }
        play(&mut g, scrooge);
        settle(&mut g);
        g.apply(Move::Quest(s));
        settle(&mut g);
        g.lore(0)
    };
    assert_eq!(quest_lore(true), quest_lore(false) + 1, "the boosted character gets +1 ◊");
}

// ---- End of turn: what the next player's ready step leaves exerted. ----

/// Ming Lee - Overprotective Parent: "When you shift a character on top of this character, chosen
/// opposing exerted character can't ready at the start of their next turn." `shifted_onto` was
/// ignored, so it fired on every play of its player and never on the Shift that covers it (Python
/// `cover_shift_bases` passes the covered card's play listeners as observers, rule 4.3.4.2).
#[test]
fn ming_lee_grounds_only_when_shifted_onto() {
    let db = db();
    let ming = card(&db, "Ming Lee - Overprotective Parent");
    let sun_yee = card(&db, "Sun Yee - Red Panda Spirit");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pedro, sun_yee], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, ming, false, false).unwrap();
    let h = g.test_spawn(1, hades, true, false).unwrap();
    // An ordinary play is no Shift onto Ming Lee.
    play(&mut g, pedro);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_exerted(h), "nothing kept it from readying");
    g.apply(Move::Quest(h));
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    // Sun Yee shifts onto her: the covered Ming Lee's ability triggers.
    let me = g.to_move();
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|mv| matches!(mv, Move::Play { hand, how: How::Shift { onto, .. } } if *onto == m && g.hand_card(me, *hand) == sun_yee))
        .expect("Sun Yee can shift onto Ming Lee");
    g.apply(shift);
    drive(&mut g, &[Move::Choose(h as u16)]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_exerted(h), "it can't ready at the start of its player's turn");
}

/// Fragile as a Flower: "Exert chosen character with cost 2 or less. They can't ready at the start
/// of their next turn." The restriction is an op with `ref: last_target` (Python resolution.py), which
/// fell back to the action's own source and so applied to nothing.
#[test]
fn fragile_as_a_flower_keeps_its_target_from_readying() {
    let db = db();
    let fragile = card(&db, "Fragile as a Flower");
    let gaston = card(&db, "Gaston - Created by the Vine");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[fragile], &[]], 0);
    g.test_ink(0, 5);
    let t = g.test_spawn(1, gaston, false, false).unwrap();
    play(&mut g, fragile);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(g.test_exerted(t), "exerted");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_exerted(t), "it can't ready at the start of its player's turn");
}

/// Marshmallow - Cranky Climber: "Whenever this character quests, each opponent can't ready more
/// than 1 of their characters at the start of their next turn." `next_ready_cap` did nothing; Python
/// (`begin_capped_ready`) has the opponent choose which exerted character readies.
#[test]
fn marshmallow_lets_the_opponent_ready_only_one_character() {
    let db = db();
    let marshmallow = card(&db, "Marshmallow - Cranky Climber");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, marshmallow, false, false).unwrap();
    let a = g.test_spawn(1, pedro, true, false).unwrap();
    let b = g.test_spawn(1, pedro, true, false).unwrap();
    g.apply(Move::Quest(m));
    settle(&mut g);
    g.apply(Move::EndTurn);
    assert_eq!(g.to_move(), 1, "the opponent chooses");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(a as u16), Move::Choose(b as u16)]);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert!(g.test_exerted(a), "only one readies");
    assert!(!g.test_exerted(b), "the chosen one");
}

/// The Magic Feather: "When you play this item, choose a character of yours. While this item is in
/// play, that character gains Evasive." `source_bound_apply` lasted only this turn; Python gives it
/// the duration `while_source` (applied_rules.py), so Timothy Q. Mouse - Flight Instructor ("while you
/// have a character with Evasive in play, this character gets +1 lore") lost his lore at the end
/// of the turn.
#[test]
fn the_magic_feather_grants_evasive_while_it_is_in_play() {
    let db = db();
    let feather = card(&db, "The Magic Feather");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[feather], &[]], 0);
    g.test_ink(0, 5);
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    play(&mut g, feather);
    drive(&mut g, &[Move::Choose(p as u16)]);
    assert!(g.test_evasive(p));
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_evasive(p), "still Evasive in the next turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_evasive(p), "and the turn after");
    // GROUNDED: return the item to the hand, and the grant ends.
    let f = slot_of(&g, feather);
    let grounded = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == f))
        .expect("GROUNDED can be used");
    g.apply(grounded);
    settle(&mut g);
    assert!(!g.test_in_play(f), "the item left play");
    assert!(!g.test_evasive(p), "the grant ended with it");
}

/// Containment Unit: "When you play this item, choose a character. They can't challenge or quest
/// while this item is in play." and "At the start of your turn, choose and discard a card or banish
/// this item." The restriction used to end with the turn (Python `source_bound_apply` lasts while
/// the source is in play), and the start-of-turn choice did nothing (Python
/// `choice_discard_or_banish` offers each card in hand, or banishing the item).
#[test]
fn containment_unit_holds_its_target_until_it_leaves_play() {
    let db = db();
    let unit = card(&db, "Containment Unit");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[unit, filler], &[]], 0);
    g.test_ink(0, 5);
    let t = g.test_spawn(1, pedro, false, false).unwrap();
    play(&mut g, unit);
    drive(&mut g, &[Move::Choose(t as u16)]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.legal().as_slice().contains(&Move::Quest(t)), "no quest on the opponent's next turn");
    g.apply(Move::EndTurn);
    // Start of our turn, before the draw: discard the one card in hand, or banish the item.
    assert!(!g.is_settled(), "the item asks for a card or itself");
    let moves = g.legal().as_slice().to_vec();
    assert_eq!(moves.len(), 2, "{moves:?}");
    g.apply(moves[0]);
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 1, "the card in hand was discarded");
    assert!(board_has(&g, 0, "Containment Unit"));
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.legal().as_slice().contains(&Move::Quest(t)), "still held while the item is in play");
    g.apply(Move::EndTurn);
    let banish = *g.legal().as_slice().last().unwrap();
    g.apply(banish);
    settle(&mut g);
    assert!(!board_has(&g, 0, "Containment Unit"), "the item was banished instead");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.legal().as_slice().contains(&Move::Quest(t)), "free once the item left play");
}

// ---- Continuous static abilities: conditions on granted abilities, keyword amounts, damage
// restrictions, stats read by linked draws. ----

/// Aladdin - Barreling Through: "While there's a card under this character, your characters with
/// Reckless gain '⟳ — Gain 1 lore.'" The granted ability used to be offered with nothing under him
/// (engine.py `abilities` reads `_continuous`, which drops a rule whose condition fails).
#[test]
fn aladdin_grants_the_lore_ability_only_with_a_card_under() {
    let db = db();
    let aladdin = card(&db, "Aladdin - Barreling Through");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, aladdin, false, false).unwrap();
    let granted = |g: &Game| g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == a));
    assert_eq!(granted(&g), None, "nothing under him: no ⟳ ability");
    g.test_put_under(a, 1);
    let m = granted(&g).expect("a card under him: his Reckless characters gain it");
    g.apply(m);
    settle(&mut g);
    assert_eq!(player(&g, 0)["lore"], 1);
}

/// Scar - Finally King: "At the end of your turn, if this character is exerted, you may draw cards
/// equal to the ¤ of chosen Ally character of yours. If you do, choose and discard 2 cards and
/// banish that character." linked_draw used to draw one card (linked_rules.py `linked_draw`:
/// `self.stat(target, op['stat'], s)`, with BE GRATEFUL's +1 ¤ for the Ally).
#[test]
fn scar_draws_as_many_cards_as_the_allys_strength() {
    let db = db();
    let scar = card(&db, "Scar - Finally King");
    let ally = card(&db, "Launchpad - Trusty Sidekick");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, scar, true, false).unwrap();
    let l = g.test_spawn(0, ally, false, false).unwrap();
    assert_eq!(g.test_strength(l), 3, "2 ¤ and BE GRATEFUL's +1");
    g.apply(Move::EndTurn);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["deck"]).len(), 37, "three cards drawn");
    assert_eq!(names(&p0["hand"]).len(), 1, "two of them discarded");
    assert_eq!(count_of(&p0["discard"], "Launchpad - Trusty Sidekick"), 1, "the Ally is banished");
}

/// Pete - Created by the Vine: "Your Floodborn characters gain Challenger +1." Pete is Floodborn,
/// so he deals 2 when he challenges. Challenger from continuous statics used to be left out of
/// challenge damage (engine.py `stat` adds `keywords(...)['Challenger']` for the attacker, and
/// `keywords` adds up the continuous rules).
#[test]
fn pete_gains_challenger_from_his_own_static() {
    let db = db();
    let pete = card(&db, "Pete - Created by the Vine");
    let miguel = card(&db, "Miguel Rivera - Street Musician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let p = g.test_spawn(0, pete, false, false).unwrap();
    let m = g.test_spawn(1, miguel, true, false).unwrap();
    assert_eq!(g.test_strength(p), 1, "Challenger counts only while challenging");
    g.apply(Move::Challenge { attacker: p, defender: m });
    settle(&mut g);
    assert!(!board_has(&g, 1, "Miguel Rivera"), "2 damage banishes a 2 ⛉ character");
    assert_eq!(g.test_damage_of(p), 1);
}

/// John Silver - Greedy Treasure Seeker: "For each location you have in play, this character
/// gains Resist +1 …" A keyword amount given as a quantity used to count as 1 (engine.py
/// `keywords` evaluates it with `self.quantity`), so with no location he still had Resist +1.
#[test]
fn john_silver_gains_resist_per_location() {
    let db = db();
    let silver = card(&db, "John Silver - Greedy Treasure Seeker");
    let ariel = card(&db, "Ariel - Ethereal Voice");
    let zootopia = card(&db, "Zootopia - Police Headquarters");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for locations in 0..2u8 {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        for _ in 0..locations {
            g.test_spawn(0, zootopia, false, false).unwrap();
        }
        let s = g.test_spawn(0, silver, false, false).unwrap();
        let a = g.test_spawn(1, ariel, true, false).unwrap();
        g.apply(Move::Challenge { attacker: s, defender: a });
        settle(&mut g);
        if locations == 0 {
            assert!(!board_has(&g, 0, "John Silver"), "no location, no Resist: Ariel's 3 ¤ banishes him");
        } else {
            assert_eq!(g.test_damage_of(s), 2, "one location: Resist +1");
        }
    }
}

/// Hercules - Mighty Leader: "This character can't be dealt damage unless he's being challenged."
/// The `damage_dealt` restriction wasn't read at all, so he took damage challenging. Python:
/// `_challenge_damage` zeroes damage to a restricted character, and `_continuous` skips a
/// `target_not_challenged` rule for the defender of the current challenge.
#[test]
fn hercules_is_dealt_damage_only_while_being_challenged() {
    let db = db();
    let hercules = card(&db, "Hercules - Mighty Leader");
    let horde = card(&db, "Cauldron Born - Mindless Horde");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, hercules, false, false).unwrap();
    let c = g.test_spawn(1, horde, true, false).unwrap();
    g.apply(Move::Challenge { attacker: h, defender: c });
    settle(&mut g);
    assert!(g.test_in_play(h) && g.test_damage_of(h) == 0, "challenging, he can't be dealt damage");
    assert_eq!(g.test_damage_of(c), 5);
    g.apply(Move::EndTurn);
    settle(&mut g);
    let c2 = g.test_spawn(1, horde, false, false).unwrap();
    g.apply(Move::Challenge { attacker: c2, defender: h });
    settle(&mut g);
    assert!(!board_has(&g, 0, "Hercules"), "being challenged, he is dealt 6 damage");
}

/// Hans - Brazen Manipulator: "King and Queen characters can't quest." A rule_modifier
/// restriction other than "ready_start" used to be ignored, and its scope "any" read as "self"
/// (static_rules.py `rule_restricted` and `_rule_applies`: any controller, the filter decides).
#[test]
fn hans_keeps_every_king_and_queen_from_questing() {
    let db = db();
    let hans = card(&db, "Hans - Brazen Manipulator");
    let scar = card(&db, "Scar - Finally King");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let king = g.test_spawn(0, scar, false, false).unwrap();
    let other = g.test_spawn(0, pedro, false, false).unwrap();
    assert!(g.legal().as_slice().contains(&Move::Quest(king)));
    g.test_spawn(1, hans, false, false).unwrap();
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Quest(king)), "an opponent's Hans stops a King");
    assert!(moves.contains(&Move::Quest(other)), "not a King or Queen");
}

// ---- Putting cards under characters and taking them out. ----

fn under_of(g: &Game, p: usize, prefix: &str) -> String {
    let b = names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(prefix)).expect("on the board");
    b.split('|').find(|f| f.starts_with("under")).unwrap().to_string()
}

/// Scrooge McDuck - Reformed Ebenezer: "you may put a card from the top of your deck facedown
/// under each of your other characters. If you do, those characters gain Ward until the start of
/// your next turn." Python `zone_put_under` mode `each_other` (zone_rules.py): the player orders
/// the other characters and each gets the next card. The one card used to go under Scrooge.
#[test]
fn scrooge_reformed_puts_a_card_under_each_other_character() {
    let db = db();
    let scrooge = card(&db, "Scrooge McDuck - Reformed Ebenezer");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scrooge], &[]], 0);
    g.test_ink(0, 6);
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    let before = g.deck_len(0);
    play(&mut g, scrooge);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "the ability is optional");
    g.apply(Move::Choose(1));
    let order: Vec<Move> = g.legal().as_slice().to_vec();
    assert_eq!(order, vec![Move::Choose(p as u16), Move::Choose(t as u16)], "the other characters, in any order");
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(p as u16)]);
    assert_eq!(under_of(&g, 0, "Pedro"), "under1");
    assert_eq!(under_of(&g, 0, "Thomas"), "under1");
    assert_eq!(under_of(&g, 0, "Scrooge"), "under0", "not under Scrooge himself");
    assert_eq!(g.deck_len(0), before - 2);
    assert!(g.test_ward(p) && g.test_ward(t), "both gain Ward");
    assert!(!g.test_ward(slot_of(&g, scrooge)));
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_ward(p), "Ward lasts through the opponent's turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_ward(p), "until the start of our next turn");
}

/// Lonely Grave: "⟳, Banish chosen character of yours — Put the top card of your deck facedown
/// under one of your characters or locations with Boost." Python `extra_cost_choices` /
/// `pay_extra_costs` (costs.py): a chosen card of yours matching the cost's filter is banished;
/// with none the ability can't be used. The item used to banish itself, even with no character.
#[test]
fn lonely_grave_banishes_a_chosen_character_of_yours() {
    let db = db();
    let grave = card(&db, "Lonely Grave");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let lg = g.test_spawn(0, grave, false, false).unwrap();
    let activate = |g: &Game| g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == lg));
    assert!(activate(&g).is_none(), "no character of yours to banish");
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    g.apply(activate(&g).expect("now it can be used"));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(p as u16), Move::Choose(t as u16)], "which character pays");
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(!board_has(&g, 0, "Thomas"), "the chosen character is banished");
    assert!(board_has(&g, 0, "Pedro"));
    assert!(board_has(&g, 0, "Lonely Grave|X"), "the item stays in play, exerted");
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Thomas O'Malley - Savvy Vagabond".to_string()]);
}

/// Mickey Mouse - Bob Cratchit: "When this character is banished in a challenge, you may put all
/// cards that were under him under another chosen character or location of yours facedown."
/// Python `zone_under_departed` (zone_rules.py): the cards under him when he left play
/// (`under_instances`) go from the discard under the chosen card. Nothing used to move.
#[test]
fn mickey_cratchit_passes_his_cards_under_another_character() {
    let db = db();
    let mickey = card(&db, "Mickey Mouse - Bob Cratchit");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    g.test_put_under(m, 2);
    let d = g.test_spawn(1, pedro, true, false).unwrap();
    g.apply(Move::Challenge { attacker: m, defender: d });
    drive(&mut g, &[Move::Choose(1), Move::Choose(t as u16)]);
    assert!(!board_has(&g, 0, "Mickey"), "banished in the challenge");
    assert_eq!(under_of(&g, 0, "Thomas"), "under2", "his two cards went under Thomas");
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Mickey Mouse - Bob Cratchit".to_string()]);
}

/// Retro Evolution Device: "⟳, 1 ⬡, Banish chosen character of yours — Play a character with cost
/// up to 2 more than the banished character for free." Python `pay_extra_costs` keeps the
/// banished card (`banished_cost_card`) and `playrule_instruction` caps the cost with it
/// (`cost_card_max_cost`). The item banished itself and any character could be played.
#[test]
fn retro_evolution_device_plays_up_to_two_more_than_the_banished_character() {
    let db = db();
    let device = card(&db, "Retro Evolution Device");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let scrooge = card(&db, "Scrooge McDuck - Reformed Ebenezer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scrooge, thomas], &[]], 0);
    g.test_ink(0, 1);
    let d = g.test_spawn(0, device, false, false).unwrap();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let act = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == d)).unwrap();
    g.apply(act);
    g.apply(Move::Choose(p as u16));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0)], "only the character costing up to 2 + 2");
    settle(&mut g);
    assert!(board_has(&g, 0, "Thomas"), "played for free");
    assert!(board_has(&g, 0, "Retro Evolution Device|X"), "the item stays in play");
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["Scrooge McDuck - Reformed Ebenezer".to_string()]);
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Pedro Madrigal - Family Patriarch".to_string()]);
}

/// Edna Mode - Fashion Designer: "return chosen item with cost 2 or less to its player's hand. If
/// you do, its player draws a card." Clarabelle - Out for a Stroll: "banish chosen item. If you do,
/// its player puts the top card of their deck into their inkwell facedown and exerted." Judy Hopps
/// - Optimistic Officer: "you may banish chosen item. Its player draws a card." `linked_player`
/// did nothing; Python (linked_rules.py) acts for `context['target_owner']`, the chosen item's
/// player, after the item has left play, and for nobody when no item was chosen.
#[test]
fn linked_player_acts_for_the_chosen_items_player() {
    let db = db();
    let edna = card(&db, "Edna Mode - Fashion Designer");
    let clarabelle = card(&db, "Clarabelle - Out for a Stroll");
    let judy = card(&db, "Judy Hopps - Optimistic Officer");
    let lantern = card(&db, "Lantern");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[edna, clarabelle], &[]], 0);
    g.test_ink(0, 10);
    let a = g.test_spawn(1, lantern, false, false).unwrap();
    let b = g.test_spawn(1, lantern, false, false).unwrap();
    play(&mut g, edna);
    drive(&mut g, &[Move::Choose(1), Move::Choose(a as u16)]);
    let p1 = player(&g, 1);
    assert_eq!(count_of(&p1["hand"], "Lantern"), 1, "the item went back to its player's hand");
    assert_eq!(names(&p1["hand"]).len(), 2, "and its player drew a card");
    assert_eq!(g.hand_len(0), 1, "Edna's player didn't draw");
    play(&mut g, clarabelle);
    drive(&mut g, &[Move::Choose(1), Move::Choose(b as u16)]);
    let p1 = player(&g, 1);
    assert_eq!(count_of(&p1["discard"], "Lantern"), 1, "the item was banished");
    assert_eq!((p1["ink"].as_u64(), p1["ready_ink"].as_u64()), (Some(1), Some(0)), "its player ramped, exerted");

    // Judy Hopps with the banish declined: nobody draws.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[judy], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(1, lantern, false, false).unwrap();
    play(&mut g, judy);
    drive(&mut g, &[Move::Decline]);
    assert_eq!((g.hand_len(0), g.hand_len(1)), (0, 0), "no item chosen, no draw");
}

/// Aladdin & Genie - Mischievous Pals: "you may put any number of cards from your hand on the
/// bottom of your deck in any order. If you do, draw that number of cards plus 1." Python
/// `zone_hand_bottom` (zone_rules.py) puts hand cards on the bottom one at a time and then draws
/// that many plus `draw_plus`. Putting none on the bottom isn't doing [A], so nothing is drawn
/// (6.1.1, 6.1.5.1 and its Example B; decision 10, RULES-DECISIONS section 14). Rust put Aladdin &
/// Genie itself on the bottom of the deck.
#[test]
fn aladdin_and_genie_put_cards_on_the_bottom_and_draw_one_more() {
    let db = db();
    let pals = card(&db, "Aladdin & Genie - Mischievous Pals");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let lantern = card(&db, "Lantern");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[pals, pedro, mickey, lantern], &[]], 0);
    g.test_ink(0, 5);
    play(&mut g, pals);
    drive(&mut g, &[Move::Choose(1), Move::Choose(0), Move::Choose(0), Move::Decline]);
    assert!(board_has(&g, 0, "Aladdin & Genie"), "the character stays in play");
    let p0 = player(&g, 0);
    let hand = names(&p0["hand"]);
    assert_eq!(hand.len(), 4, "two put on the bottom, three drawn: {hand:?}");
    assert_eq!(count_of(&p0["hand"], "Lantern"), 1);
    let deck = names(&p0["deck"]);
    assert_eq!(deck[deck.len() - 2..], ["Pedro Madrigal - Family Patriarch".to_string(), "Mickey Mouse - True Friend".to_string()]);

    let mut g = Game::from_setup(db.clone(), [&deck_of(lantern), &deck_of(lantern)], [&[pals, pedro], &[]], 0);
    g.test_ink(0, 5);
    play(&mut g, pals);
    drive(&mut g, &[Move::Choose(1), Move::Decline]);
    // Decision 10 (6.1.1, 6.1.5.1 Example B): 0 cards put on the bottom is not doing [A], so the
    // draw doesn't happen. This used to pin the rejected reading ("still draws one").
    assert_eq!(g.hand_len(0), 1, "none put on the bottom draws nothing");
}

/// Belle - Snowfield Strategist: "Whenever one of your characters is banished, you may put that
/// card from your discard into your inkwell facedown and exerted." Python `recover_event`
/// (resolution.py) moves the event's card (`event_instance`); Rust returned the first card of the
/// discard to the hand.
#[test]
fn belle_puts_the_banished_card_into_the_inkwell() {
    let db = db();
    let belle = card(&db, "Belle - Snowfield Strategist");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let lantern = card(&db, "Lantern");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.set_zone_cards(0, &deck, &[], Some(&[lantern]));
    g.test_spawn(0, belle, false, false).unwrap();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: p, defender: m });
    drive(&mut g, &[Move::Choose(1)]);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["inkwell"]), ["Pedro Madrigal - Family Patriarch".to_string()], "that card went into the inkwell");
    assert_eq!(p0["ready_ink"].as_u64(), Some(0), "exerted");
    assert_eq!(names(&p0["discard"]), ["Lantern".to_string()], "the other discard card stays");
    assert!(names(&p0["hand"]).is_empty());
    assert_eq!(names(&player(&g, 1)["discard"]), ["Mickey Mouse - True Friend".to_string()], "only your own characters");
}

/// Nibs - Lost Boy: "When this character is banished in a challenge, return this card to your
/// hand." Python `zone_source_return` (zone_rules.py) takes the card from the discard once it
/// has left play; Rust only returned it from play.
#[test]
fn nibs_returns_to_the_hand_when_banished_in_a_challenge() {
    let db = db();
    let nibs = card(&db, "Nibs - Lost Boy");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let n = g.test_spawn(0, nibs, false, false).unwrap();
    let m = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: n, defender: m });
    settle(&mut g);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["hand"]), ["Nibs - Lost Boy".to_string()]);
    assert!(names(&p0["discard"]).is_empty());
}

/// Chernabog - Unnatural Force: "you may shuffle chosen opposing character into their player's
/// deck. If you do, that player may play a character from their discard for free." Python's
/// `recipient: target_owner` (play_rules.py) is the player of the chosen character after it left
/// play; Rust looked for the character in play and so never offered the play.
#[test]
fn chernabog_lets_the_shuffled_characters_player_play_from_the_discard() {
    let db = db();
    let chernabog = card(&db, "Chernabog - Unnatural Force");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[chernabog], &[]], 0);
    g.set_zone_cards(1, &deck, &[], Some(&[pedro]));
    g.test_ink(0, 5);
    let m = g.test_spawn(1, mickey, false, false).unwrap();
    play(&mut g, chernabog);
    drive(&mut g, &[Move::Choose(1), Move::Choose(m as u16), Move::Choose(0)]);
    assert!(!board_has(&g, 1, "Mickey Mouse"), "shuffled away");
    assert!(board_has(&g, 1, "Pedro Madrigal"), "its player played a character from their discard");
    assert!(names(&player(&g, 1)["discard"]).is_empty());
}

/// Chief Tui - Weaving a Tale: "Once during your turn, whenever a card is put into your inkwell,
/// look at the top card of your deck." Python resets `resolved_counts` every turn
/// (`_finish_end`); a triggered ability's limit was never reset here, so it worked once a game.
#[test]
fn once_per_turn_triggers_come_back_next_turn() {
    let db = db();
    let tui = card(&db, "Chief Tui - Weaving a Tale");
    let filler = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler], &[]], 0);
    g.test_spawn(0, tui, false, false).unwrap();
    g.apply(Move::Ink(0));
    assert!(!g.is_settled(), "the first card into the inkwell triggers");
    settle(&mut g);
    for _ in 0..2 {
        g.apply(Move::EndTurn);
        settle(&mut g);
    }
    g.apply(Move::Ink(0));
    assert!(!g.is_settled(), "and again next turn");
}

/// John Silver - Alien Pirate: "chosen opposing character gains Reckless during their next turn."
/// The lockstep harness keeps one position per fingerprint; the timed Reckless wasn't part of it,
/// so choosing one character or another looked the same and only one choice survived.
#[test]
fn the_fingerprint_tells_timed_effects_apart() {
    let db = db();
    let silver = card(&db, "John Silver - Alien Pirate");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[silver], &[]], 0);
    g.test_ink(0, 6);
    let a = g.test_spawn(1, mickey, false, false).unwrap();
    let b = g.test_spawn(1, mickey, false, false).unwrap();
    play(&mut g, silver);
    let mut ga = g.clone();
    drive(&mut ga, &[Move::Choose(a as u16)]);
    let mut gb = g.clone();
    drive(&mut gb, &[Move::Choose(b as u16)]);
    assert_eq!(ga.summary(), gb.summary());
    assert_ne!(ga.fingerprint(), gb.fingerprint());
}

/// Kristoff's Lute: "⟳, 2 ⬡ — Reveal the top card of your deck. You may play it as if it were in
/// your hand. Otherwise, put it in your discard." `playrule_top` used to play the first card of
/// the hand for free (play_rules.py `start_play_rule`, `play_rule_choices`, `resume_play_rule`).
#[test]
fn kristoffs_lute_plays_the_top_card_of_the_deck() {
    let db = db();
    let lute = card(&db, "Kristoff's Lute");
    let koslov = card(&db, "Koslov - Imposing Enforcer");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck = vec![koslov];
    deck.extend(deck_of(filler));
    for play in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
        g.test_ink(0, 6);
        let l = g.test_spawn(0, lute, false, false).unwrap();
        let act = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == l)).unwrap();
        g.apply(act);
        let moves = g.legal().as_slice().to_vec();
        assert!(moves.contains(&Move::Decline) && moves.contains(&Move::Choose(0)), "{moves:?}");
        drive(&mut g, &[if play { Move::Choose(0) } else { Move::Decline }]);
        let p0 = player(&g, 0);
        assert_eq!(names(&p0["hand"]), vec!["Hen Wen's Visions".to_string()], "the hand card stays");
        assert_eq!(names(&p0["deck"])[0], "Hen Wen's Visions", "the top card left the deck");
        if play {
            assert!(board_has(&g, 0, "Koslov - Imposing Enforcer"));
            assert_eq!(p0["ready_ink"], 0, "2 for the Lute and 4 for Koslov");
        } else {
            assert_eq!(count_of(&p0["discard"], "Koslov - Imposing Enforcer"), 1, "declined: into the discard");
            assert_eq!(p0["ready_ink"], 4);
        }
    }
}

/// Fairy Godmother - Magical Benefactor: "… you may banish chosen opposing character. If you do,
/// their player may reveal the top card of their deck. If that card is a character or item card,
/// they may play it for free. Otherwise, they put it on the bottom of their deck." The banished
/// character's player reveals and plays (`recipient: target_owner`, `optional_reveal`,
/// `decline_destination: bottom`); Rust played a card from Fairy Godmother's player's hand.
#[test]
fn fairy_godmother_lets_the_banished_characters_player_play_their_top_card() {
    let db = db();
    let fairy = card(&db, "Fairy Godmother - Magical Benefactor");
    let negaduck = card(&db, "Negaduck - Evil Doppelganger");
    let koslov = card(&db, "Koslov - Imposing Enforcer");
    let filler = card(&db, "Hen Wen's Visions");
    let deck0 = deck_of(filler);
    let mut deck1 = vec![koslov];
    deck1.extend(deck_of(filler));
    for play in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[negaduck], &[]], 0);
        g.test_ink(0, 3);
        let f = g.test_spawn(0, fairy, false, false).unwrap();
        let t = g.test_spawn(1, negaduck, false, false).unwrap();
        g.apply(Move::Boost(f));
        let last = if play { Move::Choose(0) } else { Move::Decline };
        drive(&mut g, &[Move::Choose(1), Move::Choose(t as u16), Move::Choose(1), last]);
        let p1 = player(&g, 1);
        assert_eq!(count_of(&p1["discard"], "Negaduck - Evil Doppelganger"), 1, "banished");
        assert_eq!(g.hand_len(0), 1, "nothing is played from Fairy Godmother's side");
        if play {
            assert!(board_has(&g, 1, "Koslov - Imposing Enforcer"), "played for free by its player");
            assert_eq!(p1["ready_ink"], 0);
        } else {
            assert_eq!(names(&p1["deck"]).last().map(|s| s.as_str()), Some("Koslov - Imposing Enforcer"), "to the bottom");
        }
    }
}

/// Chernabog - Unnatural Force: "you may shuffle chosen opposing character into their player's deck.
/// If you do, that player may play a character from their discard for free." The player was read
/// from the chosen character's slot after it had left play, so nothing was played (Python keeps
/// `context['target_owner']` from when the character was chosen).
#[test]
fn chernabog_lets_the_shuffled_characters_player_play_from_their_discard() {
    let db = db();
    let chernabog = card(&db, "Chernabog - Unnatural Force");
    let negaduck = card(&db, "Negaduck - Evil Doppelganger");
    let koslov = card(&db, "Koslov - Imposing Enforcer");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[chernabog], &[]], 0);
    g.set_zone_cards(1, &deck, &[], Some(&[koslov]));
    g.test_ink(0, 5);
    let t = g.test_spawn(1, negaduck, false, false).unwrap();
    play(&mut g, chernabog);
    drive(&mut g, &[Move::Choose(1), Move::Choose(t as u16), Move::Choose(0)]);
    let p1 = player(&g, 1);
    assert!(!board_has(&g, 1, "Negaduck"), "shuffled into the deck");
    assert!(names(&p1["deck"]).contains(&"Negaduck - Evil Doppelganger".to_string()));
    assert!(board_has(&g, 1, "Koslov - Imposing Enforcer"), "its player played from their discard");
    assert!(names(&p1["discard"]).is_empty());
}

/// Retro Evolution Device: "⟳, 1 ⬡, Banish chosen character of yours — Play a character with cost
/// up to 2 more than the banished character for free." The item banished itself, was offered with
/// no character to banish, and played any character (costs.py `extra_cost_choices` /
/// `pay_extra_costs`, `banished_cost_card`; play_rules.py `cost_card_max_cost`).
#[test]
fn retro_evolution_device_banishes_a_character_of_yours() {
    let db = db();
    let device = card(&db, "Retro Evolution Device");
    let negaduck = card(&db, "Negaduck - Evil Doppelganger");
    let koslov = card(&db, "Koslov - Imposing Enforcer");
    let soldiers = card(&db, "Card Soldiers - Full Deck");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[soldiers, koslov], &[]], 0);
    g.test_ink(0, 1);
    let d = g.test_spawn(0, device, false, false).unwrap();
    let activate = |g: &Game| g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == d));
    assert!(activate(&g).is_none(), "no character of yours to banish");
    let n = g.test_spawn(0, negaduck, false, false).unwrap();
    g.apply(activate(&g).expect("a character to banish"));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(n as u16)], "the cost: one of your characters");
    g.apply(Move::Choose(n as u16));
    let moves = g.legal().as_slice().to_vec();
    assert_eq!(moves, vec![Move::Choose(0)], "only the character costing up to 2 + 2");
    drive(&mut g, &[Move::Choose(0)]);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Retro Evolution Device"), "the item stays");
    assert_eq!(count_of(&p0["discard"], "Negaduck - Evil Doppelganger"), 1, "banished as the cost");
    assert!(board_has(&g, 0, "Koslov - Imposing Enforcer"));
    assert_eq!(names(&p0["hand"]), vec!["Card Soldiers - Full Deck".to_string()]);
}

// ---- Sing Together and singing (engine.py `begin_singing` / `choose_singer` / `finish_singing`). ----

/// The Sing Together move for the song in hand (`How::Together`).
fn together(g: &Game, song: u16) -> Move {
    let me = g.to_move();
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Together } if g.hand_card(me, *hand) == song))
        .expect("Sing Together is offered")
}

/// Sing Together lets any group of ready singers whose total reaches the number sing, extra
/// singers included (Python `choose_singer` while `s.singing`). Rust offered single singers, else
/// pairs, else triples, so a pair that already reached the number could not take a third singer
/// along (Nobody Like U, corpus-1/c09519), and a character that may sing only with Sing Together
/// could not join (Meilin Lee - Lead Vocalist, restriction `sing_alone`).
#[test]
fn sing_together_takes_any_group_that_reaches_the_number() {
    let db = db();
    let song = card(&db, "Nobody Like U");
    assert_eq!(db.cards[song as usize].kw.sing_together, 5);
    let peg = card(&db, "Peg - Late-Night Vocalist");
    let hermes = card(&db, "Hermes - Harried Messenger");
    let meilin = card(&db, "Meilin Lee - Lead Vocalist");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let a = g.test_spawn(0, peg, false, false).unwrap();
    let b = g.test_spawn(0, hermes, false, false).unwrap();
    let c = g.test_spawn(0, meilin, false, false).unwrap();
    // Meilin (Singer 3) can't sing the 5-cost song, and never alone.
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Sing { a, .. }, .. } if *a == c)));
    g.apply(together(&g, song));
    assert!(!g.is_settled(), "the singers are chosen next");
    // Peg 4, Hermes 3, Meilin 3: no one alone; every pair (7, 7, 6); all three (10). The singers
    // are chosen one at a time in the order they entered play (`Choose(slot)`, Python
    // `choose_singer`), and `Decline` finishes once they reach 5 (`finish_singing`; rules 8.12.1,
    // 8.12.2; D06): Meilin can't start a group (3, and no one after her), and the pair of Peg and
    // Hermes, which already reaches 5, may finish or take Meilin along.
    let (ca, cb, cc) = (Move::Choose(a as u16), Move::Choose(b as u16), Move::Choose(c as u16));
    assert_eq!(g.legal().as_slice(), &[ca, cb]);
    g.apply(ca);
    assert_eq!(g.legal().as_slice(), &[cb, cc], "Peg's 4 doesn't reach 5: no finish yet");
    g.apply(cb);
    assert_eq!(g.legal().as_slice(), &[Move::Decline, cc], "the pair reaches 5 and may take Meilin along");
    g.apply(cc);
    assert_eq!(g.legal().as_slice(), &[Move::Decline], "all three: finish");
    g.apply(Move::Decline);
    settle(&mut g);
    for s in [a, b, c] {
        assert!(g.test_exerted(s), "every chosen singer exerts");
    }
    assert_eq!(count_of(&player(&g, 0)["discard"], "Nobody Like U"), 1);
}

/// I2I: "If 2 or more characters sang this song, ready them. They can't quest for the rest of
/// this turn." Rust treated `linked_singers_ready` as readying one target and never readied the
/// singers (linked_rules.py reads the action's `song_singers`; corpus-1/c04407).
#[test]
fn i2i_readies_the_characters_that_sang_it() {
    let db = db();
    let song = card(&db, "I2I");
    let peg = card(&db, "Peg - Late-Night Vocalist");
    let queen = card(&db, "Queen of Hearts - Impatient Traveler");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let a = g.test_spawn(0, peg, false, false).unwrap();
    let b = g.test_spawn(0, queen, false, false).unwrap();
    let c = g.test_spawn(0, olaf, false, false).unwrap();
    g.apply(together(&g, song));
    // Peg 4 + Queen 4 + Olaf 1 = 9: the only group, its singers chosen one at a time, then the
    // finish (`Choose(slot)`, `Decline`; rules 8.12.1, 8.12.2).
    drive(&mut g, &[Move::Choose(a as u16), Move::Choose(b as u16), Move::Choose(c as u16), Move::Decline]);
    for s in [a, b, c] {
        assert!(!g.test_exerted(s), "the singers ready");
        assert!(!g.legal().as_slice().contains(&Move::Quest(s)), "and can't quest this turn");
    }
    assert_eq!(player(&g, 0)["lore"], 2);
}

/// Un Poco Loco: "Choose 2 characters of yours. If one of them is cost 3 or less, return both to
/// your hand." Rust's `zone_conditional_return` returned nothing (zone_rules.py chooses the
/// characters, then returns them together; corpus-1/c08789).
#[test]
fn un_poco_loco_returns_both_chosen_characters() {
    let db = db();
    let song = card(&db, "Un Poco Loco");
    let merlin = card(&db, "Merlin - Profoundly Curious");
    let frozone = card(&db, "Frozone - Super Slick");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let f = g.test_spawn(0, frozone, true, false).unwrap();
    let m = g.test_spawn(0, merlin, false, false).unwrap();
    let sing = Move::Play { hand: 0, how: How::Sing { a: m, b: 255, c: 255 } };
    assert!(g.legal().as_slice().contains(&sing), "Merlin (cost 4) sings it alone");
    g.apply(sing);
    drive(&mut g, &[Move::Choose(f as u16), Move::Choose(m as u16)]);
    let hand = names(&player(&g, 0)["hand"]);
    assert!(hand.contains(&"Frozone - Super Slick".to_string()) && hand.contains(&"Merlin - Profoundly Curious".to_string()), "{hand:?}");
    assert!(!board_has(&g, 0, "Frozone") && !board_has(&g, 0, "Merlin"));
}

/// The Mob Song: "Deal 3 damage to up to 3 chosen characters and/or locations." Rust dealt 3 to
/// every character (damage_rules.py `damage_choose_group` chooses up to 3, possibly none;
/// corpus-1/c00926).
#[test]
fn the_mob_song_damages_only_the_chosen_ones() {
    let db = db();
    let song = card(&db, "The Mob Song");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for pick in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
        g.test_ink(0, 10);
        let x = g.test_spawn(1, pedro, false, false).unwrap();
        let y = g.test_spawn(1, hades, false, false).unwrap();
        let z = g.test_spawn(0, hades, false, false).unwrap();
        play(&mut g, song);
        assert!(g.legal().as_slice().contains(&Move::Decline), "up to 3: none is allowed");
        if pick {
            drive(&mut g, &[Move::Choose(y as u16), Move::Decline]);
        } else {
            drive(&mut g, &[Move::Decline]);
        }
        assert_eq!(g.test_damage_of(y), if pick { 3 } else { 0 });
        for s in [x, z] {
            assert_eq!(g.test_damage_of(s), 0, "unchosen characters take nothing");
        }
    }
}

/// With a Few Good Friends: "Chosen player draws a card for each different ink type of characters
/// you have in play." Counts with `distinct` counted cards instead of colors (expressions.py
/// `count`; corpus-1/c07535).
#[test]
fn with_a_few_good_friends_counts_ink_types() {
    let db = db();
    let song = card(&db, "With a Few Good Friends");
    let peg = card(&db, "Peg - Late-Night Vocalist");
    let hermes = card(&db, "Hermes - Harried Messenger");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 6);
    for c in [peg, hermes, olaf] {
        g.test_spawn(0, c, false, false).unwrap();
    }
    play(&mut g, song);
    settle(&mut g);
    let drawn = names(&player(&g, 0)["hand"]).len() + names(&player(&g, 1)["hand"]).len();
    assert_eq!(drawn, 2, "Ruby and Amethyst: two cards, not one per character");
}

/// Though I Have to Say Goodbye: "Chosen character gets +1 ¤ this turn for each song card in your
/// discard." The song itself was already in the discard while it resolved, because the action
/// card left limbo before its program (waiting in the bag) ran. engine.py discards an action
/// once its effect has resolved (`resolving_card`; corpus-1/c03305).
#[test]
fn a_song_is_not_in_the_discard_while_it_resolves() {
    let db = db();
    let song = card(&db, "Though I Have to Say Goodbye");
    let cookie = card(&db, "Jebidiah Farnsworth - Cookie");
    let deck = deck_of(card(&db, "Hades - King of Olympus"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let j = g.test_spawn(0, cookie, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Sing { a: j, b: 255, c: 255 } });
    drive(&mut g, &[Move::Choose(j as u16)]);
    assert_eq!(g.test_strength(j), 3, "no song card was in the discard");
    assert_eq!(count_of(&player(&g, 0)["discard"], "Though I Have to Say Goodbye"), 1, "it is there afterwards");
}

// ---- Shift variants: `shift_mode` statics (shift_rules.py `variant_shift_actions`). ----

/// The nine cards with a `shift_mode` static have no numeric Shift keyword in our catalog: their
/// Shift is the static's, Python's own move kind `shift_variant` (the lockstep labels it from
/// `Keywords::shift_variant`). A printed numeric Shift stays an ordinary `shift`.
#[test]
fn shift_mode_statics_are_variant_shifts() {
    let db = db();
    for (name, kind, cost, drops) in [
        ("Baymax - Amped Up", ShiftKind::Name, 0, 2),
        ("Meilin Lee - Popular Red Panda", ShiftKind::Temporary, 3, 0),
        ("Sun Yee - Red Panda Spirit", ShiftKind::TemporaryClass, 2, 0),
        ("Posey - Vampire Potato", ShiftKind::Potato, 5, 0),
        ("Sulley & Boo - Scare Buddies", ShiftKind::Combo, 4, 0),
        ("Mickey Mouse & Minnie Mouse - Adventuring Duo", ShiftKind::Duo, 0, 0),
    ] {
        let kw = db.cards[card(&db, name) as usize].kw;
        assert!(kw.shift_variant, "{name}");
        assert_eq!((kw.shift, kw.shift_cost, kw.shift_drops), (kind, cost, drops), "{name}");
    }
    let plain = db.cards[card(&db, "Héctor Rivera - Worldwide Sensation") as usize].kw;
    assert!(!plain.shift_variant && plain.shift == ShiftKind::Name && plain.shift_cost == 4);
}

/// Baymax - Amped Up: "Shift: Remove 2 ink drops" is a `shift_mode` static, variant "drop", cost
/// 0, `required_drops` 2 (shift_rules.py `compile_shift_variant`). The card list reads it as
/// Shift 0, so it was offered with no drops and removed none.
#[test]
fn baymax_amped_up_shifts_by_removing_two_ink_drops() {
    let db = db();
    let amped = card(&db, "Baymax - Amped Up");
    let base = card(&db, "Baymax - Qualified Physician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let shifts = |g: &Game| -> Vec<Move> {
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. })).collect()
    };
    for drops in [0u8, 1] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[amped], &[]], 0);
        g.test_ink(0, 7);
        g.test_drops(0, drops);
        g.test_spawn(0, base, false, false).unwrap();
        assert!(shifts(&g).is_empty(), "{drops} drops are not enough");
    }
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[amped], &[]], 0);
    g.test_ink(0, 3);
    g.test_drops(0, 3);
    let s = g.test_spawn(0, base, false, false).unwrap();
    let m = shifts(&g);
    assert_eq!(m, vec![Move::Play { hand: 0, how: How::Shift { onto: s, exerted: false } }]);
    g.apply(m[0]);
    settle(&mut g);
    assert_eq!(player(&g, 0)["drops"], 1, "two drops removed");
    assert_eq!(player(&g, 0)["ready_ink"], 3, "no ink paid");
    assert!(board_has(&g, 0, "Baymax - Amped Up|R|dry|dmg0|at:-|under1"), "{:?}", player(&g, 0)["board"]);
}

// ---- zone_transform (zone_rules.py `start_zone`): every form of the instruction, "that card"
// of an event, and the fingerprint of timed effects. ----

/// Aurora - Delightful Musician: "return a song card you played this turn with cost 3 or less
/// from your discard to your hand." `played_this_turn` forms used the old slot code, which
/// returned Aurora herself to the hand (Python `_zone_pool` keeps this turn's played cards).
#[test]
fn aurora_returns_the_song_played_this_turn() {
    let db = db();
    let aurora = card(&db, "Aurora - Delightful Musician");
    let song = card(&db, "If I Didn't Have You");
    let older = card(&db, "Be Our Guest");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, aurora], &[]], 0);
    g.test_ink(0, 10);
    g.test_discard(0, older);
    play(&mut g, song);
    settle(&mut g);
    play(&mut g, aurora);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Aurora - Delightful Musician"), "Aurora stays in play");
    assert_eq!(count_of(&p0["hand"], "If I Didn't Have You"), 1, "the song played this turn returns");
    assert_eq!(count_of(&p0["discard"], "Be Our Guest"), 1, "a song not played this turn stays");
}

/// Chip - Retrieval Expert: "you may return a character card with 4 willpower or more from your
/// discard to your hand." `minimum_stat` forms returned Chip himself.
#[test]
fn chip_returns_a_character_with_four_willpower() {
    let db = db();
    let chip = card(&db, "Chip - Retrieval Expert");
    let weak = card(&db, "Abuelita - Loving Grandmother");
    let strong = card(&db, "Bagheera - Cautious Explorer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[chip], &[]], 0);
    g.test_ink(0, 10);
    g.test_discard(0, weak);
    g.test_discard(0, strong);
    play(&mut g, chip);
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "Chip - Retrieval Expert"), "Chip stays in play");
    assert_eq!(names(&p0["hand"]), vec!["Bagheera - Cautious Explorer".to_string()], "the 4-willpower card, not the 3");
    assert_eq!(names(&p0["discard"]), vec!["Abuelita - Loving Grandmother".to_string()]);
}

/// Pluto - Clever Cluefinder: "If you have a Detective character in play, return an item card
/// from your discard to your hand. Otherwise, put it on the top of your deck." `destination_if`
/// forms returned Pluto to the hand.
#[test]
fn pluto_sends_the_item_by_whether_a_detective_is_in_play() {
    let db = db();
    let pluto = card(&db, "Pluto - Clever Cluefinder");
    let lantern = card(&db, "Lantern");
    let detective = card(&db, "Darkwing Duck - Crime Fighter");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for with_detective in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let p = g.test_spawn(0, pluto, false, false).unwrap();
        if with_detective {
            g.test_spawn(0, detective, false, false).unwrap();
        }
        g.test_discard(0, lantern);
        let activate = g
            .legal()
            .as_slice()
            .iter()
            .copied()
            .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == p))
            .expect("ON THE TRAIL can be used");
        g.apply(activate);
        settle(&mut g);
        let p0 = player(&g, 0);
        assert!(board_has(&g, 0, "Pluto - Clever Cluefinder"), "Pluto stays in play");
        assert_eq!(count_of(&p0["discard"], "Lantern"), 0);
        if with_detective {
            assert_eq!(count_of(&p0["hand"], "Lantern"), 1, "with a Detective: to the hand");
        } else {
            assert_eq!(names(&p0["deck"])[0], "Lantern", "without: on top of the deck");
        }
    }
}

/// Taran - Magically Armed: "put up to 2 cards from chosen player's discard on the bottom of their
/// deck in any order." `side: any` read the controller's own discard; Python first asks whose
/// (`zone_player`).
#[test]
fn taran_takes_from_the_chosen_players_discard() {
    let db = db();
    let taran = card(&db, "Taran - Magically Armed");
    let a = card(&db, "Abuelita - Loving Grandmother");
    let b = card(&db, "Bagheera - Cautious Explorer");
    let own = card(&db, "Nakoma - Waiting Out the Storm");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[taran], &[]], 0);
    g.test_ink(0, 10);
    g.test_discard(0, own);
    g.test_discard(1, a);
    g.test_discard(1, b);
    play(&mut g, taran);
    // The opponent's discard, then both of its cards in that order.
    drive(&mut g, &[Move::Choose(1), Move::Choose(0), Move::Choose(1)]);
    let p1 = player(&g, 1);
    assert!(names(&p1["discard"]).is_empty());
    let deck1 = names(&p1["deck"]);
    assert_eq!(&deck1[deck1.len() - 2..], &["Abuelita - Loving Grandmother".to_string(), "Bagheera - Cautious Explorer".to_string()]);
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Nakoma - Waiting Out the Storm".to_string()], "not our discard");
}

/// Kida - Crystal Scion: "each player may put up to 5 cards from their discard into their inkwell
/// facedown and exerted." `chooser_side` forms put Kida herself into the inkwell; Python has each
/// player choose from their own discard. Cards bound for the inkwell are offered as sets (rising
/// positions) with "finish" first, so a search needn't try every order.
#[test]
fn kida_lets_each_player_ink_from_their_own_discard() {
    let db = db();
    let kida = card(&db, "Kida - Crystal Scion");
    let a = card(&db, "Abuelita - Loving Grandmother");
    let b = card(&db, "Bagheera - Cautious Explorer");
    let c = card(&db, "Nakoma - Waiting Out the Storm");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[kida], &[]], 0);
    g.test_ink(0, 10);
    g.test_discard(0, a);
    g.test_discard(0, b);
    for x in [a, b, c] {
        g.test_discard(1, x);
    }
    play(&mut g, kida);
    assert_eq!(g.to_move(), 0);
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(0), Move::Choose(1)]);
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice(), &[Move::Decline], "position 0 comes before the card taken");
    g.apply(Move::Decline);
    assert_eq!(g.to_move(), 1, "the other player chooses from their own discard");
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(0), Move::Choose(1), Move::Choose(2)]);
    drive(&mut g, &[Move::Choose(0), Move::Choose(2), Move::Decline]);
    assert!(board_has(&g, 0, "Kida - Crystal Scion"), "Kida stays in play");
    let (p0, p1) = (player(&g, 0), player(&g, 1));
    assert_eq!(names(&p0["discard"]), vec!["Abuelita - Loving Grandmother".to_string()]);
    assert_eq!(count_of(&p0["inkwell"], "Bagheera - Cautious Explorer"), 1);
    assert_eq!(names(&p1["discard"]), vec!["Bagheera - Cautious Explorer".to_string()]);
    assert_eq!(count_of(&p1["inkwell"], "Abuelita - Loving Grandmother"), 1);
    assert_eq!(count_of(&p1["inkwell"], "Nakoma - Waiting Out the Storm"), 1);
    assert_eq!(p1["ready_ink"], 0, "facedown and exerted");
}

/// Belle - Snowfield Strategist: "Whenever one of your characters is banished, you may put that
/// card from your discard into your inkwell facedown and exerted." `recover_event` returned the
/// first card of the discard to the hand; Python takes the event's card (`event_instance`).
#[test]
fn belle_inks_the_banished_character() {
    let db = db();
    let belle = card(&db, "Belle - Snowfield Strategist");
    let attacker = card(&db, "Abuelita - Loving Grandmother");
    let defender = card(&db, "Bagheera - Cautious Explorer");
    let old = card(&db, "Nakoma - Waiting Out the Storm");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, belle, false, false).unwrap();
    let at = g.test_spawn(0, attacker, false, false).unwrap();
    let df = g.test_spawn(1, defender, true, false).unwrap();
    g.test_discard(0, old);
    g.apply(Move::Challenge { attacker: at, defender: df });
    settle(&mut g);
    let p0 = player(&g, 0);
    assert!(!board_has(&g, 0, "Abuelita"), "the attacker was banished");
    assert_eq!(count_of(&p0["inkwell"], "Abuelita - Loving Grandmother"), 1, "that card went to the inkwell");
    assert_eq!(p0["ready_ink"], 0, "exerted");
    assert_eq!(names(&p0["discard"]), vec!["Nakoma - Waiting Out the Storm".to_string()], "another card stays");
    assert!(names(&p0["hand"]).is_empty());
}

/// Cobra Bubbles - Dedicated Official: "chosen opposing character can't challenge and must quest
/// during their next turn". The grant is a timed effect, missing from `fingerprint`, so the
/// lockstep search merged the positions with either character chosen and kept the wrong one.
#[test]
fn the_fingerprint_tells_apart_timed_effects() {
    let db = db();
    let cobra = card(&db, "Cobra Bubbles - Dedicated Official");
    let nakoma = card(&db, "Nakoma - Waiting Out the Storm");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let c = g.test_spawn(0, cobra, false, false).unwrap();
    let a = g.test_spawn(1, nakoma, false, false).unwrap();
    let b = g.test_spawn(1, nakoma, false, false).unwrap();
    g.apply(Move::Quest(c));
    let (mut ga, mut gb) = (g.clone(), g);
    drive(&mut ga, &[Move::Choose(a as u16)]);
    drive(&mut gb, &[Move::Choose(b as u16)]);
    assert_eq!(ga.summary(), gb.summary());
    assert_ne!(ga.fingerprint(), gb.fingerprint());
}

// ---- Cards put into the inkwell. ----

fn ink_of(g: &Game, p: usize) -> (u64, u64) {
    let v = player(g, p);
    (v["ink"].as_u64().unwrap(), v["ready_ink"].as_u64().unwrap())
}

/// Clarabelle - Out for a Stroll: "you may banish chosen item. If you do, its player puts the top
/// card of their deck into their inkwell facedown and exerted." Sudden Scare: "That player puts
/// the top card of their deck into their inkwell facedown." `linked_player` did nothing: it is
/// the chosen target's player (linked_rules.py, `context['target_owner']`) even after the target
/// left play.
#[test]
fn linked_player_ramps_the_chosen_targets_player() {
    let db = db();
    let clarabelle = card(&db, "Clarabelle - Out for a Stroll");
    let scare = card(&db, "Sudden Scare");
    let lantern = card(&db, "Lantern");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let top = card(&db, "Hades - King of Olympus");
    let filler = card(&db, "Hen Wen's Visions");
    let mut d1 = vec![top];
    d1.extend(deck_of(filler));
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &d1], [&[clarabelle], &[]], 0);
    g.test_ink(0, 6);
    g.test_ink(1, 2);
    g.test_spawn(1, lantern, false, false).unwrap();
    play(&mut g, clarabelle);
    settle(&mut g);
    assert!(!board_has(&g, 1, "Lantern"), "the item was banished");
    assert_eq!(count_of(&player(&g, 1)["inkwell"], "Hades - King of Olympus"), 1, "its player's top card");
    assert_eq!(ink_of(&g, 1), (3, 2), "facedown and exerted");
    assert_eq!(ink_of(&g, 0).0, 6, "not the controller's inkwell");

    let mut g = Game::from_setup(db.clone(), [&deck, &d1], [&[scare], &[]], 0);
    g.test_ink(0, 4);
    let t = g.test_spawn(1, pedro, false, false).unwrap();
    play(&mut g, scare);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert_eq!(count_of(&player(&g, 1)["inkwell"], "Hades - King of Olympus"), 1);
    assert_eq!(ink_of(&g, 1), (2, 2), "the character and the top card, both ready");
}

/// Kida - Crystal Scion: "each player may put up to 5 cards from their discard into their inkwell
/// facedown and exerted." Its `zone_transform` with `chooser_side` fell back to the old code,
/// which put Kida herself into the inkwell. zone_rules.py `_zone_seat`: each player picks from
/// their own discard, the active player first.
#[test]
fn kida_lets_each_player_ink_from_their_own_discard_inkwell() {
    let db = db();
    let kida = card(&db, "Kida - Crystal Scion");
    let filler = card(&db, "Hen Wen's Visions");
    let wipe = card(&db, "Wipe Out!");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[kida], &[]], 0);
    g.test_ink(0, 8);
    for _ in 0..3 {
        g.test_discard(0, filler);
        g.test_discard(1, wipe);
    }
    play(&mut g, kida);
    assert_eq!(g.to_move(), 0, "the active player chooses first");
    g.apply(Move::Choose(0));
    g.apply(Move::Decline);
    assert_eq!(g.to_move(), 1, "then the other player, for their own discard");
    g.apply(Move::Choose(0));
    g.apply(Move::Choose(2));
    g.apply(Move::Decline);
    settle(&mut g);
    assert!(board_has(&g, 0, "Kida - Crystal Scion"), "Kida stays in play");
    assert_eq!(count_of(&player(&g, 0)["inkwell"], "Hen Wen's Visions"), 1);
    assert_eq!(count_of(&player(&g, 1)["inkwell"], "Wipe Out!"), 2);
    assert_eq!(ink_of(&g, 1), (2, 0), "facedown and exerted");
    assert_eq!(count_of(&player(&g, 1)["discard"], "Wipe Out!"), 1);
}

/// "Up to" picks for the inkwell, hand or discard offer each set of cards once (in zone order,
/// stopping first), so the lockstep search can reach the choice Python made: Kida's two "up to 5"
/// picks listed every order of every set and ran out the search budget.
#[test]
fn up_to_picks_offer_each_set_once() {
    let db = db();
    let kida = card(&db, "Kida - Crystal Scion");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[kida], &[]], 0);
    g.test_ink(0, 8);
    for _ in 0..4 {
        g.test_discard(0, filler);
    }
    play(&mut g, kida);
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(0), Move::Choose(1), Move::Choose(2), Move::Choose(3)]);
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(2), Move::Choose(3)], "only later cards");
}

/// Spooky Sight: "Put all characters with cost 3 or less into their players' inkwells facedown
/// and exerted." `zone_mass_move` asked for one character to put there (zone_rules.py moves every
/// match, unchosen, batch_rules.py `remove_batch`).
#[test]
fn spooky_sight_inks_every_cheap_character() {
    let db = db();
    let sight = card(&db, "Spooky Sight");
    let flynn = card(&db, "Flynn Rider - Spectral Scoundrel");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let big = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sight], &[]], 0);
    g.test_ink(0, 6);
    g.test_spawn(0, flynn, false, false).unwrap();
    g.test_spawn(1, flynn, false, false).unwrap();
    g.test_spawn(1, pedro, false, false).unwrap();
    g.test_spawn(1, big, false, false).unwrap();
    assert!(db.cards[pedro as usize].cost <= 3 && db.cards[big as usize].cost > 3);
    play(&mut g, sight);
    assert!(g.is_settled(), "nothing to choose");
    assert!(!board_has(&g, 0, "Flynn Rider") && !board_has(&g, 1, "Flynn Rider") && !board_has(&g, 1, "Pedro"));
    assert!(board_has(&g, 1, "Hades - King of Olympus"));
    assert_eq!(ink_of(&g, 0), (7, 0), "Flynn, exerted");
    assert_eq!(ink_of(&g, 1), (2, 0));
}

/// A character put into the inkwell takes the cards under it along, Boost cards too (glossary "in
/// a stack"; batch_rules.py `remove_batch` moves all of `b.under`). Boost cards went to the
/// discard.
#[test]
fn boost_cards_follow_their_character_into_the_inkwell() {
    let db = db();
    let go = card(&db, "Let It Go");
    let flynn = card(&db, "Flynn Rider - Spectral Scoundrel");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[go], &[]], 0);
    g.test_ink(0, 5);
    let f = g.test_spawn(1, flynn, false, false).unwrap();
    g.test_put_under(f, 2);
    play(&mut g, go);
    drive(&mut g, &[Move::Choose(f as u16)]);
    assert_eq!(ink_of(&g, 1), (3, 0), "Flynn and both Boost cards, exerted");
    assert_eq!(g.test_discard_len(1), 0);
}

/// Power Surge: "Each player puts the top 2 cards of their deck into their inkwell facedown and
/// exerted." Only one card each went (ink_rules.py `ink_ramp_players` takes `count`).
#[test]
fn power_surge_ramps_two_cards_each() {
    let db = db();
    let surge = card(&db, "Power Surge");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[surge], &[]], 0);
    g.test_ink(0, 4);
    play(&mut g, surge);
    settle(&mut g);
    assert_eq!(ink_of(&g, 0), (6, 0));
    assert_eq!(ink_of(&g, 1), (2, 0));
}

/// Daisy Duck - Paranormal Investigator: "While this character is exerted, cards enter opponents'
/// inkwells exerted." The `ink_entry` rule was never applied (ink_rules.py `_put_inkwell` asks
/// `ink_enters_exerted` for every card that would enter ready, inking included).
#[test]
fn daisy_duck_makes_opposing_ink_enter_exerted() {
    let db = db();
    let daisy = card(&db, "Daisy Duck - Paranormal Investigator");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[filler]], 1);
    g.test_main(1);
    g.test_spawn(0, daisy, true, false).unwrap();
    g.apply(Move::Ink(0));
    assert_eq!(ink_of(&g, 1), (1, 0), "Daisy is exerted: the card enters exerted");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[filler]], 1);
    g.test_main(1);
    g.test_spawn(0, daisy, false, false).unwrap();
    g.apply(Move::Ink(0));
    assert_eq!(ink_of(&g, 1), (1, 1), "a ready Daisy changes nothing");
}

/// Gadget Hackwrench - Finder of Lost Parts: "When this character leaves play, you may return an
/// item card from your discard to your hand." Put into the inkwell (Let It Go), he left play
/// without triggering it (batch_rules.py `remove_batch` queues "leaves" for any destination).
#[test]
fn a_character_put_into_the_inkwell_leaves_play() {
    let db = db();
    let gadget = card(&db, "Gadget Hackwrench - Finder of Lost Parts");
    let go = card(&db, "Let It Go");
    let lantern = card(&db, "Lantern");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[go], &[]], 0);
    g.test_ink(0, 5);
    g.test_discard(0, lantern);
    let t = g.test_spawn(0, gadget, false, false).unwrap();
    play(&mut g, go);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert_eq!(count_of(&player(&g, 0)["inkwell"], "Gadget Hackwrench - Finder of Lost Parts"), 1);
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["Lantern"], "USEFUL BITS returned the item");
}

/// Chief Tui - Weaving a Tale: "Once during your turn, whenever a card is put into your inkwell,
/// look at the top card of your deck. You may put it on either the top or the bottom of your
/// deck." The count of a limited triggered ability never reset, so it fired once per game
/// (engine.py `_finish_end` clears `resolved_counts` every turn).
#[test]
fn once_per_turn_triggers_count_again_next_turn() {
    let db = db();
    let tui = card(&db, "Chief Tui - Weaving a Tale");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler], &[]], 0);
    g.test_spawn(0, tui, false, false).unwrap();
    g.apply(Move::Ink(0));
    assert!(!g.is_settled(), "AND THEN... asks top or bottom");
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    let ink = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Ink(_))).expect("can ink");
    g.apply(ink);
    assert!(!g.is_settled(), "and again on the next turn");
}

// ---- Damage family: moving damage, damage events, mill counts, Ward, the lore win. ----

/// Morgana Macawber - Reformed Spellcaster: "you may choose an opposing character and move 1
/// damage from each other character to them." The chosen character receives the damage
/// (damage_rules.py `damage_move_each`); 1 damage used to be removed from it instead.
#[test]
fn morgana_moves_one_damage_from_each_other_character() {
    let db = db();
    let morgana = card(&db, "Morgana Macawber - Reformed Spellcaster");
    let mickey = card(&db, "Mickey Mouse - Tiny Tim's Father");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[morgana], &[]], 0);
    g.test_ink(0, 6);
    let ours = g.test_spawn(0, mickey, false, false).unwrap();
    let chosen = g.test_spawn(1, mickey, false, false).unwrap();
    let other = g.test_spawn(1, mickey, false, false).unwrap();
    g.test_damage(ours, 3);
    g.test_damage(chosen, 1);
    g.test_damage(other, 2);
    play(&mut g, morgana);
    drive(&mut g, &[Move::Choose(1), Move::Choose(chosen as u16)]);
    assert_eq!(g.test_damage_of(chosen), 3, "1 of its own and 1 from each of the two others");
    assert_eq!(g.test_damage_of(ours), 2);
    assert_eq!(g.test_damage_of(other), 1);
}

/// Can't Hold It Back Anymore: "Exert chosen opposing character. Move all damage counters from
/// all other characters to that character." (zone_rules.py `zone_move_all_damage` with
/// `destination: last_target`, `origin: all_other`). No damage used to move.
#[test]
fn cant_hold_it_back_moves_all_damage_to_the_chosen_character() {
    let db = db();
    let song = card(&db, "Can't Hold It Back Anymore");
    let mickey = card(&db, "Mickey Mouse - Tiny Tim's Father");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 4);
    let ours = g.test_spawn(0, mickey, false, false).unwrap();
    let chosen = g.test_spawn(1, mickey, false, false).unwrap();
    let other = g.test_spawn(1, mickey, false, false).unwrap();
    g.test_damage(ours, 2);
    g.test_damage(other, 3);
    play(&mut g, song);
    drive(&mut g, &[Move::Choose(chosen as u16)]);
    assert!(g.test_exerted(chosen), "the chosen character is exerted");
    assert_eq!(g.test_damage_of(chosen), 5, "all damage from both other characters");
    assert_eq!(g.test_damage_of(ours), 0);
    assert_eq!(g.test_damage_of(other), 0);
}

/// Quackerjack - Loony Toymaker: "put the top 4 cards of your deck into your discard. You may
/// deal 1 damage to chosen character for each item card put into your discard this way."
/// (zone_rules.py `zone_mill` sets `milled_item_count`). It used to deal no damage.
#[test]
fn quackerjack_deals_one_damage_per_milled_item() {
    let db = db();
    let quackerjack = card(&db, "Quackerjack - Loony Toymaker");
    let mickey = card(&db, "Mickey Mouse - Tiny Tim's Father");
    let item = card(&db, "Rose Lantern");
    let filler = card(&db, "Hen Wen's Visions");
    // Items and other cards alternate: any 4 cards in a row hold exactly 2 items.
    let deck: Vec<u16> = (0..40).map(|i| if i % 2 == 0 { item } else { filler }).collect();
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[quackerjack], &[]], 0);
    g.test_ink(0, 5);
    let target = g.test_spawn(1, mickey, false, false).unwrap();
    play(&mut g, quackerjack);
    drive(&mut g, &[Move::Choose(1), Move::Choose(target as u16)]);
    assert_eq!(g.test_discard_len(0), 4, "four cards milled");
    assert_eq!(g.test_damage_of(target), 2, "1 damage for each of the 2 items");
}

/// Marie - Caught in the Act: "Whenever this character quests, if an opposing character took
/// damage this turn, get 1 ink drop." Challenge damage counts: Python's "damage" event, whose
/// player is the damaged card's owner. Only damage from abilities used to be recorded, as the
/// player who dealt it.
#[test]
fn marie_sees_challenge_damage_to_an_opposing_character() {
    let db = db();
    let marie = card(&db, "Marie - Caught in the Act");
    let mickey = card(&db, "Mickey Mouse - Tiny Tim's Father");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, marie, false, false).unwrap();
    let attacker = g.test_spawn(0, mickey, false, false).unwrap();
    let defender = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker, defender });
    settle(&mut g);
    assert_eq!(g.test_damage_of(defender), 6);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert_eq!(player(&g, 0)["drops"], 1, "an opposing character took damage this turn");
}

/// Elinor - Renowned Diplomat: "At the end of your turn, if you have 3 or more exerted characters
/// in play, deal 1 damage to chosen opposing character, gain 1 lore, and draw a card." 20 lore
/// wins at the next game state check (1.8.1.1, 1.8.5; engine.py `_check`), once the ability has
/// resolved, so the card is still drawn. The game used to end in the middle of the ability.
#[test]
fn twenty_lore_wins_after_the_ability_resolves() {
    let db = db();
    let elinor = card(&db, "Elinor - Renowned Diplomat");
    let mickey = card(&db, "Mickey Mouse - Tiny Tim's Father");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, elinor, false, false).unwrap();
    for _ in 0..3 {
        g.test_spawn(0, mickey, true, false).unwrap();
    }
    let theirs = g.test_spawn(1, mickey, false, false).unwrap();
    g.test_lore(0, 19);
    g.apply(Move::EndTurn);
    drive(&mut g, &[Move::Choose(theirs as u16)]);
    assert_eq!(g.outcome(), Outcome::Win(0));
    assert_eq!(g.test_damage_of(theirs), 1);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 1, "the card was drawn before the win");
}

/// Ward: "Opponents can't choose this character except to challenge." (8.15.1; engine.py
/// `targets(chosen=True)`). Elinor - Renowned Diplomat's "deal 1 damage to chosen opposing
/// character" finds no character to choose, and still gains the lore and draws. An opposing
/// Ward character used to be offered.
#[test]
fn ward_characters_cannot_be_chosen_by_opponents() {
    let db = db();
    let elinor = card(&db, "Elinor - Renowned Diplomat");
    let mickey = card(&db, "Mickey Mouse - Tiny Tim's Father");
    let phoenix = card(&db, "Splatter Phoenix - Rejected Artist");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, elinor, false, false).unwrap();
    for _ in 0..3 {
        g.test_spawn(0, mickey, true, false).unwrap();
    }
    let ward = g.test_spawn(1, phoenix, false, false).unwrap();
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_damage_of(ward), 0, "not chosen");
    assert_eq!(g.lore(0), 1, "the rest of the ability resolved");
}

// ---- Lore gain and applied effects: players named by turn, event subjects, per-turn limits,
// damage replacement, applied effects in the harness's fingerprint. ----

/// Baloo - Carefree Bear: "choose one: • Each player draws a card. • Each player chooses and
/// discards a card." The second mode is `discard_player` for the `active`, then the `nonactive`
/// player; "nonactive" was read as "own", so the player discarded twice and the opponent never
/// (Python: any side but own, opponent and active is `1-s.active`).
#[test]
fn baloo_makes_each_player_discard_a_card() {
    let db = db();
    let baloo = card(&db, "Baloo - Carefree Bear");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[baloo, pedro, pedro], &[pedro, pedro]], 0);
    g.test_ink(0, 5);
    play(&mut g, baloo);
    g.apply(Move::Choose(1));
    assert_eq!(g.to_move(), 0, "the active player discards first");
    g.apply(g.legal().as_slice()[0]);
    assert_eq!(g.to_move(), 1, "then the other player chooses a card");
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 1, "one card each");
    assert_eq!(g.test_discard_len(1), 1, "one card each");
}

/// Gaston - Frightful Bully: "Whenever this character quests, if there's a card under him, chosen
/// opposing character can't challenge and must quest if able during their next turn." Who was
/// chosen shows in no summary, and the lockstep harness keeps one position per fingerprint, which
/// ignored effects applied for a while: both choices gave one position, the first, and the
/// challenges offered next turn differed from Python's.
#[test]
fn an_applied_effect_tells_two_positions_apart() {
    let db = db();
    let gaston = card(&db, "Gaston - Frightful Bully");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s = g.test_spawn(0, gaston, false, false).unwrap();
    g.test_put_under(s, 1);
    let a = g.test_spawn(1, pedro, false, false).unwrap();
    let b = g.test_spawn(1, pedro, false, false).unwrap();
    g.apply(Move::Quest(s));
    let mut on_a = g.clone();
    drive(&mut on_a, &[Move::Choose(a as u16)]);
    let mut on_b = g.clone();
    drive(&mut on_b, &[Move::Choose(b as u16)]);
    assert_eq!(on_a.summary(), on_b.summary(), "the summaries can't tell");
    assert_ne!(on_a.fingerprint(), on_b.fingerprint(), "the positions differ");
    on_a.apply(Move::EndTurn);
    settle(&mut on_a);
    let moves = on_a.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Challenge { attacker: a, defender: s }), "the chosen one can't challenge");
    assert!(moves.contains(&Move::Challenge { attacker: b, defender: s }), "the other one can");
}

/// Ares - God of War: "Once during your turn, whenever you put a card under one of your characters
/// or locations, you may ready chosen character." A triggered ability's limit was never reset, so
/// after its first time Ares never fired again in the game; Python clears `resolved_counts` at
/// every turn (engine.py `_finish_end`).
#[test]
fn a_once_per_turn_trigger_fires_again_next_turn() {
    let db = db();
    let ares = card(&db, "Ares - God of War");
    let gaston = card(&db, "Gaston - Frightful Bully");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, ares, false, false).unwrap();
    let s = g.test_spawn(0, gaston, false, false).unwrap();
    g.apply(Move::Boost(s));
    assert!(!g.is_settled(), "Ares fires");
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    g.apply(Move::Boost(s));
    assert!(!g.is_settled(), "and fires again in the next turn");
}

/// Scrooge McDuck - Cavern Prospector: "Whenever you play a character or location with Boost, you
/// may put the top card of your deck facedown under them." `under_top` with `ref: event_subject`
/// put the card under Scrooge himself; it goes under the card played (Python takes
/// `context['event']['event_uid']`), and only a card with Boost (`subject_keyword`) is a match.
#[test]
fn scrooge_puts_the_card_under_the_boost_character_played() {
    let db = db();
    let scrooge = card(&db, "Scrooge McDuck - Cavern Prospector");
    let gaston = card(&db, "Gaston - Frightful Bully");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[baloo, gaston], &[]], 0);
    g.test_ink(0, 6);
    g.test_spawn(0, scrooge, false, false).unwrap();
    play(&mut g, baloo);
    assert!(g.is_settled(), "no Boost, no trigger");
    play(&mut g, gaston);
    drive(&mut g, &[Move::Choose(1)]);
    let board = names(&player(&g, 0)["board"]);
    assert!(board.iter().any(|b| b.starts_with("Gaston - Frightful Bully|") && b.contains("|under1|")), "{board:?}");
    assert!(board.iter().any(|b| b.starts_with("Scrooge McDuck - Cavern Prospector|") && b.contains("|under0|")), "{board:?}");
}

/// Lilo - Bundled Up: "During each opponent's turn, the first time this character would take
/// damage, she takes no damage instead." (`first_damage_prevention`, damage_rules.py.) The rule
/// was ignored, so the first challenge against her banished her.
#[test]
fn lilo_takes_no_damage_the_first_time_in_each_opponent_turn() {
    let db = db();
    let lilo = card(&db, "Lilo - Bundled Up");
    let gaston = card(&db, "Gaston - Frightful Bully");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let l = g.test_spawn(1, lilo, true, false).unwrap();
    let a = g.test_spawn(0, gaston, false, false).unwrap();
    let b = g.test_spawn(0, gaston, false, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: l });
    settle(&mut g);
    assert!(g.test_in_play(l), "the first damage is prevented");
    assert_eq!(g.test_damage_of(l), 0);
    assert_eq!(g.test_damage_of(a), 1, "Lilo still deals her damage");
    g.apply(Move::Challenge { attacker: b, defender: l });
    settle(&mut g);
    assert!(!g.test_in_play(l), "only the first time");
}

// ---- Returning cards to hand (November 17, round 3). ----

/// The Claw: "⟳, 2 ⬡, Banish one of your characters — Return chosen opposing character to their
/// player's hand." The banish is a cost paid with a character of yours that the player chooses
/// (Python `extra_cost_choices` / `pay_extra_costs`, costs.py); The Claw used to banish itself.
/// With no character of yours in play the ability can't be used.
#[test]
fn the_claw_banishes_a_chosen_character_of_yours() {
    let db = db();
    let claw = card(&db, "The Claw");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mickey = card(&db, "Mickey Mouse - Inquisitive Explorer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let activation = |g: &Game, c: u8| {
        g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == c))
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let c = g.test_spawn(0, claw, false, false).unwrap();
    let theirs = g.test_spawn(1, mickey, false, false).unwrap();
    assert!(activation(&g, c).is_none(), "no character of yours to banish");
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    g.apply(activation(&g, c).expect("The Claw can be activated"));
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Choose(p as u16)) && moves.contains(&Move::Choose(m as u16)), "{moves:?}");
    assert!(!moves.contains(&Move::Choose(c as u16)), "an item is not a character: {moves:?}");
    drive(&mut g, &[Move::Choose(m as u16), Move::Choose(theirs as u16)]);
    let p0 = player(&g, 0);
    assert!(board_has(&g, 0, "The Claw|X"), "The Claw stays in play, exerted");
    assert!(board_has(&g, 0, "Pedro Madrigal"), "the other character stays");
    assert_eq!(names(&p0["discard"]), vec!["Mickey Mouse - Inquisitive Explorer".to_string()], "the chosen one is banished");
    assert_eq!(names(&player(&g, 1)["hand"]), vec!["Mickey Mouse - Inquisitive Explorer".to_string()]);
}

/// Un Poco Loco: "Choose 2 characters of yours. If one of them is cost 3 or less, return both to
/// your hand." (Python `zone_conditional_return`, zone_rules.py.) It used to do nothing.
#[test]
fn un_poco_loco_returns_both_when_one_is_cheap() {
    let db = db();
    let song = card(&db, "Un Poco Loco");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mickey = card(&db, "Mickey Mouse - Inquisitive Explorer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 3);
    let m1 = g.test_spawn(0, mickey, false, false).unwrap();
    let p = g.test_spawn(0, pedro, false, false).unwrap();
    g.test_spawn(0, mickey, false, false).unwrap();
    play(&mut g, song);
    drive(&mut g, &[Move::Choose(m1 as u16), Move::Choose(p as u16)]);
    let hand = names(&player(&g, 0)["hand"]);
    assert_eq!(hand.len(), 2, "both chosen characters return: {hand:?}");
    assert!(!board_has(&g, 0, "Pedro Madrigal"));
    assert_eq!(names(&player(&g, 0)["board"]).len(), 1, "the third character stays");

    // Neither costs 3 or less: both stay.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, mickey, false, false).unwrap();
    g.test_spawn(0, mickey, false, false).unwrap();
    play(&mut g, song);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 0);
    assert_eq!(names(&player(&g, 0)["board"]).len(), 2);
}

/// HeiHei - Persistent Presence: "When this character is banished in a challenge, return this
/// card to your hand." (Python `zone_source_return` takes the card from the discard once it has
/// left play.) It used to stay in the discard.
#[test]
fn heihei_returns_to_hand_when_banished_in_a_challenge() {
    let db = db();
    let heihei = card(&db, "HeiHei - Persistent Presence");
    let mickey = card(&db, "Mickey Mouse - Inquisitive Explorer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, heihei, false, false).unwrap();
    let d = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Challenge { attacker: h, defender: d });
    settle(&mut g);
    assert!(!board_has(&g, 0, "HeiHei"), "banished in the challenge");
    assert_eq!(names(&player(&g, 0)["hand"]), vec!["HeiHei - Persistent Presence".to_string()]);
    assert_eq!(g.test_discard_len(0), 0, "it left the discard");
}

/// Retro Evolution Device: "⟳, 1 ⬡, Banish chosen character of yours — Play a character with cost
/// up to 2 more than the banished character for free." The cap is the banished character's cost
/// plus 2 (Python `cost_card_max_cost` reads the `banished_cost_card` fact of `pay_extra_costs`);
/// the Device used to banish itself and any character could be played.
#[test]
fn retro_evolution_device_plays_up_to_two_more_than_the_banished_cost() {
    let db = db();
    let device = card(&db, "Retro Evolution Device");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mickey = card(&db, "Mickey Mouse - Inquisitive Explorer");
    let minnie = card(&db, "Minnie Mouse - Mrs. Cratchit");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (hand, played) in [(vec![minnie], None), (vec![minnie, mickey], Some("Mickey Mouse - Inquisitive Explorer"))] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        g.test_ink(0, 1);
        let d = g.test_spawn(0, device, false, false).unwrap();
        let p = g.test_spawn(0, pedro, false, false).unwrap();
        let m = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot, .. } if *slot == d));
        g.apply(m.expect("the Device can be activated"));
        drive(&mut g, &[Move::Choose(p as u16)]);
        assert!(board_has(&g, 0, "Retro Evolution Device"), "the Device stays in play");
        assert_eq!(count_of(&player(&g, 0)["discard"], "Pedro Madrigal - Family Patriarch"), 1, "Pedro (cost 2) paid the cost");
        assert!(!board_has(&g, 0, "Minnie Mouse"), "cost 5 is more than 2 + 2");
        assert_eq!(played.map_or(false, |n| board_has(&g, 0, n)), played.is_some(), "a cost 4 character is played for free");
    }
}

// ---- Which challenges are legal (November 17, challenge-legality family). ----

/// The challenges a position offers, as (attacker, defender) slots.
fn challenges(g: &Game) -> Vec<(u8, u8)> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match *m {
            Move::Challenge { attacker, defender } => Some((attacker, defender)),
            _ => None,
        })
        .collect()
}

/// Cobra Bubbles - Dedicated Official: "Whenever this character quests, chosen opposing character
/// can't challenge and must quest during their next turn if able." A character with Ward can't be
/// chosen (rule 8.15.1, engine.py `targets(chosen=True)`); lab targets used to offer it.
#[test]
fn ward_keeps_a_character_from_being_chosen_by_lab_effects() {
    let db = db();
    let cobra = card(&db, "Cobra Bubbles - Dedicated Official");
    let webby = card(&db, "Webby Vanderquack - Junior Prospector");
    let bob = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 1);
    let w = g.test_spawn(0, webby, false, false).unwrap();
    let b = g.test_spawn(0, bob, false, false).unwrap();
    let c = g.test_spawn(1, cobra, false, false).unwrap();
    g.apply(Move::Quest(c));
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Choose(w as u16)), "Ward: {moves:?}");
    assert!(moves.contains(&Move::Choose(b as u16)));
}

/// The lockstep harness keeps one position per fingerprint. "Can't challenge during their next
/// turn" lives in a timed aura that the fingerprint left out, so the positions after choosing
/// either opposing character looked the same and only one was kept.
#[test]
fn the_fingerprint_tells_apart_who_cannot_challenge() {
    let db = db();
    let cobra = card(&db, "Cobra Bubbles - Dedicated Official");
    let a = card(&db, "Abuelita - Loving Grandmother");
    let b = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 1);
    let sa = g.test_spawn(0, a, false, false).unwrap();
    let sb = g.test_spawn(0, b, false, false).unwrap();
    let c = g.test_spawn(1, cobra, false, false).unwrap();
    g.apply(Move::Quest(c));
    let (mut x, mut y) = (g.clone(), g.clone());
    drive(&mut x, &[Move::Choose(sa as u16)]);
    drive(&mut y, &[Move::Choose(sb as u16)]);
    assert_eq!(x.summary(), y.summary(), "the summary can't tell");
    assert_ne!(x.fingerprint(), y.fingerprint());
    x.apply(Move::EndTurn);
    settle(&mut x);
    assert!(x.legal().as_slice().contains(&Move::Quest(sa)));
    assert!(!x.legal().as_slice().contains(&Move::EndTurn), "it must quest");
}

/// Prince Charming - Protector of the Realm: "Each turn, only one character can challenge."
/// (Python `rule_action_filter` `one_challenger`.) A second character could challenge.
#[test]
fn prince_charming_allows_one_challenger_per_turn() {
    let db = db();
    let prince = card(&db, "Prince Charming - Protector of the Realm");
    let a = card(&db, "Abuelita - Loving Grandmother");
    let b = card(&db, "Bagheera - Cautious Explorer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let sa = g.test_spawn(0, a, false, false).unwrap();
    let sb = g.test_spawn(0, b, false, false).unwrap();
    let p = g.test_spawn(1, prince, true, false).unwrap();
    assert!(challenges(&g).contains(&(sb, p)));
    g.apply(Move::Challenge { attacker: sa, defender: p });
    settle(&mut g);
    assert!(challenges(&g).is_empty(), "{:?}", challenges(&g));
}

/// Darkwing Duck - Cool Under Pressure: "This character can challenge ready Villain characters."
/// (Python `rule_challenge_ready`, a `challenge_ready_filter` rule.)
#[test]
fn darkwing_duck_challenges_ready_villains() {
    let db = db();
    let darkwing = card(&db, "Darkwing Duck - Cool Under Pressure");
    let villain = card(&db, "Black Heron - Real Bad Egg");
    let hero = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let d = g.test_spawn(0, darkwing, false, false).unwrap();
    let v = g.test_spawn(1, villain, false, false).unwrap();
    g.test_spawn(1, hero, false, false).unwrap();
    assert_eq!(challenges(&g), vec![(d, v)]);
}

/// Diablo - Stone Servant: "While this character is exerted, your Villain characters can't be
/// challenged." A `rule_modifier` restriction keyed `be_challenged`; only `ready_start` was read.
#[test]
fn diablo_keeps_villains_from_being_challenged_while_exerted() {
    let db = db();
    let diablo = card(&db, "Diablo - Stone Servant");
    let villain = card(&db, "Black Heron - Real Bad Egg");
    let hero = card(&db, "Aurora - Regal Princess");
    let attacker = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, attacker, false, false).unwrap();
    g.test_spawn(1, diablo, true, false).unwrap();
    let v = g.test_spawn(1, villain, true, false).unwrap();
    let h = g.test_spawn(1, hero, true, false).unwrap();
    let offered = challenges(&g);
    assert!(offered.contains(&(a, h)));
    assert!(!offered.contains(&(a, v)), "{offered:?}");
}

/// Club Door: "Your locations can't be challenged by characters with cost 2 or less." (Python
/// `rule_action_filter` `challenge_cost_limit`.)
#[test]
fn club_door_turns_away_cheap_challengers() {
    let db = db();
    let door = card(&db, "Club Door");
    let place = card(&db, "Agrabah - Marketplace");
    let cheap = card(&db, "Aurora - Regal Princess");
    let dear = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let c = g.test_spawn(0, cheap, false, false).unwrap();
    let d = g.test_spawn(0, dear, false, false).unwrap();
    g.test_spawn(1, door, false, false).unwrap();
    let l = g.test_spawn(1, place, false, false).unwrap();
    let offered = challenges(&g);
    assert!(offered.contains(&(d, l)));
    assert!(!offered.contains(&(c, l)), "{offered:?}");
}

/// Flash - Efficient Clerk: "All characters lose Rush and can't gain Rush." (Python `rule_keywords`
/// `lose_and_cannot_gain`, scope "any", which used to read as "self".) A drying character with Rush
/// can't challenge, and Peter Pan's Shadow's "your other characters with Rush gain Evasive" no
/// longer counts it.
#[test]
fn flash_takes_rush_from_every_character() {
    let db = db();
    let flash = card(&db, "Flash - Efficient Clerk");
    let owl = card(&db, "Archimedes - Messenger Owl");
    let shadow = card(&db, "Peter Pan's Shadow - Not Sewn On");
    let attacker = card(&db, "Abuelita - Loving Grandmother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let fresh = g.test_spawn(0, owl, false, true).unwrap();
    let a = g.test_spawn(0, attacker, false, false).unwrap();
    let target = g.test_spawn(1, owl, true, false).unwrap();
    g.test_spawn(1, shadow, true, false).unwrap();
    let plain = g.test_spawn(1, card(&db, "Aurora - Regal Princess"), true, false).unwrap();
    let before = challenges(&g);
    assert!(before.contains(&(fresh, plain)), "Rush: {before:?}");
    assert!(!before.contains(&(a, target)), "Evasive through Rush");
    g.test_spawn(1, flash, true, false).unwrap();
    let after = challenges(&g);
    assert!(!after.iter().any(|(x, _)| *x == fresh), "lost Rush: {after:?}");
    assert!(after.contains(&(a, target)), "no Rush, so no Evasive: {after:?}");
}

/// Shere Khan - Khan Industries CEO: "When you play this character, chosen character can challenge
/// ready characters this turn." The `apply` op's permission was dropped.
#[test]
fn shere_khan_lets_the_chosen_character_challenge_ready_ones() {
    let db = db();
    let khan = card(&db, "Shere Khan - Khan Industries CEO");
    let mine = card(&db, "Abuelita - Loving Grandmother");
    let theirs = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[khan], &[]], 0);
    g.test_ink(0, 4);
    let a = g.test_spawn(0, mine, false, false).unwrap();
    let t = g.test_spawn(1, theirs, false, false).unwrap();
    assert!(challenges(&g).is_empty());
    play(&mut g, khan);
    drive(&mut g, &[Move::Choose(a as u16)]);
    assert_eq!(challenges(&g), vec![(a, t)]);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(challenges(&g).is_empty(), "this turn only");
}

/// Mystical Inkcaster: "Play a character with cost 5 or less for free. They gain Rush. At the end
/// of your turn, banish them." (play_rules.py `after_play: rush_end_banish`; both halves were
/// missing.)
#[test]
fn mystical_inkcaster_gives_rush_then_banishes_at_the_end_of_turn() {
    let db = db();
    let inkcaster = card(&db, "Mystical Inkcaster");
    let summoned = card(&db, "Abuelita - Loving Grandmother");
    let theirs = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[summoned], &[]], 0);
    g.test_ink(0, 3);
    let i = g.test_spawn(0, inkcaster, false, false).unwrap();
    g.test_spawn(1, theirs, true, false).unwrap();
    let activate = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == i))
        .expect("the item can be activated");
    g.apply(activate);
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| matches!(m, Move::Choose(_))).unwrap_or(moves[0]);
        g.apply(m);
    }
    assert!(board_has(&g, 0, "Abuelita - Loving Grandmother"), "played for free");
    let s = slot_of(&g, summoned);
    assert!(challenges(&g).iter().any(|(x, _)| *x == s), "Rush the turn it is played");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!board_has(&g, 0, "Abuelita - Loving Grandmother"), "banished at the end of the turn");
    assert_eq!(g.test_discard_len(0), 1);
}

/// Pocahontas - Peacekeeper: "When you play this character, if you used Shift to play her and none
/// of your characters challenged this turn, characters can't challenge until the start of your
/// next turn." (applied_rules.py: a global timed restriction; only the source was stopped.)
#[test]
fn pocahontas_peacekeeper_stops_every_challenge_until_her_next_turn() {
    let db = db();
    let peacekeeper = card(&db, "Pocahontas - Peacekeeper");
    let base = card(&db, "Pocahontas - Guiding the Tribe");
    let mine = card(&db, "Abuelita - Loving Grandmother");
    let theirs = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[peacekeeper], &[]], 0);
    g.test_ink(0, 3);
    let onto = g.test_spawn(0, base, false, false).unwrap();
    let a = g.test_spawn(0, mine, false, false).unwrap();
    g.test_spawn(1, theirs, false, false).unwrap();
    let x = g.test_spawn(1, mine, true, false).unwrap();
    assert!(challenges(&g).contains(&(a, x)));
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Shift { onto: o, .. }, .. } if *o == onto))
        .expect("Peacekeeper can shift");
    g.apply(shift);
    settle(&mut g);
    assert!(challenges(&g).is_empty(), "ours can't: {:?}", challenges(&g));
    g.apply(Move::Quest(a));
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(challenges(&g).is_empty(), "theirs can't either: {:?}", challenges(&g));
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.test_spawn(1, mine, true, false).unwrap();
    assert!(!challenges(&g).is_empty(), "over at the start of our turn");
}

/// Moana - Curious Explorer: "You can ink cards from your discard." The `ink_permission` for the
/// discard was ignored. Python lists an ink for each card with ◉ in the discard (engine.py
/// `legal_actions`, ink_rules.py `ink_from_discard_allowed`), and it is the turn's ink.
#[test]
fn moana_inks_cards_from_the_discard() {
    let db = db();
    let moana = card(&db, "Moana - Curious Explorer");
    let visions = card(&db, "Hen Wen's Visions");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[visions], &[]], 0);
    g.test_discard(0, hades);
    g.test_discard(0, visions);
    let from_discard = |g: &Game| -> Vec<Move> {
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::InkDiscard(_))).collect()
    };
    assert!(from_discard(&g).is_empty(), "not without Moana");
    g.test_spawn(0, moana, false, false).unwrap();
    assert_eq!(from_discard(&g), vec![Move::InkDiscard(1)], "the discard's card with ◉, not Hades");
    assert!(g.legal().as_slice().contains(&Move::Ink(0)), "the hand can still be inked");
    let ink = g.ink_total(0);
    g.apply(Move::InkDiscard(1));
    settle(&mut g);
    assert_eq!(g.ink_total(0), ink + 1);
    assert_eq!(names(&player(&g, 0)["discard"]), vec!["Hades - King of Olympus"]);
    assert_eq!(player(&g, 0)["ready_ink"], 1, "it enters ready");
    assert!(
        !g.legal().as_slice().iter().any(|m| matches!(m, Move::Ink(_) | Move::InkDiscard(_))),
        "it was the turn's ink"
    );
}

/// Hans - Brazen Manipulator: "King and Queen characters can't quest." A rule modifier's
/// restriction was read only for "ready_start", and its scope "any" as "self" (static_rules.py
/// `rule_restricted`, `_rule_applies`): it reaches every King and Queen, the opponent's too.
#[test]
fn hans_stops_kings_and_queens_questing() {
    let db = db();
    let hans = card(&db, "Hans - Brazen Manipulator");
    let iduna = card(&db, "Iduna - Alarmed Queen");
    let louie = card(&db, "King Louie - King of Swing");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let queen = g.test_spawn(0, iduna, false, false).unwrap();
    let king = g.test_spawn(0, louie, false, false).unwrap();
    let other = g.test_spawn(0, mickey, false, false).unwrap();
    assert!(g.legal().as_slice().contains(&Move::Quest(queen)));
    g.test_spawn(1, hans, false, false).unwrap();
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Quest(queen)), "a Queen can't quest");
    assert!(!moves.contains(&Move::Quest(king)), "a King can't quest");
    assert!(moves.contains(&Move::Quest(other)), "anyone else can");
}

/// Max Goof - Rockin' Teen: "This character can't move to locations." A continuous static's
/// "move" restriction was ignored (Python `restricted(s,b,'move')` in `legal_actions`).
#[test]
fn max_goof_cant_move_to_locations() {
    let db = db();
    let max = card(&db, "Max Goof - Rockin' Teen");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let castle = card(&db, "Beast's Castle - Winter Gardens");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 3);
    let loc = g.test_spawn(0, castle, false, false).unwrap();
    let goof = g.test_spawn(0, max, false, false).unwrap();
    let other = g.test_spawn(0, mickey, false, false).unwrap();
    let moves = g.legal().as_slice().to_vec();
    assert!(!moves.contains(&Move::Relocate { character: goof, location: loc }), "Max Goof stays home");
    assert!(moves.contains(&Move::Relocate { character: other, location: loc }));
}

/// Pizza Planet - Spaceport: "Your Toy characters can move here for free." Ring of Stones - Place
/// of Legends: "Your exerted characters can move here for free." `move_payment` statics were
/// ignored, so the printed move cost was always due (engine.py `move_cost`).
#[test]
fn move_payments_make_moves_free() {
    let db = db();
    let buzz = card(&db, "Buzz Lightyear - Grounded");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let planet = card(&db, "Pizza Planet - Spaceport");
    let stones = card(&db, "Ring of Stones - Place of Legends");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let p = g.test_spawn(0, planet, false, false).unwrap();
    let s = g.test_spawn(0, stones, false, false).unwrap();
    let toy = g.test_spawn(0, buzz, false, false).unwrap();
    let tired = g.test_spawn(0, mickey, true, false).unwrap();
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&Move::Relocate { character: toy, location: p }), "a Toy moves to Pizza Planet free");
    assert!(!moves.contains(&Move::Relocate { character: tired, location: p }), "others pay 2");
    assert!(moves.contains(&Move::Relocate { character: tired, location: s }), "an exerted one moves to Ring of Stones free");
    assert!(!moves.contains(&Move::Relocate { character: toy, location: s }), "a ready one pays 3");
    g.apply(Move::Relocate { character: toy, location: p });
    settle(&mut g);
    assert_eq!(g.test_at(toy), p);
}

/// Whether the player to move may cast this hand card (play, not shift or sing).
fn castable(g: &Game, card: u16) -> bool {
    let me = g.to_move();
    g.legal()
        .as_slice()
        .iter()
        .any(|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(me, *hand) == card))
}

/// Toulouse - Rough and Tumble: "When you play this character, opponents can't play actions until
/// the start of your next turn." Keep the Ancient Ways: "Opponents can't play actions or items until
/// the start of your next turn." `rule_play_forbidden` was read as a restriction on Toulouse
/// himself, so the opponent still played actions (applied_rules.py `start_applied` keeps a timed
/// row that static_rules.py `rule_can_play` reads).
#[test]
fn toulouse_keeps_opponents_from_playing_actions() {
    let db = db();
    let toulouse = card(&db, "Toulouse - Rough and Tumble");
    let ancient = card(&db, "Keep the Ancient Ways");
    let petrify = card(&db, "Petrify");
    let chair = card(&db, "Darkwing's Chair Set");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[toulouse], &[petrify, chair, pedro]], 0);
    g.test_ink(0, 5);
    g.test_ink(1, 5);
    play(&mut g, toulouse);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!castable(&g, petrify), "no actions on the opponent's turn");
    assert!(castable(&g, chair) && castable(&g, pedro), "items and characters are still played");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(castable(&g, petrify), "the restriction ended at the start of Toulouse's player's turn");
    // Its filter is "any_of": actions or items.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ancient], &[petrify, chair, pedro]], 0);
    g.test_ink(0, 5);
    g.test_ink(1, 5);
    play(&mut g, ancient);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!castable(&g, petrify) && !castable(&g, chair), "no actions or items");
    assert!(castable(&g, pedro), "characters are still played");
    // The same check reads `play_forbidden` rule modifiers (`_rule_rows`): Gizmoduck - Duckburg
    // Defender, "While you have no cards in your hand, opponents can't play actions with cost 4
    // or more."
    let gizmoduck = card(&db, "Gizmoduck - Duckburg Defender");
    let hakuna = card(&db, "Hakuna Matata");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[hakuna, petrify]], 1);
    g.test_ink(1, 5);
    g.test_spawn(0, gizmoduck, false, false).unwrap();
    assert!(!castable(&g, hakuna) && castable(&g, petrify), "cost 4 or more only");
    g.test_hand(0, petrify);
    assert!(castable(&g, hakuna), "only while its player's hand is empty");
}

/// Grandmother Willow - Ancient Advisor: "Once during your turn, you pay 1 ⬡ less for the next
/// character you play this turn." Its `limit` was ignored, so every character cost 1 less
/// (engine.py `play_cost` skips a limited payment modifier once `consume_static_payments` has
/// counted that many plays this turn).
#[test]
fn grandmother_willow_discounts_one_character_a_turn() {
    let db = db();
    let willow = card(&db, "Grandmother Willow - Ancient Advisor");
    let julieta = card(&db, "Julieta Madrigal - Caring Baker");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[julieta, julieta, julieta], &[]], 0);
    g.test_ink(0, 1);
    g.test_spawn(0, willow, false, false).unwrap();
    play(&mut g, julieta);
    settle(&mut g);
    assert_eq!(player(&g, 0)["ready_ink"], 1, "the first character costs 1 less");
    play(&mut g, julieta);
    settle(&mut g);
    assert_eq!(player(&g, 0)["ready_ink"], 0, "the second pays in full");
    assert!(!castable(&g, julieta), "and a third can't be paid");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    play(&mut g, julieta);
    settle(&mut g);
    assert_eq!(player(&g, 0)["ready_ink"], 1, "the next turn it works again");
}

/// Incrediboy - Buddy Pine: "This character also counts as being named Syndrome for Shift." The
/// `shift_alias` rule was ignored, so Syndrome - Out for Revenge could not shift onto him
/// (static_rules.py `shift_base_matches`).
#[test]
fn incrediboy_counts_as_syndrome_for_shift() {
    let db = db();
    let incrediboy = card(&db, "Incrediboy - Buddy Pine");
    let syndrome = card(&db, "Syndrome - Out for Revenge");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[syndrome], &[]], 0);
    g.test_ink(0, 4);
    let base = g.test_spawn(0, incrediboy, false, false).unwrap();
    let shift = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Shift { onto, .. }, .. } if *onto == base))
        .expect("Syndrome shifts onto Incrediboy");
    g.apply(shift);
    settle(&mut g);
    let board = names(&player(&g, 0)["board"]);
    assert!(board.iter().any(|b| b.starts_with("Syndrome - Out for Revenge") && b.contains("|under1|")), "{board:?}");
}

/// The Black Cauldron: "⟳, 1 ⬡ — Put a character card from your discard under this item faceup."
/// and "⟳, 1 ⬡ — This turn, you may play characters from under this item." Plays from under the
/// item were never offered (play_rules.py `extra_play_actions` over `_play_rule_rows` for the zone
/// "under").
#[test]
fn the_black_cauldron_plays_characters_from_under_it() {
    let db = db();
    let cauldron = card(&db, "The Black Cauldron");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_discard(0, pedro);
    g.test_ink(0, 8);
    let c = g.test_spawn(0, cauldron, false, false).unwrap();
    let activations = |g: &Game| -> Vec<Move> {
        g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == c)).collect()
    };
    let acts = activations(&g);
    assert_eq!(acts.len(), 2, "{acts:?}");
    g.apply(acts[0]);
    settle(&mut g);
    assert!(board_has(&g, 0, "The Black Cauldron|X|-|dmg0|at:-|under1|"), "{:?}", player(&g, 0)["board"]);
    assert!(play_rule_moves(&g).is_empty(), "nothing is played from under it without the permission");
    g.test_ready(c);
    let acts = activations(&g);
    g.apply(acts[1]);
    settle(&mut g);
    let moves = play_rule_moves(&g);
    assert_eq!(moves.len(), 1, "{moves:?}");
    g.apply(moves[0]);
    settle(&mut g);
    assert!(board_has(&g, 0, "Pedro Madrigal - Family Patriarch"));
    assert!(board_has(&g, 0, "The Black Cauldron|X|-|dmg0|at:-|under0|"), "{:?}", player(&g, 0)["board"]);
    assert_eq!(player(&g, 0)["ready_ink"], 4, "1 + 1 for the abilities, 2 for Pedro");
}

// ---- Activation costs and move payments (round-2 costs-and-looks, ported). ----

fn activation_of(g: &Game, slot: u8) -> Option<Move> {
    g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot))
}

/// Merlin's Wand: "⟳, Reveal 2 cards with the same name in your hand — You pay 1 ⬡ less for the
/// next card you play with that name this turn." The reveal was no cost at all, so the Wand could
/// always be used, and the discount went to the next card of any name. Python (costs.py
/// `extra_cost_choices` / `pay_extra_costs`, cost_patterns.py `start_cost_pattern`) needs two
/// hand cards sharing a printed name and discounts only cards with the name revealed.
#[test]
fn merlins_wand_reveals_two_cards_with_the_same_name() {
    let db = db();
    let wand = card(&db, "Merlin's Wand");
    let friend = card(&db, "Mickey Mouse - True Friend");
    let detective = card(&db, "Mickey Mouse - Detective");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[friend, pedro], &[]], 0);
    let w = g.test_spawn(0, wand, false, false).unwrap();
    assert!(activation_of(&g, w).is_none(), "no two cards share a name");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[friend, pedro, detective], &[]], 0);
    g.test_ink(0, 5);
    let w = g.test_spawn(0, wand, false, false).unwrap();
    g.apply(activation_of(&g, w).expect("two Mickey Mouse cards"));
    settle(&mut g);
    play(&mut g, pedro);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 3, "Pedro Madrigal pays in full");
    play(&mut g, friend);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 1, "Mickey Mouse pays 1 less");
    // With two names to reveal, the player chooses one.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[friend, pedro, detective, pedro], &[]], 0);
    g.test_ink(0, 5);
    let w = g.test_spawn(0, wand, false, false).unwrap();
    g.apply(activation_of(&g, w).unwrap());
    let name = db.names.id("Pedro Madrigal");
    assert_eq!(g.legal().as_slice().len(), 2, "Mickey Mouse or Pedro Madrigal");
    drive(&mut g, &[Move::Choose(name)]);
    play(&mut g, friend);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 2, "Mickey Mouse pays in full");
    play(&mut g, pedro);
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 1, "Pedro Madrigal pays 1 less");
}

/// Upgraded Chem Purse: "⟳, 1 ⬡, Banish one of your other items — …". It used to banish itself,
/// even with no other item in play. The cost takes one of the controller's items other than the
/// Purse (costs.py `extra_cost_choices`: `other`), so with none the ability can't be used. Chosen
/// banish costs came with an earlier fix (Lonely Grave, The Claw); this pins the `other` case.
#[test]
fn upgraded_chem_purse_banishes_one_of_your_other_items() {
    let db = db();
    let purse = card(&db, "Upgraded Chem Purse");
    let collar = card(&db, "Translation Collar");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let p = g.test_spawn(0, purse, false, false).unwrap();
    assert!(activation_of(&g, p).is_none(), "no other item to banish");
    let c = g.test_spawn(0, collar, false, false).unwrap();
    g.apply(activation_of(&g, p).expect("the collar can pay"));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(c as u16)], "only the other item");
    settle(&mut g);
    assert!(g.test_in_play(p) && !g.test_in_play(c), "the collar was banished, not the purse");
}

/// Raksha - Fearless Mother: "ON PATROL Once during your turn, you may pay 1 ⬡ less to move this
/// character to a location." It was never applied. Python (static_rules.py
/// `move_payment_options` × `payments`, `consume_move_discounts`) offers the move at full cost and
/// with the discount, each with every split of ink drops, once per turn.
#[test]
fn raksha_may_pay_one_less_to_move_once_per_turn() {
    let db = db();
    let raksha = card(&db, "Raksha - Fearless Mother");
    let castle = card(&db, "Castle Wyvern - Above the Clouds");
    let tower = card(&db, "Beast's Castle - Overrun by the Vine");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let r = g.test_spawn(0, raksha, false, false).unwrap();
    let wyvern = g.test_spawn(0, castle, false, false).unwrap();
    let vine = g.test_spawn(0, tower, false, false).unwrap();
    // Beast's Castle costs 2 to move to: only the discount makes it affordable with 1 ink.
    let to_vine = Move::Relocate { character: r, location: vine };
    assert!(g.legal().as_slice().contains(&to_vine), "1 ink pays 2 - 1");
    // Castle Wyvern costs 1: pay 1, or 0 with the discount.
    g.apply(Move::Relocate { character: r, location: wyvern });
    assert_eq!(g.legal().as_slice().len(), 2, "full cost or the discount");
    g.apply(g.legal().as_slice()[1]);
    settle(&mut g);
    assert_eq!(g.test_at(r), wyvern);
    assert_eq!(g.ink_ready(0), 1, "moved for free");
    assert!(!g.legal().as_slice().contains(&to_vine), "the discount is spent for this turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.legal().as_slice().contains(&to_vine), "and back on the next turn");
    // With an ink drop too: 2 paid as 1 drop + 1 ink, or 1 paid with the drop or the ink.
    g.test_drops(0, 1);
    g.apply(to_vine);
    assert_eq!(g.legal().as_slice().len(), 3, "{:?}", g.legal().as_slice());
}

// ---- Zone moves (round 2, ported): an action resolving before the abilities its play
// triggered, shuffling discards into decks, banishing cards with the same name. ----

/// Though I Have to Say Goodbye: "Put the top 3 cards of your deck into your discard. Chosen
/// character gets +1 ¤ this turn for each song card in your discard." Powerline - Megastar:
/// "Once during your turn, whenever you play a song, return a character card with Singer from
/// your discard to your hand." An action's effect resolves before the abilities its play
/// triggered (rules 5.4.1.2 and 5.4.5; engine.py `_legal_actions` resolves `s.pending` before
/// the bag), so the Singer card milled by the song comes back, and the song, not yet in the
/// discard, doesn't count itself. The song's program waited in the bag with BACKUP SINGERS and
/// the player could resolve BACKUP SINGERS first.
#[test]
fn an_action_resolves_before_the_abilities_its_play_triggers() {
    let db = db();
    let goodbye = card(&db, "Though I Have to Say Goodbye");
    let megastar = card(&db, "Powerline - Megastar");
    let song = card(&db, "Hakuna Matata");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mut deck = vec![megastar];
    deck.extend(deck_of(pedro));
    for songs_before in [0u8, 1] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goodbye], &[]], 0);
        g.test_ink(0, 2);
        for _ in 0..songs_before {
            g.test_discard(0, song);
        }
        let p = g.test_spawn(0, megastar, false, false).unwrap();
        let before = g.test_strength(p);
        play(&mut g, goodbye);
        drive(&mut g, &[Move::Choose(p as u16)]);
        assert_eq!(g.test_strength(p), before + songs_before as i16, "{songs_before} song(s) in the discard before");
        let p0 = player(&g, 0);
        assert_eq!(names(&p0["hand"]), vec!["Powerline - Megastar".to_string()], "the milled Singer card came back");
        assert_eq!(count_of(&p0["discard"], "Pedro Madrigal - Family Patriarch"), 2, "three cards milled");
        assert_eq!(count_of(&p0["discard"], "Though I Have to Say Goodbye"), 1, "then the song is discarded");
    }
}

/// What Else Can I Do?: "… If a character sang this song, your characters gain Ward until the
/// start of your next turn." (predicate_rules.py `pr_source_sung`: the action's own
/// `sang_this_song`.) Played for free by Powerline - World's Greatest Rock Star's MASH-UP
/// ("whenever this character sings a song, look at the top 4 cards of your deck. You may reveal
/// a song card with cost 9 or less and play it for free") it was not sung; it used to take the
/// flag of the song Powerline had just sung.
#[test]
fn what_else_can_i_do_gives_ward_only_when_sung() {
    let db = db();
    let what = card(&db, "What Else Can I Do?");
    let powerline = card(&db, "Powerline - World's Greatest Rock Star");
    let song = card(&db, "Hakuna Matata");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let mut g = Game::from_setup(db.clone(), [&deck_of(pedro), &deck_of(pedro)], [&[what], &[]], 0);
    let p = g.test_spawn(0, powerline, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Sing { a: p, b: 255, c: 255 } });
    settle(&mut g);
    assert!(g.test_ward(p), "Powerline sang it");
    let mut deck = vec![what];
    deck.extend(deck_of(pedro));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let p = g.test_spawn(0, powerline, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Sing { a: p, b: 255, c: 255 } });
    drive(&mut g, &[Move::Choose(0)]);
    assert_eq!(count_of(&player(&g, 0)["discard"], "What Else Can I Do?"), 1, "MASH-UP played it");
    assert!(!g.test_ward(p), "played for free, not sung");
}

/// DunBroch Family Tapestry: "⟳, Banish this item — Each player shuffles all character cards
/// from their discard into their deck." (zone_rules.py `zone_shuffle_discards`, once for the
/// `active` player and once for the `nonactive` one.) It only shuffled a deck: no card moved.
#[test]
fn dunbroch_tapestry_shuffles_each_players_characters_into_their_deck() {
    let db = db();
    let tapestry = card(&db, "DunBroch Family Tapestry");
    let hades = card(&db, "Hades - King of Olympus");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let visions = card(&db, "Hen Wen's Visions");
    let deck = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    for (p, c) in [(0, hades), (0, visions), (1, pedro), (1, visions), (1, hades)] {
        g.test_discard(p, c);
    }
    let decks = [g.deck_len(0), g.deck_len(1)];
    let t = g.test_spawn(0, tapestry, false, false).unwrap();
    let mend = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == t))
        .expect("MEND THE BOND can be used");
    g.apply(mend);
    settle(&mut g);
    let (p0, p1) = (player(&g, 0), player(&g, 1));
    assert_eq!(names(&p0["discard"]), vec!["DunBroch Family Tapestry".to_string(), "Hen Wen's Visions".to_string()]);
    assert_eq!(names(&p1["discard"]), vec!["Hen Wen's Visions".to_string()]);
    assert_eq!(g.deck_len(0), decks[0] + 1);
    assert_eq!(g.deck_len(1), decks[1] + 2);
    assert_eq!(count_of(&p0["deck"], "Hades - King of Olympus"), 1);
    assert_eq!(count_of(&p1["deck"], "Pedro Madrigal - Family Patriarch"), 1);
    assert_eq!(count_of(&p1["deck"], "Hades - King of Olympus"), 1);
}

/// One and Only: "Choose a character. Banish all other characters with the same name as that
/// character." Sabotage: "Banish chosen item or location and all other items or locations with
/// the same name." (linked_rules.py `linked_same_name_banish`, with and without
/// `exclude_target`.) Both banished the chosen card and nothing else.
#[test]
fn one_and_only_banishes_the_others_with_that_name() {
    let db = db();
    let one = card(&db, "One and Only");
    let hades = card(&db, "Hades - King of Olympus");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[one], &[]], 0);
    g.test_ink(0, 3);
    let mine = g.test_spawn(0, hades, false, false).unwrap();
    let theirs = g.test_spawn(1, hades, false, false).unwrap();
    let other = g.test_spawn(1, pedro, false, false).unwrap();
    play(&mut g, one);
    drive(&mut g, &[Move::Choose(mine as u16)]);
    assert!(g.test_in_play(mine), "the chosen character stays");
    assert!(!g.test_in_play(theirs), "the other Hades is banished");
    assert!(g.test_in_play(other), "a character with another name stays");
    assert_eq!(names(&player(&g, 1)["discard"]), vec!["Hades - King of Olympus".to_string()]);
    let sabotage = card(&db, "Sabotage");
    let tapestry = card(&db, "DunBroch Family Tapestry");
    let chair = card(&db, "Darkwing's Chair Set");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sabotage], &[]], 0);
    g.test_ink(0, 3);
    let mine = g.test_spawn(0, tapestry, false, false).unwrap();
    let theirs = g.test_spawn(1, tapestry, false, false).unwrap();
    let other = g.test_spawn(1, chair, false, false).unwrap();
    play(&mut g, sabotage);
    drive(&mut g, &[Move::Choose(theirs as u16)]);
    assert!(!g.test_in_play(theirs) && !g.test_in_play(mine), "the chosen item and the other with its name");
    assert!(g.test_in_play(other), "an item with another name stays");
    assert_eq!(count_of(&player(&g, 0)["discard"], "DunBroch Family Tapestry"), 1);
}

/// Mamá Imelda - No-Nonsense Ancestor: "put 3 cards from your discard on the bottom of your deck
/// in any order or banish her." With 3 cards she stays and they go to the bottom. She used to put
/// herself on the bottom of the deck. With fewer cards [A] is done as far as possible (rule
/// 6.1.5.2, "[A] or [B]", has no "completely"; 1.2.3, 6.1.2; decision 4, RULES-DECISIONS
/// section 8): it used to banish her (`zt_fallback`). tests/fix_mama_imelda_part_done.rs covers
/// 0, 1, 2 and 3 cards and both modes.
#[test]
fn mama_imelda_puts_three_discard_cards_on_the_bottom_or_leaves() {
    let db = db();
    let imelda = card(&db, "Mamá Imelda - No-Nonsense Ancestor");
    let pedro = card(&db, "Pedro Madrigal - Family Patriarch");
    let visions = card(&db, "Hen Wen's Visions");
    let deck = deck_of(visions);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[imelda], &[]], 0);
    g.test_ink(0, 4);
    for _ in 0..3 {
        g.test_discard(0, pedro);
    }
    let before = g.deck_len(0);
    play(&mut g, imelda);
    drive(&mut g, &[Move::Choose(0), Move::Choose(0), Move::Choose(1), Move::Choose(2)]);
    assert!(board_has(&g, 0, "Mamá Imelda - No-Nonsense Ancestor"), "she stays");
    assert_eq!(g.test_discard_len(0), 0);
    assert_eq!(g.deck_len(0), before + 3);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["deck"]).last().map(|s| s.as_str()), Some("Pedro Madrigal - Family Patriarch"), "on the bottom");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[imelda], &[]], 0);
    g.test_ink(0, 4);
    for _ in 0..2 {
        g.test_discard(0, pedro);
    }
    let before = g.deck_len(0);
    play(&mut g, imelda);
    drive(&mut g, &[Move::Choose(0)]);
    // Rule 6.1.5.2 and decision 4: with 2 cards [A] can be done in part, so it can be chosen; both
    // cards go to the bottom and she stays (1.2.3). It used to banish her with fewer than 3.
    assert!(board_has(&g, 0, "Mamá Imelda - No-Nonsense Ancestor"), "two cards: [A] is done in part and she stays");
    assert_eq!(g.test_discard_len(0), 0, "both cards left the discard");
    assert_eq!(g.deck_len(0), before + 2);
    let p0 = player(&g, 0);
    assert_eq!(names(&p0["deck"]).last().map(|s| s.as_str()), Some("Pedro Madrigal - Family Patriarch"), "on the bottom");
}

/// Wreck-It Ralph - Raging Wrecker: "POWERED UP This character gets +1 ¤ for each card under him.
/// WHO'S COMIN' WITH ME? When this character is banished, banish all characters with ¤ equal to
/// or less than the ¤ he had in play." (damage_rules.py `damage_banish_stat_group`: the limit is
/// expressions.py `source_stat`, the departure snapshot's `source_strength` once he is gone, rule
/// 6.7.7; every character in play at or under it leaves, both players'.) It used to deal 1 damage
/// to every character instead. Here he is banished to pay Lonely Grave's cost with 1 card under
/// him: ¤ 4, so the 4s and under go, his own player's too, and the 5s stay.
#[test]
fn wreck_it_ralph_banishes_characters_up_to_the_strength_he_had_in_play() {
    let db = db();
    let ralph = card(&db, "Wreck-It Ralph - Raging Wrecker");
    let grave = card(&db, "Lonely Grave");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let soldiers = card(&db, "Card Soldiers - Full Deck");
    let bagheera = card(&db, "Bagheera - Cautious Explorer");
    let copper = card(&db, "Copper - Creative Storyteller");
    let carl = card(&db, "Carl Fredricksen - Wilderness Guide");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let lg = g.test_spawn(0, grave, false, false).unwrap();
    let r = g.test_spawn(0, ralph, false, false).unwrap();
    g.test_put_under(r, 1);
    assert_eq!(g.test_strength(r), 4, "3 + 1 for the card under him");
    let mine = g.test_spawn(0, abuelita, false, false).unwrap();
    let big = g.test_spawn(0, soldiers, false, false).unwrap();
    let equal = g.test_spawn(1, bagheera, false, false).unwrap();
    let small = g.test_spawn(1, copper, false, false).unwrap();
    let theirs = g.test_spawn(1, carl, false, false).unwrap();
    g.apply(activation_of(&g, lg).expect("HAUNTING PRESENCE can be used"));
    drive(&mut g, &[Move::Choose(r as u16)]);
    assert!(!g.test_in_play(r), "Ralph pays the cost");
    assert!(!g.test_in_play(mine) && !g.test_in_play(equal) && !g.test_in_play(small), "¤ 3, 4 and 2 are banished");
    assert!(g.test_in_play(big) && g.test_in_play(theirs), "¤ 5 stays");
    assert_eq!(g.test_damage_of(big), 0, "no damage is dealt");
    assert_eq!(g.test_damage_of(theirs), 0);
    let (p0, p1) = (player(&g, 0), player(&g, 1));
    assert_eq!(count_of(&p0["discard"], "Wreck-It Ralph - Raging Wrecker"), 1);
    assert_eq!(count_of(&p0["discard"], "Hen Wen's Visions"), 1, "the card that was under him");
    assert_eq!(count_of(&p0["discard"], "Abuelita - Loving Grandmother"), 1);
    assert_eq!(count_of(&p1["discard"], "Bagheera - Cautious Explorer"), 1);
    assert_eq!(count_of(&p1["discard"], "Copper - Creative Storyteller"), 1);
    // With nothing under him he had ¤ 3: Bagheera (¤ 4) stays.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let lg = g.test_spawn(0, grave, false, false).unwrap();
    let r = g.test_spawn(0, ralph, false, false).unwrap();
    let equal = g.test_spawn(1, bagheera, false, false).unwrap();
    let small = g.test_spawn(1, copper, false, false).unwrap();
    g.apply(activation_of(&g, lg).unwrap());
    drive(&mut g, &[Move::Choose(r as u16)]);
    assert!(g.test_in_play(equal), "¤ 4 is more than the 3 he had");
    assert!(!g.test_in_play(small));
}

// ---- Rules fixes B1 to B3 (November 17, late; r4/rules-check.md). Both engines follow the
// official rules here: a limited ability is used up only when it fully resolved (6.1.1, 6.1.13.2),
// "chosen" is recorded only for text that chooses (1.7.3, 6.1.3), and an effect on every match
// asks for no target (6.1.3, 8.15.2). ----

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// Rapunzel - Escaping the Tower: "Once during your turn, you may discard a card to give this
/// character +1 ◊ and Evasive …". It is an activated ability (1.6.1) whose discard is its cost
/// (1.6.1.2), so using it is discarding: no yes/no follows. Once
/// it has fully resolved it is spent (6.1.1, 6.1.13.2). Rust used to spend it when activated; then
/// (B1, first version) it offered a decline that could be repeated forever.
/// With no card in hand it isn't offered, as the rules require: a cost must be paid in full to use
/// the ability (1.5.2, 4.4.3.4). See docs/RULES-DECISIONS.md.
#[test]
fn b1_a_costless_once_ability_is_used_by_doing_its_first_step() {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Escaping the Tower");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, rapunzel, false, false).unwrap();
    assert!(activations_of(&g, r).is_empty(), "no card to discard: the use would change nothing");
    g.test_hand(0, filler);
    g.test_hand(0, filler);
    let act = activations_of(&g, r);
    assert_eq!(act.len(), 1);
    g.apply(act[0]);
    assert!(!g.legal().as_slice().contains(&Move::Decline), "using it was the yes");
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "a card was discarded");
    assert!(g.test_evasive(r));
    assert!(activations_of(&g, r).is_empty(), "fully resolved: spent for this turn");
}

/// The Bitterwood - Underground Forest: "Once during your turn, whenever you move a character with
/// 5 ¤ or more here, you may draw a card." The trigger is added to the bag every time and checks
/// its limit when it resolves (6.1.13.2, the Taffyta Muttonfudge example). A declined first one
/// doesn't use it up; the second draws; the third resolves with no effect. Rust used to count
/// the use when it queued the trigger, so the second never reached the bag.
#[test]
fn b1_declined_once_per_turn_trigger_is_not_used_up() {
    let db = db();
    let forest = card(&db, "The Bitterwood - Underground Forest");
    let big = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let loc = g.test_spawn(0, forest, false, false).unwrap();
    let chars: Vec<u8> = (0..3).map(|_| g.test_spawn(0, big, false, false).unwrap()).collect();
    assert!(g.test_strength(chars[0]) >= 5);
    g.apply(Move::Relocate { character: chars[0], location: loc });
    drive(&mut g, &[Move::Decline]);
    assert_eq!(g.hand_len(0), 0, "declined: no card drawn");
    g.apply(Move::Relocate { character: chars[1], location: loc });
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "the declined trigger didn't use the ability up");
    g.apply(Move::Relocate { character: chars[2], location: loc });
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "fully resolved once this turn: no effect");
}

/// Pongo - Determined Father: "Once per turn, you may pay 2 ⬡ to reveal the top card of your deck.
/// If it's a character card, put it into your hand. Otherwise, put it on the bottom of your deck."
/// Using it is choosing to pay (8.4.1): with 1 ink that use would be a declined payment (6.1.4.1)
/// that changes nothing, so it isn't offered; with more it pays at once, no yes/no. A miss that
/// goes to the bottom performed the "otherwise" half: fully resolved, spent.
#[test]
fn b1_pongo_is_used_by_paying_and_a_miss_spends_it() {
    let db = db();
    let pongo = card(&db, "Pongo - Determined Father");
    let item = card(&db, "Lonely Grave");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck = vec![item];
    deck.extend(deck_of(filler));
    let other = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &other], [&[], &[]], 0);
    g.test_ink(0, 1);
    let p = g.test_spawn(0, pongo, false, false).unwrap();
    assert!(activations_of(&g, p).is_empty(), "1 ink: the payment can't be made");
    g.test_ink(0, 6);
    g.apply(activations_of(&g, p)[0]);
    assert!(!g.legal().as_slice().contains(&Move::Decline), "using it was the choice to pay");
    settle(&mut g);
    assert_eq!(g.ink_ready(0), 4, "paid 2");
    assert_eq!(g.hand_len(0), 0, "an item: not taken");
    assert!(activations_of(&g, p).is_empty(), "the miss went to the bottom: fully resolved");
}

/// The Claw: "⟳, 2 ⬡, Banish one of your characters — Return chosen opposing character to their
/// player's hand." Only the returned character is chosen; the banished one isn't (1.7.3, 6.1.3).
/// Lonely Grave's "Banish chosen character of yours" does choose.
#[test]
fn b2_a_banish_cost_is_chosen_only_when_the_text_says_chosen() {
    let db = db();
    let claw = card(&db, "The Claw");
    let grave = card(&db, "Lonely Grave");
    let mine = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let c = g.test_spawn(0, claw, false, false).unwrap();
    let paid = g.test_spawn(0, mine, false, false).unwrap();
    let theirs = g.test_spawn(1, mine, false, false).unwrap();
    g.apply(activations_of(&g, c)[0]);
    settle(&mut g);
    assert!(!g.test_in_play(paid) && !g.test_in_play(theirs), "cost paid, target returned");
    // (This engine doesn't record the effect's own target pick as chosen yet; only the cost is
    // checked here.)
    assert!(
        !g.test_chosen_this_turn().iter().any(|(s, c)| *s == paid && *c == mine),
        "the character banished to pay \"one of your characters\" isn't chosen"
    );

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let gr = g.test_spawn(0, grave, false, false).unwrap();
    let paid = g.test_spawn(0, mine, false, false).unwrap();
    g.apply(activations_of(&g, gr)[0]);
    settle(&mut g);
    assert!(!g.test_in_play(paid));
    assert_eq!(g.test_chosen_this_turn().iter().map(|(s, _)| *s).collect::<Vec<_>>(), vec![paid]);
}

/// Mor'du - Savage Cursed Prince: "When you play this character, exert all your characters not
/// named Mor'du." Every match is exerted and nothing is chosen (6.1.3, 8.15.2): no target is asked
/// for and no "chosen" is recorded. Rust used to ask for a placeholder target first.
#[test]
fn b3_exert_all_asks_for_no_target() {
    let db = db();
    let mordu = card(&db, "Mor'du - Savage Cursed Prince");
    let mine = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mordu], &[]], 0);
    g.test_ink(0, 9);
    let a = g.test_spawn(0, mine, false, false).unwrap();
    let b = g.test_spawn(0, mine, false, false).unwrap();
    play(&mut g, mordu);
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        assert_eq!(moves.len(), 1, "no choice to make: {moves:?}");
        g.apply(moves[0]);
    }
    assert!(g.is_settled());
    assert!(g.test_exerted(a) && g.test_exerted(b), "every match is exerted");
    assert!(g.test_chosen_this_turn().is_empty(), "nothing chosen");
}

/// Merlin's Shop and Smithy - Magical Market: "Once during your turn, whenever a character moves
/// here, draw a card and gain 1 lore." With an empty deck no card is drawn, so the ability didn't
/// fully resolve (6.1.1) and the next move here resolves it again.
#[test]
fn b1_a_draw_from_an_empty_deck_is_not_a_full_resolution() {
    let db = db();
    let shop = card(&db, "Merlin's Shop and Smithy - Magical Market");
    let big = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let empty: Vec<u16> = Vec::new();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&empty, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let loc = g.test_spawn(0, shop, false, false).unwrap();
    let a = g.test_spawn(0, big, false, false).unwrap();
    let b = g.test_spawn(0, big, false, false).unwrap();
    g.apply(Move::Relocate { character: a, location: loc });
    settle(&mut g);
    assert_eq!(g.lore(0), 1);
    g.apply(Move::Relocate { character: b, location: loc });
    settle(&mut g);
    assert_eq!(g.lore(0), 2, "nothing drawn the first time: not fully resolved");
}

// ---- Review round (November 17, night): the costless "once" abilities, "doing as much as you
// can", Chief Tui's top, the batch effects, and limits that belong to the card, not its slot. ----

/// HeiHei - At the Crosswalk: "Once during your turn, if this character is at a location, you may
/// move him to another location for free. If you do, gain 1 lore." Away from a location the effect
/// doesn't apply (6.1.16.2), so it isn't offered. At a location with nowhere else to go the move
/// can't be made, and it isn't offered either, as the rules require: the move is the activated
/// ability's cost (1.6.1, 1.6.1.2), which must be payable in full (1.5.2, 4.4.3.4; see
/// docs/RULES-DECISIONS.md). It used to be offered there, a use that changed nothing.
#[test]
fn b1_heihei_is_offered_only_at_a_location_with_another_to_go_to() {
    let db = db();
    let heihei = card(&db, "HeiHei - At the Crosswalk");
    let place = card(&db, "Merlin's Shop and Smithy - Magical Market");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let h = g.test_spawn(0, heihei, false, false).unwrap();
    let first = g.test_spawn(0, place, false, false).unwrap();
    assert!(activations_of(&g, h).is_empty(), "not at a location: the effect doesn't apply");
    g.apply(Move::Relocate { character: h, location: first });
    settle(&mut g);
    assert_eq!(g.test_at(h), first);
    assert!(activations_of(&g, h).is_empty(), "no other location to move to");
    let second = g.test_spawn(0, place, false, false).unwrap();
    let lore = g.lore(0);
    let act = activations_of(&g, h);
    assert_eq!(act.len(), 1);
    g.apply(act[0]);
    assert!(!g.legal().as_slice().contains(&Move::Decline), "using it was the yes");
    settle(&mut g);
    assert_eq!(g.test_at(h), second, "moved to the other location");
    assert!(g.lore(0) >= lore + 1, "gained 1 lore (and the Shop's own lore)");
    assert!(activations_of(&g, h).is_empty(), "fully resolved: spent");
}

/// Four "Once during your turn, you may [A] …" abilities
/// whose first step [A] is not an ink payment: Angel - Experiment 624 ("you may choose and discard
/// a card to deal 2 damage to chosen character"), Goliath - Transformed Warrior ("you may choose and
/// discard a card. If you do, move up to 2 damage …"), Rapunzel - Escaping the Tower ("you may
/// discard a card to give this character …") and Carl's House - Flying High ("you may move chosen
/// character from here to another location for free. If you do, gain 1 lore."). They are activated
/// abilities (1.6.1): "a cost and an effect that occurs if that cost is paid" (1.6.1.2), [A] being
/// the cost, which must be paid in full to use the ability (1.5.2, 4.4.3.4). So each is offered only
/// while [A] can be done (docs/RULES-DECISIONS.md).
#[test]
fn four_abilities_need_their_cost_payable_to_be_used() {
    let db = db();
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    for name in ["Angel - Experiment 624", "Goliath - Transformed Warrior", "Rapunzel - Escaping the Tower"] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 9);
        let me = g.test_spawn(0, card(&db, name), false, false).unwrap();
        g.test_spawn(1, card(&db, "Abigail Callaghan - Seasoned Test Pilot"), false, false).unwrap();
        assert!(activations_of(&g, me).is_empty(), "{name}: no card to discard, not offered (pending ruling)");
        g.test_hand(0, filler);
        assert_eq!(activations_of(&g, me).len(), 1, "{name}: a card to discard, offered");
    }
    let house = card(&db, "Carl's House - Flying High");
    let place = card(&db, "Zootopia - Tundratown");
    let walker = card(&db, "Big Nose - Lovesick Poet");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let h = g.test_spawn(0, house, false, false).unwrap();
    let w = g.test_spawn(0, walker, false, false).unwrap();
    assert!(activations_of(&g, h).is_empty(), "no character here, no other location: not offered");
    g.apply(Move::Relocate { character: w, location: h });
    settle(&mut g);
    assert_eq!(g.test_at(w), h);
    assert!(activations_of(&g, h).is_empty(), "a character here, no other location: not offered (pending ruling)");
    let other = g.test_spawn(0, place, false, false).unwrap();
    assert_eq!(activations_of(&g, h).len(), 1, "a character here and another location: offered");
    g.apply(Move::Relocate { character: w, location: other });
    settle(&mut g);
    assert!(activations_of(&g, h).is_empty(), "no character here: not offered (pending ruling)");
}

/// Chief Tui - Weaving a Tale: "Once during your turn, whenever a card is put into your inkwell,
/// look at the top card of your deck. You may put it on either the top or the bottom of your
/// deck." Putting it back on top changes nothing, the same as declining the "may" (6.1.4): not
/// fully resolved (6.1.1), so the next card into the inkwell resolves it again. The bottom is a
/// full resolution, and a third card then resolves with no effect (6.1.13.2).
#[test]
fn b1_chief_tui_top_keeps_it_and_bottom_spends_it() {
    let db = db();
    let tui = card(&db, "Chief Tui - Weaving a Tale");
    let jump = card(&db, "One Jump Ahead");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[jump, filler, jump], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, tui, false, false).unwrap();
    play(&mut g, jump);
    drive(&mut g, &[Move::Choose(0)]);
    assert!(g.is_settled());
    let ink_at = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Ink(i) if g.hand_card(0, *i) == filler)).unwrap();
    g.apply(ink_at);
    assert!(!g.is_settled(), "put back on top: not fully resolved, so it resolves again");
    let deck_before = g.deck_len(0);
    drive(&mut g, &[Move::Choose(1)]);
    assert_eq!(g.deck_len(0), deck_before, "the card went to the bottom");
    play(&mut g, jump);
    for _ in 0..8 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        assert!(!moves.contains(&Move::Choose(1)), "spent: no top-or-bottom choice: {moves:?}");
        g.apply(moves[0]);
    }
    assert!(g.is_settled());
}

/// Ariel - Ethereal Voice: "Once during your turn, whenever you play a song, if there's a card
/// under this character, you may draw a card." A false "if" resolves with no effect (6.2.4): not
/// fully resolved, so the next song resolves it.
#[test]
fn b1_a_false_if_on_a_once_trigger_does_not_use_it_up() {
    let db = db();
    let ariel = card(&db, "Ariel - Ethereal Voice");
    let song = card(&db, "But I'm Much Faster");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, song, song], &[]], 0);
    g.test_ink(0, 9);
    let a = g.test_spawn(0, ariel, false, false).unwrap();
    play(&mut g, song);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 2, "nothing under Ariel: no draw");
    g.test_put_under(a, 1);
    play(&mut g, song);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 2, "the false \"if\" didn't use it up: drew 1 for the song played");
    play(&mut g, song);
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "fully resolved once this turn: no effect (only the song left the hand)");
}

/// Norton Nimnul - Misanthropic Genius: "Once during your turn, whenever you play an item, chosen
/// opposing character gets -2 ¤ this turn." With no opposing character there is no legal choice and
/// the effect resolves with no effect (1.7.7): not fully resolved, so the next item resolves it.
#[test]
fn b1_no_legal_target_does_not_use_it_up() {
    let db = db();
    let norton = card(&db, "Norton Nimnul - Misanthropic Genius");
    let potato = card(&db, "Potato");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[potato, potato, potato], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, norton, false, false).unwrap();
    play(&mut g, potato);
    settle(&mut g);
    let f = g.test_spawn(1, foe, false, false).unwrap();
    let strength = g.test_strength(f);
    play(&mut g, potato);
    settle(&mut g);
    assert_eq!(g.test_strength(f), strength - 2, "no target the first time: not used up");
    play(&mut g, potato);
    settle(&mut g);
    assert_eq!(g.test_strength(f), strength - 2, "fully resolved once: the third item does nothing");
}

/// Effects on every match choose nothing (6.1.3, 1.7.3): "Put 1 damage counter on each opposing
/// character" (Malicious, Mean, and Scary), "Banish all items" (I Find 'Em, I Flatten 'Em), and
/// Demona's "exert all opposing characters", which sits in a block before her draw. Rust used to
/// stop each on a placeholder target pick; Python gives them no target step.
#[test]
fn b3_damage_banish_and_exert_on_every_match_ask_for_no_target() {
    let db = db();
    let scary = card(&db, "Malicious, Mean, and Scary");
    let flatten = card(&db, "I Find 'Em, I Flatten 'Em");
    let demona = card(&db, "Demona - Scourge of the Wyvern Clan");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let item = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let no_choice = |g: &mut Game| {
        for _ in 0..16 {
            if g.is_settled() {
                break;
            }
            let moves = g.legal().as_slice().to_vec();
            assert_eq!(moves.len(), 1, "no choice to make: {moves:?}");
            g.apply(moves[0]);
        }
        assert!(g.is_settled());
    };

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scary], &[]], 0);
    g.test_ink(0, 9);
    let foes: Vec<u8> = (0..3).map(|_| g.test_spawn(1, foe, false, false).unwrap()).collect();
    play(&mut g, scary);
    no_choice(&mut g);
    assert!(foes.iter().all(|f| g.test_damage_of(*f) == 1), "each opposing character");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[flatten], &[]], 0);
    g.test_ink(0, 9);
    let items: Vec<u8> = (0..3).map(|k| g.test_spawn((k % 2) as u8, item, false, false).unwrap()).collect();
    play(&mut g, flatten);
    no_choice(&mut g);
    assert!(items.iter().all(|i| !g.test_in_play(*i)), "all items");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[demona], &[]], 0);
    g.test_ink(0, 9);
    let foes: Vec<u8> = (0..2).map(|_| g.test_spawn(1, foe, false, false).unwrap()).collect();
    play(&mut g, demona);
    no_choice(&mut g);
    assert!(foes.iter().all(|f| g.test_exerted(*f)), "every opposing character exerted");
    assert!(g.test_chosen_this_turn().is_empty(), "nothing chosen");
}

/// Upgraded Chem Purse: "⟳, 1 ⬡, Banish one of your other items — …". The item banished to pay
/// isn't chosen (1.7.3, 6.1.3).
#[test]
fn b2_upgraded_chem_purse_cost_is_not_chosen() {
    let db = db();
    let purse = card(&db, "Upgraded Chem Purse");
    let item = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let p = g.test_spawn(0, purse, false, false).unwrap();
    let paid = g.test_spawn(0, item, false, false).unwrap();
    g.apply(activations_of(&g, p)[0]);
    settle(&mut g);
    assert!(!g.test_in_play(paid), "the cost was paid");
    assert!(g.test_chosen_this_turn().is_empty(), "nothing chosen");
}

/// A limit belongs to the card, not to the place it held: each ability checks only whether it has
/// fully resolved itself (6.1.13.2; Python keys `resolved_counts` by the card's uid). A Pongo that
/// has used its once leaves play to pay The Claw's cost; a new Pongo put where it was can use its
/// own. Rust kept the record by slot, so the new card inherited it.
#[test]
fn b1_a_new_card_does_not_inherit_a_spent_once() {
    let db = db();
    let pongo = card(&db, "Pongo - Determined Father");
    let claw = card(&db, "The Claw");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let p = g.test_spawn(0, pongo, false, false).unwrap();
    g.apply(activations_of(&g, p)[0]);
    settle(&mut g);
    assert!(activations_of(&g, p).is_empty(), "spent");
    let c = g.test_spawn(0, claw, false, false).unwrap();
    g.test_spawn(1, foe, false, false).unwrap();
    g.apply(activations_of(&g, c)[0]);
    settle(&mut g);
    assert!(!g.test_in_play(p), "Pongo paid The Claw's cost");
    let q = g.test_spawn(0, pongo, false, false).unwrap();
    assert_eq!(q, p, "the new Pongo takes the freed place");
    assert_eq!(activations_of(&g, q).len(), 1, "its own once is unused");
}

/// Lenny - Toy Binoculars: "Once during your turn, whenever you play an action, you may ready this
/// character." Readying him while he is ready changes nothing (6.1.1): not fully resolved, so after
/// he quests the next action readies him.
#[test]
fn b1_readying_a_ready_character_does_not_use_it_up() {
    let db = db();
    let lenny = card(&db, "Lenny - Toy Binoculars");
    let scout = card(&db, "Scout Ahead");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scout, scout], &[]], 0);
    g.test_ink(0, 9);
    let l = g.test_spawn(0, lenny, false, false).unwrap();
    play(&mut g, scout);
    settle(&mut g);
    assert!(!g.test_exerted(l));
    g.apply(Move::Quest(l));
    settle(&mut g);
    assert!(g.test_exerted(l), "quested");
    play(&mut g, scout);
    settle(&mut g);
    assert!(!g.test_exerted(l), "the first use changed nothing, so this one readies him");
}

/// Peter Pan's Shadow - Not Sewn On, TIPTOE: "Your other characters with Rush gain Evasive."
/// Whether a character has Rush depends only on what gives or takes away Rush (8.1.1, 8.9.1, 6.4.1;
/// engine.py `keywords(only='Rush')`, whose `_continuous(keyword='Rush')` skips rules that don't
/// grant Rush before testing their scope and filter). Rust worked out every keyword to test Rush,
/// so each TIPTOE's "with Rush" re-tested every TIPTOE in play: with two Shadows that doubled at
/// each of 32 nested levels, and corpus-r2/c02160 and c09263 ran past the 600-second watchdog.
/// The answers stay the same: Rush gains Evasive, no Rush (or Rush lost to Flash - Efficient
/// Clerk) doesn't.
#[test]
fn two_shadows_test_rush_without_working_out_every_keyword() {
    let db = db();
    let shadow = card(&db, "Peter Pan's Shadow - Not Sewn On");
    let owl = card(&db, "Archimedes - Messenger Owl");
    let plain = card(&db, "Aurora - Regal Princess");
    let flash = card(&db, "Flash - Efficient Clerk");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let s1 = g.test_spawn(0, shadow, false, false).unwrap();
    let s2 = g.test_spawn(0, shadow, false, false).unwrap();
    let o = g.test_spawn(0, owl, false, false).unwrap();
    let p = g.test_spawn(0, plain, false, false).unwrap();
    let (tx, rx) = std::sync::mpsc::channel();
    std::thread::spawn(move || {
        let before = [g.test_evasive(o), g.test_evasive(p), g.test_evasive(s1), g.test_evasive(s2)];
        let moves = g.legal().as_slice().len();
        g.test_spawn(1, flash, false, false).unwrap();
        let after = [g.test_evasive(o), g.test_evasive(p), g.test_evasive(s1), g.test_evasive(s2)];
        tx.send((before, after, moves)).unwrap();
    });
    let (before, after, moves) =
        rx.recv_timeout(std::time::Duration::from_secs(20)).expect("keyword tests did not finish in 20 seconds");
    assert_eq!(before, [true, false, true, true], "owl with Rush gains Evasive; Aurora doesn't; Shadows print it");
    assert_eq!(after, [false, false, true, true], "Flash takes Rush, so the owl no longer gains Evasive");
    assert!(moves > 0);
}

/// The lore a card in play shows in the summary ("…|s0w4l2" ends in its lore).
fn board_lore(g: &Game, p: usize, prefix: &str) -> i64 {
    let entry = names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(prefix)).expect("on the board");
    entry.rsplit('l').next().unwrap().parse().unwrap()
}

/// Don Karnage - Debonair Pirate, SO SUAVE: "While this character is exerted, each opposing
/// damaged character gets -1 ◊." Only a character card in play is a character (rules 5.3.1,
/// 5.6.1), so a damaged opposing location keeps its ◊. engine.py `_continuous` limits a friendly,
/// opposing, "here" or same-location rule to `rule.get('type', 'Character')`; Rust read a rule
/// that names no type as covering every card.
#[test]
fn so_suave_skips_damaged_locations() {
    let db = db();
    let karnage = card(&db, "Don Karnage - Debonair Pirate");
    let lair = card(&db, "Leviathan's Lair - Dangerous Ground");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, karnage, true, false).unwrap();
    let l = g.test_spawn(1, lair, false, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    g.test_damage(l, 1);
    g.test_damage(f, 1);
    assert_eq!(board_lore(&g, 1, "Abigail Callaghan"), 0, "the damaged character gets -1 ◊");
    assert_eq!(board_lore(&g, 1, "Leviathan's Lair"), 2, "the damaged location keeps its 2 ◊");
}

/// Sprout - Experiment 509, BOTANICAL EVIL: "you may choose and discard an Alien character card or
/// a location card from your hand. If you do, deal 2 damage to chosen character." Python
/// `card_matches` ANDs a filter's `any_of` with its other keys; Rust's card test ignored `any_of`,
/// so any card in hand could be discarded (and The Queen - Conceited Ruler discarded any card for
/// "a Princess or Queen character card").
#[test]
fn any_of_limits_the_cards_a_hand_choice_takes() {
    let db = db();
    let sprout = card(&db, "Sprout - Experiment 509");
    let plain = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sprout, plain], &[]], 0);
    g.test_ink(0, 5);
    let f = g.test_spawn(1, plain, false, false).unwrap();
    play(&mut g, sprout);
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        g.apply(m);
    }
    assert!(g.is_settled());
    assert_eq!(g.hand_len(0), 1, "no Alien character or location card to discard");
    assert_eq!(g.test_damage_of(f), 0, "so no damage");
}

/// Mulan - Resourceful Recruit, RIGOROUS TRAINING: "Whenever this character quests, gain lore equal
/// to her ¤, to a maximum of 6 lore." Her ¤ is her current one, every modifier counted (6.6.1);
/// expressions.py `source_stat` reads engine.py `stat`. Rust read her printed ¤ plus this turn's
/// modifiers, so Lumiere - Fiery Friend's "+1 ¤" was missed.
#[test]
fn source_stat_reads_the_current_strength() {
    let db = db();
    let mulan = card(&db, "Mulan - Resourceful Recruit");
    let lumiere = card(&db, "Lumiere - Fiery Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    g.test_spawn(0, lumiere, false, false).unwrap();
    assert_eq!(g.test_strength(m), 2);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert_eq!(g.lore(0), 2, "her 2 ¤ (0 ◊ from questing)");
}

/// I'm Never Not by Your Side: "Remove up to 4 damage total from any number of your characters.
/// You gain 1 lore for each 1 damage removed this way." (linked_rules.py `linked_heal_spread`:
/// an amount for each character, at most its damage and the total left, then finish.) Rust
/// treated it as a heal with no target and removed nothing.
#[test]
fn im_never_not_by_your_side_spreads_four_damage_removed() {
    let db = db();
    let song = card(&db, "I'm Never Not by Your Side");
    let ally = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 5);
    let a = g.test_spawn(0, ally, false, false).unwrap();
    let b = g.test_spawn(0, ally, false, false).unwrap();
    g.test_damage(a, 2);
    g.test_damage(b, 3);
    play(&mut g, song);
    let pick = |s: u8, n: u16| Move::Choose(s as u16 | n << 8);
    for _ in 0..8 {
        if g.legal().as_slice().contains(&pick(a, 2)) {
            break;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    g.apply(pick(a, 2));
    let moves = g.legal().as_slice().to_vec();
    assert!(moves.contains(&pick(b, 2)) && !moves.contains(&pick(b, 3)), "at most the 2 still left: {moves:?}");
    assert!(!moves.contains(&pick(a, 0)), "each character once");
    g.apply(pick(b, 2));
    g.apply(Move::Decline);
    settle(&mut g);
    assert_eq!((g.test_damage_of(a), g.test_damage_of(b)), (0, 1));
    assert_eq!(g.lore(0), 4, "1 lore for each 1 damage removed");
}

/// Chief Bogo - Calling the Shots, DEPUTIZE: "Your other characters gain the Detective
/// classification." A granted classification is one the character has, so Nick Wilde - Providing
/// Backup ("While you have another Detective character in play, this character gains Support")
/// counts them (classification_rules.py `classifications`, read by `_pr_definition_matches`).
/// Rust tested printed classifications only.
#[test]
fn granted_classifications_count_in_filters() {
    let db = db();
    let bogo = card(&db, "Chief Bogo - Calling the Shots");
    let nick = card(&db, "Nick Wilde - Providing Backup");
    let ally = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, bogo, false, false).unwrap();
    let n = g.test_spawn(0, nick, false, false).unwrap();
    let a = g.test_spawn(0, ally, false, false).unwrap();
    g.apply(Move::Quest(n));
    // Support asks for another character: Chief Bogo (choice 0) or Abigail (choice 1).
    assert!(!g.is_settled(), "Nick has Support: Abigail is a Detective now");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1), Move::Decline]);
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.test_strength(a), 7 + 3, "Nick's 3 ¤ added to Abigail's");
}

/// Magical Hunny Staff: "you may pay 1 ⬡ to give chosen character of yours the Hunny
/// classification until the start of your next turn" and "⟳, 2 ⬡ — Chosen Hunny character of
/// yours gains Evasive until the start of your next turn". The timed classification
/// (classification_rules.py `_base_classifications`) makes the character a Hunny character for
/// the second ability; Rust dropped it. It ends at the start of the player's next turn.
#[test]
fn a_timed_classification_counts_until_it_ends() {
    let db = db();
    let staff = card(&db, "Magical Hunny Staff");
    let ally = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let st = g.test_spawn(0, staff, false, false).unwrap();
    let a = g.test_spawn(0, ally, false, false).unwrap();
    // The staff's usable abilities are listed in printed order (GIFT OF THE HIVE first; once
    // used it is no longer listed, and SPELL OF SWIFTNESS is the last one).
    let swiftness = |g: &Game| activations_of(g, st).last().copied().unwrap();
    g.apply(activations_of(&g, st)[0]);
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        g.apply(m);
    }
    g.apply(swiftness(&g));
    settle(&mut g);
    assert!(g.test_evasive(a), "a Hunny character of yours: it gains Evasive");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_evasive(a), "both end at the start of the player's next turn");
    g.test_ink(0, 5);
    let n = activations_of(&g, st).len();
    assert_eq!(n, 2, "both abilities usable again");
    g.apply(swiftness(&g));
    settle(&mut g);
    assert!(!g.test_evasive(a), "no longer a Hunny character");
}

// ---- Playing cards from other zones (round 5, play-from-zones). ----

/// Max Goof - Chart Topper: "Whenever this character quests, you may play a song card with cost 4
/// or less from your discard for free, then put it on the bottom of your deck instead of into your
/// discard." The song resolved and then went into the discard anyway. "Instead of" is a
/// replacement effect (rule 6.5); play_rules.py `cleanup_bottom`, `route_play_cleanup`
/// (corpus-r2/c03412). Lady Tremaine - Sinister Socialite has the same instruction.
#[test]
fn max_goof_puts_the_song_he_played_on_the_bottom_of_the_deck() {
    let db = db();
    let max = card(&db, "Max Goof - Chart Topper");
    let song = card(&db, "If I Didn't Have You");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, max, false, false).unwrap();
    g.test_discard(0, song);
    g.apply(Move::Quest(m));
    settle(&mut g);
    let me = player(&g, 0);
    assert_eq!(count_of(&me["discard"], "If I Didn't Have You"), 0, "not into the discard");
    assert_eq!(names(&me["deck"]).last().map(String::as_str), Some("If I Didn't Have You"), "on the bottom of the deck");
    assert_eq!(names(&me["hand"]).len(), 2, "the song resolved: its player drew 2");
}

/// Mother Gothel - Evil as Ever: "During your turn, when you discard this card, you may play this
/// character from your discard. (You pay all costs.)" The ability works from the discard (rule
/// 6.1.12; events.py `_emit` lets the discarded card observe its own event), and was never
/// triggered: only permanents were observers (corpus-r1/c02714).
#[test]
fn mother_gothel_can_be_played_from_the_discard_when_discarded() {
    let db = db();
    let gothel = card(&db, "Mother Gothel - Evil as Ever");
    let plan = card(&db, "Dangerous Plan");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, gothel], &[]], 0);
    g.test_ink(0, 5);
    // Dangerous Plan discards at random; the hint picks her, as in the lockstep harness.
    g.random_hint = Some(Box::new([vec![gothel], vec![]]));
    play(&mut g, plan);
    assert!(!g.is_settled(), "her ability triggered");
    settle(&mut g);
    let me = player(&g, 0);
    assert!(names(&me["board"]).iter().any(|b| b.starts_with("Mother Gothel - Evil as Ever|")), "{me}");
    assert_eq!(me["ready_ink"], 5 - 1 - 2, "Dangerous Plan, then her full cost");
}

/// Rapunzel & Flynn Rider - Unlikely Pair: "During your turn, whenever you discard a character
/// card, you may play that character from your discard." Only the discarded card may be played
/// (play_rules.py `instance_event_field: event_instance`, `exact_instance`); any character in the
/// discard was offered (9 outcome-set mismatches, e.g. corpus-r1/c04799).
#[test]
fn rapunzel_and_flynn_play_only_the_character_just_discarded() {
    let db = db();
    let pair = card(&db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let plan = card(&db, "Dangerous Plan");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, mickey], &[]], 0);
    g.test_ink(0, 10);
    g.test_spawn(0, pair, false, false).unwrap();
    g.test_discard(0, olaf);
    g.random_hint = Some(Box::new([vec![mickey], vec![]]));
    play(&mut g, plan);
    g.apply(Move::Choose(1));
    let picks = g.legal().as_slice().iter().filter(|m| matches!(m, Move::Choose(_))).count();
    assert_eq!(picks, 1, "only Mickey, not Olaf: {:?}", g.legal().as_slice());
}

/// Let's Get Dangerous: "Each player shuffles their deck and then reveals the top card. Each player
/// who reveals a character card may play that character for free." The active player acts first,
/// then the other (rule 6.7.6.1). In the lockstep harness the shuffle follows the Python engine's
/// (`shuffle_hint`): the revealed card can't be compared otherwise, and 25 games diverged on it
/// (corpus-r1/c06258).
#[test]
fn lets_get_dangerous_lets_each_player_play_the_character_revealed() {
    let db = db();
    let song = card(&db, "Let's Get Dangerous");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let mut deck = deck_of(card(&db, "Hen Wen's Visions"));
    deck[20] = mickey;
    deck[30] = olaf;
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_ink(0, 4);
    g.shuffle_hint = Some(Box::new([vec![mickey], vec![olaf]]));
    play(&mut g, song);
    assert_eq!(names(&player(&g, 0)["deck"])[0], "Mickey Mouse - True Friend", "revealed after the shuffle");
    drive(&mut g, &[Move::Choose(0), Move::Choose(0)]);
    let board = |p: usize| names(&player(&g, p)["board"]);
    assert!(board(0).iter().any(|b| b.starts_with("Mickey Mouse - True Friend|")), "{:?}", board(0));
    assert!(board(1).iter().any(|b| b.starts_with("Olaf - Friendly Snowman|")), "{:?}", board(1));
}

/// RULES-CHECK B9. Prophetic Vision: "Shuffle your deck, then reveal the top card. If it's an
/// action card, you may play it for free." An action is in the Play zone while its effect resolves
/// (rules 5.4.1.2, 6.7.1.2, 7.4.1) and its effect never enters the bag (5.4.1.2, 7.7.2); one played
/// while another effect resolves waits until that effect is done, then resolves before any
/// triggered ability (6.7.8, 6.7.8.1; engine.py `action_queue`). Its effect used to be a bag item
/// given priority, and an action played while another was resolving put the earlier card into
/// the discard at once. No Core card made the two differ, so this pins the order: Prophetic Vision
/// finishes and goes to the discard, then Fire the Cannons! resolves (its card in play, not in the
/// discard), and only then Lenny - Toy Binoculars' "whenever you play an action" trigger.
#[test]
fn b9_an_action_played_by_an_action_waits_in_play_and_resolves_before_the_bag() {
    let db = db();
    let vision = card(&db, "Prophetic Vision");
    let cannons = card(&db, "Fire the Cannons!");
    let lenny = card(&db, "Lenny - Toy Binoculars");
    let deck = deck_of(cannons);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[vision], &[]], 0);
    g.test_ink(0, 2);
    let l = g.test_spawn(0, lenny, true, false).unwrap();
    let mufasa = g.test_spawn(1, card(&db, "Mufasa - King of the Pride Lands"), false, false).unwrap();
    play(&mut g, vision);
    // Prophetic Vision's choice: play the revealed Fire the Cannons! for free.
    assert!(g.legal().as_slice().contains(&Move::Choose(0)), "{:?}", g.legal().as_slice());
    g.apply(Move::Choose(0));
    // Fire the Cannons! now chooses its target: Prophetic Vision has finished, Fire the Cannons! is
    // in play, and Lenny's two triggers still wait in the bag.
    let me = player(&g, 0);
    assert_eq!(count_of(&me["discard"], "Prophetic Vision"), 1, "{me}");
    assert_eq!(count_of(&me["discard"], "Fire the Cannons!"), 0, "{me}");
    assert!(g.test_exerted(l), "Lenny's triggers haven't resolved yet");
    g.apply(Move::Choose(mufasa as u16));
    assert_eq!(g.test_damage_of(mufasa), 2, "the action's effect resolved");
    let me = player(&g, 0);
    assert_eq!(count_of(&me["discard"], "Fire the Cannons!"), 1, "{me}");
    assert!(g.test_exerted(l), "then the bag: one trigger for each action played");
    settle(&mut g);
    assert!(!g.test_exerted(l), "Lenny readied");
}

// ---- Round 5 review: the exact card, deck origins, discard-zone triggers, bag order. ----

/// Rules 6.1.11 and 6.1.11.1: "this character" and "that character" are one particular card; once
/// it has left the discard the instruction "fails and resolves with no effect, even if there are
/// other cards whose full name matches". Rapunzel & Flynn Rider - Unlikely Pair quests and CLEVER
/// SWAP discards Mother Gothel - Evil as Ever while an older Gothel is already in the discard: both
/// MUMMY'S BACK and FRESH START trigger for the new copy, which one of them plays; the other plays
/// nothing (play_rules.py `exact_instance`). The card-id approximation played both Gothels.
#[test]
fn an_exact_card_never_stands_for_another_copy_in_the_discard() {
    let db = db();
    let pair = card(&db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let gothel = card(&db, "Mother Gothel - Evil as Ever");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[gothel], &[]], 0);
    g.test_ink(0, 10);
    let r = g.test_spawn(0, pair, false, false).unwrap();
    g.test_discard(0, gothel);
    g.apply(Move::Quest(r));
    // CLEVER SWAP: draw (yes), then discard the Gothel from the hand (index 0); then both triggers,
    // each accepted.
    drive(&mut g, &[Move::Choose(1), Move::Choose(0)]);
    let me = player(&g, 0);
    let on_board = names(&me["board"]).iter().filter(|b| b.starts_with("Mother Gothel - Evil as Ever|")).count();
    assert_eq!(on_board, 1, "only the copy just discarded: {me}");
    assert_eq!(count_of(&me["discard"], "Mother Gothel - Evil as Ever"), 1, "the older copy stays: {me}");
    assert_eq!(me["ready_ink"], 10 - 2, "one Gothel paid for: {me}");
}

/// Mother Gothel - Evil as Ever: "During your turn, when you discard this card, …". Discarded on
/// the opponent's turn (Sudden Chill: "Each opponent chooses and discards a card") she doesn't
/// trigger; nor does Look What You've Done ("During your turn, when you discard this card, you may
/// play it from your discard").
#[test]
fn discard_zone_abilities_need_their_own_turn() {
    let db = db();
    let chill = card(&db, "Sudden Chill");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for name in ["Mother Gothel - Evil as Ever", "Look What You've Done"] {
        let mine = card(&db, name);
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mine], &[chill]], 1);
        g.test_ink(0, 5);
        g.test_ink(1, 2);
        play(&mut g, chill);
        assert_eq!(g.to_move(), 0, "player 0 chooses the card to discard");
        g.apply(Move::Choose(0));
        assert!(g.is_settled(), "{name}: nothing triggered on the opponent's turn");
        assert_eq!(count_of(&player(&g, 0)["discard"], name), 1);
    }
}

/// Two Mother Gothels discarded together (You Broke My Smolder: "Discard your hand. Draw 2
/// cards.") each trigger, and each plays its own card.
#[test]
fn two_gothels_discarded_together_each_play_themselves() {
    let db = db();
    let smolder = card(&db, "You Broke My Smolder");
    let gothel = card(&db, "Mother Gothel - Evil as Ever");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smolder, gothel, gothel], &[]], 0);
    g.test_ink(0, 5);
    play(&mut g, smolder);
    settle(&mut g);
    let me = player(&g, 0);
    let on_board = names(&me["board"]).iter().filter(|b| b.starts_with("Mother Gothel - Evil as Ever|")).count();
    assert_eq!(on_board, 2, "{me}");
    assert_eq!(count_of(&me["discard"], "Mother Gothel - Evil as Ever"), 0, "{me}");
    assert_eq!(me["ready_ink"], 0, "{me}");
}

/// Look What You've Done: "Deal 2 damage to chosen character. During your turn, when you discard
/// this card, you may play it from your discard. (You pay all costs.)" The second sentence is a
/// triggered ability that works from the discard (rules 6.1.12, 1.6.1); the catalog had compiled it
/// into the action's own effect, so discarding it did nothing (rules_catalog.py
/// `_sentence_sequence` now leaves it to play_rules.py, which keeps both programs).
#[test]
fn look_what_youve_done_can_be_played_from_the_discard_when_discarded() {
    let db = db();
    let lwyd = card(&db, "Look What You've Done");
    let plan = card(&db, "Dangerous Plan");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, lwyd], &[]], 0);
    g.test_ink(0, 3);
    let mufasa = g.test_spawn(1, card(&db, "Mufasa - King of the Pride Lands"), false, false).unwrap();
    g.random_hint = Some(Box::new([vec![lwyd], vec![]]));
    play(&mut g, plan);
    assert!(!g.is_settled(), "its discard ability triggered");
    settle(&mut g);
    assert_eq!(g.test_damage_of(mufasa), 2, "played from the discard, it resolved");
    let me = player(&g, 0);
    assert_eq!(count_of(&me["discard"], "Look What You've Done"), 1, "then back to the discard: {me}");
    assert_eq!(me["ready_ink"], 0, "Dangerous Plan, then its full cost: {me}");
}

/// The Torn Corner: "When this card is put into your discard from your deck, if you have an item
/// named Rivera Family Photo in play, you may play this card from your discard for free." Héctor
/// Rivera - Worldwide Sensation's BIG HIT puts the rest of the top 3 into the discard from the deck
/// (reveal_rules.py `_to_discard(..., 'deck')`); only milled cards recorded the deck as their origin.
#[test]
fn the_torn_corner_triggers_when_a_look_puts_it_into_the_discard() {
    let db = db();
    let hector = card(&db, "Héctor Rivera - Worldwide Sensation");
    let photo = card(&db, "Rivera Family Photo");
    let corner = card(&db, "The Torn Corner");
    let mut deck = deck_of(card(&db, "Mickey Mouse - True Friend"));
    deck[0] = corner;
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, hector, false, false).unwrap();
    g.test_spawn(0, photo, false, false).unwrap();
    g.apply(Move::Quest(h));
    settle(&mut g);
    assert!(board_has(&g, 0, "The Torn Corner|"), "{}", player(&g, 0));
}

/// The other deck-to-discard moves record the deck too (reveal_rules.py `reveal_place`, play_rules.py
/// `playrule_top` declined): Shepherd's Journal ("Put it on either the top of your deck or into your
/// discard") and Dash Parr - Super Fast ("If you do, you may play it. Otherwise, put it into your
/// discard").
#[test]
fn the_torn_corner_triggers_when_a_placement_or_a_declined_play_discards_it() {
    let db = db();
    let photo = card(&db, "Rivera Family Photo");
    let corner = card(&db, "The Torn Corner");
    let journal = card(&db, "Shepherd's Journal");
    let dash = card(&db, "Dash Parr - Super Fast");
    let mut deck = deck_of(card(&db, "Mickey Mouse - True Friend"));
    deck[0] = corner;

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[journal], &[]], 0);
    g.test_ink(0, 2);
    g.test_spawn(0, photo, false, false).unwrap();
    play(&mut g, journal);
    // "You may look" (yes), then "into your discard".
    drive(&mut g, &[Move::Choose(1), Move::Choose(1)]);
    assert!(board_has(&g, 0, "The Torn Corner|"), "Shepherd's Journal: {}", player(&g, 0));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, photo, false, false).unwrap();
    let d = g.test_spawn(0, dash, false, false).unwrap();
    g.apply(Move::Quest(d));
    // "You may reveal" (yes), then decline to play it: it goes into the discard from the deck.
    drive(&mut g, &[Move::Choose(1), Move::Decline]);
    assert!(board_has(&g, 0, "The Torn Corner|"), "Dash Parr: {}", player(&g, 0));
}

/// The Torn Corner only triggers from the deck: not when discarded from the hand (Dangerous Plan's
/// random discard) nor when banished from play (Benja - Guardian of the Dragon Gem).
#[test]
fn the_torn_corner_ignores_other_ways_into_the_discard() {
    let db = db();
    let photo = card(&db, "Rivera Family Photo");
    let corner = card(&db, "The Torn Corner");
    let plan = card(&db, "Dangerous Plan");
    let benja = card(&db, "Benja - Guardian of the Dragon Gem");
    let deck = deck_of(card(&db, "Mickey Mouse - True Friend"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[plan, corner], &[]], 0);
    g.test_ink(0, 1);
    g.test_spawn(0, photo, false, false).unwrap();
    g.random_hint = Some(Box::new([vec![corner], vec![]]));
    play(&mut g, plan);
    assert!(g.is_settled(), "from the hand: no trigger");
    assert_eq!(count_of(&player(&g, 0)["discard"], "The Torn Corner"), 1);

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[benja], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, photo, false, false).unwrap();
    let c = g.test_spawn(0, corner, false, false).unwrap();
    play(&mut g, benja);
    // "You may" (yes), then the chosen item: The Torn Corner.
    drive(&mut g, &[Move::Choose(1), Move::Choose(c as u16)]);
    let me = player(&g, 0);
    assert!(!board_has(&g, 0, "The Torn Corner|"), "banished from play, it stays in the discard: {me}");
    assert!(board_has(&g, 0, "Rivera Family Photo|"), "{me}");
    assert_eq!(count_of(&me["discard"], "The Torn Corner"), 1, "{me}");
}

/// Widow Tweed - Kindly Soul: "return a character card from your discard to your hand. If that
/// character is named Tod, you may play him for free." "That character" is the card returned
/// (play_rules.py `instance_context_field: recovered_instance`; rule 6.1.11): a Tod already in the
/// hand isn't it.
#[test]
fn widow_tweed_plays_only_the_character_she_returned() {
    let db = db();
    let widow = card(&db, "Widow Tweed - Kindly Soul");
    let tod = card(&db, "Tod - Nimble Fox");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[widow, tod], &[]], 0);
    g.test_ink(0, 6);
    g.test_discard(0, olaf);
    play(&mut g, widow);
    settle(&mut g);
    let me = player(&g, 0);
    assert!(!board_has(&g, 0, "Tod - Nimble Fox|"), "she returned Olaf: {me}");
    assert_eq!(count_of(&me["hand"], "Tod - Nimble Fox"), 1, "{me}");
    assert_eq!(count_of(&me["hand"], "Olaf - Friendly Snowman"), 1, "{me}");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[widow], &[]], 0);
    g.test_ink(0, 6);
    g.test_discard(0, tod);
    play(&mut g, widow);
    settle(&mut g);
    let me = player(&g, 0);
    assert!(board_has(&g, 0, "Tod - Nimble Fox|"), "she returned Tod: {me}");
    assert_eq!(me["ready_ink"], 0, "for free: {me}");
}

/// Tiana - Party Hostess: "you may draw 2 cards, then choose and discard a card. If you discarded a
/// location card this way, you may play it from your discard for free." Only a location discarded
/// this way (play_rules.py `instances_context_field: discarded_cards`; rule 6.1.11): not one already
/// in the discard, and nothing when the draw and discard were declined.
#[test]
fn tiana_plays_only_a_location_she_discarded() {
    let db = db();
    let tiana = card(&db, "Tiana - Party Hostess");
    let town = card(&db, "Zootopia - Tundratown");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let start = |hand: &[u16]| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
        g.test_ink(0, 7);
        g.test_discard(0, town);
        g
    };
    // Declined: nothing was discarded this way.
    let mut g = start(&[tiana, olaf]);
    play(&mut g, tiana);
    drive(&mut g, &[Move::Decline]);
    assert!(!board_has(&g, 0, "Zootopia - Tundratown|"), "{}", player(&g, 0));
    // She discards Olaf (index 0 after drawing): the location already in the discard isn't it.
    let mut g = start(&[tiana, olaf]);
    play(&mut g, tiana);
    drive(&mut g, &[Move::Choose(1), Move::Choose(0)]);
    assert!(!board_has(&g, 0, "Zootopia - Tundratown|"), "{}", player(&g, 0));
    // She discards a Tundratown from the hand: that one is played, the older copy stays.
    let mut g = start(&[tiana, town]);
    play(&mut g, tiana);
    drive(&mut g, &[Move::Choose(1), Move::Choose(0)]);
    let me = player(&g, 0);
    assert!(board_has(&g, 0, "Zootopia - Tundratown|"), "{me}");
    assert_eq!(count_of(&me["discard"], "Zootopia - Tundratown"), 1, "{me}");
}

/// Rules 7.7.4.2 and 7.7.4.5: when the bag is checked the active player resolves first, and once
/// the bag is empty the game continues with the active player, so a new bag starts with them
/// (engine.py `_check`: `bag_owner = None`). The opponent's Signed Contract ("Whenever an opponent
/// plays a song, you may draw a card") resolves alone after the first song; after the second song,
/// Ariel - Determined Mermaid (the active player's) must resolve before it.
#[test]
fn a_new_bag_starts_with_the_active_player() {
    let db = db();
    let song = card(&db, "One Jump Ahead");
    let contract = card(&db, "Signed Contract");
    let ariel = card(&db, "Ariel - Determined Mermaid");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, song], &[]], 0);
    g.test_ink(0, 4);
    g.test_spawn(1, contract, false, false).unwrap();
    play(&mut g, song);
    assert_eq!(g.to_move(), 1, "Signed Contract, alone in the bag");
    settle(&mut g);
    g.test_spawn(0, ariel, false, false).unwrap();
    play(&mut g, song);
    assert_eq!(g.to_move(), 0, "the active player's Ariel first: {:?}", g.legal().as_slice());
    settle(&mut g);
}

/// B17. Pluto - Steel Champion, WINNER TAKE ALL: "During your turn, whenever one of your other
/// Steel characters banishes another character in a challenge, gain 2 lore." Koslov - Imposing
/// Enforcer (Steel, 4/4) challenges Mushu - Braggin' Dragon (4/4) and both are banished by the same
/// game state check. Rule 1.8.1.4: Mushu "is considered banished by" Koslov, so Pluto, who stays in
/// play, gains the lore (whether Koslov leaves with Mushu or just before him, the open question
/// below: 6.7.7, last-known information, gives his Steel classification). Rust banished the lethal
/// cards one at a time, so with Koslov in the lower place he was gone before Mushu's banishment was
/// announced and nobody banished Mushu.
#[test]
fn b17_an_attacker_banished_with_its_victim_still_banished_it() {
    let db = db();
    let mushu = card(&db, "Mushu - Braggin' Dragon");
    let pluto = card(&db, "Pluto - Steel Champion");
    let koslov = card(&db, "Koslov - Imposing Enforcer");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, koslov, false, false).unwrap();
    g.test_spawn(0, pluto, false, false).unwrap();
    let d = g.test_spawn(1, mushu, true, false).unwrap();
    assert!(a < d, "the attacker holds the lower place");
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert!(!g.test_in_play(a) && !g.test_in_play(d), "both are banished");
    assert_eq!(g.lore(0), 2, "WINNER TAKE ALL");
}

/// B17, open question (pins the current behaviour of both engines, not a rules result). Scar -
/// Created by the Vine, VICTOR'S REWARD: "During your turn, whenever one of your Floodborn
/// characters banishes another character in a challenge, gain 1 lore." Scar challenges Mushu and
/// both are banished by the same game state check. Both engines banish them together, so Scar sees
/// his own kill (7.4.3) and gains 1 lore. Rule 1.8.4 says "If multiple conditions are met by multiple
/// players during a game state check, a single game state check occurs and each player's results
/// occur in turn order": if a character's condition counts as met by its player, Scar (the active
/// player's) leaves first, alone, and VICTOR'S REWARD doesn't trigger. The 1.8.1.4 condition is
/// stated of "a character or location", and the rules' examples say the character meets it (1.8.3,
/// examples A and B). See docs/RULES-CHECK-2026-11-17.md, B17.
#[test]
fn b17_open_question_an_attacker_banished_with_its_victim_sees_its_own_kill() {
    let db = db();
    let scar = card(&db, "Scar - Created by the Vine");
    let mushu = card(&db, "Mushu - Braggin' Dragon");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, scar, false, false).unwrap();
    let d = g.test_spawn(1, mushu, true, false).unwrap();
    assert!(a < d, "the attacker holds the lower place");
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert!(!g.test_in_play(a) && !g.test_in_play(d), "both are banished");
    assert_eq!(g.lore(0), 1, "VICTOR'S REWARD (current behaviour on an open question, RULES-CHECK B17)");
}

/// Rule 4.6.2: "Only the challenging character and the character or location being challenged are
/// considered to be in the challenge." The rules' own example (1.8.3, example B): the location dies
/// to the challenge, then a character that lived only by its willpower bonus dies at the next
/// check. Here Abigail Callaghan banishes Hundred Acre Wood - Hunny Campsite ("Characters get +1 ⛉
/// while here"); Nibs - Lost Boy, there with 3 damage, then dies too. Nibs was never in the
/// challenge, so his LOOK WHO'S BACK ("When this character is banished in a challenge, return this
/// card to your hand") must not fire. Rust treated every card banished during the damage step as
/// banished in the challenge.
#[test]
fn only_the_combatants_are_banished_in_the_challenge() {
    let db = db();
    let wood = card(&db, "Hundred Acre Wood - Hunny Campsite");
    let nibs = card(&db, "Nibs - Lost Boy");
    let abigail = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(1);
    g.test_ink(1, 3);
    let w = g.test_spawn(1, wood, false, false).unwrap();
    let n = g.test_spawn(1, nibs, false, false).unwrap();
    g.apply(Move::Relocate { character: n, location: w });
    settle(&mut g);
    assert_eq!(g.test_at(n), w, "Nibs is at the location");
    g.test_damage(n, 3);
    g.test_main(0);
    let a = g.test_spawn(0, abigail, false, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: w });
    settle(&mut g);
    assert!(!g.test_in_play(w), "the location is banished in the challenge");
    assert!(!g.test_in_play(n), "Nibs loses the +1 ⛉ and is banished at the next check");
    assert!(names(&player(&g, 1)["discard"]).contains(&"Nibs - Lost Boy".to_string()), "Nibs stays in the discard");
    assert!(!names(&player(&g, 1)["hand"]).contains(&"Nibs - Lost Boy".to_string()), "LOOK WHO'S BACK doesn't fire");
}

/// Rule 7.4.3: "Whenever 1 or more cards would leave play, they first check whether any abilities
/// would trigger from them and/or others leaving play with them" (its example: Be Prepared, "banish
/// all characters"). Raging Storm ("Banish all characters.") banishes the opponent's Scar - Created
/// by the Vine and Nick Wilde - Persistent Investigator together; Scar's FILL THE RANKS ("During an
/// opponent's turn, whenever one of your Floodborn characters is banished, draw a card") sees both
/// Floodborn characters leave. Rust banished them one at a time (batch_rules.py `remove_batch`
/// removes them together), so Scar, gone first, drew once.
#[test]
fn cards_banished_together_see_each_other_leave() {
    let db = db();
    let storm = card(&db, "Raging Storm");
    let scar = card(&db, "Scar - Created by the Vine");
    let nick = card(&db, "Nick Wilde - Persistent Investigator");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[storm], &[]], 0);
    g.test_ink(0, 8);
    let s = g.test_spawn(1, scar, false, false).unwrap();
    let k = g.test_spawn(1, nick, false, false).unwrap();
    assert!(s < k, "Scar holds the lower place");
    let before = g.hand_len(1);
    play(&mut g, storm);
    settle(&mut g);
    assert!(!g.test_in_play(s) && !g.test_in_play(k), "both are banished");
    assert_eq!(g.hand_len(1), before + 2, "FILL THE RANKS draws for each Floodborn character");
}

/// Rule 6.5.4: "When an event is replaced, it never happens … abilities that would have triggered
/// from it don't." Mickey Mouse & Minnie Mouse - Adventuring Duo: "If this character would be
/// banished, put them into your inkwell facedown and exerted instead." Challenged to death, the Duo
/// goes to the inkwell; it was not banished, so the challenger did not banish it and The Sword of
/// Hercules (HAND-TO-HAND: "whenever one of your characters banishes another character in a
/// challenge, gain 1 lore") gives nothing. batch_rules.py `remove_batch` emits only "leaves" for a
/// card routed elsewhere than the discard; Rust announced the banishment anyway.
#[test]
fn a_banishment_replaced_by_the_inkwell_rewards_nobody() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let sword = card(&db, "The Sword of Hercules");
    let abigail = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, sword, false, false).unwrap();
    let a = g.test_spawn(0, abigail, false, false).unwrap();
    let d = g.test_spawn(1, duo, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert!(!g.test_in_play(d), "the Duo leaves play");
    assert!(
        names(&player(&g, 1)["inkwell"]).contains(&"Mickey Mouse & Minnie Mouse - Adventuring Duo".to_string()),
        "THINKING OF YOU puts it into the inkwell"
    );
    assert_eq!(g.lore(0), 0, "nothing was banished, so HAND-TO-HAND doesn't trigger");
}

/// Take the first legal move that is not Decline: every "may" is accepted.
fn settle_accepting(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
}

/// Rule 4.6.9, example B: a character in the challenge that is banished while the challenge goes
/// on is banished in a challenge, though challenge damage didn't banish it (Marshmallow, banished
/// by Cheshire Cat's LOSE SOMETHING?, still returns to hand); the glossary: both characters "are
/// considered 'in a challenge' for the duration of the challenge". Robin Hood - Champion of
/// Sherwood (3/6, 2 damage) challenges Bellwether - Master Manipulator (3/3): Bellwether is
/// banished (SKILLED COMBATANT: +2 lore) and Robin lives with 5 damage. VENDETTA ("When this
/// character is challenged and banished, put 1 damage counter on each opposing character") resolves
/// in the challenge, and Robin is banished at the next check: THE GOOD OF OTHERS ("When this
/// character is banished in a challenge, you may draw a card") draws. Only a kill by challenge
/// damage credits the other character (1.8.1.4), so VENDETTA's counter credits nobody.
#[test]
fn a_combatant_banished_later_in_the_challenge_is_banished_in_a_challenge() {
    let db = db();
    let robin = card(&db, "Robin Hood - Champion of Sherwood");
    let bell = card(&db, "Bellwether - Master Manipulator");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, robin, false, false).unwrap();
    g.test_damage(a, 2);
    let d = g.test_spawn(1, bell, true, false).unwrap();
    let hand = g.hand_len(0);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(d), "Bellwether is banished by the challenge damage");
    assert_eq!(g.lore(0), 2, "SKILLED COMBATANT: Robin banished Bellwether");
    assert!(!g.test_in_play(a), "VENDETTA's counter banishes Robin");
    assert_eq!(g.hand_len(0), hand + 1, "THE GOOD OF OTHERS: Robin was banished in a challenge");
}

/// Rule 4.6.9, example B, with Core cards: Archimedes - Messenger Owl (3/2) challenges Lester the
/// Possum - Park Mascot (0/3, Emerald) while Goofy - Emerald Champion is in play. Lester is
/// banished; EVEN THE SCORE ("Whenever one of your other Emerald characters is challenged and
/// banished, banish the challenging character") banishes Archimedes while the challenge goes on,
/// so THE INDIGNITY! ("When this character is banished in a challenge, get 1 ink drop") triggers.
/// Both engines missed it: they counted only a banishment by challenge damage.
#[test]
fn a_challenger_banished_by_an_ability_in_the_challenge_is_banished_in_a_challenge() {
    let db = db();
    let owl = card(&db, "Archimedes - Messenger Owl");
    let goofy = card(&db, "Goofy - Emerald Champion");
    let lester = card(&db, "Lester the Possum - Park Mascot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, owl, false, false).unwrap();
    g.test_spawn(1, goofy, false, false).unwrap();
    let d = g.test_spawn(1, lester, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle_accepting(&mut g);
    assert!(!g.test_in_play(d), "Lester is banished by the challenge damage");
    assert!(!g.test_in_play(a), "EVEN THE SCORE banishes Archimedes");
    assert_eq!(g.ink_drops(0), 1, "THE INDIGNITY!: Archimedes was banished in a challenge");
}

/// Rules 5.1.1.7 and 8.10.7: when the top card of a stack leaves play, every card in the stack
/// moves to the same zone and gains its state there; rule 6.5.4: the modified event "may trigger
/// abilities". Mickey Mouse & Minnie Mouse - Adventuring Duo, with two cards under it, challenges
/// Abigail Callaghan (7/6) on its player's turn and would be banished: THINKING OF YOU puts it into
/// the inkwell facedown and exerted, with both cards under it (batch_rules.py `remove_batch`), and
/// each of the three is a card put into the inkwell for Scrooge McDuck - Miserly Ebenezer (BAH,
/// HUMBUG: "During your turn, whenever a card is put into your inkwell, chosen character gets -1 ¤
/// this turn"). Rust put the two cards under it into the discard and announced no inkwell entry.
#[test]
fn a_duo_replaced_into_the_inkwell_takes_its_stack_and_each_card_is_announced() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let scrooge = card(&db, "Scrooge McDuck - Miserly Ebenezer");
    let abigail = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let sc = g.test_spawn(0, scrooge, false, false).unwrap();
    let a = g.test_spawn(0, duo, false, false).unwrap();
    g.test_put_under(a, 2);
    let d = g.test_spawn(1, abigail, true, false).unwrap();
    let (ink, ready, discard) = (g.ink_total(0), g.ink_ready(0), g.test_discard_len(0));
    let strength = g.test_strength(sc) + g.test_strength(d);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert!(!g.test_in_play(a), "the Duo leaves play");
    assert_eq!(g.ink_total(0), ink + 3, "the Duo and both cards under it go into the inkwell");
    assert_eq!(g.ink_ready(0), ready, "facedown and exerted, all three");
    assert_eq!(g.test_discard_len(0), discard, "nothing goes into the discard");
    assert_eq!(g.test_strength(sc) + g.test_strength(d), strength - 3, "BAH, HUMBUG once per card");
}

// ---- Payments inside abilities (round 5): "unless their player pays", ink-drop splits (B21),
// costs that deal damage. ----

/// The moves of the pending decision, after resolving the bag with first moves until `who` is
/// asked something.
fn decision_of(g: &mut Game, who: u8) -> Vec<Move> {
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        if g.to_move() == who {
            return g.legal().as_slice().to_vec();
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("{who} was never asked");
}

/// Source of the Vine: "SIPHON Whenever an opposing character quests, you gain 1 lore unless their
/// player pays 1 ⬡." The questing player decides (choice_rules.py `choice_unless_pay`, payer
/// `linked`): not paying (`Decline`) gives the lore; paying in full (1.5.3) stops it, with ready
/// ink or an ink drop as they choose (1.13.1.2, 4.4.3.4). With nothing to pay with, only not
/// paying is offered. Rust used to give the lore every time and never asked.
#[test]
fn source_of_the_vine_asks_the_questing_player_to_pay() {
    let db = db();
    let vine = card(&db, "Source of the Vine");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // (ready ink, drops, move, expected moves, lore of Source's player, ready ink, drops after)
    let cases: [(u8, u8, Move, &[Move], i64, i64, i64); 5] = [
        (0, 0, Move::Decline, &[Move::Decline], 1, 0, 0),
        (1, 0, Move::Decline, &[Move::Decline, Move::Choose(0)], 1, 1, 0),
        (1, 0, Move::Choose(0), &[Move::Decline, Move::Choose(0)], 0, 0, 0),
        (1, 1, Move::Choose(0), &[Move::Decline, Move::Choose(0), Move::Choose(1)], 0, 0, 1),
        (1, 1, Move::Choose(1), &[Move::Decline, Move::Choose(0), Move::Choose(1)], 0, 1, 0),
    ];
    for (ready, drops, choice, offered, lore, ready_after, drops_after) in cases {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_main(1);
        g.test_spawn(0, vine, false, false).unwrap();
        let m = g.test_spawn(1, mickey, false, false).unwrap();
        g.test_ink(1, ready);
        g.test_drops(1, drops);
        g.apply(Move::Quest(m));
        assert_eq!(decision_of(&mut g, 1), offered, "the questing player chooses ({ready} ink, {drops} drops)");
        g.apply(choice);
        settle(&mut g);
        assert_eq!(player(&g, 0)["lore"], lore);
        assert_eq!(player(&g, 1)["ready_ink"], ready_after);
        assert_eq!(player(&g, 1)["drops"], drops_after);
    }
}

/// A `choice_unless_pay` with no player bound to pay has no rules-correct outcome: Python
/// `start_choice` raises, and so does Rust now. It used to give the effect silently, taking the
/// choice from "their player". Every Core trigger carries its event's player, so this gives Source
/// of the Vine a payer the engine doesn't know in a copy of the card data.
#[test]
#[should_panic(expected = "no player is bound to pay")]
fn an_unless_pay_with_no_payer_is_an_error() {
    let base = db();
    let vine = card(&base, "Source of the Vine");
    let mickey = card(&base, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&base, "Hen Wen's Visions"));
    let mut edited = (*base).clone();
    let lix = edited.cards[vine as usize].lab_ix as usize;
    let lab_card = edited.lab.cards[lix];
    let siphon = (0..lab_card.n_effects as usize)
        .map(|i| edited.lab.effects[lab_card.effects as usize + i].ops as usize)
        .find(|o| format!("{:?}", edited.lab.ops[*o].kind) == "ChoiceUnlessPay")
        .expect("SIPHON");
    assert_eq!(edited.lab.ops[siphon].side, 0, "\"their player\": linked");
    edited.lab.ops[siphon].side = 3;
    let mut g = Game::from_setup(std::sync::Arc::new(edited), [&deck, &deck], [&[], &[]], 0);
    g.test_main(1);
    g.test_spawn(0, vine, false, false).unwrap();
    let m = g.test_spawn(1, mickey, false, false).unwrap();
    g.test_ink(1, 1);
    g.apply(Move::Quest(m));
    settle(&mut g);
}

/// Aladdin - Doing His Part: "When you play this character, you may pay 1 ⬡ to banish chosen
/// item." Ink drops pay toward any ⬡ cost as the player chooses (1.13.1.2, 4.4.3.4; RULES-CHECK
/// B21): with ready ink and a drop, paying with either is offered (`Choose(1 + drops)`), as Python
/// lists each split of `payments`. Rust always spent the drop first.
#[test]
fn a_you_may_pay_offers_each_split_of_ink_and_drops() {
    let db = db();
    let aladdin = card(&db, "Aladdin - Doing His Part");
    let potato = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (choice, ready, drops) in [(Move::Choose(1), 0, 1), (Move::Choose(2), 1, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[aladdin], &[]], 0);
        g.test_ink(0, 3);
        g.test_drops(0, 1);
        let item = g.test_spawn(1, potato, false, false).unwrap();
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        g.apply(Move::Choose(0)); // the play itself: no drop
        assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Choose(2), Move::Decline], "ink, the drop, or not");
        g.apply(choice);
        settle(&mut g);
        assert!(!g.test_in_play(item), "paid: the item is banished");
        assert_eq!(player(&g, 0)["ready_ink"], ready);
        assert_eq!(player(&g, 0)["drops"], drops);
    }
}

/// Kronk - Meat Hut Cook: "PICKUP! Once during your turn, you may pay 1 ⬡ to draw a card, then
/// choose and discard a card." Using it is paying (docs/RULES-DECISIONS.md), so no "no" follows,
/// but the player still chooses ready ink or the drop (1.13.1.2). With only the drop there is
/// nothing to choose.
#[test]
fn a_costless_pay_ability_asks_only_how_to_pay() {
    let db = db();
    let kronk = card(&db, "Kronk - Meat Hut Cook");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (choice, ready, drops) in [(Move::Choose(1), 0, 1), (Move::Choose(2), 1, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 1);
        g.test_drops(0, 1);
        let k = g.test_spawn(0, kronk, false, false).unwrap();
        g.apply(activations_of(&g, k)[0]);
        assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Choose(2)], "ink or the drop, no decline");
        g.apply(choice);
        settle(&mut g);
        assert_eq!(player(&g, 0)["ready_ink"], ready);
        assert_eq!(player(&g, 0)["drops"], drops);
        assert_eq!(names(&player(&g, 0)["discard"]).len(), 1, "drew and discarded");
    }
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_drops(0, 1);
    let k = g.test_spawn(0, kronk, false, false).unwrap();
    g.apply(activations_of(&g, k)[0]);
    settle(&mut g);
    assert_eq!(player(&g, 0)["drops"], 0, "the drop paid, with no question");
}

/// Shere Khan - Fierce and Furious: "WILD RAGE 1 ⬡, Deal 1 damage to this character — Ready this
/// character." The damage is part of the cost, paid before the ability resolves (4.4.3.4, 4.4.4;
/// costs.py `pay_extra_costs`); Rust never dealt it. (A cost must be paid in full, 1.5.2 and
/// 1.5.3, so the ability isn't offered while he can't be dealt damage, as in Python
/// `extra_cost_choices`; no Core card can stop him being dealt damage, so that half has no test.)
#[test]
fn shere_khan_wild_rage_pays_its_damage_cost() {
    let db = db();
    let khan = card(&db, "Shere Khan - Fierce and Furious");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let s = g.test_spawn(0, khan, true, false).unwrap();
    g.apply(activations_of(&g, s)[0]);
    settle(&mut g);
    assert!(!g.test_exerted(s), "readied");
    assert_eq!(g.test_damage_of(s), 1, "the cost dealt 1 damage to him");
    assert_eq!(player(&g, 0)["ready_ink"], 1);
}

/// The Robot Queen: "Whenever you play a character, you may pay 1 ⬡ and banish this item to deal 2
/// damage to chosen character." After the "may", one choice names the character and the way to
/// pay the ⬡: each character it may choose with each split (damage_rules.py `damage_choices` ×
/// `payments`; 1.13.1.2), `Choose(target | drops << 8)`. Rust used to ask for the character a
/// first time in a step the payment then ignored. An opposing character with Ward can't be
/// chosen ("Your opponents can't choose this card when resolving an effect", 8.15.1): it used to
/// be offered here and take the 2 damage. Your own Ward character can be.
#[test]
fn robot_queen_offers_each_target_with_each_split() {
    let db = db();
    let queen = card(&db, "The Robot Queen");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let ward = card(&db, "Aurora - Tranquil Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey], &[]], 0);
    g.test_ink(0, 4);
    g.test_drops(0, 1);
    let q = g.test_spawn(0, queen, false, false).unwrap();
    let own_ward = g.test_spawn(0, ward, false, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    let their_ward = g.test_spawn(1, ward, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    g.apply(Move::Choose(0)); // the play itself: no drop
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "the may");
    g.apply(Move::Choose(1));
    let mut targets = vec![slot_of(&g, mickey) as u16, own_ward as u16, f as u16];
    targets.sort();
    let want: Vec<Move> = targets.iter().flat_map(|t| [Move::Choose(*t), Move::Choose(*t | 1 << 8)]).collect();
    assert_eq!(g.legal().as_slice(), &want[..], "one choice; not the opposing Ward character (slot {their_ward})");
    g.apply(Move::Choose(f as u16 | 1 << 8));
    settle(&mut g);
    assert_eq!(g.test_damage_of(f), 2);
    assert_eq!(g.test_damage_of(their_ward), 0);
    assert!(!g.test_in_play(q), "the item was banished");
    assert_eq!(player(&g, 0)["ready_ink"], 1, "the drop paid");
    assert_eq!(player(&g, 0)["drops"], 0);
}

/// The Robot Queen's "may" when the ⬡ can't be paid in full: unable to pay is the same as
/// choosing not to (6.1.4.1; Alex's ink rule), so only not paying is offered, as for "you may pay
/// N ⬡" (`lab_pay`). Rust offered yes, which then did nothing. With the ink, yes is offered.
#[test]
fn robot_queen_unpayable_offers_only_no() {
    let db = db();
    let queen = card(&db, "The Robot Queen");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (ink, offered) in [(3u8, &[Move::Decline][..]), (4, &[Move::Choose(1), Move::Decline][..])] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey], &[]], 0);
        g.test_ink(0, ink);
        let q = g.test_spawn(0, queen, false, false).unwrap();
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        assert_eq!(g.legal().as_slice(), offered, "{} ready ink after the 3 ⬡ play", ink - 3);
        g.apply(Move::Decline);
        settle(&mut g);
        assert!(g.test_in_play(q));
    }
}

/// Hades - Looking for a Deal: "WHAT D'YA SAY? When you play this character, you may choose an
/// opposing character. If you do, draw 2 cards unless that character's player puts that card on
/// the bottom of their deck." The opposing character is chosen once (Python `choice_choices`:
/// `choice_refusal_target`), never one with Ward (8.15.1); Rust asked twice, and its second step
/// offered the Ward character. With only a Ward character to choose from, there is no legal
/// choice and nothing happens (1.7.7).
#[test]
fn hades_cannot_choose_an_opposing_ward_character() {
    let db = db();
    let hades = card(&db, "Hades - Looking for a Deal");
    let ward = card(&db, "Aurora - Tranquil Princess");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hades], &[]], 0);
    g.test_ink(0, 5);
    let a = g.test_spawn(1, ward, false, false).unwrap();
    let m = g.test_spawn(1, mickey, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "the may");
    g.apply(Move::Choose(1));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(m as u16)], "one pick, without the Ward character");
    g.apply(Move::Choose(m as u16));
    assert_eq!(g.to_move(), 1, "its player chooses");
    g.apply(Move::Choose(1)); // the bottom of their deck
    settle(&mut g);
    assert!(!g.test_in_play(m));
    assert!(g.test_in_play(a));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hades], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(1, ward, false, false).unwrap();
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    g.apply(Move::Choose(1));
    assert!(g.is_settled(), "no legal choice: {:?}", g.legal().as_slice());
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 0, "no draw");
}

/// "WILD RAGE 1 ⬡, Deal 1 damage to this character — …": a cost must be paid in full (1.5.2,
/// 1.5.3, 4.4.3.4), so the ability isn't offered while Shere Khan can't be dealt damage (costs.py
/// `extra_cost_choices`). No Core card can stop him being dealt damage, so this gives him Chief
/// Bogo - Calling the Shots' "During your turn, this character can't be dealt damage" in a copy
/// of the card data.
#[test]
fn shere_khan_wild_rage_needs_him_able_to_be_dealt_damage() {
    let base = db();
    let khan = card(&base, "Shere Khan - Fierce and Furious");
    let bogo = card(&base, "Chief Bogo - Calling the Shots");
    let deck = deck_of(card(&base, "Hen Wen's Visions"));
    let mut edited = (*base).clone();
    let bogo_lab = &edited.lab.cards[edited.cards[bogo as usize].lab_ix as usize];
    let range = bogo_lab.statics as usize..bogo_lab.statics as usize + bogo_lab.n_statics as usize;
    let jurisdiction = range.clone().find(|i| edited.lab.statics[*i].restrict != 0).expect("MY JURISDICTION");
    let khan_lab = edited.cards[khan as usize].lab_ix as usize;
    edited.lab.cards[khan_lab].statics = jurisdiction as u16;
    edited.lab.cards[khan_lab].n_statics = 1;
    for (data, offered) in [(base.clone(), true), (std::sync::Arc::new(edited), false)] {
        let mut g = Game::from_setup(data, [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 2);
        let s = g.test_spawn(0, khan, true, false).unwrap();
        assert_eq!(!activations_of(&g, s).is_empty(), offered);
    }
}

/// resolution.py `pay`: not paying is offered for a "may" payment (`optional`, the default) and,
/// for a mandatory one, only when it can't be paid in full (1.5.3). Every Core `pay` is a "may";
/// this makes Aladdin - Doing His Part's mandatory in a copy of the card data.
#[test]
fn a_mandatory_payment_offers_no_decline_while_payable() {
    let base = db();
    let aladdin = card(&base, "Aladdin - Doing His Part");
    let potato = card(&base, "Potato");
    let deck = deck_of(card(&base, "Hen Wen's Visions"));
    let mut edited = (*base).clone();
    let lix = edited.cards[aladdin as usize].lab_ix as usize;
    let first = edited.lab.effects[edited.lab.cards[lix].effects as usize].ops as usize;
    assert_eq!(edited.lab.ops[first].flags & 1, 1, "a \"may\" payment as printed");
    edited.lab.ops[first].flags &= !1;
    let edited = std::sync::Arc::new(edited);
    for (data, ready, offered) in [
        (base.clone(), 3, &[Move::Choose(1), Move::Decline][..]),
        (edited.clone(), 3, &[Move::Choose(1)][..]),
        (edited, 2, &[Move::Decline][..]),
    ] {
        let mut g = Game::from_setup(data, [&deck, &deck], [&[aladdin], &[]], 0);
        g.test_ink(0, ready);
        g.test_spawn(1, potato, false, false).unwrap();
        g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
        assert_eq!(g.legal().as_slice(), offered, "{ready} ready ink");
    }
}

/// Rapunzel & Flynn Rider - Unlikely Pair: "FRESH START During your turn, whenever you discard a
/// character card, you may play that character from your discard. (You pay all costs.)" A paid
/// play inside an ability is offered once per split of its cost between ready ink and ink drops
/// (play_rules.py `_instruction_choices` × `payments`; 1.13.1.2, 4.3.2.4). Rust offered one and
/// paid drops first.
#[test]
fn a_paid_play_from_an_ability_offers_each_split() {
    let db = db();
    let kronk = card(&db, "Kronk - Meat Hut Cook");
    let pair = card(&db, "Rapunzel & Flynn Rider - Unlikely Pair");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (pick, ready, drops) in [(0usize, 0, 1), (1, 1, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mickey], &[]], 0);
        g.test_ink(0, 4);
        g.test_drops(0, 1);
        let k = g.test_spawn(0, kronk, false, false).unwrap();
        g.test_spawn(0, pair, false, false).unwrap();
        g.apply(activations_of(&g, k)[0]);
        g.apply(Move::Choose(1)); // Kronk's ⬡ from ready ink: 3 ready ink and the drop left
        let discard = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Choose(i) if g.hand_card(0, *i as u8) == mickey));
        g.apply(discard.expect("Mickey can be discarded"));
        assert!(g.legal().as_slice().contains(&Move::Choose(1)), "the may: {:?}", g.legal().as_slice());
        g.apply(Move::Choose(1));
        let plays: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))).collect();
        assert_eq!(plays.len(), 2, "pay 3 with ready ink, or with 2 ink and the drop: {plays:?}");
        g.apply(plays[pick]);
        settle(&mut g);
        slot_of(&g, mickey);
        assert_eq!(player(&g, 0)["ready_ink"], ready);
        assert_eq!(player(&g, 0)["drops"], drops);
    }
}

// ---- Round 5, listen-fields: listener keys the parser dropped (alternatives, ordinal,
// detail_equals, defending, by_owner, choosing_source_types, damage details) and events never
// announced ("chosen" for a picked target, "support_chosen"). ----

/// The lore a board card shows in `summary` ("…|s3w5l2" → 2).
fn shown_lore(g: &Game, p: usize, prefix: &str) -> i64 {
    let entry = names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(prefix)).expect("card on the board");
    entry.rsplit('l').next().unwrap().parse().unwrap()
}

/// Héctor Rivera - Worldwide Sensation, BIG HIT: when he quests, and when he first sings each turn,
/// he looks at the top 3 cards and the rest go to the discard. Two trigger conditions, each its own
/// (6.2.6), and each about this character (6.2.1). Rust dropped `alternatives`, so the listener
/// heard every quest of his player (B24).
#[test]
fn listen_hector_big_hit_needs_his_own_quest() {
    let db = db();
    let hector = card(&db, "Héctor Rivera - Worldwide Sensation");
    let other = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let h = g.test_spawn(0, hector, false, false).unwrap();
    let m = g.test_spawn(0, other, false, false).unwrap();
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 0, "another character's quest is not his");
    g.apply(Move::Quest(h));
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 3, "his own quest looks at 3 cards and discards them (no song)");
}

/// Belle - Exceptional Writer, HYPERIA CITY SECRETS: 3 lore when you play your third action of the
/// turn. The trigger condition is the third action (6.2.2; Python `ordinal`). Rust dropped the
/// ordinal and gained 3 lore for every action.
#[test]
fn listen_belle_gains_lore_for_the_third_action_only() {
    let db = db();
    let belle = card(&db, "Belle - Exceptional Writer");
    let scout = card(&db, "Scout Ahead");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scout, scout, scout, scout], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, belle, false, false).unwrap();
    for (n, want) in [(1, 0), (2, 0), (3, 3), (4, 3)] {
        play(&mut g, scout);
        settle(&mut g);
        assert_eq!(g.lore(0), want, "after action {n}");
    }
}

/// Mamá Coco - Visiting the Park, DISTANT MEMORY: +1 ◊ this turn when you put cards from your deck
/// into your discard. One trigger per batch (6.2.1; engine.py `_to_discard` announces
/// "cards_discard_entered" once, with `origin_zone`), and none for a card from another zone. Rust
/// heard every card entering the discard from anywhere: an action going to the discard after it
/// resolved gave +1, and 3 milled cards +3.
#[test]
fn listen_mama_coco_counts_batches_from_the_deck() {
    let db = db();
    let coco = card(&db, "Mamá Coco - Visiting the Park");
    let hector = card(&db, "Héctor Rivera - Worldwide Sensation");
    let cannons = card(&db, "Fire the Cannons!");
    let foe = card(&db, "Space Cows - Unexpected Allies");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, coco, false, false).unwrap();
    let h = g.test_spawn(0, hector, false, false).unwrap();
    g.test_spawn(1, foe, false, false).unwrap();
    play(&mut g, cannons);
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 1, "the action is in the discard");
    assert_eq!(shown_lore(&g, 0, "Mamá Coco"), 1, "an action leaving play isn't from the deck");
    g.apply(Move::Quest(h));
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 4, "3 cards from the deck");
    assert_eq!(shown_lore(&g, 0, "Mamá Coco"), 2, "one batch from the deck: +1 once");
}

/// Lester the Possum - Park Mascot, BEAT IT, DOOFUS!: when he is challenged and banished, each
/// opponent loses 2 lore. Only the character being challenged is "challenged" (4.6.1 and the
/// glossary); Python `defending`. Rust dropped it, so Lester banished while challenging also fired.
#[test]
fn listen_lester_needs_to_be_the_challenged_character() {
    let db = db();
    let lester = card(&db, "Lester the Possum - Park Mascot");
    let big = card(&db, "Space Cows - Unexpected Allies");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // Lester challenges and is banished: no trigger.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_lore(1, 5);
    let l = g.test_spawn(0, lester, false, false).unwrap();
    let b = g.test_spawn(1, big, true, false).unwrap();
    g.apply(Move::Challenge { attacker: l, defender: b });
    settle(&mut g);
    assert!(!g.test_in_play(l), "Lester is banished");
    assert_eq!(g.lore(1), 5, "he was the challenger");
    // Lester is challenged and banished: the opponent loses 2 lore.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 1);
    g.test_lore(1, 5);
    let l = g.test_spawn(0, lester, true, false).unwrap();
    let b = g.test_spawn(1, big, false, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: l });
    settle(&mut g);
    assert!(!g.test_in_play(l), "Lester is banished");
    assert_eq!(g.lore(1), 3, "challenged and banished");
}

/// Flynn Rider - High-Climbing Rogue, WE CAN WORK THIS OUT: an opponent who chooses him for an
/// action or ability discards a card. A target picked for an op is chosen (1.7.3, 6.1.3; Python
/// `record_chosen`), but Rust announced "chosen" only from a few multi-step choices, never from the
/// plain target pick, so the discard never happened.
#[test]
fn listen_flynn_rider_sees_an_action_choose_him() {
    let db = db();
    let flynn = card(&db, "Flynn Rider - High-Climbing Rogue");
    let cannons = card(&db, "Fire the Cannons!");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons, filler], &[]], 0);
    g.test_ink(0, 5);
    let f = g.test_spawn(1, flynn, false, false).unwrap();
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(f as u16)]);
    assert!(!g.test_in_play(f), "Flynn was chosen and banished by the 2 damage");
    assert_eq!(g.test_discard_len(0), 2, "the action and the card its player discarded");
}

/// Flynn Rider and Support: Support adds the quester's ¤ to another chosen character, so it
/// chooses (Python runs Support as an op with a selector, `record_chosen`); an opponent's Support
/// choosing Flynn makes that opponent discard.
#[test]
fn listen_flynn_rider_sees_an_opponents_support() {
    let db = db();
    let flynn = card(&db, "Flynn Rider - High-Climbing Rogue");
    let eilonwy = card(&db, "Eilonwy - Princess of Llyr");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    let e = g.test_spawn(0, eilonwy, false, false).unwrap();
    let f = g.test_spawn(1, flynn, false, false).unwrap();
    g.apply(Move::Quest(e));
    // Support's pick is by position among the other characters: Flynn is the only one.
    drive(&mut g, &[Move::Choose(0)]);
    assert_eq!(g.test_strength(f), 5, "Flynn got Eilonwy's ¤");
    assert_eq!(g.test_discard_len(0), 1, "the Support's player discarded");
}

/// Rapunzel - Ready for Adventure, ACT OF KINDNESS: one of your characters chosen for Support takes
/// no damage the next time it would be dealt damage (until the start of your next turn). Python
/// announces "support_chosen"; Rust never did. (The barrier is checked here in a challenge, where
/// this engine applies it.)
#[test]
fn listen_rapunzel_protects_the_character_chosen_for_support() {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Ready for Adventure");
    let eilonwy = card(&db, "Eilonwy - Princess of Llyr");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, rapunzel, false, false).unwrap();
    let e = g.test_spawn(0, eilonwy, false, false).unwrap();
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    let foe = g.test_spawn(1, mickey, true, false).unwrap();
    g.apply(Move::Quest(e));
    // Support's pick is by position among the other characters: Rapunzel, then Mickey.
    drive(&mut g, &[Move::Choose(1)]);
    assert_eq!(g.test_strength(m), 5, "Mickey got Eilonwy's ¤");
    g.apply(Move::Challenge { attacker: m, defender: foe });
    settle(&mut g);
    assert!(!g.test_in_play(foe), "the defender is banished");
    assert!(g.test_in_play(m), "the supported character took no damage");
    assert_eq!(g.test_damage_of(m), 0);
}

/// Tod - Knows All the Tricks, IMPRESSIVE LEAPS: twice during your turn he may ready when chosen for
/// an action or an item's ability. Python `choosing_source_types`: a character's ability choosing
/// him is no match. Rust never announced the plain target pick, so he never readied.
#[test]
fn listen_tod_readies_when_an_action_chooses_him() {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let rahr = card(&db, "Rahr!");
    let webby = card(&db, "Webby Vanderquack - Mystery Enthusiast");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[rahr], &[]], 0);
    g.test_ink(0, 5);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    play(&mut g, rahr);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(!g.test_exerted(t), "chosen for an action: readied");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[webby], &[]], 0);
    g.test_ink(0, 5);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    play(&mut g, webby);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(g.test_exerted(t), "chosen for a character's ability: no match");
}

/// Merida - Formidable Archer, STEADY AIM: when one of your actions deals damage to an opposing
/// character, 2 more damage to it (rule 1.9.5 uses this very card). Python's "damage_dealt" is the
/// damaged card's owner's event, with the source's owner and type; Rust gave it the dealing player
/// and no details, so Merida answered the opponent's actions (on her own side) and never her
/// player's.
#[test]
fn listen_merida_answers_her_players_actions() {
    let db = db();
    let merida = card(&db, "Merida - Formidable Archer");
    let cannons = card(&db, "Fire the Cannons!");
    let big = card(&db, "Space Cows - Unexpected Allies");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // Her player's action damages an opposing character: 2 more.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, merida, false, false).unwrap();
    let b = g.test_spawn(1, big, false, false).unwrap();
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert_eq!(g.test_damage_of(b), 4, "Fire the Cannons! and Steady Aim");
    // The opponent's action damages her player's character: nothing more.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[cannons]], 1);
    g.test_ink(1, 5);
    g.test_spawn(0, merida, false, false).unwrap();
    let b = g.test_spawn(0, big, false, false).unwrap();
    play(&mut g, cannons);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert_eq!(g.test_damage_of(b), 2, "not one of her player's actions");
}

/// Grand Pabbie - Oldest and Wisest, ANCIENT INSIGHT: 2 lore when you remove damage from one of your
/// characters. The healed character must be yours and the removal your doing (Python: the event's
/// player is the character's owner, `by_owner` the remover). Rust gave the event the remover as its
/// player and ignored `by_owner`, so healing an opposing character fired.
#[test]
fn listen_grand_pabbie_needs_one_of_your_characters() {
    let db = db();
    let pabbie = card(&db, "Grand Pabbie - Oldest and Wisest");
    let heal = card(&db, "Heal What Has Been Hurt");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (side, want) in [(1u8, 0i16), (0u8, 2i16)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[heal], &[]], 0);
        g.test_ink(0, 5);
        g.test_spawn(0, pabbie, false, false).unwrap();
        let m = g.test_spawn(side, mickey, false, false).unwrap();
        g.test_damage(m, 2);
        play(&mut g, heal);
        drive(&mut g, &[Move::Choose(m as u16), Move::Choose(2)]);
        assert_eq!(g.test_damage_of(m), 0, "the damage was removed");
        assert_eq!(g.lore(0), want, "healed character of player {side}");
    }
}

/// John Smith - Undaunted Protector, DO YOUR WORST: opponents must choose him for actions and
/// abilities if able (target_rules.py `filter_required_targets`; card text over the rules, 1.2.1).
/// Rust offered every legal target. Once Tod - Knows All the Tricks readied when an item's ability
/// chose him, that extra pick reached a position Python can't (lockstep guest-grok4-v4-20261117/g0169,
/// Tiny Tim's Crutch).
#[test]
fn target_requirement_john_smith_is_the_only_choice() {
    let db = db();
    let john = card(&db, "John Smith - Undaunted Protector");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let cannons = card(&db, "Fire the Cannons!");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cannons], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, mickey, false, false).unwrap();
    let j = g.test_spawn(1, john, false, false).unwrap();
    g.test_spawn(1, mickey, false, false).unwrap();
    play(&mut g, cannons);
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(j as u16)], "only John Smith");
}

/// Takes the first legal move other than Decline until `want` is offered (a scripted way to reach
/// a choice stage); returns the moves offered there.
fn until_offered(g: &mut Game, want: Move) -> Vec<Move> {
    for _ in 0..32 {
        let moves = g.legal().as_slice().to_vec();
        if moves.contains(&want) {
            return moves;
        }
        assert!(!g.is_settled(), "settled before {want:?} was offered");
        let m = moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]);
        g.apply(m);
    }
    panic!("{want:?} was never offered");
}

/// John Smith - Undaunted Protector, DO YOUR WORST ("Opponents must choose this character for
/// actions and abilities if able"; rule 6.7.3, examples A and B; card text over the rules, 1.2.1)
/// binds both choices of "move damage from chosen character to chosen opposing character".
/// Python `_choices` keeps the origins that have another legal destination (1.9.2.4), applies the
/// requirement to them, then to each origin's destinations. Rust left move_damage out entirely.
#[test]
fn target_requirement_john_smith_in_move_damage() {
    let db = db();
    let john = card(&db, "John Smith - Undaunted Protector");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let cows = card(&db, "Space Cows - Unexpected Allies");
    let belle = card(&db, "Belle - Untrained Mystic");
    let alma = card(&db, "Alma Madrigal - Heart of the Family");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // Belle - Untrained Mystic: from chosen character (any) to chosen opposing character. John
    // Smith can be the origin (Space Cows is another destination), so he must be.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[belle], &[]], 0);
    g.test_ink(0, 3);
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    g.test_damage(m, 2);
    let j = g.test_spawn(1, john, false, false).unwrap();
    let c = g.test_spawn(1, cows, false, false).unwrap();
    g.test_damage(c, 1);
    play(&mut g, belle);
    let origins = until_offered(&mut g, Move::Choose(j as u16));
    assert!(!origins.contains(&Move::Choose(m as u16)) && !origins.contains(&Move::Choose(c as u16)), "only John Smith: {origins:?}");
    g.apply(Move::Choose(j as u16));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(c as u16)], "then the other opposing character");
    // Alma Madrigal - Heart of the Family: from chosen character of yours. The destination must be
    // John Smith.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, alma, false, false).unwrap();
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    g.test_damage(m, 2);
    let c = g.test_spawn(1, cows, false, false).unwrap();
    let j = g.test_spawn(1, john, false, false).unwrap();
    g.apply(Move::Quest(a));
    until_offered(&mut g, Move::Choose(m as u16));
    g.apply(Move::Choose(m as u16));
    let dests = g.legal().as_slice().to_vec();
    assert!(dests.contains(&Move::Choose(j as u16)) && !dests.contains(&Move::Choose(c as u16)), "only John Smith: {dests:?}");
    // Then how many (up to 1).
    drive(&mut g, &[Move::Choose(j as u16), Move::Choose(1)]);
    assert_eq!(g.test_damage_of(j), 1, "the counter went to John Smith");
}

/// DO YOUR WORST in the other choices Python makes with the requirement: "up to N chosen"
/// groups (resolution.py `required_group_choices`: the choice can't end before John Smith is
/// chosen), damage groups (damage_rules.py `damage_group`), The Robot Queen's damage payment,
/// Hades - Looking for a Deal's choice and Support's "another chosen character".
#[test]
fn target_requirement_john_smith_in_groups_payments_and_support() {
    let db = db();
    let john = card(&db, "John Smith - Undaunted Protector");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let cows = card(&db, "Space Cows - Unexpected Allies");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // Two characters of the chooser's first, so the opposing cards' slots (2 and 3) are never
    // the answer to a yes/no question (`Choose(0)` / `Choose(1)`).
    let setup = |hand: &[u16]| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [hand, &[]], 0);
        g.test_ink(0, 10);
        let m = g.test_spawn(0, mickey, false, false).unwrap();
        g.test_spawn(0, mickey, false, false).unwrap();
        let c = g.test_spawn(1, cows, false, false).unwrap();
        let j = g.test_spawn(1, john, false, false).unwrap();
        assert!(c > 1 && j > 1);
        (g, c, j, m)
    };
    // Cower Before Me!: up to 2 chosen opposing characters.
    let cower = card(&db, "Cower Before Me!");
    let (mut g, c, j, _) = setup(&[cower]);
    play(&mut g, cower);
    let first = until_offered(&mut g, Move::Choose(j as u16));
    assert!(!first.contains(&Move::Decline), "can't choose none while John Smith can be chosen: {first:?}");
    g.apply(Move::Choose(c as u16));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(j as u16)], "the second pick must be John Smith");
    // The Mob Song: deal 3 damage to up to 3 chosen characters and/or locations.
    let mob = card(&db, "The Mob Song");
    let (mut g, _, j, _) = setup(&[mob]);
    play(&mut g, mob);
    let first = until_offered(&mut g, Move::Choose(j as u16));
    assert!(!first.contains(&Move::Decline), "can't stop before choosing John Smith: {first:?}");
    g.apply(Move::Choose(j as u16));
    assert!(g.legal().as_slice().contains(&Move::Decline), "John Smith chosen: may stop");
    // Hades - Looking for a Deal: "you may choose an opposing character".
    let hades = card(&db, "Hades - Looking for a Deal");
    let (mut g, c, j, _) = setup(&[hades]);
    play(&mut g, hades);
    let picks = until_offered(&mut g, Move::Choose(j as u16));
    assert!(!picks.contains(&Move::Choose(c as u16)), "only John Smith: {picks:?}");
    // One choice, announced once (it used to be asked twice, "chosen" both times).
    g.apply(Move::Choose(j as u16));
    assert!(!g.legal().as_slice().contains(&Move::Choose(j as u16)), "asked once");
    assert_eq!(g.test_chosen_this_turn().iter().filter(|(s, _)| *s == j).count(), 1);
    // The Robot Queen: pay 1 and banish it to deal 2 damage to chosen character.
    let queen = card(&db, "The Robot Queen");
    let (mut g, c, j, m) = setup(&[mickey]);
    g.test_spawn(0, queen, false, false).unwrap();
    play(&mut g, mickey);
    let picks = until_offered(&mut g, Move::Choose(j as u16));
    assert!(!picks.contains(&Move::Choose(c as u16)) && !picks.contains(&Move::Choose(m as u16)), "only John Smith: {picks:?}");
    g.apply(Move::Choose(j as u16));
    assert!(g.is_settled() || !g.legal().as_slice().contains(&Move::Choose(j as u16)), "asked once");
    assert_eq!(g.test_chosen_this_turn().iter().filter(|(s, _)| *s == j).count(), 1);
    // Rapunzel - Outgoing Artist: "you may choose another character and reveal …".
    let artist = card(&db, "Rapunzel - Outgoing Artist");
    let (mut g, c, j, m) = setup(&[mickey]);
    let r = g.test_spawn(0, artist, false, false).unwrap();
    g.apply(Move::Quest(r));
    let picks = until_offered(&mut g, Move::Choose(j as u16));
    assert!(!picks.contains(&Move::Choose(c as u16)) && !picks.contains(&Move::Choose(m as u16)), "only John Smith: {picks:?}");
    // Support: "another chosen character" (by position among the matches: John Smith alone).
    let eilonwy = card(&db, "Eilonwy - Princess of Llyr");
    let (mut g, _, j, _) = setup(&[]);
    let e = g.test_spawn(0, eilonwy, false, false).unwrap();
    let before = g.test_strength(j);
    g.apply(Move::Quest(e));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Decline], "Support: John Smith or nobody");
    drive(&mut g, &[Move::Choose(0)]);
    assert_eq!(g.test_strength(j), before + 2, "John Smith got Eilonwy's ¤");
}

/// Tod - Knows All the Tricks, IMPRESSIVE LEAPS: "whenever this character is chosen for an action
/// or an item's ability". A move chooses the character that moves and the location, whatever the
/// effect's words (rule 4.7.1: "A player can choose only their characters to move. A player can
/// choose only their locations to move characters to"; 4.7.3.1, 4.7.4; movement_rules.py
/// `record_move_choice`), so Touch the Sky chooses Tod for an action. Rust's movement picks
/// announced nothing.
#[test]
fn listen_tod_readies_when_an_action_moves_him() {
    let db = db();
    let tod = card(&db, "Tod - Knows All the Tricks");
    let sky = card(&db, "Touch the Sky");
    let lagoon = card(&db, "Never Land - Mermaid Lagoon");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sky], &[]], 0);
    g.test_ink(0, 2);
    let t = g.test_spawn(0, tod, true, false).unwrap();
    let l = g.test_spawn(0, lagoon, false, false).unwrap();
    play(&mut g, sky);
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(l as u16)]);
    assert_eq!(g.test_at(t), l, "Tod moved");
    assert!(!g.test_exerted(t), "chosen for an action: readied");
    assert!(g.test_chosen_this_turn().iter().any(|(s, _)| *s == l), "the location was chosen too");
}

/// Ordinals count every event of the turn (6.2.2). The history was a 128-row ring: past 128
/// events in a turn the first rows were lost, so Belle - Exceptional Writer's third action could
/// count as the first.
#[test]
fn history_ordinals_see_every_row_of_the_turn() {
    let db = db();
    let belle = card(&db, "Belle - Exceptional Writer");
    let scout = card(&db, "Scout Ahead");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scout, scout, scout], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, belle, false, false).unwrap();
    for _ in 0..2 {
        play(&mut g, scout);
        settle(&mut g);
    }
    for _ in 0..200 {
        assert!(g.load_history_event("draw", 1, None, None));
    }
    play(&mut g, scout);
    settle(&mut g);
    assert_eq!(g.lore(0), 3, "the third action, 200 events later");
}

/// An ordinal on "this character" counts its own events only (Python compares the row's uid): a
/// Héctor Rivera - Worldwide Sensation that enters the slot of one that already sang this turn
/// sings for the first time. Rows used to be matched by slot alone.
#[test]
fn history_ordinals_belong_to_the_card_not_the_slot() {
    let db = db();
    let hector = card(&db, "Héctor Rivera - Worldwide Sensation");
    let cows = card(&db, "Space Cows - Unexpected Allies");
    let song = card(&db, "Strange Things");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    let first = g.test_spawn(0, hector, false, false).unwrap();
    // The first Héctor sang this turn, then lost a challenge.
    assert!(g.load_history_event("sung", 0, Some(first), Some(hector)));
    let foe = g.test_spawn(1, cows, true, false).unwrap();
    g.apply(Move::Challenge { attacker: first, defender: foe });
    settle(&mut g);
    assert!(!g.test_in_play(first), "the first Héctor was banished");
    let second = g.test_spawn(0, hector, false, false).unwrap();
    assert_eq!(second, first, "the new Héctor takes the same slot");
    let before = g.test_discard_len(0);
    g.apply(Move::Play { hand: 0, how: How::Sing { a: second, b: 255, c: 255 } });
    settle(&mut g);
    // The song, and BIG HIT's 3 cards (no song among them).
    assert_eq!(g.test_discard_len(0), before + 4, "his first song this turn");
}

/// This turn's history is part of the position: two positions that differ only in it play
/// differently later in the turn (an ordinal, a history count), so `fingerprint` (which the
/// lockstep outcome search uses to merge positions) tells them apart.
#[test]
fn fingerprint_includes_this_turns_history() {
    let db = db();
    let scout = card(&db, "Scout Ahead");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let mut h = g.clone();
    assert!(h.load_history_event("played", 0, None, Some(scout)));
    assert_ne!(g.fingerprint(), h.fingerprint());
    // The order of the rows is never read: the same rows in another order are one position.
    let mut a = g.clone();
    let mut b = g.clone();
    assert!(a.load_history_event("played", 0, None, Some(scout)));
    assert!(a.load_history_event("draw", 1, None, None));
    assert!(b.load_history_event("draw", 1, None, None));
    assert!(b.load_history_event("played", 0, None, Some(scout)));
    assert_eq!(a.fingerprint(), b.fingerprint());
}

/// Applies first moves until `want` is offered, and returns what was offered then (sorted).
fn offered_with(g: &mut Game, want: Move) -> Vec<Move> {
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        let mut moves = g.legal().as_slice().to_vec();
        if moves.contains(&want) {
            moves.sort_by_key(|m| match m {
                Move::Decline => 0u32,
                Move::Choose(c) => 1 + *c as u32,
                _ => u32::MAX,
            });
            return moves;
        }
        g.apply(moves[0]);
    }
    panic!("{want:?} was never offered");
}

/// Wasabi - Called into Battle, TWIN BLADES: "During your turn, whenever this character deals
/// damage to another character in a challenge, deal damage equal to this character's ¤ to another
/// chosen character." Challenge damage is dealt damage (rules 1.9.2.1, 4.6.6.2), so it triggers;
/// "another chosen character" is neither Wasabi nor the character he damaged (6.1.2, 6.1.6), nor
/// an opposing character with Ward (8.15.1); the amount is his ¤ now, BRING THE HEAT's +2 for an
/// ink drop included. Rust never announced challenge damage as dealt, so TWIN BLADES never fired
/// (engine.py `_challenge_damage`, damage_rules.py `damage_choose_group`).
#[test]
fn b14_wasabi_twin_blades_chooses_another_character_without_ward() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_drops(0, 1);
    let w = g.test_spawn(0, card(&db, "Wasabi - Called into Battle"), false, false).unwrap();
    let mine = g.test_spawn(0, card(&db, "Baloo - Laid-Back Bear"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Genie - Investigative Mind"), true, false).unwrap();
    let kaa = g.test_spawn(1, card(&db, "Kaa - Suspicious Serpent"), false, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    assert_eq!(g.test_strength(w), 6, "BRING THE HEAT: +2 ¤ with an ink drop");
    g.apply(Move::Challenge { attacker: w, defender: d });
    let offered = offered_with(&mut g, Move::Choose(foe as u16));
    assert_eq!(offered, vec![Move::Choose(mine as u16), Move::Choose(foe as u16)], "one is required; not Kaa (Ward)");
    g.apply(Move::Choose(foe as u16));
    settle(&mut g);
    assert_eq!(g.test_damage_of(foe), 6, "his ¤ now");
    assert_eq!(g.test_damage_of(d), 6, "the challenge itself");
    assert_eq!(g.test_damage_of(kaa), 0);
    assert_eq!(g.test_damage_of(mine), 0);
}

/// Mulan - Elite Archer, TRIPLE SHOT: "During your turn, whenever this character deals damage to
/// another character in a challenge, deal the same amount of damage to up to 2 other chosen
/// characters." Up to 2 includes none (6.1.3), the challenged character and Mulan aren't "other"
/// (6.1.6), an opposing Ward character can't be chosen (8.15.1), and the amount is the damage
/// the event dealt (Python's `context` `amount`).
#[test]
fn b14_mulan_triple_shot_is_up_to_two_chosen_others() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, card(&db, "Mulan - Elite Archer"), false, false).unwrap();
    let mine = g.test_spawn(0, card(&db, "Baloo - Laid-Back Bear"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Genie - Investigative Mind"), true, false).unwrap();
    let kaa = g.test_spawn(1, card(&db, "Kaa - Suspicious Serpent"), false, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: m, defender: d });
    let offered = offered_with(&mut g, Move::Choose(foe as u16));
    assert_eq!(offered, vec![Move::Decline, Move::Choose(mine as u16), Move::Choose(foe as u16)], "up to two; not Kaa");
    g.apply(Move::Choose(mine as u16));
    assert_eq!(g.legal().as_slice(), &[Move::Decline, Move::Choose(foe as u16)], "a second, or stop");
    g.apply(Move::Choose(foe as u16));
    settle(&mut g);
    assert_eq!((g.test_damage_of(mine), g.test_damage_of(foe), g.test_damage_of(kaa)), (2, 2, 0), "the 2 she dealt");
    assert_eq!(g.test_damage_of(d), 2);
}

/// Grab Your Bow: "Banish up to 2 chosen characters with 2 ¤ or less." An opposing character with
/// Ward can't be chosen (8.15.1; engine.py `targets(chosen=True)` for `choose_group`). The
/// choose-group list (`PC_CHOICE`) offered every match.
#[test]
fn b14_ward_character_is_not_offered_to_choose_group() {
    let db = db();
    let bow = card(&db, "Grab Your Bow");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[bow], &[]], 0);
    g.test_ink(0, 5);
    let ward = g.test_spawn(1, card(&db, "Aurora - Tranquil Princess"), false, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Baloo - Laid-Back Bear"), false, false).unwrap();
    play(&mut g, bow);
    let offered = offered_with(&mut g, Move::Choose(foe as u16));
    assert_eq!(offered, vec![Move::Decline, Move::Choose(foe as u16)], "not Aurora (Ward)");
    g.apply(Move::Choose(foe as u16));
    settle(&mut g);
    assert!(!g.test_in_play(foe));
    assert!(g.test_in_play(ward));
}

/// Three Arrows: "Deal 2 damage to chosen character. Then, you may deal 1 damage to another chosen
/// character." "Another" can't be a card the ability already selected (6.1.6; engine.py `targets`
/// skips `selected_targets`). Rust offered the first character again.
#[test]
fn b14_another_chosen_character_is_not_the_one_already_chosen() {
    let db = db();
    let arrows = card(&db, "Three Arrows");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[arrows], &[]], 0);
    g.test_ink(0, 3);
    let a = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    let b = g.test_spawn(1, card(&db, "Genie - Investigative Mind"), false, false).unwrap();
    play(&mut g, arrows);
    let first = offered_with(&mut g, Move::Choose(a as u16));
    assert!(first.contains(&Move::Choose(b as u16)));
    g.apply(Move::Choose(a as u16));
    let second = offered_with(&mut g, Move::Choose(b as u16));
    assert!(!second.contains(&Move::Choose(a as u16)), "Cetus was already chosen: {second:?}");
    g.apply(Move::Choose(b as u16));
    settle(&mut g);
    assert_eq!((g.test_damage_of(a), g.test_damage_of(b)), (2, 1));
}

/// Only the challenging and the challenged character are in a challenge (4.6.2), and a character
/// is banished by challenge damage only for damage taken in the challenge since the last game
/// state check (1.8.1.4; engine.py `_check` takes `damage_pending` once). Robin Hood - Champion of
/// Sherwood ("When this character is banished in a challenge, you may draw a card") banished by
/// TWIN BLADES while the challenge's bag resolves isn't banished in a challenge. Rust counted every
/// banish until the challenge ended.
#[test]
fn b14_a_character_an_ability_banishes_during_a_challenge_is_not_banished_in_it() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_drops(0, 1);
    let w = g.test_spawn(0, card(&db, "Wasabi - Called into Battle"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Genie - Investigative Mind"), true, false).unwrap();
    let robin = g.test_spawn(1, card(&db, "Robin Hood - Champion of Sherwood"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: w, defender: d });
    offered_with(&mut g, Move::Choose(robin as u16));
    g.apply(Move::Choose(robin as u16));
    assert!(!g.test_in_play(robin), "6 damage banished him");
    assert!(g.is_settled(), "THE GOOD OF OTHERS didn't trigger: {:?}", g.legal().as_slice());
}

/// Merida - Formidable Archer, STEADY AIM: "Whenever one of your actions deals damage to an opposing
/// character, deal 2 damage to that character." The "damage_dealt" event's player is the damaged
/// card's (events.py `_emit`), and the listener needs the damage's source to be your action
/// (`damage_source_owner`, `detail_equals` `damage_source_type`; rule 1.9.5's example). Challenge
/// damage, now announced, doesn't trigger it; Smash does. Rust read the event's player as the
/// dealer's, so Merida fired for the opponent's actions and never for yours.
#[test]
fn b14_merida_steady_aim_follows_your_actions_only() {
    let db = db();
    let smash = card(&db, "Smash");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smash], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, card(&db, "Merida - Formidable Archer"), false, false).unwrap();
    let baloo = g.test_spawn(0, card(&db, "Baloo - Laid-Back Bear"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Genie - Investigative Mind"), true, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: baloo, defender: d });
    settle(&mut g);
    assert_eq!(g.test_damage_of(d), 2, "challenge damage only");
    play(&mut g, smash);
    drive(&mut g, &[Move::Choose(foe as u16)]);
    assert_eq!(g.test_damage_of(foe), 5, "Smash's 3, then STEADY AIM's 2");
}

// ---- B14 review: banished in a challenge, Challenger, the amount dealt, Ward lists, replaced damage.

/// Plays until settled, choosing the card in `want` whenever it is offered and otherwise the
/// first move that isn't Decline (accepting every "may"). Every list that offers `want` is a list
/// of cards to choose, and must not offer the card in `never`. Returns how many such lists there
/// were. (Option prompts also use `Choose(i)` with small `i`, so tests keep both slots above 1.)
fn drive_never(g: &mut Game, want: u8, never: u8) -> usize {
    let mut lists = 0;
    for _ in 0..48 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = if moves.contains(&Move::Choose(want as u16)) {
            assert!(!moves.contains(&Move::Choose(never as u16)), "slot {never} offered: {moves:?}");
            lists += 1;
            Move::Choose(want as u16)
        } else {
            moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0])
        };
        g.apply(m);
    }
    assert!(g.is_settled(), "did not settle");
    lists
}

/// Plays until settled, accepting every "may" (the first move that isn't Decline).
fn accept_all(g: &mut Game) {
    for _ in 0..48 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        g.apply(moves.iter().copied().find(|m| *m != Move::Decline).unwrap_or(moves[0]));
    }
    panic!("did not settle");
}

/// Rule 4.6.9 Example B with Core cards: Kuzco - Temperamental Emperor's NO TOUCHY ("When this
/// character is challenged and banished, you may banish the challenging character") banishes Robin
/// Hood - Champion of Sherwood while the challenge's bag resolves. He is still in the challenge
/// (4.6.2, 4.6.7), so THE GOOD OF OTHERS ("When this character is banished in a challenge, you may
/// draw a card") triggers. The lab Banish op passed "not in a challenge"; only the first check's
/// challenge-damage banishes counted.
#[test]
fn b14_combatant_banished_by_an_effect_is_banished_in_the_challenge() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let robin = g.test_spawn(0, card(&db, "Robin Hood - Champion of Sherwood"), false, false).unwrap();
    let kuzco = g.test_spawn(1, card(&db, "Kuzco - Temperamental Emperor"), true, false).unwrap();
    g.test_damage(kuzco, 1);
    let before = player(&g, 0)["hand"].as_array().map_or(0, |a| a.len());
    g.apply(Move::Challenge { attacker: robin, defender: kuzco });
    accept_all(&mut g);
    assert!(!g.test_in_play(kuzco));
    assert!(!g.test_in_play(robin), "NO TOUCHY banished him");
    assert_eq!(player(&g, 0)["lore"].as_i64(), Some(2), "SKILLED COMBATANT: he banished Kuzco in the challenge");
    assert_eq!(player(&g, 0)["hand"].as_array().map_or(0, |a| a.len()), before + 1, "THE GOOD OF OTHERS drew a card");
}

/// Rules 4.6.2 and 4.6.7: a combatant banished at a later game state check, while the challenge's
/// bag still resolves, is banished in a challenge. Robin Hood - Champion of Sherwood (4 damage)
/// challenges Pete - Created by the Vine; Pete is banished, The Vine - Towering Stalk's HOSTILE
/// SWARM deals 1 damage to each opposing character, and Robin is banished at the next check: THE
/// GOOD OF OTHERS draws. The fix had limited it to the first check after challenge damage.
#[test]
fn b14_combatant_banished_at_a_later_check_is_banished_in_the_challenge() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let robin = g.test_spawn(0, card(&db, "Robin Hood - Champion of Sherwood"), false, false).unwrap();
    g.test_damage(robin, 4);
    g.test_spawn(1, card(&db, "The Vine - Towering Stalk"), false, false).unwrap();
    let pete = g.test_spawn(1, card(&db, "Pete - Created by the Vine"), true, false).unwrap();
    let before = player(&g, 0)["hand"].as_array().map_or(0, |a| a.len());
    g.apply(Move::Challenge { attacker: robin, defender: pete });
    accept_all(&mut g);
    assert!(!g.test_in_play(pete));
    assert!(!g.test_in_play(robin), "HOSTILE SWARM's 1 damage banished him");
    assert_eq!(player(&g, 0)["hand"].as_array().map_or(0, |a| a.len()), before + 1, "THE GOOD OF OTHERS drew a card");
}

/// Rule 8.5.1: Challenger +N is "+N ¤ while this character is challenging", and 4.6.7: "while
/// challenging" ends once the challenge's bag is empty. TWIN BLADES resolves in that bag, so "this
/// character's ¤" counts Swordplay's Challenger +3: 4 + 2 (BRING THE HEAT) + 3 = 9 (engine.py
/// `stat()` adds Challenger for the attacker). `base_stat` read `strength_of`, without it.
#[test]
fn b14_twin_blades_counts_challenger_while_challenging() {
    let db = db();
    let sword = card(&db, "Swordplay");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sword], &[]], 0);
    g.test_ink(0, 3);
    g.test_drops(0, 1);
    let w = g.test_spawn(0, card(&db, "Wasabi - Called into Battle"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Genie - Investigative Mind"), true, false).unwrap();
    let manny = g.test_spawn(1, card(&db, "Headless Manhorse - Manny"), false, false).unwrap();
    play(&mut g, sword);
    drive(&mut g, &[Move::Choose(w as u16)]);
    assert_eq!(g.test_strength(w), 6, "Challenger only counts while challenging");
    g.apply(Move::Challenge { attacker: w, defender: d });
    drive(&mut g, &[Move::Choose(manny as u16)]);
    assert!(!g.test_in_play(d), "9 challenge damage (6 + Challenger 3) banished Genie (7 ⛉)");
    assert_eq!(g.test_damage_of(manny), 9, "TWIN BLADES: his ¤ while challenging");
}

/// Mulan - Elite Archer (2 ¤), TRIPLE SHOT: "deal the same amount of damage to up to 2 other chosen
/// characters". Into Eeyore - Overstuffed Donkey (Resist +1) she deals 1: the damage dealt is the
/// total after damage modifiers (rules 1.9.4.2-1.9.4.3, 4.6.6.1-4.6.6.2; 8.8.1: Resist "modifies
/// the amount of damage dealt"). Maudie - Exasperated Nursemaid (Resist +1) then takes 0 and
/// Cetus - Mighty Serpent 1. Rust and Python used her ¤ before Resist (2).
#[test]
fn b14_mulan_deals_the_amount_she_dealt_after_resist() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, card(&db, "Mulan - Elite Archer"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Eeyore - Overstuffed Donkey"), true, false).unwrap();
    let maudie = g.test_spawn(1, card(&db, "Maudie - Exasperated Nursemaid"), false, false).unwrap();
    let cetus = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: m, defender: d });
    offered_with(&mut g, Move::Choose(maudie as u16));
    g.apply(Move::Choose(maudie as u16));
    g.apply(Move::Choose(cetus as u16));
    settle(&mut g);
    assert_eq!((g.test_damage_of(d), g.test_damage_of(maudie), g.test_damage_of(cetus)), (1, 0, 1));
}

/// Rule 1.9.5: a character whose damage modifiers reduce to 0 is still considered to deal damage.
/// Mulan - Elite Archer (2 ¤) into Omnidroid - Ultimate Iteration (Resist +2) deals 0, and TRIPLE
/// SHOT still triggers, for 0 (the amount she dealt).
#[test]
fn b14_damage_reduced_to_zero_is_still_dealt_in_a_challenge() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, card(&db, "Mulan - Elite Archer"), false, false).unwrap();
    let d = g.test_spawn(1, card(&db, "Omnidroid - Ultimate Iteration"), true, false).unwrap();
    let cetus = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: m, defender: d });
    let offered = offered_with(&mut g, Move::Choose(cetus as u16));
    assert!(offered.contains(&Move::Decline), "up to 2: {offered:?}");
    g.apply(Move::Choose(cetus as u16));
    settle(&mut g);
    assert_eq!((g.test_damage_of(d), g.test_damage_of(cetus)), (0, 0));
    assert!(g.test_dealt_this_turn().iter().any(|(s, _)| *s == d), "Mulan dealt damage to Omnidroid");
}

/// Rule 1.9.5's own example: Merida - Formidable Archer's STEADY AIM ("Whenever one of your
/// actions deals damage to an opposing character, deal 2 damage to that character") triggers when
/// Smash's 3 damage is reduced to 0 by Namaari - Resolute Daughter's Resist +3. Both deals are
/// "damage_dealt" events on Namaari; she takes none.
#[test]
fn b14_steady_aim_triggers_on_damage_resist_reduces_to_zero() {
    let db = db();
    let smash = card(&db, "Smash");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smash], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, card(&db, "Merida - Formidable Archer"), false, false).unwrap();
    let namaari = g.test_spawn(1, card(&db, "Namaari - Resolute Daughter"), false, false).unwrap();
    play(&mut g, smash);
    drive(&mut g, &[Move::Choose(namaari as u16)]);
    settle(&mut g);
    assert_eq!(g.test_damage_of(namaari), 0);
    let dealt = g.test_dealt_this_turn().iter().filter(|(s, _)| *s == namaari).count();
    assert_eq!(dealt, 2, "Smash, then STEADY AIM");
}

/// Rule 6.5.4: a replaced event never happens. Lilo - Bundled Up (EXTRA LAYERS: "During each
/// opponent's turn, the first time this character would take damage, she takes no damage
/// instead") replaces Smash's damage, so it isn't dealt and STEADY AIM doesn't trigger (its 2
/// damage would banish her); Wasabi - Called into Battle's challenge damage to her is replaced the
/// same way, and TWIN BLADES doesn't trigger.
#[test]
fn b14_replaced_damage_is_not_dealt() {
    let db = db();
    let smash = card(&db, "Smash");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smash], &[]], 0);
    g.test_ink(0, 3);
    g.test_spawn(0, card(&db, "Merida - Formidable Archer"), false, false).unwrap();
    let lilo = g.test_spawn(1, card(&db, "Lilo - Bundled Up"), false, false).unwrap();
    play(&mut g, smash);
    drive(&mut g, &[Move::Choose(lilo as u16)]);
    settle(&mut g);
    assert!(g.test_in_play(lilo), "no STEADY AIM");
    assert_eq!(g.test_damage_of(lilo), 0);
    assert!(g.test_dealt_this_turn().is_empty());

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let w = g.test_spawn(0, card(&db, "Wasabi - Called into Battle"), false, false).unwrap();
    let lilo = g.test_spawn(1, card(&db, "Lilo - Bundled Up"), true, false).unwrap();
    g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: w, defender: lilo });
    assert!(g.is_settled(), "TWIN BLADES didn't trigger: {:?}", g.legal().as_slice());
    assert!(g.test_in_play(lilo));
    assert_eq!(g.test_damage_of(w), 1, "Lilo's 1 ¤ is dealt to Wasabi");
}

/// TWIN BLADES needs damage dealt "to another character": a location Wasabi challenges isn't one
/// (the listener's subject filter is Character), so nothing triggers.
#[test]
fn b14_twin_blades_ignores_a_challenged_location() {
    let db = db();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let w = g.test_spawn(0, card(&db, "Wasabi - Called into Battle"), false, false).unwrap();
    let loc = g.test_spawn(1, card(&db, "Agrabah - Marketplace"), false, false).unwrap();
    g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    g.apply(Move::Challenge { attacker: w, defender: loc });
    assert!(g.is_settled(), "TWIN BLADES didn't trigger: {:?}", g.legal().as_slice());
    assert_eq!(g.test_damage_of(loc), 4);
}

/// Rule 8.15.1 in the damage-payment list (DPAY_TARGET): The Robot Queen's MAJOR MALFUNCTION
/// ("you may pay 1 ⬡ and banish this item to deal 2 damage to chosen character") can't choose
/// Kaa - Suspicious Serpent (Ward).
#[test]
fn b14_ward_character_is_not_offered_to_damage_payment() {
    let db = db();
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[baloo], &[]], 0);
    g.test_ink(0, 5);
    let queen = g.test_spawn(0, card(&db, "The Robot Queen"), false, false).unwrap();
    g.test_spawn(0, card(&db, "Genie - Investigative Mind"), false, false).unwrap();
    let kaa = g.test_spawn(1, card(&db, "Kaa - Suspicious Serpent"), false, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    assert!(kaa > 1 && foe > 1);
    play(&mut g, baloo);
    assert!(drive_never(&mut g, foe, kaa) > 0, "Cetus was offered");
    assert_eq!(g.test_damage_of(foe), 2);
    assert!(!g.test_in_play(queen));
}

/// Rule 8.15.1 in the refusal-draw list (CR_TARGET): Hades - Looking for a Deal's WHAT D'YA SAY?
/// ("you may choose an opposing character") can't choose Kaa - Suspicious Serpent (Ward).
#[test]
fn b14_ward_character_is_not_offered_to_hades() {
    let db = db();
    let hades = card(&db, "Hades - Looking for a Deal");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hades], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, card(&db, "Genie - Investigative Mind"), false, false).unwrap();
    g.test_spawn(0, card(&db, "Baloo - Laid-Back Bear"), false, false).unwrap();
    let kaa = g.test_spawn(1, card(&db, "Kaa - Suspicious Serpent"), false, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    assert!(kaa > 1 && foe > 1);
    play(&mut g, hades);
    assert!(drive_never(&mut g, foe, kaa) > 0, "Cetus was offered");
    assert!(g.test_in_play(kaa));
}

/// Rule 8.15.1 in the single-target pick (`ensure_target`, `lab_pick_targets`): Sudden Scare's
/// "Put chosen opposing character into their player's inkwell facedown" can't choose Kaa -
/// Suspicious Serpent (Ward).
#[test]
fn b14_ward_character_is_not_offered_to_sudden_scare() {
    let db = db();
    let scare = card(&db, "Sudden Scare");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scare], &[]], 0);
    g.test_ink(0, 4);
    g.test_spawn(0, card(&db, "Genie - Investigative Mind"), false, false).unwrap();
    g.test_spawn(0, card(&db, "Baloo - Laid-Back Bear"), false, false).unwrap();
    let kaa = g.test_spawn(1, card(&db, "Kaa - Suspicious Serpent"), false, false).unwrap();
    let foe = g.test_spawn(1, card(&db, "Cetus - Mighty Serpent"), false, false).unwrap();
    assert!(kaa > 1 && foe > 1);
    play(&mut g, scare);
    assert!(drive_never(&mut g, foe, kaa) > 0, "Cetus was offered");
    assert!(!g.test_in_play(foe), "Cetus went to the inkwell");
    assert!(g.test_in_play(kaa));
}

/// Rule 8.15.1 in the name-pair list (RV_NP_CHAR): Rapunzel - Outgoing Artist's PICTURE PERFECT
/// ("Whenever this character quests, you may choose another character and reveal a character card
/// in your hand. If they have the same name, draw a card.") can't choose Kaa - Suspicious Serpent
/// (Ward); Cetus - Mighty Serpent, named like the card revealed, draws.
#[test]
fn b14_ward_character_is_not_offered_to_a_name_pair() {
    let db = db();
    let cetus_card = card(&db, "Cetus - Mighty Serpent");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[cetus_card], &[]], 0);
    g.test_spawn(0, card(&db, "Genie - Investigative Mind"), false, false).unwrap();
    let rapunzel = g.test_spawn(0, card(&db, "Rapunzel - Outgoing Artist"), false, false).unwrap();
    let kaa = g.test_spawn(1, card(&db, "Kaa - Suspicious Serpent"), false, false).unwrap();
    let foe = g.test_spawn(1, cetus_card, false, false).unwrap();
    assert!(kaa > 1 && foe > 1);
    let before = g.hand_len(0);
    g.apply(Move::Quest(rapunzel));
    assert!(drive_never(&mut g, foe, kaa) > 0, "Cetus was offered");
    assert_eq!(g.hand_len(0), before + 1, "same name: draw a card");
}

// ---- Round 5, under-pile-and-last-known: the cards under a card are one pile (Shift bases,
// Boost and put-under cards; rules 5.1.1.5-5.1.1.7, 8.4.1), and a card that left play is read by
// its last-known information (6.7.7). ----

/// The pile under the card in `slot`, from the summary (`under{n}`).
fn under_shown(g: &Game, p: usize, prefix: &str) -> usize {
    let board = names(&player(g, p)["board"]);
    let row = board.iter().find(|b| b.starts_with(prefix)).expect("on the board");
    let field = row.split('|').find(|f| f.starts_with("under")).unwrap();
    field["under".len()..].parse().unwrap()
}

/// RULES-CHECK B19. Goofy - Ghost of Jacob Marley, GRAVE OUTCOME: "When this character is
/// banished, each opponent chooses and discards a card for each card that was under him." With
/// no card under him that is no card at all; a computed amount was raised to 1 (`.max(1)`).
#[test]
fn r5_goofy_discards_nothing_when_nothing_was_under_him() {
    let db = db();
    let goofy = card(&db, "Goofy - Ghost of Jacob Marley");
    let maui = card(&db, "Maui - Demigod");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler, filler], &[]], 0);
    let a = g.test_spawn(0, maui, false, false).unwrap();
    let d = g.test_spawn(1, goofy, true, false).unwrap();
    let before = g.hand_len(0);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert!(!board_has(&g, 1, "Goofy - Ghost of Jacob Marley"), "banished");
    assert_eq!(g.hand_len(0), before, "no card was under him: nothing is discarded");
}

/// Rule 6.7.7 (RULES-CHECK B16/B19): "for each card that was under him" counts the pile he had in
/// play, Boost cards included. Read after he left play, the empty place gave 0 (then 1).
#[test]
fn r5_goofy_counts_the_cards_that_were_under_him() {
    let db = db();
    let goofy = card(&db, "Goofy - Ghost of Jacob Marley");
    let maui = card(&db, "Maui - Demigod");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler, filler], &[]], 0);
    let a = g.test_spawn(0, maui, false, false).unwrap();
    let d = g.test_spawn(1, goofy, true, false).unwrap();
    g.test_put_under(d, 2);
    let before = g.hand_len(0);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert_eq!(g.hand_len(0), before - 2, "two cards were under him: two discards");
}

/// RULES-CHECK B16, rule 6.7.7. Merlin - Completing His Research, LEGACY OF LEARNING: "When this
/// character is banished in a challenge, if he had a card under him, draw 2 cards." The condition
/// read his empty place after the banish and failed.
#[test]
fn r5_merlin_remembers_the_card_he_had_under_him() {
    let db = db();
    let merlin = card(&db, "Merlin - Completing His Research");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, maui, false, false).unwrap();
    let d = g.test_spawn(1, merlin, true, false).unwrap();
    g.test_put_under(d, 1);
    let before = g.hand_len(1);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert!(!board_has(&g, 1, "Merlin - Completing His Research"), "banished in the challenge");
    assert_eq!(g.hand_len(1), before + 2, "he had a card under him: draw 2");
}

/// Rules 8.4.1 and 5.1.1.5: a Boost card is under the character like any other card. Alice -
/// Well-Read Whisper, MYSTICAL INSIGHT: "Whenever this character quests, put all cards from under
/// her into your hand." The Boost card stayed under her (Rust kept Boost cards in a second pile).
#[test]
fn r5_alice_takes_her_boost_card_into_hand() {
    let db = db();
    let alice = card(&db, "Alice - Well-Read Whisper");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let a = g.test_spawn(0, alice, false, false).unwrap();
    g.apply(Move::Boost(a));
    settle(&mut g);
    assert_eq!(under_shown(&g, 0, "Alice - Well-Read Whisper"), 1);
    let before = g.hand_len(0);
    g.apply(Move::Quest(a));
    settle(&mut g);
    assert_eq!(under_shown(&g, 0, "Alice - Well-Read Whisper"), 0, "nothing left under her");
    assert_eq!(g.hand_len(0), before + 1, "the Boost card went to the hand");
}

/// Minnie Mouse - Mrs. Cratchit, A MOTHER'S LOVE: "When you play this character, you may put the
/// top card of your deck facedown under one of your characters or locations with Boost. If you do,
/// draw a card." The card went under, but the "If you do" draw (`reward_operations`) was dropped.
#[test]
fn r5_minnie_draws_after_putting_a_card_under() {
    let db = db();
    let minnie = card(&db, "Minnie Mouse - Mrs. Cratchit");
    let goofy = card(&db, "Goofy - Ghost of Jacob Marley");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[minnie], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(0, goofy, false, false).unwrap();
    play(&mut g, minnie);
    let hand_after_play = g.hand_len(0);
    // Accept the "may", then choose Goofy (the only character with Boost).
    for _ in 0..8 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| !matches!(m, Move::Decline)).unwrap_or(moves[0]);
        g.apply(m);
    }
    assert!(g.is_settled());
    assert_eq!(under_shown(&g, 0, "Goofy - Ghost of Jacob Marley"), 1, "the top card went under Goofy");
    assert_eq!(g.hand_len(0), hand_after_play + 1, "if you do, draw a card");
}

/// Sulley & Boo - Scare Buddies, THE POWER OF FRIENDSHIP: "When this character is banished, if any
/// of the cards that were under them are character cards, you may play those characters from your
/// discard for free." Only the cards that were under them (Python `instances_event_field:
/// under_instances`), and all of them (`play_all`); any character in the discard was offered.
#[test]
fn r5_sulley_and_boo_play_only_the_cards_that_were_under_them() {
    let db = db();
    let sulley = card(&db, "Sulley & Boo - Scare Buddies");
    let maui = card(&db, "Maui - Demigod");
    let lilo = card(&db, "Lilo - Making a Wish");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(lilo);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, maui, false, false).unwrap();
    let d = g.test_spawn(1, sulley, true, false).unwrap();
    g.test_put_under(d, 2);
    g.test_discard(1, mickey);
    g.apply(Move::Challenge { attacker: a, defender: d });
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| !matches!(m, Move::Decline)).unwrap_or(moves[0]);
        g.apply(m);
    }
    assert!(g.is_settled());
    let board = names(&player(&g, 1)["board"]);
    assert_eq!(board.iter().filter(|b| b.starts_with("Lilo - Making a Wish")).count(), 2, "both cards that were under them");
    assert!(!board_has(&g, 1, "Mickey Mouse - True Friend"), "a character that wasn't under them stays in the discard");
}

/// Rule 5.1.1.7: "If the top card in a stack leaves play, all cards in the stack move to the same
/// zone as the top card." Mickey Mouse & Minnie Mouse - Adventuring Duo, THINKING OF YOU: "If this
/// character would be banished, put them into your inkwell facedown and exerted instead." The
/// cards under the Duo went to the discard (Python `remove_batch` sends the stack to the inkwell).
#[test]
fn r5_a_stack_banished_into_the_inkwell_goes_there_whole() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, maui, false, false).unwrap();
    let d = g.test_spawn(1, duo, true, false).unwrap();
    g.test_put_under(d, 2);
    let ink_before = player(&g, 1)["ink"].as_u64().unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    assert_eq!(player(&g, 1)["ink"].as_u64().unwrap(), ink_before + 3, "the Duo and both cards under it");
    assert_eq!(g.test_discard_len(1), 0, "nothing goes to the discard");
}

/// resolution.py `bottom_deck` (Shere Khan - Ruthless Entrepreneur: "put chosen opposing character
/// with 3 ¤ or less on the bottom of their player's deck"): the character and the card under it
/// go to the bottom (5.1.1.7) in the order the deck's owner chooses (Python `order_limbo`; the
/// rules give no order for one stack). Rust put them in one fixed order.
#[test]
fn r5_a_stack_put_on_the_bottom_is_ordered_by_its_owner() {
    let db = db();
    let khan = card(&db, "Shere Khan - Ruthless Entrepreneur");
    let merlin = card(&db, "Merlin - Completing His Research");
    let filler = card(&db, "Hen Wen's Visions");
    let other = card(&db, "Lilo - Making a Wish");
    let deck = deck_of(filler);
    let mut deck1 = deck_of(filler);
    deck1.push(other);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck1], [&[khan], &[]], 0);
    g.test_ink(0, 7);
    let m = g.test_spawn(1, merlin, false, false).unwrap();
    g.test_put_under(m, 1);
    play(&mut g, khan);
    let mut bottoms = std::collections::BTreeSet::new();
    let mut explore = vec![g.clone()];
    while let Some(h) = explore.pop() {
        if h.is_settled() {
            bottoms.insert(h.summary()["players"][1]["deck"].to_string());
            continue;
        }
        for mv in h.legal().as_slice() {
            let mut k = h.clone();
            k.apply(*mv);
            explore.push(k);
        }
    }
    assert!(bottoms.len() >= 2, "the owner orders Merlin and the card under him: {bottoms:?}");
}

/// Rule 8.10.6: "A shifted character retains whatever damage is on the character or characters
/// it's put on top of." A Duo Shift onto two damaged characters keeps both amounts (Python
/// `cover_shift_bases` sums them); merging the two stacks kept only the first one's damage.
#[test]
fn r5_a_duo_shift_keeps_the_damage_of_both_characters() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Beloved Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[duo], &[]], 0);
    g.test_ink(0, 7);
    let a = g.test_spawn(0, mickey, false, false).unwrap();
    let b = g.test_spawn(0, minnie, false, false).unwrap();
    g.test_damage(a, 1);
    g.test_damage(b, 2);
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. }))
        .expect("the Duo Shift is offered");
    g.apply(m);
    settle(&mut g);
    let s = slot_of(&g, duo);
    assert_eq!(g.test_damage_of(s), 3, "1 + 2 damage");
    assert_eq!(under_shown(&g, 0, "Mickey Mouse & Minnie Mouse"), 2, "both covered cards are under it");
}

/// Resolve pending choices, taking every "you may" (the first move that isn't a decline).
fn settle_yes(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| !matches!(m, Move::Decline)).unwrap_or(moves[0]);
        g.apply(m);
    }
    panic!("did not settle");
}

/// Every settled position reachable from `g`.
fn outcomes(g: &Game) -> Vec<Game> {
    let mut out = Vec::new();
    let mut stack = vec![g.clone()];
    while let Some(h) = stack.pop() {
        assert!(out.len() < 5000, "too many outcomes");
        if h.is_settled() {
            out.push(h);
            continue;
        }
        for mv in h.legal().as_slice() {
            let mut k = h.clone();
            k.apply(*mv);
            stack.push(k);
        }
    }
    out
}

/// Rules 6.2.4, 6.7.7, 5.3.1 (review of round 5). Ursula - Deal Maker, BY THE WAY: "At the end of
/// your turn, if this character is exerted, put chosen character of yours into your inkwell
/// facedown and exerted." John Smith - Snow Tracker, FOLLOW THE TRACKS: "At the end of your turn,
/// if this character is exerted and none of your characters challenged this turn, gain 1 lore."
/// When Ursula's resolves first and puts John into the inkwell, his "if" is checked as it resolves
/// (6.2.4): in the inkwell he is a character card, no character (5.3.1), and 6.7.7 keeps only
/// characteristics, not that he was exerted. He gains nothing. The departure snapshot made him gain
/// 1 lore.
#[test]
fn r5_john_smith_put_into_the_inkwell_first_gains_nothing() {
    let db = db();
    let ursula = card(&db, "Ursula - Deal Maker");
    let john = card(&db, "John Smith - Snow Tracker");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, ursula, true, false).unwrap();
    g.test_spawn(0, john, true, false).unwrap();
    let lore = g.lore(0);
    g.apply(Move::EndTurn);
    let seen: std::collections::BTreeSet<(i16, bool)> =
        outcomes(&g).iter().map(|o| (o.lore(0) - lore, board_has(o, 0, "John Smith"))).collect();
    // John's first (+1), then John or Ursula into the inkwell; Ursula's first, choosing Ursula:
    // John is still exerted in play (+1); choosing John: nothing.
    assert!(seen.contains(&(0, false)), "John put into the inkwell first gains no lore: {seen:?}");
    assert!(seen.contains(&(1, true)), "{seen:?}");
}

/// Present tense on a quest trigger (review of round 5; 6.2.4, 5.1.1.7): Pete - Ghost of Christmas
/// Future, FOREBODING GLANCE: "Whenever this character quests, look at a number of cards from the
/// top of your deck equal to the number of cards under him." Read as it resolves, with Pete still
/// in play, the count is the cards under him now.
#[test]
fn r5_a_present_tense_count_reads_the_source_in_play() {
    let db = db();
    let pete = card(&db, "Pete - Ghost of Christmas Future");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let p = g.test_spawn(0, pete, false, false).unwrap();
    g.test_put_under(p, 2);
    let hand = g.hand_len(0);
    g.apply(Move::Quest(p));
    settle(&mut g);
    assert_eq!(g.hand_len(0), hand + 1, "looked at 2, put one into the hand");
}

/// Come Out and Fight!: "Put all cards from under chosen character, item, or location on the
/// bottom of their player's deck in a random order. Draw a card." (zone_rules.py
/// `zone_under_random`). The cards went into the hand.
#[test]
fn r5_come_out_and_fight_puts_the_cards_on_the_bottom_of_their_deck() {
    let db = db();
    let coaf = card(&db, "Come Out and Fight!");
    let kanga = card(&db, "Kanga - Peaceful Gatherer");
    let lilo = card(&db, "Lilo - Making a Wish");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    // Top card first: the two Lilos are the top cards, put under Kanga.
    let mut deck1 = deck.clone();
    deck1.insert(0, lilo);
    deck1.insert(0, lilo);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck1], [&[coaf], &[]], 0);
    g.test_ink(0, 5);
    let k = g.test_spawn(1, kanga, false, false).unwrap();
    g.test_put_under(k, 2);
    let (hand0, hand1, deck1_len) = (g.hand_len(0), g.hand_len(1), g.deck_len(1));
    play(&mut g, coaf);
    settle(&mut g);
    assert_eq!(g.hand_len(1), hand1, "nothing goes into their hand");
    assert_eq!(g.deck_len(1), deck1_len + 2, "both cards go into their player's deck");
    let bottom: Vec<String> = names(&player(&g, 1)["deck"]).into_iter().rev().take(2).collect();
    assert!(bottom.iter().all(|n| n.starts_with("Lilo - Making a Wish")), "on the bottom: {bottom:?}");
    assert_eq!(under_shown(&g, 1, "Kanga"), 0);
    assert_eq!(g.hand_len(0), hand0 - 1 + 1, "Come Out and Fight! left the hand, and its player drew a card");
}

/// Donald Duck - Fred Honeywell, WELL WISHES: "During opponents' turns, whenever one of your other
/// characters is banished, you may draw a card for each card that was under them." Python records
/// `event_under_count` with the event (events.py `_emit`); Rust read context key 2 as 0.
#[test]
fn r5_donald_draws_for_each_card_that_was_under_the_banished_character() {
    let db = db();
    let donald = card(&db, "Donald Duck - Fred Honeywell");
    let kanga = card(&db, "Kanga - Peaceful Gatherer");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, maui, false, false).unwrap();
    g.test_spawn(1, donald, false, false).unwrap();
    let k = g.test_spawn(1, kanga, true, false).unwrap();
    g.test_put_under(k, 2);
    let before = g.hand_len(1);
    g.apply(Move::Challenge { attacker: a, defender: k });
    settle_yes(&mut g);
    assert!(!board_has(&g, 1, "Kanga"), "banished in the challenge");
    assert_eq!(g.hand_len(1), before + 2, "two cards were under her: two draws");
}

/// Last-known information belongs to the card, not to its place (6.7.7; Python compares
/// `source_instance`). Sulley & Boo - Scare Buddies challenges Goofy - Ghost of Jacob Marley and both
/// are banished. THE POWER OF FRIENDSHIP resolves first and plays the character that was under
/// Sulley into the place Goofy left; GRAVE OUTCOME must still count the 2 cards that were under
/// Goofy, not the new card's 0.
#[test]
fn r5_last_known_information_follows_the_card_not_its_place() {
    let db = db();
    let goofy = card(&db, "Goofy - Ghost of Jacob Marley");
    let sulley = card(&db, "Sulley & Boo - Scare Buddies");
    let lilo = card(&db, "Lilo - Making a Wish");
    let filler = card(&db, "Hen Wen's Visions");
    let mut deck0 = deck_of(filler);
    deck0.insert(0, lilo);
    let deck1 = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [&[filler, filler, filler], &[]], 0);
    let gf = g.test_spawn(1, goofy, true, false).unwrap();
    g.test_put_under(gf, 2);
    let s = g.test_spawn(0, sulley, false, false).unwrap();
    g.test_put_under(s, 1);
    g.test_damage(s, 1);
    assert!(gf < s, "Goofy's place is the first free one after the challenge");
    let hand = g.hand_len(0);
    g.apply(Move::Challenge { attacker: s, defender: gf });
    settle_yes(&mut g);
    assert!(board_has(&g, 0, "Lilo - Making a Wish"), "played from under Sulley & Boo");
    assert_eq!(g.test_card_at(gf), Some(lilo), "into the place Goofy left");
    assert_eq!(g.hand_len(0), hand - 2, "two cards were under Goofy: two discards");
}

/// Mulan - Resourceful Recruit, RIGOROUS TRAINING: "Whenever this character quests, gain lore equal
/// to her ¤, to a maximum of 6 lore." Her ¤ is her current ¤ with every change (Python `stat`):
/// Lumiere - Fiery Friend's "Your other characters get +1 ¤" makes it 2. Rust read the printed ¤
/// plus this turn's changes (1). The same read serves Wasabi - Called into Battle's TWIN BLADES
/// ("damage equal to this character's ¤") and Zipper - Big Helper.
#[test]
fn r5_a_source_stat_reads_the_full_value() {
    let db = db();
    let mulan = card(&db, "Mulan - Resourceful Recruit");
    let lumiere = card(&db, "Lumiere - Fiery Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, lumiere, false, false).unwrap();
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    assert_eq!(g.test_strength(m), 2);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert_eq!(g.lore(0), 2, "her 2 ¤ (her ◊ is 0)");
}

/// The Frozen Vine - Monstrous Plant, PERSISTENT PROBLEM: "When this location is banished, if there
/// was an exerted character here, return this card from your discard to your hand." Past tense on
/// its own banishing (1.2.1): the characters that were at it as it left (Python
/// `source_exerted_here`). Rust read `pr_had_exerted_here` as always false.
#[test]
fn r5_the_frozen_vine_remembers_the_exerted_character_that_was_there() {
    let db = db();
    let vine = card(&db, "The Frozen Vine - Monstrous Plant");
    let lilo = card(&db, "Lilo - Making a Wish");
    let maui = card(&db, "Maui - Demigod");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for exerted in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 9);
        let v = g.test_spawn(0, vine, false, false).unwrap();
        let l = g.test_spawn(0, lilo, false, false).unwrap();
        g.apply(Move::Relocate { character: l, location: v });
        settle(&mut g);
        assert_eq!(g.test_at(l), v);
        if exerted {
            g.apply(Move::Quest(l));
            settle(&mut g);
        }
        assert_eq!(g.test_exerted(l), exerted);
        g.test_main(1);
        let a = g.test_spawn(1, maui, false, false).unwrap();
        let hand = g.hand_len(0);
        g.apply(Move::Challenge { attacker: a, defender: v });
        settle(&mut g);
        assert!(!board_has(&g, 0, "The Frozen Vine"), "banished in the challenge");
        assert_eq!(g.hand_len(0), hand + exerted as u8, "exerted character there: {exerted}");
    }
}

/// Rule 7.4.3 (batch_rules.py `remove_batch`): the cards one game state check banishes are
/// remembered before any of them leaves play. Lilo - Making a Wish, exerted at The Frozen Vine -
/// Monstrous Plant, is banished in the same check as the Vine, and is banished first (she is in the
/// earlier place), yet "if there was an exerted character here" still sees her: PERSISTENT PROBLEM
/// returns the Vine to its owner's hand.
#[test]
fn r5_the_frozen_vine_banished_with_the_exerted_character_there_remembers_her() {
    let db = db();
    let vine = card(&db, "The Frozen Vine - Monstrous Plant");
    let lilo = card(&db, "Lilo - Making a Wish");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let l = g.test_spawn(0, lilo, false, false).unwrap();
    let v = g.test_spawn(0, vine, false, false).unwrap();
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    assert!(l < v, "Lilo is banished first");
    g.apply(Move::Relocate { character: l, location: v });
    settle(&mut g);
    g.apply(Move::Quest(l));
    settle(&mut g);
    assert_eq!(g.test_at(l), v);
    assert!(g.test_exerted(l));
    let hand = g.hand_len(0);
    g.test_damage(l, 1);
    g.test_damage(v, 4);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert!(!board_has(&g, 0, "The Frozen Vine"), "the Vine is banished");
    assert!(!board_has(&g, 0, "Lilo"), "Lilo is banished with it");
    assert_eq!(g.hand_len(0), hand + 1, "the Vine returns to the hand");
}

// ---- Round 5, zone moves: returns, mass moves and zone picks. ----

/// B20. Returning a card to its player's hand, or putting it into an inkwell, is leaving play
/// (rules 7.4.1, 7.4.3; batch_rules.py `remove_batch` fires "leaves play" for every destination).
/// Gadget Hackwrench - Finder of Lost Parts: "When this character leaves play, you may return an
/// item card from your discard to your hand", returned by Narrow Escape. Mickey Mouse - Snowboard
/// Ace: "… when he leaves play, each opponent chooses and discards a card", put into the inkwell by
/// Randall Boggs - Scary Smart. Neither ability used to trigger.
#[test]
fn b20_returned_or_inked_characters_leave_play() {
    let db = db();
    let escape = card(&db, "Narrow Escape");
    let gadget = card(&db, "Gadget Hackwrench - Finder of Lost Parts");
    let item = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[escape], &[]], 0);
    g.test_ink(0, 4);
    let s = g.test_spawn(0, gadget, false, false).unwrap();
    g.test_discard(0, item);
    play(&mut g, escape);
    drive(&mut g, &[Move::Choose(s as u16)]);
    let hand = names(&player(&g, 0)["hand"]);
    assert!(hand.contains(&"Gadget Hackwrench - Finder of Lost Parts".to_string()), "{hand:?}");
    assert!(hand.contains(&"Potato".to_string()), "his leaves-play ability returned the item: {hand:?}");

    let randall = card(&db, "Randall Boggs - Scary Smart");
    let mickey = card(&db, "Mickey Mouse - Snowboard Ace");
    let filler = card(&db, "Hen Wen's Visions");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[randall], &[filler]], 0);
    g.test_ink(0, 4);
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    play(&mut g, randall);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert!(!g.test_in_play(m), "Mickey went into the inkwell");
    assert_eq!(names(&player(&g, 1)["hand"]).len(), 0, "the opponent discarded for his leaving play");
    assert_eq!(g.test_discard_len(1), 1);
}

/// The Family Scattered: "Chosen opponent chooses 3 of their characters and returns one of those
/// cards to their hand, puts one on the bottom of their deck, and puts one on the top of their
/// deck." The opponent chooses the three, then names the card for each place in the order written
/// (6.1.2; linked_rules.py `linked_family`). With one character it goes to the hand. It used to
/// do nothing.
#[test]
fn the_family_scattered_moves_the_three_the_opponent_chooses() {
    let db = db();
    let scattered = card(&db, "The Family Scattered");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let aurora = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scattered], &[]], 0);
    g.test_ink(0, 8);
    let a = g.test_spawn(1, tibbs, false, false).unwrap();
    let b = g.test_spawn(1, flounder, false, false).unwrap();
    let kept = g.test_spawn(1, aurora, false, false).unwrap();
    let c = g.test_spawn(1, baloo, false, false).unwrap();
    assert!(a < b && b < kept && kept < c);
    play(&mut g, scattered);
    assert_eq!(g.to_move(), 1, "the opponent chooses");
    // Choose Tibbs, Flounder and Baloo; Baloo to the hand, Tibbs to the bottom, Flounder on top.
    let script = [a, b, c, c, a, b].map(|s| Move::Choose(s as u16));
    drive(&mut g, &script);
    let p1 = player(&g, 1);
    assert_eq!(names(&p1["hand"]), vec!["Baloo - Laid-Back Bear".to_string()]);
    let deck = names(&p1["deck"]);
    assert_eq!(deck.first().map(|s| s.as_str()), Some("Flounder - Voice of Reason"), "top");
    assert_eq!(deck.last().map(|s| s.as_str()), Some("Sergeant Tibbs - Courageous Cat"), "bottom");
    assert!(g.test_in_play(kept) && !g.test_in_play(a) && !g.test_in_play(b) && !g.test_in_play(c));

    let mut g = Game::from_setup(db.clone(), [&deck_of(tibbs), &deck_of(tibbs)], [&[scattered], &[]], 0);
    g.test_ink(0, 8);
    let only = g.test_spawn(1, baloo, false, false).unwrap();
    play(&mut g, scattered);
    settle(&mut g);
    assert!(!g.test_in_play(only));
    assert_eq!(names(&player(&g, 1)["hand"]), vec!["Baloo - Laid-Back Bear".to_string()], "a single one goes to the hand");
}

/// Family Fishing Pole: "⟳, 1 ⬡, Banish this item — Return chosen exerted character of yours to
/// your hand to gain 2 lore" ([A] to [B], 6.1.5.1); Super Relocation Program: "Return chosen
/// character of yours to your hand. If you returned a Hero character this way, draw 2 cards."
/// The rewards (zone_rules.py `zone_permanent_pick`: `reward_lore`, `reward_if_hero`) never came.
#[test]
fn returns_pay_their_rewards() {
    let db = db();
    let pole = card(&db, "Family Fishing Pole");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let p = g.test_spawn(0, pole, false, false).unwrap();
    let t = g.test_spawn(0, tibbs, true, false).unwrap();
    g.apply(activations_of(&g, p)[0]);
    settle(&mut g);
    assert!(!g.test_in_play(t));
    assert_eq!(player(&g, 0)["lore"], 2, "2 lore for the return");

    let program = card(&db, "Super Relocation Program");
    let hero = card(&db, "Aurora - Regal Princess");
    for (who, draws) in [(hero, 2usize), (tibbs, 0)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[program], &[]], 0);
        g.test_ink(0, 4);
        g.test_spawn(0, who, false, false).unwrap();
        let before = names(&player(&g, 0)["hand"]).len();
        play(&mut g, program);
        settle(&mut g);
        let hand = names(&player(&g, 0)["hand"]);
        assert_eq!(hand.len(), before - 1 + 1 + draws, "{hand:?}");
    }
}

/// Narrow Escape: "Return up to 2 chosen characters, items, or locations with cost 2 or less each
/// to their player's hand." "Up to" includes 0 (6.1.3; zone_rules.py `zone_choices` offers
/// `vm_zone_finish`). Rust used to return one card whatever the player wanted.
#[test]
fn narrow_escape_returns_up_to_two() {
    let db = db();
    let escape = card(&db, "Narrow Escape");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let item = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for picks in 0..=2usize {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[escape], &[]], 0);
        g.test_ink(0, 4);
        let t = g.test_spawn(1, tibbs, false, false).unwrap();
        let i = g.test_spawn(1, item, false, false).unwrap();
        assert!(t < i);
        play(&mut g, escape);
        assert!(g.legal().as_slice().contains(&Move::Decline), "finishing is offered");
        let mut script: Vec<Move> = [t, i].iter().take(picks).map(|s| Move::Choose(*s as u16)).collect();
        if picks < 2 {
            script.push(Move::Decline);
        }
        drive(&mut g, &script);
        assert_eq!(names(&player(&g, 1)["hand"]).len(), picks);
        assert_eq!(names(&player(&g, 1)["board"]).len(), 2 - picks);
    }
}

/// Under the Sea: "Put all opposing characters with 2 ¤ or less on the bottom of their players'
/// decks in any order." Every match goes, and their player orders them (rules 7.2.3 and its
/// example; zone_rules.py `_zone_prepare_mass_bottom`). One character used to go, in no chosen
/// order.
#[test]
fn under_the_sea_puts_every_match_on_the_bottom_in_its_players_order() {
    let db = db();
    let sea = card(&db, "Under the Sea");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let big = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sea], &[]], 0);
    g.test_ink(0, 8);
    let low: Vec<u8> = [tibbs, flounder, olaf].iter().map(|c| g.test_spawn(1, *c, false, false).unwrap()).collect();
    let b = g.test_spawn(1, big, false, false).unwrap();
    play(&mut g, sea);
    assert_eq!(g.to_move(), 1, "their player orders them");
    assert_eq!(g.legal().len, 3, "any of the three may go first");
    settle(&mut g);
    assert!(low.iter().all(|s| !g.test_in_play(*s)), "every match left");
    assert!(g.test_in_play(b));
    let deck = names(&player(&g, 1)["deck"]);
    let bottom: Vec<&str> = deck[deck.len() - 3..].iter().map(|s| s.as_str()).collect();
    let mut sorted = bottom.clone();
    sorted.sort();
    assert_eq!(sorted, vec!["Flounder - Voice of Reason", "Olaf - Friendly Snowman", "Sergeant Tibbs - Courageous Cat"]);
}

/// Escape Plan: "Each player chooses 2 of their characters and puts them into their inkwell
/// facedown and exerted." The active player, then the other, chooses among their own characters
/// (6.7.6; zone_rules.py `zone_permanent_choice` with `chooser_side`). The player of Escape Plan
/// used to choose one of their own characters for each player.
#[test]
fn escape_plan_each_player_inks_two_of_their_own() {
    let db = db();
    let plan = card(&db, "Escape Plan");
    let scout = card(&db, "Scout Ahead");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scout, scout, plan], &[]], 0);
    g.test_ink(0, 7);
    let mine: Vec<u8> = (0..3).map(|_| g.test_spawn(0, tibbs, false, false).unwrap()).collect();
    let theirs: Vec<u8> = (0..2).map(|_| g.test_spawn(1, flounder, false, false).unwrap()).collect();
    play(&mut g, scout);
    settle(&mut g);
    play(&mut g, scout);
    settle(&mut g);
    let ink1 = player(&g, 1)["ink"].as_u64().unwrap();
    play(&mut g, plan);
    let mut opponent_chose = false;
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        opponent_chose |= g.to_move() == 1;
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert!(opponent_chose, "the other player chooses their own");
    assert!(theirs.iter().all(|s| !g.test_in_play(*s)), "both of theirs went");
    assert_eq!(player(&g, 1)["ink"].as_u64().unwrap(), ink1 + 2, "into their own inkwell");
    assert_eq!(mine.iter().filter(|s| g.test_in_play(**s)).count(), 1, "two of mine went");
}

/// A card leaving play ends its continuous effects, so the next game state check banishes a
/// character it was keeping alive (1.8.1, 1.8.1.4; Python `_check` always looks). Beast - Gracious
/// Prince: "Your Princess characters get +1 ¤ and +1 ⛉"; Tiana - Diligent Waitress has 3 damage
/// and 3 ⛉. Super Relocation Program returns Beast. Rust only looked after damage.
#[test]
fn leaving_play_ends_a_willpower_bonus_at_the_next_check() {
    let db = db();
    let program = card(&db, "Super Relocation Program");
    let beast = card(&db, "Beast - Gracious Prince");
    let tiana = card(&db, "Tiana - Diligent Waitress");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[program], &[]], 0);
    g.test_ink(0, 4);
    let b = g.test_spawn(0, beast, false, false).unwrap();
    let t = g.test_spawn(0, tiana, false, false).unwrap();
    g.test_damage(t, 3);
    assert!(g.test_in_play(t));
    play(&mut g, program);
    drive(&mut g, &[Move::Choose(b as u16)]);
    assert!(!g.test_in_play(b));
    assert!(!g.test_in_play(t), "Tiana is banished once Beast's bonus is gone");
    assert!(names(&player(&g, 0)["discard"]).contains(&"Tiana - Diligent Waitress".to_string()));
}

/// Above the Crowd: "Put chosen opposing character with 3 ¤ or less on the bottom of their
/// player's deck." A card under the character goes with it (8.10.7) and its player orders the two
/// (resolution.py `bottom_deck`, `order_limbo`). The stack used to keep its order.
#[test]
fn a_stack_put_on_the_bottom_is_ordered_by_its_player() {
    let db = db();
    let crowd = card(&db, "Above the Crowd");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[crowd], &[]], 0);
    g.test_ink(0, 5);
    let s = g.test_spawn(1, baloo, false, false).unwrap();
    g.test_put_under(s, 1);
    play(&mut g, crowd);
    let mut ordered = false;
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        if g.to_move() == 1 && g.legal().len == 2 {
            ordered = true;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert!(ordered, "their player orders the two cards");
    assert!(!g.test_in_play(s));
    let deck = names(&player(&g, 1)["deck"]);
    assert!(deck[deck.len() - 2..].contains(&"Baloo - Laid-Back Bear".to_string()));
}

// ---- Round 5 review, zone moves: the game state check, stack order, and the pinned cases. ----

/// Rule 1.8.1: the game checks "after every turn action is completed … after all effects from an
/// action or ability resolve", and 1.8.1.4 banishes a character whose damage reaches its Willpower;
/// its Example B is a character kept alive by a location's "+2 ⛉ while here". Sergeant Tibbs -
/// Courageous Cat (2 ⛉) has 2 damage at Hidden Cove - Tranquil Haven ("Characters get +1 ¤ and +1 ⛉
/// while here") and moves to Agrabah - Marketplace: the check after the move banishes him. The
/// check used to run only when a flag was set, and a banish with no trigger left the flag set for
/// the next free move, so he survived unless something else had been banished earlier that turn:
/// two positions with the same fingerprint played differently.
#[test]
fn the_state_check_does_not_depend_on_an_earlier_banish() {
    let db = db();
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let market = card(&db, "Agrabah - Marketplace");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for earlier_banish in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 9);
        let here = g.test_spawn(0, cove, false, false).unwrap();
        let there = g.test_spawn(0, market, false, false).unwrap();
        let t = g.test_spawn(0, tibbs, false, false).unwrap();
        let b = g.test_spawn(0, baloo, false, false).unwrap();
        let f = g.test_spawn(1, flounder, false, false).unwrap();
        g.apply(Move::Relocate { character: t, location: here });
        settle(&mut g);
        g.test_damage(t, 2);
        if earlier_banish {
            g.test_damage(f, 2);
        }
        g.apply(Move::Quest(b));
        settle(&mut g);
        assert!(g.test_in_play(t) && g.test_at(t) == here, "+1 ⛉ keeps him alive at the Cove");
        assert_eq!(g.test_in_play(f), !earlier_banish);
        g.apply(Move::Relocate { character: t, location: there });
        settle(&mut g);
        assert!(!g.test_in_play(t), "earlier banish {earlier_banish}: 2 damage, 2 ⛉ away from the Cove");
        assert!(names(&player(&g, 0)["discard"]).contains(&"Sergeant Tibbs - Courageous Cat".to_string()));
    }
}

/// Hades - Looking for a Deal: "… draw 2 cards unless that character's player puts that card on the
/// bottom of their deck." Python puts it there with resolution.py `bottom_deck`, so the cards of a
/// stack go with it (8.10.7) and their player orders them (`order_limbo`), as for Above the Crowd.
/// The rules don't say who orders a stack moved without "in any order" (RULES-CHECK B20a); Rust
/// follows Python. The stack used to keep its order.
#[test]
fn hades_lets_a_stacks_player_order_it() {
    let db = db();
    let hades = card(&db, "Hades - Looking for a Deal");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut places = Vec::new();
    for pick in 0..2usize {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hades], &[]], 0);
        g.test_ink(0, 5);
        let s = g.test_spawn(1, baloo, false, false).unwrap();
        g.test_put_under(s, 1);
        play(&mut g, hades);
        let mut orders = 0;
        for _ in 0..32 {
            if g.is_settled() {
                break;
            }
            let legal = g.legal().as_slice().to_vec();
            let m = if g.to_move() == 1 && legal == [Move::Choose(0), Move::Choose(1)] {
                Move::Choose(1) // put it on the bottom of the deck
            } else if g.to_move() == 1 && legal.len() == 2 && legal.iter().all(|m| matches!(m, Move::Choose(p) if *p >= 30)) {
                orders += 1;
                legal[pick]
            } else {
                legal[0]
            };
            g.apply(m);
        }
        assert!(g.is_settled());
        assert!(!g.test_in_play(s));
        assert_eq!(orders, 1, "their player orders the two cards once");
        let deck = names(&player(&g, 1)["deck"]);
        let at = deck.iter().rposition(|c| c == "Baloo - Laid-Back Bear").unwrap();
        assert!(at + 2 >= deck.len(), "Baloo is one of the bottom two");
        places.push(at);
    }
    assert_ne!(places[0], places[1], "either order can be chosen");
}

/// Narrow Escape: "Return up to 2 chosen characters, items, or locations with cost 2 or less each
/// to their player's hand." Ward (8.15.1): "Your opponents can't choose this card when resolving an
/// effect"; its own player can. Aurora - Tranquil Princess has Ward and cost 2.
#[test]
fn narrow_escape_cant_choose_an_opposing_ward_card() {
    let db = db();
    let escape = card(&db, "Narrow Escape");
    let aurora = card(&db, "Aurora - Tranquil Princess");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[escape], &[]], 0);
    g.test_ink(0, 4);
    let theirs = g.test_spawn(1, aurora, false, false).unwrap();
    let t = g.test_spawn(1, tibbs, false, false).unwrap();
    let mine = g.test_spawn(0, aurora, false, false).unwrap();
    assert!(g.test_ward(theirs) && g.test_ward(mine));
    play(&mut g, escape);
    let legal = g.legal().as_slice().to_vec();
    assert!(!legal.contains(&Move::Choose(theirs as u16)), "{legal:?}");
    assert!(legal.contains(&Move::Choose(t as u16)) && legal.contains(&Move::Choose(mine as u16)), "{legal:?}");
    drive(&mut g, &[Move::Choose(t as u16), Move::Choose(mine as u16)]);
    assert!(g.test_in_play(theirs) && !g.test_in_play(t) && !g.test_in_play(mine));
}

/// Under the Sea: "Put all opposing characters with 2 ¤ or less on the bottom of their players'
/// decks in any order." Nothing is chosen (6.1.3), so Ward doesn't protect (8.15.2: Ward only stops
/// choosing). Aurora - Tranquil Princess has Ward and 1 ¤.
#[test]
fn under_the_sea_puts_an_opposing_ward_character_on_the_bottom() {
    let db = db();
    let sea = card(&db, "Under the Sea");
    let aurora = card(&db, "Aurora - Tranquil Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sea], &[]], 0);
    g.test_ink(0, 8);
    let w = g.test_spawn(1, aurora, false, false).unwrap();
    assert!(g.test_ward(w));
    play(&mut g, sea);
    settle(&mut g);
    assert!(!g.test_in_play(w));
    let deck = names(&player(&g, 1)["deck"]);
    assert_eq!(deck.last().map(|s| s.as_str()), Some("Aurora - Tranquil Princess"));
}

/// The Family Scattered with two opposing characters: the opponent chooses both, as much as
/// possible (6.1.2), and the places are filled in the order written: one goes to the hand, the other
/// to the bottom of the deck; nothing is left for the top.
#[test]
fn the_family_scattered_with_two_characters_fills_hand_then_bottom() {
    let db = db();
    let scattered = card(&db, "The Family Scattered");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scattered], &[]], 0);
    g.test_ink(0, 8);
    let a = g.test_spawn(1, tibbs, false, false).unwrap();
    let b = g.test_spawn(1, flounder, false, false).unwrap();
    play(&mut g, scattered);
    for s in [a, b] {
        assert_eq!(g.to_move(), 1);
        assert_eq!(g.legal().as_slice(), [Move::Choose(s as u16)], "both are chosen");
        g.apply(Move::Choose(s as u16));
    }
    assert_eq!(g.legal().as_slice(), [Move::Choose(a as u16), Move::Choose(b as u16)], "which one goes to the hand");
    g.apply(Move::Choose(b as u16));
    settle(&mut g);
    let p1 = player(&g, 1);
    assert_eq!(names(&p1["hand"]), vec!["Flounder - Voice of Reason".to_string()]);
    assert_eq!(names(&p1["deck"]).last().map(|s| s.as_str()), Some("Sergeant Tibbs - Courageous Cat"));
    assert_eq!(names(&p1["deck"]).first().map(|s| s.as_str()), Some("Hen Wen's Visions"), "nothing went on top");
    assert!(names(&p1["board"]).is_empty());
}

/// The Family Scattered: a stack put on the top or the bottom of the deck goes there whole
/// (8.10.7), and its player orders its cards, as resolution.py `top_deck`/`bottom_deck` do
/// (`order_limbo`; the rules leave the order open, RULES-CHECK B20a).
#[test]
fn the_family_scattered_lets_a_stacks_player_order_it() {
    let db = db();
    let scattered = card(&db, "The Family Scattered");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for top in [true, false] {
        let mut places = Vec::new();
        for pick in 0..2usize {
            let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scattered], &[]], 0);
            g.test_ink(0, 8);
            let a = g.test_spawn(1, tibbs, false, false).unwrap();
            let b = g.test_spawn(1, flounder, false, false).unwrap();
            let c = g.test_spawn(1, baloo, false, false).unwrap();
            g.test_put_under(c, 1);
            play(&mut g, scattered);
            for s in [a, b, c] {
                g.apply(Move::Choose(s as u16));
            }
            g.apply(Move::Choose(a as u16)); // hand
            if top {
                g.apply(Move::Choose(b as u16)); // bottom
                assert_eq!(g.legal().as_slice(), [Move::Choose(c as u16)]);
                g.apply(Move::Choose(c as u16)); // top
                assert_eq!(g.to_move(), 1);
                assert_eq!(g.legal().as_slice(), [Move::Choose(0), Move::Choose(1)], "the order of the top two");
            } else {
                g.apply(Move::Choose(c as u16)); // bottom
                assert_eq!(g.to_move(), 1);
                let legal = g.legal().as_slice().to_vec();
                assert!(legal.len() == 2 && legal.iter().all(|m| matches!(m, Move::Choose(p) if *p >= 30)), "{legal:?}");
            }
            let m = g.legal().as_slice()[pick];
            g.apply(m);
            settle(&mut g);
            assert!(!g.test_in_play(a) && !g.test_in_play(b) && !g.test_in_play(c));
            let deck = names(&player(&g, 1)["deck"]);
            let at = deck.iter().position(|s| s == "Baloo - Laid-Back Bear").unwrap();
            if top {
                assert!(at < 2, "{deck:?}");
            } else {
                assert!(at + 3 >= deck.len(), "{deck:?}");
            }
            places.push(at);
        }
        assert_ne!(places[0], places[1], "top {top}: either order can be chosen");
    }
}

/// Escape Plan: "Each player chooses 2 of their characters and puts them into their inkwell
/// facedown and exerted." The active player chooses first (6.7.6). A player with only one character
/// chooses it, as much as possible (6.1.2).
#[test]
fn escape_plan_with_one_character_inks_that_one() {
    let db = db();
    let plan = card(&db, "Escape Plan");
    let scout = card(&db, "Scout Ahead");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let flounder = card(&db, "Flounder - Voice of Reason");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scout, scout, plan], &[]], 0);
    g.test_ink(0, 7);
    let mine: Vec<u8> = (0..3).map(|_| g.test_spawn(0, tibbs, false, false).unwrap()).collect();
    let only = g.test_spawn(1, flounder, false, false).unwrap();
    play(&mut g, scout);
    settle(&mut g);
    play(&mut g, scout);
    settle(&mut g);
    let ink = |g: &Game, p: usize| player(g, p)["ink"].as_u64().unwrap();
    let (ink0, ink1) = (ink(&g, 0), ink(&g, 1));
    play(&mut g, plan);
    let mut movers = Vec::new();
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        movers.push(g.to_move());
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    assert!(g.is_settled());
    assert_eq!(movers, vec![0, 0, 1], "the active player chooses 2, then the other player their one");
    assert!(!g.test_in_play(only));
    assert_eq!(ink(&g, 1), ink1 + 1);
    assert_eq!(mine.iter().filter(|s| g.test_in_play(**s)).count(), 1);
    assert_eq!(ink(&g, 0), ink0 + 2);
}

/// Family Fishing Pole: "⟳, 1 ⬡, Banish this item — Return chosen exerted character of yours to your
/// hand to gain 2 lore." The cost can be paid, so the ability can be used (4.4.3); with no exerted
/// character of yours, [A] can't be done, so [B] doesn't happen (6.1.5.1: "[A] to [B]").
#[test]
fn family_fishing_pole_with_no_exerted_character_gains_no_lore() {
    let db = db();
    let pole = card(&db, "Family Fishing Pole");
    let tibbs = card(&db, "Sergeant Tibbs - Courageous Cat");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 1);
    let p = g.test_spawn(0, pole, false, false).unwrap();
    let t = g.test_spawn(0, tibbs, false, false).unwrap();
    let uses = activations_of(&g, p);
    assert_eq!(uses.len(), 1, "the cost can be paid");
    g.apply(uses[0]);
    settle(&mut g);
    assert!(!g.test_in_play(p), "banished as part of the cost");
    assert!(g.test_in_play(t), "a ready character can't be returned");
    assert_eq!(player(&g, 0)["lore"], 0);
}

// ---- Round 5, keywords and challenge damage (rules 1.9, 4.6, 6.5, 8.5; RULES-CHECK B13, B15). ----

/// Resolve pending choices taking the first offered move that isn't a decline (the optional
/// "you may" and "chosen" choices of these tests are accepted).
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

/// Dale - Ready for His Shot, SPIKE SUIT: "During challenges, your characters deal damage with their
/// ⛉ instead of their ¤." Rule 1.9.4.1 makes a challenger's base damage its ¤; Dale's replacement
/// (6.5.1) makes it the ⛉ for his player's characters, challenging or challenged (damage_rules.py
/// `challenge_base_damage`). Rust dealt ¤: Bo Peep (2 ¤, 3 ⛉) left Koslov at 2 damage, not 3
/// (corpus-r1/c05669).
#[test]
fn dale_spike_suit_challenge_damage_uses_willpower() {
    let db = db();
    let dale = card(&db, "Dale - Ready for His Shot");
    let bo = card(&db, "Bo Peep - Caring Shepherd");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, dale, false, false).unwrap();
    let b = g.test_spawn(0, bo, false, false).unwrap();
    let f = g.test_spawn(1, foe, true, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: f });
    settle(&mut g);
    assert_eq!(g.test_damage_of(f), 3, "Bo Peep deals her 3 ⛉, not her 2 ¤");
    // The other way round: Dale's player's character is challenged and deals its ⛉ too.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 1);
    g.test_spawn(0, dale, false, false).unwrap();
    let b = g.test_spawn(0, bo, true, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    g.apply(Move::Challenge { attacker: f, defender: b });
    settle(&mut g);
    assert_eq!(g.test_damage_of(f), 3, "the challenged Bo Peep deals her ⛉");
    // Without Dale, ¤ as usual.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, bo, false, false).unwrap();
    let f = g.test_spawn(1, foe, true, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: f });
    settle(&mut g);
    assert_eq!(g.test_damage_of(f), 2);
}

/// RULES-CHECK B13: Challenger +N is "+N ¤ while this character is challenging" (8.5.1), from the
/// moment the challenge occurs (4.6.4.5) until it is over (4.6.7), for everything that reads ¤.
/// Elsa - Gloves Off (3 ¤, Challenger +3) banishes Wreck-It Ralph - Raging Wrecker in a challenge;
/// his "banish all characters with ¤ equal to or less than the ¤ he had in play" (3) resolves while
/// she is still challenging with 6 ¤, so she stays (engine.py `stat`). Rust read 3 ¤ there and
/// banished her (corpus-r1/c03614). After the challenge she has 3 ¤ again.
#[test]
fn b13_challenger_counts_for_the_whole_challenge() {
    let db = db();
    let elsa = card(&db, "Elsa - Gloves Off");
    let ralph = card(&db, "Wreck-It Ralph - Raging Wrecker");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let e = g.test_spawn(0, elsa, false, false).unwrap();
    let r = g.test_spawn(1, ralph, true, false).unwrap();
    assert_eq!(g.test_strength(e), 3, "not challenging: no Challenger");
    g.apply(Move::Challenge { attacker: e, defender: r });
    settle(&mut g);
    assert!(!g.test_in_play(r), "Ralph took 6");
    assert!(g.test_in_play(e), "Elsa had 6 ¤ when his ability resolved");
    assert_eq!(g.test_damage_of(e), 3);
    assert_eq!(g.test_strength(e), 3, "the challenge is over");
}

/// "Takes no damage from challenges": the character is dealt none and takes none (rule 4.6.9
/// example C: Rafiki "won't be dealt any damage"; `b14_nothing_is_dealt_to_a_character_that_takes_no_damage`).
/// Beast - Snowfield Troublemaker: "Whenever this character challenges, if he's at a location, he
/// takes no damage from the challenge" (a timed `challenge_damage` restriction for this challenge);
/// Mulan - Standing Her Ground: "During your turn, if you've put a card under one of your
/// characters or locations this turn, this character takes no damage from challenges" (a
/// continuous one). The restriction key was dropped, so both took the damage (corpus-r1/c04207's
/// Beast games, corpus-r2/c01460).
#[test]
fn takes_no_damage_from_challenges() {
    let db = db();
    let beast = card(&db, "Beast - Snowfield Troublemaker");
    let mulan = card(&db, "Mulan - Standing Her Ground");
    let gaston = card(&db, "Gaston - Frightful Bully");
    let place = card(&db, "Remote Inklands - Desert Ruins");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let b = g.test_spawn(0, beast, false, false).unwrap();
    let loc = g.test_spawn(0, place, false, false).unwrap();
    let f = g.test_spawn(1, foe, true, false).unwrap();
    g.apply(Move::Relocate { character: b, location: loc });
    settle(&mut g);
    g.apply(Move::Challenge { attacker: b, defender: f });
    settle(&mut g);
    assert!(g.test_in_play(b), "Beast at a location takes no damage from the challenge");
    assert_eq!(g.test_damage_of(b), 0);
    assert_eq!(g.test_damage_of(f), 5, "3 ¤ and the location's +2 ¤");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    let gs = g.test_spawn(0, gaston, false, false).unwrap();
    let f = g.test_spawn(1, foe, true, false).unwrap();
    g.apply(Move::Boost(gs));
    settle(&mut g);
    g.apply(Move::Challenge { attacker: m, defender: f });
    settle(&mut g);
    assert!(g.test_in_play(m), "a card was put under one of her player's characters this turn");
    assert_eq!(g.test_damage_of(m), 0);
    assert_eq!(g.test_damage_of(f), 4);
}

/// Pushing Boundaries: "Chosen character of yours takes no damage while challenging this turn."
/// (`damage_while_challenging`, damage_rules.py `_damage_immunity`): a restriction to the end of
/// the turn, read while that character is the challenger. It was dropped.
#[test]
fn pushing_boundaries_no_damage_while_challenging() {
    let db = db();
    let boundaries = card(&db, "Pushing Boundaries");
    let beast = card(&db, "Beast - Snowfield Troublemaker");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[boundaries], &[]], 0);
    g.test_ink(0, 9);
    let b = g.test_spawn(0, beast, false, false).unwrap();
    let f = g.test_spawn(1, foe, true, false).unwrap();
    play(&mut g, boundaries);
    settle(&mut g);
    g.apply(Move::Challenge { attacker: b, defender: f });
    settle(&mut g);
    assert!(g.test_in_play(b), "no damage while challenging");
    assert_eq!(g.test_damage_of(f), 3);
}

/// Rapunzel - Ready for Adventure, ACT OF KINDNESS: "Whenever one of your characters is chosen
/// for Support, until the start of your next turn, the next time they would be dealt damage they
/// take no damage instead." The barrier lasts through the opponent's turn (damage_rules.py
/// `damage_barrier`, expires at the start of its controller's next turn) and replaces the next
/// damage dealt to them, challenge or ability (rules 6.5.1, 1.9.2.1). Rust cleared it at the end of
/// every turn and never checked it for ability damage.
#[test]
fn damage_barrier_lasts_until_your_next_turn() {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Ready for Adventure");
    let ally = card(&db, "Bo Peep - Caring Shepherd");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let r = g.test_spawn(0, rapunzel, false, false).unwrap();
    let a = g.test_spawn(0, ally, false, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    g.apply(Move::Quest(a));
    settle(&mut g);
    g.apply(Move::Quest(r));
    // Support: Rapunzel's ¤ goes to Bo Peep, who is chosen for Support.
    accept(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    g.apply(Move::Challenge { attacker: f, defender: a });
    settle(&mut g);
    assert!(g.test_in_play(a), "the barrier still holds in the opponent's turn");
    assert_eq!(g.test_damage_of(a), 0);
    assert_eq!(g.test_damage_of(f), 2, "Bo Peep still deals her damage");
}

/// Rule 1.9.3: "A character or location takes damage whenever damage is placed on it, by any
/// means", moved damage included. Lilo - Bundled Up ("During each opponent's turn, the first time
/// this character would take damage, she takes no damage instead") takes none of the damage
/// Morgana Macawber - Reformed Spellcaster moves to her; the damage still leaves the others
/// (damage_rules.py `damage_replacement_options` for method "move"). Rust moved it onto her
/// (corpus-r2/c00348).
#[test]
fn lilo_takes_no_moved_damage() {
    let db = db();
    let morgana = card(&db, "Morgana Macawber - Reformed Spellcaster");
    let lilo = card(&db, "Lilo - Bundled Up");
    let ally = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[morgana], &[]], 0);
    g.test_ink(0, 9);
    let a = g.test_spawn(0, ally, false, false).unwrap();
    g.test_damage(a, 2);
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    play(&mut g, morgana);
    accept(&mut g);
    assert_eq!(g.test_damage_of(a), 1, "1 damage moved off");
    assert_eq!(g.test_damage_of(l), 0, "Lilo took none of it");
}

/// Buzz Lightyear - Grounded, NOT A FLYING TOY: "This character can't gain Evasive." The Magic
/// Feather ("that character gains Evasive") gives him nothing (durations.py `add_timed` leaves out
/// a keyword `rule_restricted(…,'gain_'+k)` forbids). Rust gave him Evasive and offered challenges
/// only Evasive characters may make (corpus-r2/c00953).
#[test]
fn buzz_grounded_cannot_gain_evasive() {
    let db = db();
    let buzz = card(&db, "Buzz Lightyear - Grounded");
    let feather = card(&db, "The Magic Feather");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[feather], &[]], 0);
    g.test_ink(0, 9);
    let b = g.test_spawn(0, buzz, false, false).unwrap();
    play(&mut g, feather);
    settle(&mut g);
    assert!(!g.test_evasive(b), "can't gain Evasive");
}

/// Angela - Night Warrior: "you may give chosen character Challenger +2 and Resist +2 until the
/// start of your next turn." Until the start of the next turn, Challenger kept no number (only
/// Resist was stored), so the chosen character challenged without the +2 ¤.
#[test]
fn angela_challenger_until_next_turn_keeps_its_number() {
    let db = db();
    let angela = card(&db, "Angela - Night Warrior");
    let ally = card(&db, "Bo Peep - Caring Shepherd");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[angela], &[]], 0);
    g.test_ink(0, 9);
    let a = g.test_spawn(0, ally, false, false).unwrap();
    let f = g.test_spawn(1, foe, true, false).unwrap();
    play(&mut g, angela);
    // Choose Bo Peep (the first character offered other than declining).
    accept(&mut g);
    g.apply(Move::Challenge { attacker: a, defender: f });
    settle(&mut g);
    assert_eq!(g.test_damage_of(f), 4, "2 ¤ + Challenger +2");
}

/// Rule 1.9.2.2: damage put on a character isn't dealt (1.9.2.1), so it makes no "damage_dealt"
/// event (damage_rules.py `_continue_damage_batch`: only method "deal"). Malicious, Mean, and
/// Scary ("Put 1 damage counter on each opposing character") with Wasabi - Called into Battle in
/// play: Wasabi listens to "damage_dealt" (TWIN BLADES), and Rust announced put damage as dealt, so
/// he answered each counter with 4 damage to the other opposing character.
#[test]
fn put_damage_is_not_dealt() {
    let db = db();
    let wasabi = card(&db, "Wasabi - Called into Battle");
    let scary = card(&db, "Malicious, Mean, and Scary");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scary], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, wasabi, false, false).unwrap();
    let f1 = g.test_spawn(1, foe, false, false).unwrap();
    let f2 = g.test_spawn(1, foe, false, false).unwrap();
    play(&mut g, scary);
    accept(&mut g);
    assert_eq!((g.test_damage_of(f1), g.test_damage_of(f2)), (1, 1), "one counter each, nothing more");
}

/// RULES-CHECK B15, rule 6.5.7: when several replacement effects can apply to one event, "the
/// player whose cards or card effects are being affected" chooses which applies (6.5.7.2). Lilo -
/// Bundled Up ("During each opponent's turn, the first time this character would take damage, she
/// takes no damage instead") chosen for Rapunzel - Ready for Adventure's Support also has a damage
/// barrier. When she is challenged in the opponent's turn, her player chooses (damage_rules.py
/// `damage_replacement_options`). Rust applied the barrier without asking.
/// The rest: whichever she applies, the challenge uses up both (KNOWN-ISSUES B01, decided by the
/// text; fix_replacement_occasion_spent.rs): it was "the first time this character would take
/// damage" this turn and "the next time they would be dealt damage", the occasion each names
/// (1.2.1, 6.5.1; the Winterspell Q&A on Lilo - Bundled Up: "It doesn't apply to damage she would
/// take after that"). So the put damage later that turn is replaced by neither (the barrier never
/// covers put damage). This used to pin the one not chosen staying for a later event.
#[test]
fn b15_lilo_player_chooses_between_two_damage_replacements() {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Ready for Adventure");
    let lilo = card(&db, "Lilo - Bundled Up");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let scary = card(&db, "Malicious, Mean, and Scary");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[scary], &[]], 1);
    g.test_ink(0, 9);
    let r = g.test_spawn(1, rapunzel, false, false).unwrap();
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    let f = g.test_spawn(0, foe, false, false).unwrap();
    g.apply(Move::Quest(l));
    settle(&mut g);
    g.apply(Move::Quest(r));
    accept(&mut g);
    assert_eq!(g.test_strength(l), 2, "Lilo was chosen for Support");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    g.apply(Move::Challenge { attacker: f, defender: l });
    assert_eq!(g.to_move(), 1, "Lilo's player chooses");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)]);
    // Her own prevention: the barrier is used up too (B01), and it doesn't cover put damage.
    let mut first = g.clone();
    first.apply(Move::Choose(0));
    settle(&mut first);
    assert_eq!(first.test_damage_of(l), 0);
    play(&mut first, scary);
    settle(&mut first);
    assert_eq!(first.test_damage_of(l), 1, "the barrier doesn't replace put damage");
    // The barrier: her prevention is used up too (B01, rule 6.5.1), so she takes the put damage.
    // (It used to stay unused this turn and replace it.)
    let mut barrier = g.clone();
    barrier.apply(Move::Choose(1));
    settle(&mut barrier);
    assert_eq!(barrier.test_damage_of(l), 0);
    play(&mut barrier, scary);
    settle(&mut barrier);
    assert_eq!(barrier.test_damage_of(l), 1, "the challenge used up her first-damage prevention");
}

// ---- Round 5 review: the 6.5.7 choice per event, can't-gain at grant time, slot reuse. ----

/// RULES-CHECK B15, rules 6.5.3 and 6.5.7: a replacement effect applies when its event would
/// happen, and the affected card's player chooses among those that can apply to that event.
/// Windstorm ("Deal 1 damage to each opposing character and location. Then, deal 2 damage to each
/// opposing character with Evasive …") hits Lilo - Bundled Up twice when she is Evasive (The Magic
/// Feather); she also has Rapunzel - Ready for Adventure's barrier. Her player chooses at the first
/// hit, before the second sentence, and the second hit meets what is left (damage_rules.py
/// `start_damage_batch` asks per operation). Whichever she applies, the first hit uses up both
/// (KNOWN-ISSUES B01, decided by the text: it was the occasion each names, rules 1.2.1 and 6.5.1;
/// fix_replacement_occasion_spent.rs), so nothing is left: the second hit's 2 damage banishes her
/// (2 ⛉). This used to pin the second hit meeting the one not chosen, and Piercing Attack then
/// banishing her. Rust asked once the whole action was done: both hits were prevented.
#[test]
fn b15_each_damage_event_meets_the_replacement_left() {
    let db = db();
    let rapunzel = card(&db, "Rapunzel - Ready for Adventure");
    let lilo = card(&db, "Lilo - Bundled Up");
    let feather = card(&db, "The Magic Feather");
    let windstorm = card(&db, "Windstorm");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[windstorm], &[feather]], 1);
    g.test_ink(0, 9);
    g.test_ink(1, 9);
    let l = g.test_spawn(1, lilo, false, false).unwrap();
    let r = g.test_spawn(1, rapunzel, false, false).unwrap();
    play(&mut g, feather);
    drive(&mut g, &[Move::Choose(l as u16)]);
    assert!(g.test_evasive(l), "The Magic Feather");
    g.apply(Move::Quest(r));
    accept(&mut g);
    assert_eq!(g.test_strength(l), 2, "Lilo was chosen for Support");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 0);
    play(&mut g, windstorm);
    assert_eq!(g.test_damage_of(r), 1, "the first sentence is done");
    assert_eq!(g.to_move(), 1, "Lilo's player chooses at the first hit");
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)]);
    for choice in [0u16, 1] {
        let mut h = g.clone();
        h.apply(Move::Choose(choice));
        assert!(h.is_settled(), "the second hit has no replacement left: nothing to choose");
        assert!(!h.test_in_play(l), "choice {choice}: the first hit used up both, so the second banishes her");
    }
}

/// Mystical Inkcaster ("Play a character with cost 5 or less for free. They gain Rush. …") with
/// Flash - Efficient Clerk in play ("All characters lose Rush and can't gain Rush"): the played
/// character gains no Rush (play_rules.py: `rule_restricted(played,'gain_Rush')`, as `grant_kw`
/// for every other grant), so once Flash has left play it still can't challenge that turn. Rust
/// gave it Rush, which showed once Flash was gone. Whether "can't gain" is checked when the effect
/// is made or for as long as it lasts is open (RULES-CHECK B29): this pins both engines' current
/// behaviour.
#[test]
fn inkcaster_gives_no_rush_while_it_cant_be_gained() {
    let db = db();
    let inkcaster = card(&db, "Mystical Inkcaster");
    let flash = card(&db, "Flash - Efficient Clerk");
    let summoned = card(&db, "Abuelita - Loving Grandmother");
    let attacker = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let theirs = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[summoned], &[]], 0);
    g.test_ink(0, 3);
    let i = g.test_spawn(0, inkcaster, false, false).unwrap();
    let a = g.test_spawn(0, attacker, false, false).unwrap();
    let f = g.test_spawn(1, flash, true, false).unwrap();
    g.test_spawn(1, theirs, true, false).unwrap();
    let activate = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == i))
        .expect("the item can be activated");
    g.apply(activate);
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| matches!(m, Move::Choose(_))).unwrap_or(moves[0]);
        g.apply(m);
    }
    let s = slot_of(&g, summoned);
    assert!(!challenges(&g).iter().any(|(x, _)| *x == s), "no Rush while Flash is in play");
    g.apply(Move::Challenge { attacker: a, defender: f });
    settle(&mut g);
    assert!(!g.test_in_play(f), "Flash is banished");
    assert!(!challenges(&g).iter().any(|(x, _)| *x == s), "Rush wasn't gained, so it doesn't appear now");
}

/// The challenge is kept by slot; a card that leaves play is out of the challenge (rule 4.6.9;
/// engine.py keys it by card). Boo - Energetic Child ("Whenever this character challenges another
/// character with 3 ¤ or less, banish that character. (No damage is dealt in that challenge.)")
/// challenges Duke Weaselton - Surly Crook, whose "When this character is banished, you may play a
/// character with cost 2 or less for free" puts Aurora - Regal Princess into his old slot before
/// the damage step. Rust took her for the one challenged: she and Boo dealt each other damage.
#[test]
fn a_card_put_into_a_combatants_slot_is_not_in_the_challenge() {
    let db = db();
    let boo = card(&db, "Boo - Energetic Child");
    let duke = card(&db, "Duke Weaselton - Surly Crook");
    let aurora = card(&db, "Aurora - Regal Princess");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[aurora]], 0);
    let b = g.test_spawn(0, boo, false, false).unwrap();
    let d = g.test_spawn(1, duke, true, false).unwrap();
    g.apply(Move::Challenge { attacker: b, defender: d });
    accept(&mut g);
    assert!(!g.test_in_play(d) || g.test_card_at(d) != Some(duke), "Duke is banished");
    assert_eq!(slot_of(&g, aurora), d, "Aurora took Duke's slot");
    assert!(g.test_in_play(b), "Boo isn't hurt: the challenge ended without damage");
    assert_eq!(g.test_damage_of(b), 0);
    assert_eq!(g.test_damage_of(d), 0, "Aurora wasn't challenged");
}

/// Rule 4.6.9 example C: a character that "takes no damage from the challenge" "won't be dealt any
/// damage" (RULES-CHECK B14). Beast - Snowfield Troublemaker at Remote Inklands - Desert Ruins
/// (DYNAMIC MANEUVER: "Whenever this character challenges, if he's at a location, he takes no damage
/// from the challenge") challenges Abigail Callaghan - Seasoned Test Pilot; with Pushing Boundaries
/// ("Chosen character of yours takes no damage while challenging this turn") a Beast at no location
/// does too. Nothing is dealt to him: no "damage_dealt" for him, and a damage barrier on him ("the
/// next time they would be dealt damage they take no damage instead") is still there afterwards, so
/// Fire the Cannons! doesn't banish him. The branch's first version dealt him Abigail's 7 with no
/// counters (as Python did), which noted "damage_dealt" and used up the barrier. The Python twin is
/// test_batch_rules.py `test_4_6_9_example_c_nothing_is_dealt_to_a_character_that_takes_no_damage`.
#[test]
fn b14_nothing_is_dealt_to_a_character_that_takes_no_damage() {
    let db = db();
    let beast = card(&db, "Beast - Snowfield Troublemaker");
    let place = card(&db, "Remote Inklands - Desert Ruins");
    let boundaries = card(&db, "Pushing Boundaries");
    let cannons = card(&db, "Fire the Cannons!");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for pushing in [false, true] {
        for barrier in [false, true] {
            let hand: Vec<u16> = if pushing { vec![boundaries, cannons] } else { vec![cannons] };
            let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
            g.test_ink(0, 9);
            let b = g.test_spawn(0, beast, false, false).unwrap();
            let f = g.test_spawn(1, foe, true, false).unwrap();
            if pushing {
                play(&mut g, boundaries);
                settle(&mut g);
            } else {
                let loc = g.test_spawn(0, place, false, false).unwrap();
                g.apply(Move::Relocate { character: b, location: loc });
                settle(&mut g);
            }
            if barrier {
                assert!(g.set_loaded_barrier(b, 999));
            }
            g.apply(Move::Challenge { attacker: b, defender: f });
            settle(&mut g);
            let dealt = g.test_dealt_this_turn();
            assert!(dealt.iter().any(|(s, _)| *s == f), "Beast deals his damage to Abigail ({pushing}, {barrier})");
            assert!(!dealt.iter().any(|(s, _)| *s == b), "nothing is dealt to Beast ({pushing}, {barrier})");
            assert_eq!(g.test_damage_of(b), 0);
            if !barrier {
                continue;
            }
            play(&mut g, cannons);
            drive(&mut g, &[Move::Choose(b as u16)]);
            assert!(g.test_in_play(b), "the barrier replaced Fire the Cannons! ({pushing})");
            assert_eq!(g.test_damage_of(b), 0);
        }
    }
}

/// The Frozen Vine - Monstrous Plant, PERSISTENT PROBLEM: "When this location is banished, if
/// there was an exerted character here, return this card from your discard to your hand." The
/// "if" is checked as the ability resolves (rule 6.2.4), when the location has left play and its
/// characters are no longer at a location (5.6.6), so the card's past tense "there was an exerted
/// character here" can only be the location as it left play (as 6.7.7 does for a card's
/// characteristics; Python's departure snapshot `source_exerted_here`, expressions.py
/// `source_snapshot`). Rust's `pr_had_exerted_here` used to be always false: the card stayed in
/// the discard (corpus-r1/c01707, corpus-r2/c01050, corpus-r2/c07673). Main reads the departure
/// snapshot (`note_departed`, `SNAP_EXERTED_HERE`) since 3d2ff53; this pins it with a resident
/// that entered play exerted (see also
/// `r5_the_frozen_vine_remembers_the_exerted_character_that_was_there`).
#[test]
fn r5_frozen_vine_returns_if_an_exerted_character_was_there() {
    for exerted in [true, false] {
        let db = db();
        let vine = card(&db, "The Frozen Vine - Monstrous Plant");
        let resident = card(&db, "Olaf - Friendly Snowman");
        let attacker = card(&db, "Kuzco - Picky Customer");
        let deck = deck_of(card(&db, "Hen Wen's Visions"));
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 3);
        let loc = g.test_spawn(0, vine, false, false).unwrap();
        let r = g.test_spawn(0, resident, exerted, false).unwrap();
        g.apply(Move::Relocate { character: r, location: loc });
        settle(&mut g);
        assert_eq!(g.test_at(r), loc, "Olaf is at The Frozen Vine");
        let k = g.test_spawn(1, attacker, false, false).unwrap();
        g.test_main(1);
        g.apply(Move::Challenge { attacker: k, defender: loc });
        settle(&mut g);
        assert!(!g.test_in_play(loc), "5 damage banishes the location");
        let hand = names(&player(&g, 0)["hand"]);
        let back = hand.iter().any(|c| c == "The Frozen Vine - Monstrous Plant");
        assert_eq!(back, exerted, "back in hand only if an exerted character was there (exerted {exerted})");
    }
}


/// Rule 1.8.4: "If multiple conditions are met by a player during a game state check, a single
/// game state check occurs and all results occur simultaneously." Windstorm ("Deal 1 damage to each
/// opposing character and location") brings The Frozen Vine - Monstrous Plant and the exerted Olaf
/// at it to lethal damage together, so one check banishes both, and the Vine still had an exerted
/// character here as it left (batch_rules.py `remove_batch` remembers every departure first). On
/// fix-tail-challenge's base the check banished slot by slot and took the Vine's record after a
/// lower-slot Olaf had already gone; on main `banish_together` takes every record before any card
/// leaves. Both slot orders are pinned (see also
/// `r5_the_frozen_vine_banished_with_the_exerted_character_there_remembers_her`).
#[test]
fn r5_frozen_vine_and_its_resident_banished_by_one_check() {
    for olaf_first in [true, false] {
        let db = db();
        let vine = card(&db, "The Frozen Vine - Monstrous Plant");
        let olaf = card(&db, "Olaf - Friendly Snowman");
        let storm = card(&db, "Windstorm");
        let deck = deck_of(card(&db, "Hen Wen's Visions"));
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[storm]], 0);
        g.test_ink(0, 3);
        let (r, loc) = if olaf_first {
            let r = g.test_spawn(0, olaf, true, false).unwrap();
            (r, g.test_spawn(0, vine, false, false).unwrap())
        } else {
            let loc = g.test_spawn(0, vine, false, false).unwrap();
            (g.test_spawn(0, olaf, true, false).unwrap(), loc)
        };
        assert_eq!(r < loc, olaf_first);
        g.apply(Move::Relocate { character: r, location: loc });
        settle(&mut g);
        assert_eq!(g.test_at(r), loc, "Olaf is at The Frozen Vine");
        assert!(g.test_exerted(r), "Olaf is exerted");
        g.test_damage(r, 2);
        g.test_damage(loc, 3);
        g.apply(Move::EndTurn);
        settle(&mut g);
        g.test_ink(1, 4);
        play(&mut g, storm);
        settle(&mut g);
        assert!(!g.test_in_play(loc) && !g.test_in_play(r), "one check banishes both");
        let hand = names(&player(&g, 0)["hand"]);
        let back = hand.iter().any(|c| c == "The Frozen Vine - Monstrous Plant");
        assert!(back, "the Vine returns to its owner's hand (Olaf in the lower slot: {olaf_first})");
    }
}

/// The same record when an effect banishes The Frozen Vine outside a game state check: Launchpad -
/// Exceptional Pilot, OFF THE MAP ("When you play this character, you may banish chosen location";
/// corpus-r1/c05299 has Battering Ram's "Banish chosen location"). The characters at it stay in play
/// (rule 5.6.6), and the Vine returns only if one of them was exerted.
#[test]
fn r5_frozen_vine_banished_by_an_effect() {
    for exerted in [true, false] {
        let db = db();
        let vine = card(&db, "The Frozen Vine - Monstrous Plant");
        let olaf = card(&db, "Olaf - Friendly Snowman");
        let launchpad = card(&db, "Launchpad - Exceptional Pilot");
        let deck = deck_of(card(&db, "Hen Wen's Visions"));
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[launchpad]], 0);
        g.test_ink(0, 3);
        let loc = g.test_spawn(0, vine, false, false).unwrap();
        let r = g.test_spawn(0, olaf, exerted, false).unwrap();
        g.apply(Move::Relocate { character: r, location: loc });
        settle(&mut g);
        assert_eq!(g.test_at(r), loc, "Olaf is at The Frozen Vine");
        g.apply(Move::EndTurn);
        settle(&mut g);
        g.test_ink(1, 4);
        play_choosing(&mut g, launchpad, loc);
        assert!(!g.test_in_play(loc), "the Vine is banished");
        assert!(g.test_in_play(r), "Olaf stays in play");
        let hand = names(&player(&g, 0)["hand"]);
        let back = hand.iter().any(|c| c == "The Frozen Vine - Monstrous Plant");
        assert_eq!(back, exerted, "back in hand only if an exerted character was there (exerted {exerted})");
    }
}

/// Play `card` and pick `target` for its "chosen character".
fn play_choosing(g: &mut Game, card: u16, target: u8) {
    play(g, card);
    let pick = Move::Choose(target as u16);
    let mut picked = false;
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal();
        let m = if moves.as_slice().contains(&pick) {
            picked = true;
            pick
        } else {
            moves.as_slice()[0]
        };
        g.apply(m);
    }
    assert!(picked, "the target was offered");
    settle(g);
}

/// Mulan - Martial Arts Master, WAY OF THE HERO: "When you play this character, chosen character
/// gets +2 ¤ and gains 'Whenever this character challenges another character, draw a card' this
/// turn." A gained triggered ability is the character's own while the effect lasts (rules 6.1.13.4
/// "this turn", 6.2.1-6.2.3; durations.py `add_timed` with `effects`, engine.py `abilities`), and
/// only the chosen character gains it. Rust dropped the `effects` of an `apply` op, so no card was
/// drawn (corpus-r2/c02162; Hero Work too).
///
/// Hero Work: "Your characters get +1 ¤ this turn. Your Hero characters gain 'Whenever this
/// character challenges another character, each opponent loses 1 lore and you gain 1 lore' this
/// turn." Rule 6.4.2.2: an applied effect from a resolved effect affects "only cards in play at the
/// time the effect resolved", so a Hero that enters play afterwards gains nothing, and a character
/// that is not a Hero never does.
#[test]
fn r5_a_gained_triggered_ability_triggers_this_turn() {
    let db = db();
    let mulan = card(&db, "Mulan - Martial Arts Master");
    let kuzco = card(&db, "Kuzco - Picky Customer");
    let foe = card(&db, "Zipper - Tiny Helper");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mulan], &[]], 0);
    g.test_ink(0, 4);
    let k = g.test_spawn(0, kuzco, false, false).unwrap();
    let k2 = g.test_spawn(0, kuzco, false, false).unwrap();
    let z = g.test_spawn(1, foe, true, false).unwrap();
    let z2 = g.test_spawn(1, foe, true, false).unwrap();
    play_choosing(&mut g, mulan, k);
    assert_eq!(g.test_strength(k), 7, "Kuzco got +2 ¤");
    assert_eq!(g.test_strength(k2), 5, "the other Kuzco was not chosen");
    let before = g.hand_len(0);
    g.apply(Move::Challenge { attacker: k, defender: z });
    settle(&mut g);
    assert_eq!(g.hand_len(0), before + 1, "the gained ability drew a card");
    // The same turn, the Kuzco that was not chosen draws nothing.
    let before = g.hand_len(0);
    g.apply(Move::Challenge { attacker: k2, defender: z2 });
    settle(&mut g);
    assert_eq!(g.hand_len(0), before, "only the chosen character gained the ability");
    // It lasts this turn only: on the next turn the chosen Kuzco's challenge draws nothing.
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_in_play(k));
    let z3 = g.test_spawn(1, foe, true, false).unwrap();
    let before = g.hand_len(0);
    g.apply(Move::Challenge { attacker: k, defender: z3 });
    settle(&mut g);
    assert_eq!(g.hand_len(0), before, "the gained ability ended with the turn");

    // Hero Work grants through a group.
    let work = card(&db, "Hero Work");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[work], &[]], 0);
    g.test_ink(0, 2);
    g.test_lore(1, 5);
    let m = g.test_spawn(0, mulan, false, false).unwrap();
    let o = g.test_spawn(0, olaf, false, false).unwrap();
    let zs: Vec<u8> = (0..3).map(|_| g.test_spawn(1, foe, true, false).unwrap()).collect();
    play(&mut g, work);
    settle(&mut g);
    let lore = |g: &Game| (player(g, 0)["lore"].as_i64().unwrap(), player(g, 1)["lore"].as_i64().unwrap());
    g.apply(Move::Challenge { attacker: m, defender: zs[0] });
    settle(&mut g);
    assert_eq!(lore(&g), (1, 4), "the Hero's gained ability");
    g.apply(Move::Challenge { attacker: o, defender: zs[1] });
    settle(&mut g);
    assert_eq!(lore(&g), (1, 4), "Olaf is not a Hero: he gained nothing");
    // A Hero that enters play after Hero Work resolved is not affected (6.4.2.2).
    let h = g.test_spawn(0, mickey, false, false).unwrap();
    g.apply(Move::Challenge { attacker: h, defender: zs[2] });
    settle(&mut g);
    assert_eq!(lore(&g), (1, 4), "a Hero that arrived later gained nothing");
}

/// Rule 6.4.2.2: Hero Work's grant reaches every Hero in play as it resolves, however many. The
/// branch's first version kept eight entries, so a ninth Hero gained nothing (main kept no grants
/// at all before this merge). Two Hero Works give each Hero the ability twice, and each instance
/// triggers (rules 6.2.1-6.2.3; engine.py `abilities` lists one per timed row).
#[test]
fn r5_hero_work_reaches_every_hero() {
    let db = db();
    let work = card(&db, "Hero Work");
    let hero = card(&db, "Mulan - Martial Arts Master");
    let foe = card(&db, "Zipper - Tiny Helper");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let lore = |g: &Game| (player(g, 0)["lore"].as_i64().unwrap(), player(g, 1)["lore"].as_i64().unwrap());
    for (works, heroes) in [(1usize, 9usize), (2, 5)] {
        let hand = vec![work; works];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        g.test_ink(0, 2 * works as u8);
        g.test_lore(1, 15);
        let hs: Vec<u8> = (0..heroes).map(|_| g.test_spawn(0, hero, false, false).unwrap()).collect();
        let zs: Vec<u8> = (0..heroes).map(|_| g.test_spawn(1, foe, true, false).unwrap()).collect();
        for _ in 0..works {
            play(&mut g, work);
            settle(&mut g);
        }
        for (i, (h, z)) in hs.iter().zip(zs.iter()).enumerate() {
            let (mine, theirs) = lore(&g);
            g.apply(Move::Challenge { attacker: *h, defender: *z });
            settle(&mut g);
            let n = works as i64;
            assert_eq!(lore(&g), (mine + n, theirs - n), "Hero {} of {heroes} with {works} Hero Work", i + 1);
        }
    }
}

/// Rules 8.10.5 ("it does keep any effects that apply to that character when the shifted character
/// enters play") and 8.10.8 (Duo Shift follows the Shift rules): Mickey Mouse & Minnie Mouse -
/// Adventuring Duo, Duo Shifted onto the Mickey or the Minnie that Mulan - Martial Arts Master's
/// WAY OF THE HERO chose, keeps the gained "Whenever this character challenges another character,
/// draw a card" (Python's timed row follows the merged stack, engine.py `resolve_uid`). The branch's
/// first version lost the grant on the base whose slot the Duo leaves (main kept no grants before
/// this merge).
#[test]
fn r5_duo_shift_keeps_the_abilities_its_bases_gained() {
    let db = db();
    let mulan = card(&db, "Mulan - Martial Arts Master");
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Spinning Skater");
    let foe = card(&db, "Zipper - Tiny Helper");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for on_minnie in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mulan, duo], &[]], 0);
        g.test_ink(0, 4);
        let mi = g.test_spawn(0, mickey, false, false).unwrap();
        let mn = g.test_spawn(0, minnie, false, false).unwrap();
        let z = g.test_spawn(1, foe, true, false).unwrap();
        play_choosing(&mut g, mulan, if on_minnie { mn } else { mi });
        let me = g.to_move();
        let shift = g
            .legal()
            .as_slice()
            .iter()
            .copied()
            .find(|m| matches!(m, Move::Play { hand, how: How::Duo { .. } } if g.hand_card(me, *hand) == duo))
            .expect("Duo Shift onto Mickey and Minnie");
        g.apply(shift);
        settle(&mut g);
        let d = slot_of(&g, duo);
        assert!(!g.test_in_play(if d == mi { mn } else { mi }), "one stack");
        let before = g.hand_len(0);
        g.apply(Move::Challenge { attacker: d, defender: z });
        settle(&mut g);
        assert_eq!(g.hand_len(0), before + 1, "the Duo kept the ability (Mulan chose Minnie: {on_minnie})");
    }
}

/// `lab_grant` keeps only grants that last "this turn" (rule 6.1.13.4, ended by `end_grants`), and
/// `GRANT_N` (lab_exec.rs: one entry per character and granted ability, 2 × MAX_SLOTS) holds two
/// granted abilities on every character. Every compiled `apply` that grants triggered abilities is
/// "this turn", and there are two (Mulan - Martial Arts Master, Hero Work): a new one fails here.
#[test]
fn r5_every_granted_ability_lasts_this_turn() {
    fn walk(v: &Value, label: &str, out: &mut Vec<(String, String)>) {
        match v {
            Value::Object(map) => {
                let grants = map.get("effects").and_then(|e| e.as_array()).is_some_and(|a| !a.is_empty());
                if map.get("op").and_then(|o| o.as_str()) == Some("apply") && grants {
                    let duration = map.get("duration").and_then(|d| d.as_str()).unwrap_or("this_turn");
                    out.push((label.to_string(), duration.to_string()));
                }
                for x in map.values() {
                    walk(x, label, out);
                }
            }
            Value::Array(items) => {
                for x in items {
                    walk(x, label, out);
                }
            }
            _ => {}
        }
    }
    let programs: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    let mut found = Vec::new();
    for c in programs["cards"].as_array().unwrap() {
        walk(c, c["label"].as_str().unwrap_or(""), &mut found);
    }
    found.sort();
    let labels: Vec<&str> = found.iter().map(|(l, _)| l.as_str()).collect();
    assert_eq!(labels, ["Hero Work", "Mulan - Martial Arts Master"], "granting cards (raise GRANT_N for more)");
    for (label, duration) in &found {
        assert_eq!(duration, "this_turn", "{label}: only \"this turn\" grants are kept");
    }
}

/// Every position reachable from `g` by the next free move, trying every legal choice (as the
/// lockstep outcome-set check does).
fn every_outcome(g: &Game) -> Vec<Game> {
    fn walk(g: Game, depth: usize, out: &mut Vec<Game>) {
        if g.is_settled() || depth == 0 {
            out.push(g);
            return;
        }
        for &m in g.legal().as_slice() {
            let mut h = g.clone();
            h.apply(m);
            walk(h, depth - 1, out);
        }
    }
    let mut out = Vec::new();
    walk(g.clone(), 24, &mut out);
    out
}

fn drops(g: &Game, p: usize) -> i64 {
    player(g, p)["drops"].as_i64().unwrap()
}

/// Honey Lemon - Testing the Limits: "When you play this character …, you may banish chosen item
/// of yours. If you do, draw a card and get 1 ink drop." With no item of yours, [A] can't be
/// performed, so neither the draw nor the drop happens (rule 6.1.5.1, Example A). Python
/// `_choices` then offers only "skip"; Rust let her controller accept and ran the rest of the
/// program, so the ink drop (outside the "If you do" block) was gained for nothing.
#[test]
fn optional_first_choice_with_no_target_does_nothing() {
    let db = db();
    let honey = card(&db, "Honey Lemon - Testing the Limits");
    let item = card(&db, "Potato");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[honey], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(1, item, false, false).unwrap(); // the opponent's item is not "of yours"
    play(&mut g, honey);
    for o in every_outcome(&g) {
        assert_eq!(drops(&o, 0), 0, "no ink drop without banishing an item");
        assert_eq!(o.hand_len(0), 0, "no card drawn");
    }
    // With an item of hers the choice is there and both rewards follow.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[honey], &[]], 0);
    g.test_ink(0, 9);
    let mine = g.test_spawn(0, item, false, false).unwrap();
    play(&mut g, honey);
    assert!(every_outcome(&g).iter().any(|o| !o.test_in_play(mine) && drops(o, 0) == 1 && o.hand_len(0) == 1));
}

/// John Smith - Undaunted Protector: "Opponents must choose this character for actions and
/// abilities if able." Rule 6.7.3, Example A: the opponent plays Smash ("Deal 3 damage to chosen
/// character") and must choose him; Example B: with two of them either may be chosen. The same
/// holds for an ability's choice (Support's "another chosen character"). Rust had no such
/// requirement.
#[test]
fn must_choose_requirement_narrows_chosen_targets() {
    let db = db();
    let smash = card(&db, "Smash");
    let john = card(&db, "John Smith - Undaunted Protector");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let minnie = card(&db, "Minnie Mouse - Tiny Tim's Mother");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let damaged = |g: &Game, slots: &[u8]| -> Vec<u8> { slots.iter().copied().filter(|s| g.test_in_play(*s) && g.test_damage_of(*s) > 0).collect() };

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smash], &[]], 0);
    g.test_ink(0, 9);
    let mine = g.test_spawn(0, other, false, false).unwrap();
    let foe = g.test_spawn(1, other, false, false).unwrap();
    let j = g.test_spawn(1, john, false, false).unwrap();
    play(&mut g, smash);
    for o in every_outcome(&g) {
        assert_eq!(damaged(&o, &[mine, foe, j]), vec![j], "only John Smith can be chosen (Example A)");
    }

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smash], &[]], 0);
    g.test_ink(0, 9);
    let j1 = g.test_spawn(1, john, false, false).unwrap();
    let j2 = g.test_spawn(1, john, false, false).unwrap();
    g.test_spawn(1, other, false, false).unwrap();
    play(&mut g, smash);
    let hit: Vec<Vec<u8>> = every_outcome(&g).iter().map(|o| damaged(o, &[j1, j2])).collect();
    assert!(hit.contains(&vec![j1]) && hit.contains(&vec![j2]) && hit.len() == 2, "either John Smith (Example B): {hit:?}");

    // Support: the questing player's "another chosen character" is John Smith too.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let m = g.test_spawn(0, minnie, false, false).unwrap();
    let friend = g.test_spawn(0, other, false, false).unwrap();
    let j = g.test_spawn(1, john, false, false).unwrap();
    let (base, john_base) = (g.test_strength(friend), g.test_strength(j));
    g.apply(Move::Quest(m));
    let all = every_outcome(&g);
    for o in &all {
        assert_eq!(o.test_strength(friend), base, "Support can't go to a character of her own");
    }
    assert!(all.iter().any(|o| o.test_strength(j) == john_base + 2), "it goes to John Smith");
}

/// Vine Pod: "Banish chosen character of yours. You may play a character with the same name as
/// that character for free." Ursula - Voice Stealer: "exert chosen opposing ready character. Then,
/// you may play a song with cost equal to or less than the exerted character's cost for free."
/// Python `start_play_rule` narrows the play to the chosen card's printed names
/// (`target_names`) or its cost (`target_max_cost`), and with no chosen card nothing is played.
/// Rust dropped both fields and let any character or song be played.
#[test]
fn play_for_free_follows_the_chosen_card() {
    let db = db();
    let pod = card(&db, "Vine Pod");
    let minnie = card(&db, "Minnie Mouse - Tiny Tim's Mother");
    let minnie2 = card(&db, "Minnie Mouse - Curious Adventurer");
    let stranger = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[stranger, minnie2], &[]], 0);
    g.test_ink(0, 9);
    let p = g.test_spawn(0, pod, false, false).unwrap();
    g.test_spawn(0, minnie, false, false).unwrap();
    g.apply(activations_of(&g, p)[0]);
    let all = every_outcome(&g);
    assert!(all.iter().all(|o| !board_has(o, 0, "Abigail Callaghan")), "a character of another name is never played");
    assert!(all.iter().any(|o| board_has(o, 0, "Minnie Mouse - Curious Adventurer")), "the same name may be");

    let ursula = card(&db, "Ursula - Voice Stealer");
    let song = card(&db, "He Hurled His Thunderbolt");
    let cheap = card(&db, "Minnie Mouse - Curious Adventurer");
    // No ready opposing character: nothing chosen, so no song is played.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ursula, song], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(1, stranger, true, false).unwrap();
    play(&mut g, ursula);
    assert!(every_outcome(&g).iter().all(|o| o.hand_len(0) == 1), "the song stays in hand");
    // A cost-1 character exerted: a cost-4 song is too dear.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ursula, song], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(1, cheap, false, false).unwrap();
    play(&mut g, ursula);
    assert!(every_outcome(&g).iter().all(|o| o.hand_len(0) == 1), "cost 4 is more than cost 1");
}

/// Bruno Madrigal - Oasis Oracle, FIND THAT VISION: "whenever you remove damage from one of your
/// characters"; Grand Pabbie - Oldest and Wisest: "Whenever you remove 1 or more damage from one of
/// your characters, gain 2 lore." Python's `healed` event belongs to the healed character's
/// player, with the remover as `by_owner`; Rust noted the remover as its player, so removing
/// damage from an opposing character (Bruno's YOU'LL BE OKAY) fired both.
#[test]
fn removing_damage_from_an_opposing_character_is_not_from_yours() {
    let db = db();
    let bruno = card(&db, "Bruno Madrigal - Oasis Oracle");
    let pabbie = card(&db, "Grand Pabbie - Oldest and Wisest");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, bruno, false, false).unwrap();
    g.test_spawn(0, pabbie, false, false).unwrap();
    let f = g.test_spawn(1, foe, false, false).unwrap();
    g.test_damage(f, 2);
    let lore = player(&g, 0)["lore"].as_i64().unwrap();
    g.apply(Move::Quest(b));
    let bruno_lore = 1;
    let all = every_outcome(&g);
    assert!(all.iter().any(|o| o.test_damage_of(f) == 0), "the opposing character can be healed");
    for o in all {
        assert_eq!(player(&o, 0)["lore"].as_i64().unwrap(), lore + bruno_lore, "no ANCIENT INSIGHT lore");
        assert_eq!(o.hand_len(0), 0, "no FIND THAT VISION card");
    }
    // Healing one of his own still fires both.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let b = g.test_spawn(0, bruno, false, false).unwrap();
    let p = g.test_spawn(0, pabbie, false, false).unwrap();
    g.test_damage(p, 2);
    g.apply(Move::Quest(b));
    assert!(every_outcome(&g).iter().any(|o| player(o, 0)["lore"].as_i64().unwrap() == lore + bruno_lore + 2 && o.hand_len(0) == 1));
}

/// Three Arrows: "Deal 2 damage to chosen character. Then, you may deal 1 damage to another chosen
/// character." Rule 6.1.6: "another" is a card the ability hasn't already selected (Python
/// `targets`, `selected_targets`). Rust offered the first character again.
#[test]
fn another_chosen_character_is_not_the_one_already_chosen() {
    let db = db();
    let arrows = card(&db, "Three Arrows");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[arrows], &[]], 0);
    g.test_ink(0, 9);
    let a = g.test_spawn(1, foe, false, false).unwrap();
    let b = g.test_spawn(1, foe, false, false).unwrap();
    play(&mut g, arrows);
    for o in every_outcome(&g) {
        let (da, db_) = (o.test_damage_of(a), o.test_damage_of(b));
        assert!(da <= 2 && db_ <= 2, "never 3 damage on one character: {da} {db_}");
    }
}

/// Brooklyn - Second in Command, STONE BY DAY: "If you have 3 or more cards in your hand, this
/// character can't ready." Goofy - Marley's Clumsy Spirit: "you may ready chosen character. If you
/// do, they can't quest for the rest of this turn." engine.py `_ready` / `can_ready`: such a
/// character isn't readied by an effect either, and the "If you do" restriction then doesn't
/// apply. Rust readied it.
#[test]
fn a_character_that_cant_ready_is_not_readied_by_an_effect() {
    let db = db();
    let goofy = card(&db, "Goofy - Marley's Clumsy Spirit");
    let brooklyn = card(&db, "Brooklyn - Second in Command");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goofy, filler, filler, filler], &[]], 0);
    g.test_ink(0, 9);
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    play(&mut g, goofy);
    for o in every_outcome(&g) {
        assert!(o.test_exerted(b), "three cards in hand: Brooklyn can't ready");
    }
    // With two cards in hand he can.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goofy, filler, filler], &[]], 0);
    g.test_ink(0, 9);
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    play(&mut g, goofy);
    assert!(every_outcome(&g).iter().any(|o| !o.test_exerted(b)));
}

/// Hyperia City Express: "Move a character of yours to a location for free." Rule 4.7.2: a
/// character moved to the location it is already at doesn't move, so Zootopia - Police
/// Headquarters ("whenever you move a character here, you may draw a card, then choose and discard
/// a card") doesn't trigger. Rust moved it again and drew.
#[test]
fn moving_to_the_location_it_is_at_is_no_move() {
    let db = db();
    let express = card(&db, "Hyperia City Express");
    let zootopia = card(&db, "Zootopia - Police Headquarters");
    let walker = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler], &[]], 0);
    g.test_ink(0, 9);
    let z = g.test_spawn(0, zootopia, false, false).unwrap();
    let w = g.test_spawn(0, walker, false, false).unwrap();
    g.apply(Move::Relocate { character: w, location: z });
    settle_declining(&mut g);
    assert_eq!(g.test_at(w), z, "at Zootopia");
    // A new turn of hers, so NEW INFORMATION's once is fresh.
    for _ in 0..2 {
        g.apply(Move::EndTurn);
        settle_declining(&mut g);
    }
    assert_eq!(g.to_move(), 0);
    assert_eq!(g.test_at(w), z, "still at Zootopia");
    let deck_len = |g: &Game| player(g, 0)["deck"].as_array().unwrap().len();
    let deck_before = deck_len(&g);
    let e = g.test_spawn(0, express, false, false).unwrap();
    g.apply(activations_of(&g, e)[0]);
    for o in every_outcome(&g) {
        assert_eq!(deck_len(&o), deck_before, "no NEW INFORMATION draw");
        assert_eq!(o.test_at(w), z);
    }
}

/// Decline every optional step (take the last legal move, which is the decline when there is one).
fn settle_declining(g: &mut Game) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| matches!(m, Move::Decline)).unwrap_or(moves[0]);
        g.apply(m);
    }
    panic!("did not settle");
}

// ---- Review of the outcome-sets fix: readying, lost abilities, the doer of a `healed`. ----

/// Angela - Night Warrior, ETERNAL NIGHT: "Your Gargoyle characters lose the Stone by Day
/// ability." Brooklyn - Second in Command has lost STONE BY DAY ("If you have 3 or more cards in
/// your hand, this character can't ready"), so with three cards in hand Goofy - Marley's Clumsy
/// Spirit readies him, and so does the ready step (engine.py `can_ready` skips the static when
/// cost_patterns.py `named_ability_lost` holds). An opposing Angela takes nothing from him: "Your".
#[test]
fn angela_takes_stone_by_day_away_from_her_gargoyles() {
    let db = db();
    let angela = card(&db, "Angela - Night Warrior");
    let goofy = card(&db, "Goofy - Marley's Clumsy Spirit");
    let brooklyn = card(&db, "Brooklyn - Second in Command");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goofy, filler, filler, filler], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(0, angela, false, false).unwrap();
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    play(&mut g, goofy);
    assert_eq!(g.hand_len(0), 3);
    let all = every_outcome(&g);
    assert!(
        all.iter().any(|o| !o.test_exerted(b) && !o.legal().as_slice().contains(&Move::Quest(b))),
        "Goofy readies him, and then he can't quest"
    );
    // The ready step, three cards in hand.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler, filler], &[]], 0);
    g.test_spawn(0, angela, false, false).unwrap();
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    g.test_ready_step();
    assert!(!g.test_exerted(b), "he readies in the ready step");
    // The opponent's Angela: STONE BY DAY still applies to him.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goofy, filler, filler, filler], &[]], 0);
    g.test_ink(0, 9);
    g.test_spawn(1, angela, false, false).unwrap();
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    play(&mut g, goofy);
    for o in every_outcome(&g) {
        assert!(o.test_exerted(b), "an opposing Angela doesn't take his ability");
    }
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler, filler], &[]], 0);
    g.test_spawn(1, angela, false, false).unwrap();
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    g.test_ready_step();
    assert!(g.test_exerted(b), "nor in the ready step");
}

/// I2I: "Each player draws 2 cards and gains 2 lore. If 2 or more characters sang this song, ready
/// them. They can't quest for the rest of this turn." Goliath - Clan Leader sings it with one other
/// card in hand: after the draw he has 3, so STONE BY DAY keeps him from readying (linked_rules.py
/// `linked_singers_ready` readies through `_ready`, which checks `can_ready`). "They can't quest"
/// is its own sentence and holds for both singers. Rust readied him anyway.
#[test]
fn i2i_does_not_ready_a_singer_that_cant_ready() {
    let db = db();
    let song = card(&db, "I2I");
    let queen = card(&db, "Queen of Hearts - Impatient Traveler");
    let goliath = card(&db, "Goliath - Clan Leader");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    for (hand, goliath_readies) in [(vec![song, filler], false), (vec![song], true)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        let q = g.test_spawn(0, queen, false, false).unwrap();
        let go = g.test_spawn(0, goliath, false, false).unwrap();
        g.apply(together(&g, song));
        // Queen 4 + Goliath 6 = 10: the only group, its singers chosen one at a time, then the
        // finish (`Choose(slot)`, `Decline`; rules 8.12.1, 8.12.2).
        drive(&mut g, &[Move::Choose(q as u16), Move::Choose(go as u16), Move::Decline]);
        assert_eq!(g.hand_len(0) as usize, hand.len() + 1, "the song left, two cards came");
        assert!(!g.test_exerted(q), "the Queen readies");
        assert_eq!(!g.test_exerted(go), goliath_readies, "hand {}: Goliath readies only below 3 cards", g.hand_len(0));
        assert_eq!(g.test_readied_this_turn().contains(&go), goliath_readies, "readied only when he was");
        assert!(!g.legal().as_slice().contains(&Move::Quest(q)), "they can't quest");
    }
}

/// Goofy - Marley's Clumsy Spirit: "you may ready chosen character. If you do, they can't quest
/// for the rest of this turn." Readying turns an exerted card upright (rule 5.1.1.1), so choosing a
/// ready character readies nothing, and "If [A] can't be completely performed, the effect can't
/// continue in sequence" (rule 6.1.5.1): that character can still quest, and nothing was readied.
/// The project's B1 reading already counts such a ready as not having happened (6.1.1).
#[test]
fn if_you_do_needs_the_ready_to_happen() {
    let db = db();
    let goofy = card(&db, "Goofy - Marley's Clumsy Spirit");
    let friend = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goofy], &[]], 0);
    g.test_ink(0, 9);
    let r = g.test_spawn(0, friend, false, false).unwrap();
    let e = g.test_spawn(0, friend, true, false).unwrap();
    play(&mut g, goofy);
    let all = every_outcome(&g);
    for o in &all {
        assert!(o.legal().as_slice().contains(&Move::Quest(r)), "the ready character keeps its quest");
        assert!(!o.test_readied_this_turn().contains(&r), "and wasn't readied");
    }
    assert!(
        all.iter().any(|o| !o.test_exerted(e) && !o.legal().as_slice().contains(&Move::Quest(e)) && o.test_readied_this_turn() == vec![e]),
        "the exerted one is readied and can't quest"
    );
}

/// Abby Park - Over the Top: "Once during your turn, whenever you play a song, you may ready this
/// character. If you do, she can't quest or challenge for the rest of this turn." While she is ready
/// the ready doesn't happen, so she isn't restricted (rule 6.1.5.1) and her once isn't used up
/// (rules 6.1.1, 6.1.13.2; B1). After she quests, the next song readies her and restricts her.
#[test]
fn abby_park_is_restricted_only_when_she_is_readied() {
    let db = db();
    let abby = card(&db, "Abby Park - Over the Top");
    let song = card(&db, "A Very Merry Unbirthday");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song, song], &[]], 0);
    g.test_ink(0, 9);
    let a = g.test_spawn(0, abby, false, false).unwrap();
    play(&mut g, song);
    for o in every_outcome(&g) {
        assert!(o.legal().as_slice().contains(&Move::Quest(a)), "ready when the song was played: still free to quest");
    }
    drive(&mut g, &[Move::Choose(1)]);
    g.apply(Move::Quest(a));
    settle(&mut g);
    assert!(g.test_exerted(a), "quested");
    play(&mut g, song);
    drive(&mut g, &[Move::Choose(1)]);
    assert!(!g.test_exerted(a), "the once wasn't used up: she readies");
    assert!(!g.legal().as_slice().contains(&Move::Quest(a)), "and now can't quest");
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Challenge { attacker, .. } if *attacker == a)), "or challenge");
}

/// The STONE BY DAY case of fix 6, completed: when Goofy's ready can't happen (Brooklyn - Second in
/// Command with three cards in hand), "If you do, they can't quest" doesn't happen either (rule
/// 6.1.5.1). Readied later in the turn by other means, he may quest.
#[test]
fn a_blocked_ready_leaves_no_restriction() {
    let db = db();
    let goofy = card(&db, "Goofy - Marley's Clumsy Spirit");
    let brooklyn = card(&db, "Brooklyn - Second in Command");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[goofy, filler, filler, filler], &[]], 0);
    g.test_ink(0, 9);
    let b = g.test_spawn(0, brooklyn, true, false).unwrap();
    play(&mut g, goofy);
    let all = every_outcome(&g);
    assert!(all.len() > 1, "Brooklyn can be chosen");
    for mut o in all {
        assert!(o.test_exerted(b));
        assert!(!o.test_readied_this_turn().contains(&b));
        o.test_empty_hand(0);
        o.test_ready(b);
        assert!(o.legal().as_slice().contains(&Move::Quest(b)), "no restriction was left on him");
    }
}

/// "Opponents must choose this character for actions and abilities if able" (John Smith -
/// Undaunted Protector) binds only his opponents (rule 6.7.3; target_rules.py
/// `filter_required_targets` takes requirements from other players' cards): his own player's Smash
/// may go to any character.
#[test]
fn must_choose_requirement_binds_only_opponents() {
    let db = db();
    let smash = card(&db, "Smash");
    let john = card(&db, "John Smith - Undaunted Protector");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[smash], &[]], 0);
    g.test_ink(0, 9);
    let j = g.test_spawn(0, john, false, false).unwrap();
    let mine = g.test_spawn(0, other, false, false).unwrap();
    let foe = g.test_spawn(1, other, false, false).unwrap();
    play(&mut g, smash);
    let hit: Vec<u8> = every_outcome(&g)
        .iter()
        .flat_map(|o| [j, mine, foe].into_iter().filter(|s| o.test_damage_of(*s) > 0).collect::<Vec<_>>())
        .collect();
    for s in [j, mine, foe] {
        assert!(hit.contains(&s), "slot {s} can be chosen: {hit:?}");
    }
}

/// Isabela Madrigal - Such a Lovely Voice, NEW MOTIF: "When you play this character, if you removed
/// 1 or more damage from one of your characters this turn, gain 1 lore." The history count needs
/// both: the character is yours (the `healed` event's player) and you removed it (`by_owner`,
/// predicate_rules.py `_pr_history_count`). Julieta Madrigal - Caring Baker healing an opposing
/// character isn't enough; nor is damage removed from one of yours by the opponent (a loaded turn
/// history, crates/guest `turn_history` `by_owner`).
#[test]
fn isabela_counts_damage_you_removed_from_your_characters() {
    let db = db();
    let julieta = card(&db, "Julieta Madrigal - Caring Baker");
    let isabela = card(&db, "Isabela Madrigal - Such a Lovely Voice");
    let other = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let lore = |g: &Game| player(g, 0)["lore"].as_i64().unwrap();
    let isabela_lore = |o: &Game| {
        let mut o = o.clone();
        let before = lore(&o);
        play(&mut o, isabela);
        settle(&mut o);
        lore(&o) - before
    };
    // Only an opposing character was healed.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[julieta, isabela], &[]], 0);
    g.test_ink(0, 9);
    let f = g.test_spawn(1, other, false, false).unwrap();
    g.test_damage(f, 2);
    play(&mut g, julieta);
    let all = every_outcome(&g);
    assert!(all.iter().any(|o| o.test_damage_of(f) == 1), "her damage can be removed");
    for o in &all {
        assert_eq!(isabela_lore(o), 0, "no NEW MOTIF lore for an opposing character");
    }
    // One of hers was healed: 1 lore.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[julieta, isabela], &[]], 0);
    g.test_ink(0, 9);
    let m = g.test_spawn(0, other, false, false).unwrap();
    g.test_damage(m, 2);
    play(&mut g, julieta);
    assert!(every_outcome(&g).iter().any(|o| o.test_damage_of(m) == 1 && isabela_lore(o) == 1));
    // A loaded history: damage removed from her character, by the opponent and by her.
    for (by, want) in [(1u8, 0i64), (0u8, 1i64)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[isabela], &[]], 0);
        g.test_ink(0, 9);
        let m = g.test_spawn(0, other, false, false).unwrap();
        assert!(g.load_history_event_at("healed", 0, Some(m), None, None, Some(by)));
        assert_eq!(isabela_lore(&g), want, "removed by player {by}");
    }
}

// ---- tail-play (November 18, r5): play, shift, sing and boost segments. ----

/// Rule 6.6.4: "If an effect says a characteristic 'can't be reduced below' a specified value, that
/// characteristic's value can't be less than the specified value after modifiers to determine that
/// characteristic's value have been applied." Elisa Maza - Transformed Gargoyle, FOREVER STRONG:
/// "Your characters' ¤ can't be reduced below their printed value." Startle ("Chosen character
/// gets -3 ¤ this turn") leaves her player's Fergus at his printed 3; the other player's Fergus
/// drops to 0. Rust ignored the `printed_floor` rule (Python `rule_stat`).
#[test]
fn elisa_maza_keeps_printed_strength() {
    let db = db();
    let elisa = card(&db, "Elisa Maza - Transformed Gargoyle");
    let fergus = card(&db, "Fergus - King of DunBroch");
    let startle = card(&db, "Startle");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[startle, startle, startle], &[]], 0);
    g.test_ink(0, 3);
    let e = g.test_spawn(1, elisa, false, false).unwrap();
    let theirs = g.test_spawn(1, fergus, false, false).unwrap();
    let mine = g.test_spawn(0, fergus, false, false).unwrap();
    play(&mut g, startle);
    drive(&mut g, &[Move::Choose(theirs as u16)]);
    assert_eq!(g.test_strength(theirs), 3, "3 - 3 is below the printed 3");
    play(&mut g, startle);
    drive(&mut g, &[Move::Choose(e as u16)]);
    assert_eq!(g.test_strength(e), 4, "Elisa herself: 4 - 3, floored at 4");
    play(&mut g, startle);
    drive(&mut g, &[Move::Choose(mine as u16)]);
    assert_eq!(g.test_strength(mine), 0, "the rule covers only Elisa's player's characters");
}

/// Carl Fredricksen - On the Move, MOVING PARTNER: "Whenever you play a location, you may move this
/// character and up to 1 of your other characters to that location for free." "That location" is
/// the one played (Python `_movement_locations`, `location_reference: event`); Rust moved nobody.
/// ADVENTURE AWAITS: "Whenever this character quests while at a location, draw cards equal to that
/// location's ◊." (`move_draw_location`, which Rust never drew for.)
#[test]
fn carl_moves_to_the_location_just_played() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let friend = card(&db, "Fergus - King of DunBroch");
    let lair = card(&db, "Leviathan's Lair - Dangerous Ground");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[lair], &[]], 0);
    g.test_ink(0, 4);
    let c = g.test_spawn(0, carl, false, false).unwrap();
    let f = g.test_spawn(0, friend, false, false).unwrap();
    play(&mut g, lair);
    drive(&mut g, &[Move::Choose(1), Move::Choose(f as u16)]);
    let l = slot_of(&g, lair);
    assert_eq!(g.test_at(c), l, "Carl moved to the Lair");
    assert_eq!(g.test_at(f), l, "and the other character with him");
    let hand = player(&g, 0)["hand"].as_array().unwrap().len();
    g.apply(Move::Quest(c));
    settle(&mut g);
    assert_eq!(player(&g, 0)["hand"].as_array().unwrap().len(), hand + 2, "the Lair's ◊ is 2");
}

/// Rule 4.7.2: "If a player chooses to move a character to a location and that character is
/// already at that location, the move doesn't happen." Touch the Sky ("Move a character of yours to
/// a location for free. Then, draw cards equal to that location's ◊.") still draws for the chosen
/// location (Python `_movement_complete` keeps `moved_location`), but no "moved" event fires, so
/// Zootopia - Police Headquarters ("whenever you move a character here, you may draw a card, then
/// choose and discard a card") stays silent. Rust moved and announced the move, and never drew.
#[test]
fn touch_the_sky_draws_and_a_move_to_the_same_place_does_not_happen() {
    let db = db();
    let sky = card(&db, "Touch the Sky");
    let zoo = card(&db, "Zootopia - Police Headquarters");
    let mim = card(&db, "Madam Mim - Bauble Chaser");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sky], &[]], 0);
    g.test_ink(0, 3);
    let z = g.test_spawn(0, zoo, false, false).unwrap();
    let m = g.test_spawn(0, mim, false, false).unwrap();
    g.apply(Move::Relocate { character: m, location: z });
    // Zootopia's "may" declined: not fully resolved, so its once a turn is still unused (6.1.13.2).
    drive(&mut g, &[Move::Decline]);
    assert_eq!(g.test_at(m), z);
    let hand = player(&g, 0)["hand"].as_array().unwrap().len();
    play(&mut g, sky);
    drive(&mut g, &[Move::Choose(m as u16), Move::Choose(z as u16)]);
    assert_eq!(g.test_at(m), z);
    assert_eq!(g.test_discard_len(0), 1, "only Touch the Sky: Zootopia's ability didn't trigger");
    assert_eq!(player(&g, 0)["hand"].as_array().unwrap().len(), hand - 1 + 1, "Touch the Sky left, Zootopia's ◊ 1 drawn");
}

/// The Game's Afoot!: "Move up to 2 of your characters to the same location for free. That
/// location gains Resist +2 until the start of your next turn." (Python `move_many`.) Rust did
/// nothing.
#[test]
fn the_games_afoot_moves_two_characters_and_protects_the_location() {
    let db = db();
    let afoot = card(&db, "The Game's Afoot!");
    let casita = card(&db, "Casa Madrigal - Casita");
    let fergus = card(&db, "Fergus - King of DunBroch");
    let mim = card(&db, "Madam Mim - Bauble Chaser");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[afoot], &[]], 0);
    g.test_ink(0, 2);
    let loc = g.test_spawn(0, casita, false, false).unwrap();
    let a = g.test_spawn(0, fergus, false, false).unwrap();
    let b = g.test_spawn(0, mim, false, false).unwrap();
    play(&mut g, afoot);
    drive(&mut g, &[Move::Choose(a as u16), Move::Choose(b as u16), Move::Choose(loc as u16)]);
    assert_eq!(g.test_at(a), loc);
    assert_eq!(g.test_at(b), loc);
    assert_eq!(g.test_resist(loc), 2);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_resist(loc), 2, "still during the opponent's turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_resist(loc), 0, "gone at the start of its player's next turn");
}

/// Air Drop: "Deal 3 damage to chosen character. If that character has damage, deal 5 damage
/// instead." (resolution.py `damaged_amount`.) Rust always dealt 3.
#[test]
fn air_drop_deals_five_to_a_damaged_character() {
    let db = db();
    let drop = card(&db, "Air Drop");
    let mayor = card(&db, "Mayor Winddancer - Actor-Turned-Politician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[drop, drop], &[]], 0);
    g.test_ink(0, 8);
    let fresh = g.test_spawn(1, mayor, false, false).unwrap();
    let hurt = g.test_spawn(1, mayor, false, false).unwrap();
    g.test_damage(hurt, 1);
    play(&mut g, drop);
    drive(&mut g, &[Move::Choose(fresh as u16)]);
    assert_eq!(g.test_damage_of(fresh), 3);
    play(&mut g, drop);
    drive(&mut g, &[Move::Choose(hurt as u16)]);
    assert_eq!(g.test_damage_of(hurt), 6, "1 + 5");
}

/// "If you removed an ink drop to play this action" reads the action's own context (engine.py
/// `played_with_drop`). Jousting Match ("Deal 2 damage to chosen character. If you removed an ink
/// drop to play this action, deal 5 damage instead.") and Intense Research ("… look at the top 5
/// cards of your deck instead", `count_if_drop`). Rust asked for a source in play, which an action
/// never has, and read no `count_if_drop`.
#[test]
fn an_action_played_with_an_ink_drop_knows_it() {
    let db = db();
    let joust = card(&db, "Jousting Match");
    let research = card(&db, "Intense Research");
    let mayor = card(&db, "Mayor Winddancer - Actor-Turned-Politician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[joust, research], &[]], 0);
    g.test_ink(0, 2);
    g.test_drops(0, 1);
    let m = g.test_spawn(1, mayor, false, false).unwrap();
    play(&mut g, joust);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert_eq!(g.test_damage_of(m), 5, "paid with a drop: 5, not 2");
    g.test_ink(0, 1);
    g.test_drops(0, 1);
    play(&mut g, research);
    let mut seen = 0;
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        seen = seen.max(moves.iter().filter(|m| matches!(m, Move::Choose(_))).count());
        g.apply(moves[0]);
    }
    assert!(g.is_settled());
    assert_eq!(seen, 5, "5 cards looked at, not 2");
}

/// Visiting Christmas Past: "Put any number of cards from under your characters and locations into
/// your inkwell facedown and exerted." (Python `zone_under_to_ink`: pick cards one at a time, then
/// finish; one "inkwell_entered" each.) Rust did nothing.
#[test]
fn visiting_christmas_past_inks_cards_from_under() {
    let db = db();
    let past = card(&db, "Visiting Christmas Past");
    let hercules = card(&db, "Hercules - Spectral Demigod");
    let mickey = card(&db, "Mickey Mouse - Bob Cratchit");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[past], &[]], 0);
    g.test_ink(0, 3);
    let h = g.test_spawn(0, hercules, false, false).unwrap();
    let m = g.test_spawn(0, mickey, false, false).unwrap();
    g.test_put_under(h, 1);
    g.test_put_under(m, 2);
    assert_eq!(g.test_strength(h), 3, "0 + 3 with a card under him");
    let ink = player(&g, 0)["ink"].as_u64().unwrap();
    play(&mut g, past);
    let mut picks = 0;
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves.iter().copied().find(|m| matches!(m, Move::Choose(_))).unwrap_or(moves[0]);
        if matches!(m, Move::Choose(_)) {
            picks += 1;
        }
        g.apply(m);
    }
    assert!(g.is_settled());
    assert_eq!(picks, 3, "each card under is offered once");
    assert_eq!(player(&g, 0)["ink"].as_u64().unwrap(), ink + 3, "three cards into the inkwell");
    assert_eq!(g.test_strength(h), 0, "nothing under Hercules any more");
    assert!(board_has(&g, 0, "Mickey Mouse - Bob Cratchit|R|dry|dmg0|at:-|under0"));
}

/// Firefly Swarm: "Choose one: • Banish chosen character with 2 ¤ or less. • If 2 or more other
/// cards were put into your discard this turn, banish chosen character." "Other" leaves out this
/// card's own rows (Python `pr_history_count`); while its effect resolves the card is in the Play
/// zone (6.7.1.2), so every discard row this turn counts. Rust skipped every row without a place in
/// play when the source had none (an action), so the count was always 0.
#[test]
fn firefly_swarm_counts_other_cards_put_into_the_discard() {
    let db = db();
    let swarm = card(&db, "Firefly Swarm");
    let startle = card(&db, "Startle");
    let mayor = card(&db, "Mayor Winddancer - Actor-Turned-Politician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[startle, startle, swarm], &[]], 0);
    g.test_ink(0, 5);
    let m = g.test_spawn(1, mayor, false, false).unwrap();
    play(&mut g, startle);
    drive(&mut g, &[Move::Choose(m as u16)]);
    play(&mut g, startle);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert_eq!(g.test_discard_len(0), 2, "two Startles in the discard this turn");
    play(&mut g, swarm);
    drive(&mut g, &[Move::Choose(1), Move::Choose(m as u16)]);
    assert!(!g.test_in_play(m), "the second mode banished him");
}

// ---- tail-play review (November 18): what a triggered ability knows from when it triggered. ----

fn hand_len(g: &Game, p: usize) -> usize {
    player(g, p)["hand"].as_array().unwrap().len()
}

/// Goofy - Set for Adventure, FAMILY VACATION: "Once during your turn, whenever this character
/// moves to a location, you may move one of your other characters to that location for free. If
/// you do, draw a card." "That location" is the one the trigger named (6.1.11), and the bag keeps
/// the ability after Goofy leaves play (7.7). The Game's Afoot! moves Goofy and Pete - Created by
/// the Vine (Floodborn) to Vine Entrance - Ominous Passageway; its ROOT OF POWER ("The first time a
/// Floodborn character moves here each turn, you may deal 1 damage to chosen character") resolves
/// first and banishes the damaged Goofy. FAMILY VACATION still moves Fergus to Vine Entrance (the
/// other location is never in question) and draws. Rust read where Goofy is now: gone, so it
/// offered no location, moved nobody and drew nothing.
#[test]
fn goofy_gone_from_play_still_moves_a_character_to_that_location() {
    let db = db();
    let goofy = card(&db, "Goofy - Set for Adventure");
    let pete = card(&db, "Pete - Created by the Vine");
    let fergus = card(&db, "Fergus - King of DunBroch");
    let vine = card(&db, "Vine Entrance - Ominous Passageway");
    let casita = card(&db, "Casa Madrigal - Casita");
    let afoot = card(&db, "The Game's Afoot!");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[afoot], &[]], 0);
    g.test_ink(0, 2);
    let v = g.test_spawn(0, vine, false, false).unwrap();
    let c = g.test_spawn(0, casita, false, false).unwrap();
    let go = g.test_spawn(0, goofy, false, false).unwrap();
    let p = g.test_spawn(0, pete, false, false).unwrap();
    let f = g.test_spawn(0, fergus, false, false).unwrap();
    g.test_damage(go, 1);
    play(&mut g, afoot);
    for m in [Move::Choose(go as u16), Move::Choose(p as u16), Move::Choose(v as u16)] {
        assert!(g.legal().as_slice().contains(&m), "The Game's Afoot! offers {m:?}");
        g.apply(m);
    }
    assert_eq!(g.test_at(go), v);
    assert_eq!(g.test_at(p), v);
    // FAMILY VACATION (Goofy moved first) and ROOT OF POWER wait in the bag; ROOT OF POWER first.
    assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "two abilities in the bag");
    g.apply(Move::Choose(1)); // the second bag item, ROOT OF POWER
    g.apply(Move::Choose(1)); // its "you may": yes
    assert!(g.legal().as_slice().contains(&Move::Choose(go as u16)), "ROOT OF POWER chooses a character");
    g.apply(Move::Choose(go as u16));
    assert!(!g.test_in_play(go), "1 + 1 damage banishes Goofy");
    let hand = hand_len(&g, 0);
    // FAMILY VACATION: yes, then one of the other characters; the location isn't asked.
    assert!(!g.is_settled());
    g.apply(Move::Choose(1));
    let offered = g.legal().as_slice().to_vec();
    assert!(offered.contains(&Move::Choose(f as u16)), "Fergus can be moved: {offered:?}");
    g.apply(Move::Choose(f as u16));
    for _ in 0..8 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        assert!(!moves.contains(&Move::Choose(c as u16)), "Casa Madrigal - Casita is not that location");
        g.apply(moves[0]);
    }
    assert!(g.is_settled());
    assert_eq!(g.test_at(f), v, "Fergus moved to Vine Entrance");
    assert_eq!(hand_len(&g, 0), hand + 1, "and FAMILY VACATION drew a card");
}

/// FAMILY VACATION's "that location" is the location Goofy moved to, never chosen
/// (`location_reference: event`); Rust used to offer every location. A card is drawn only if the
/// other character really moved: one already at that location doesn't move (4.7.2: "If a player
/// chooses to move a character to a location and that character is already at that location, the
/// move doesn't happen"), so "If you do, draw a card" draws nothing.
#[test]
fn goofy_moves_another_character_only_to_the_location_he_moved_to() {
    let db = db();
    let goofy = card(&db, "Goofy - Set for Adventure");
    let fergus = card(&db, "Fergus - King of DunBroch");
    let lair = card(&db, "Leviathan's Lair - Dangerous Ground");
    let casita = card(&db, "Casa Madrigal - Casita");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for already_there in [false, true] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 2);
        let l1 = g.test_spawn(0, lair, false, false).unwrap();
        let l2 = g.test_spawn(0, casita, false, false).unwrap();
        let go = g.test_spawn(0, goofy, false, false).unwrap();
        let f = g.test_spawn(0, fergus, false, false).unwrap();
        if already_there {
            g.apply(Move::Relocate { character: f, location: l1 });
            settle(&mut g);
            assert_eq!(g.test_at(f), l1);
        }
        let hand = hand_len(&g, 0);
        g.apply(Move::Relocate { character: go, location: l1 });
        assert_eq!(g.legal().as_slice(), &[Move::Choose(1), Move::Decline], "FAMILY VACATION: may");
        g.apply(Move::Choose(1));
        g.apply(Move::Choose(f as u16));
        assert!(g.is_settled(), "no location is asked: {:?}", g.legal().as_slice());
        assert_eq!(g.test_at(go), l1);
        assert_eq!(g.test_at(f), l1, "Fergus is at Leviathan's Lair, not {l2}");
        let drawn = hand_len(&g, 0) - hand;
        assert_eq!(drawn, if already_there { 0 } else { 1 }, "already there: no move, no draw");
    }
}

/// Carl Fredricksen - On the Move, ADVENTURE AWAITS: "Whenever this character quests while at a
/// location, draw cards equal to that location's ◊." "That location" is where he quested (6.1.11),
/// as long as the ability waits in the bag (7.7). Banished before it resolves, he still draws the
/// ◊ of Casa Madrigal - Courtyard (2); with the Courtyard banished instead, the ability uses its
/// last known ◊ (6.7.7: "the last known detail for that characteristic from before the card left
/// play"). Rust read where Carl is now: gone from play, or at no location (5.6.6), so it drew 0.
/// The Courtyard's own HEALING HOME also triggers, so both wait in the bag for player 0's choice.
#[test]
fn adventure_awaits_draws_that_locations_lore_after_either_card_left_play() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let yard = card(&db, "Casa Madrigal - Courtyard");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for gone_is_carl in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 1);
        let c = g.test_spawn(0, carl, false, false).unwrap();
        let y = g.test_spawn(0, yard, false, false).unwrap();
        g.apply(Move::Relocate { character: c, location: y });
        settle(&mut g);
        assert_eq!(g.test_at(c), y);
        let hand = hand_len(&g, 0);
        g.apply(Move::Quest(c));
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "ADVENTURE AWAITS and HEALING HOME");
        g.test_banish(if gone_is_carl { c } else { y });
        settle(&mut g);
        assert_eq!(hand_len(&g, 0), hand + 2, "the Courtyard's ◊ is 2 (Carl gone: {gone_is_carl})");
    }
}

/// "That location's ◊" is read as the location is when the ability resolves while it is still in
/// play, and as it last was before it left play (6.7.7). Paradise Falls - Exotic Destination ("While
/// you have a character here, this location gets +3 ◊") has ◊ 4 while Carl is there and 1 without
/// him. Aurelian Gyrosensor's quest trigger keeps ADVENTURE AWAITS waiting in the bag:
/// - Carl banished: the Falls are still in play with nobody there, so 1.
/// - the Falls banished: Carl was there as they left, so their last known ◊ is 4.
/// - Carl banished, then the Falls: nobody was there as they left, so 1 (not the 4 they had when
///   he quested; engine.py `_remember_departure` updates `location_lore` the same way).
#[test]
fn adventure_awaits_reads_that_locations_lore_now_or_as_it_last_was() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let falls = card(&db, "Paradise Falls - Exotic Destination");
    let gyro = card(&db, "Aurelian Gyrosensor");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (case, expect) in [("carl", 1), ("falls", 4), ("carl then falls", 1)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_ink(0, 2);
        let c = g.test_spawn(0, carl, false, false).unwrap();
        let l = g.test_spawn(0, falls, false, false).unwrap();
        g.test_spawn(0, gyro, false, false).unwrap();
        g.apply(Move::Relocate { character: c, location: l });
        settle(&mut g);
        assert_eq!(g.test_at(c), l);
        let hand = hand_len(&g, 0);
        g.apply(Move::Quest(c));
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "ADVENTURE AWAITS and SEEKING KNOWLEDGE");
        if case != "falls" {
            g.test_banish(c);
        }
        if case != "carl" {
            g.test_banish(l);
        }
        settle(&mut g);
        assert_eq!(hand_len(&g, 0) - hand, expect, "{case} banished");
    }
}

/// Madam Mim - Resourceful Trickster, UPPER HAND: "When you play this character, if you removed an
/// ink drop to play her, draw 2 cards." How she was played doesn't change when she leaves play
/// (Python reads `played_with_drop` from the snapshot taken when the ability triggered). Coconut
/// Basket's CONSIDER THE COCONUT also triggers, so both wait in the bag; Mim is banished first.
/// Rust asked for her to be in play and drew nothing.
#[test]
fn upper_hand_remembers_the_ink_drop_after_mim_left_play() {
    let db = db();
    let mim = card(&db, "Madam Mim - Resourceful Trickster");
    let basket = card(&db, "Coconut Basket");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for with_drop in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[mim], &[]], 0);
        g.test_ink(0, if with_drop { 7 } else { 8 });
        g.test_drops(0, with_drop as u8);
        g.test_spawn(0, basket, false, false).unwrap();
        let hand = hand_len(&g, 0);
        play(&mut g, mim);
        assert_eq!(g.legal().as_slice(), &[Move::Choose(0), Move::Choose(1)], "UPPER HAND and CONSIDER THE COCONUT");
        g.test_banish(slot_of(&g, mim));
        settle(&mut g);
        let drawn = hand_len(&g, 0) + 1 - hand;
        assert_eq!(drawn, if with_drop { 2 } else { 0 }, "played with a drop: {with_drop}");
    }
}

/// The Game's Afoot! with no character chosen: "Move up to 2 of your characters to the same location
/// for free. That location gains Resist +2 until the start of your next turn." "Up to" includes 0
/// (6.1.3); "the same location" is a selection the card's instructions require (glossary,
/// "requirement"), which the effect must meet as it resolves (6.1.3.1); "that location" is that
/// selection (6.1.11). So a location is still chosen and still gains Resist +2 (both engines;
/// docs/RULES-CHECK B30).
#[test]
fn the_games_afoot_with_no_character_still_protects_the_location() {
    let db = db();
    let afoot = card(&db, "The Game's Afoot!");
    let casita = card(&db, "Casa Madrigal - Casita");
    let fergus = card(&db, "Fergus - King of DunBroch");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[afoot], &[]], 0);
    g.test_ink(0, 2);
    let loc = g.test_spawn(0, casita, false, false).unwrap();
    let a = g.test_spawn(0, fergus, false, false).unwrap();
    play(&mut g, afoot);
    assert!(g.legal().as_slice().contains(&Move::Decline), "choosing no character is allowed");
    g.apply(Move::Decline);
    assert_eq!(g.legal().as_slice(), &[Move::Choose(loc as u16)], "the location is still chosen");
    g.apply(Move::Choose(loc as u16));
    settle(&mut g);
    assert_eq!(g.test_at(a), 255, "nobody moved (255: at no location)");
    assert_eq!(g.test_resist(loc), 2);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_resist(loc), 2, "still during the opponent's turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_resist(loc), 0, "gone at the start of its player's next turn");
}

/// Firefly Swarm's second mode with exactly one other card put into the discard this turn: not
/// "2 or more". The Swarm itself is in the Play zone while it resolves (6.7.1.2), so it isn't one
/// of them.
#[test]
fn firefly_swarm_with_one_other_card_cannot_take_the_second_mode() {
    let db = db();
    let swarm = card(&db, "Firefly Swarm");
    let startle = card(&db, "Startle");
    let mayor = card(&db, "Mayor Winddancer - Actor-Turned-Politician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[startle, swarm], &[]], 0);
    g.test_ink(0, 4);
    let m = g.test_spawn(1, mayor, false, false).unwrap();
    play(&mut g, startle);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert_eq!(g.test_discard_len(0), 1);
    play(&mut g, swarm);
    // Rule 6.1.5.2 with 6.1.16.2 and 6.7.2.1 (fix unit choose_one_modes_residue, A09): the second
    // mode's "if" is false, so it would resolve with no effect; it can't be done at all and can't
    // be chosen (docs/RULES-DECISIONS.md section 8, decision 4). Only the first mode is offered: the
    // Mayor has 2 ¤ after Startle's -3. This test used to choose the second mode and banish nobody.
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0)], "one other card is not 2 or more");
    settle(&mut g);
    assert_eq!(g.test_discard_len(0), 2, "Startle, then the Swarm after it resolved");
}

/// Without an ink drop, Jousting Match deals 2 damage and Intense Research looks at 2 cards.
#[test]
fn an_action_played_without_an_ink_drop_does_the_usual() {
    let db = db();
    let joust = card(&db, "Jousting Match");
    let research = card(&db, "Intense Research");
    let mayor = card(&db, "Mayor Winddancer - Actor-Turned-Politician");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[joust, research], &[]], 0);
    g.test_ink(0, 3);
    let m = g.test_spawn(1, mayor, false, false).unwrap();
    play(&mut g, joust);
    drive(&mut g, &[Move::Choose(m as u16)]);
    assert_eq!(g.test_damage_of(m), 2, "no drop: 2");
    g.test_ink(0, 2);
    play(&mut g, research);
    let mut seen = 0;
    for _ in 0..32 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        seen = seen.max(moves.iter().filter(|m| matches!(m, Move::Choose(_))).count());
        g.apply(moves[0]);
    }
    assert!(g.is_settled());
    assert_eq!(seen, 2, "2 cards looked at");
}

// ---- tail-play merge (November 18): a move chooses its characters and its location (4.7.1). ----

/// A move chooses each character that moves and the location, whatever the effect's words (rule
/// 4.7.1: "A player can choose only their characters to move. A player can choose only their
/// locations to move characters to"; 4.7.3.1, 4.7.4). movement_rules.py `resume_movement`
/// records each character The Game's Afoot! moves and the location (`record_move_choice`), as for
/// every move_free and move_group pick.
#[test]
fn the_games_afoot_records_each_pick_as_chosen() {
    let db = db();
    let afoot = card(&db, "The Game's Afoot!");
    let casita = card(&db, "Casa Madrigal - Casita");
    let fergus = card(&db, "Fergus - King of DunBroch");
    let mim = card(&db, "Madam Mim - Bauble Chaser");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[afoot], &[]], 0);
    g.test_ink(0, 2);
    let loc = g.test_spawn(0, casita, false, false).unwrap();
    let a = g.test_spawn(0, fergus, false, false).unwrap();
    let b = g.test_spawn(0, mim, false, false).unwrap();
    play(&mut g, afoot);
    drive(&mut g, &[Move::Choose(a as u16), Move::Choose(b as u16), Move::Choose(loc as u16)]);
    let chosen: Vec<u8> = g.test_chosen_this_turn().into_iter().map(|(s, _)| s).collect();
    assert_eq!(chosen, vec![a, b, loc], "each character, then the location");
}

/// Carl Fredricksen - On the Move, MOVING PARTNER: "Whenever you play a location, you may move this
/// character and up to 1 of your other characters to that location for free." The move chooses
/// Carl, the other character and the location, "that location" included: rule 4.7.3.1, "the player
/// chooses one of their characters and one of their locations"; 4.7.4, "the chosen character moves
/// to the chosen location" (`record_move_choice`; port-A44, KNOWN-ISSUES A44). This test used to
/// pin the other character alone (the trigger naming the location made it no choice), against
/// those rules; renamed from `moving_partner_chooses_the_other_character_not_that_location`.
#[test]
fn moving_partner_chooses_carl_the_other_character_and_that_location() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let friend = card(&db, "Fergus - King of DunBroch");
    let lair = card(&db, "Leviathan's Lair - Dangerous Ground");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[lair], &[]], 0);
    g.test_ink(0, 4);
    let k = g.test_spawn(0, carl, false, false).unwrap();
    let f = g.test_spawn(0, friend, false, false).unwrap();
    play(&mut g, lair);
    drive(&mut g, &[Move::Choose(1), Move::Choose(f as u16)]);
    let l = slot_of(&g, lair);
    assert_eq!(g.test_at(f), l);
    let chosen: Vec<u8> = g.test_chosen_this_turn().into_iter().map(|(s, _)| s).collect();
    assert_eq!(chosen, vec![k, f, l], "Carl, the other character, then that location (4.7.3.1)");
}

/// Rule 1.8.1: the game state check runs after every turn action, not only after damage. Hidden
/// Cove - Tranquil Haven: "Characters get +1 ¤ and +1 ⛉ while here." A character with 2 damage
/// and 2 ⛉ survives there (3 ⛉) and is banished once it moves to The Beanstalk (1.8.1.4, the
/// rule's Example B). It used to stay in play (corpus-r2/c04565, Mushu - Sneaky Dragon). Games
/// c06144 and c08895 meet the same check through Andy's Room - Home Base ("While you have only 1
/// character here, they get +2 ⛉ and +1 ◊"), but its compiled program gives the +2 ⛉ and +1 ◊ to
/// the location itself (`scope: self`), not to the character, so they pass only because both
/// engines read the same wrong program.
#[test]
fn a_move_that_lowers_willpower_is_followed_by_the_game_state_check() {
    let db = db();
    let cove = card(&db, "Hidden Cove - Tranquil Haven");
    let stalk = card(&db, "The Beanstalk - Onward and Upward");
    let mushu = card(&db, "Mushu - Sneaky Dragon");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let c = g.test_spawn(0, cove, false, false).unwrap();
    let b = g.test_spawn(0, stalk, false, false).unwrap();
    let m = g.test_spawn(0, mushu, false, false).unwrap();
    g.apply(Move::Relocate { character: m, location: c });
    settle(&mut g);
    g.test_damage(m, 2);
    g.apply(Move::Quest(m));
    settle(&mut g);
    assert!(g.test_in_play(m), "2 damage, 3 willpower at the Cove");
    g.test_ink(0, 5);
    g.apply(Move::Relocate { character: m, location: b });
    settle(&mut g);
    assert!(!g.test_in_play(m), "2 damage, 2 willpower after the move: banished");
    assert!(names(&player(&g, 0)["discard"]).contains(&"Mushu - Sneaky Dragon".to_string()));
}

/// Carl's House - Flying High, MOVING DAY: "Once during your turn, you may move chosen character
/// from here to another location for free. If you do, gain 1 lore." (movement_rules.py
/// `move_from_here`). The op had no Rust implementation: the ability did nothing, neither move
/// nor lore (corpus-r1/c03666, c07404, c08425, corpus-r2/c05524, c09299).
#[test]
fn carls_house_moves_a_character_from_here_and_gains_lore() {
    let db = db();
    let house = card(&db, "Carl's House - Flying High");
    let place = card(&db, "Zootopia - Tundratown");
    let walker = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let h = g.test_spawn(0, house, false, false).unwrap();
    let z = g.test_spawn(0, place, false, false).unwrap();
    let w = g.test_spawn(0, walker, false, false).unwrap();
    g.apply(Move::Relocate { character: w, location: h });
    settle(&mut g);
    assert_eq!(g.test_at(w), h);
    let lore = g.lore(0);
    let acts = activations_of(&g, h);
    assert_eq!(acts.len(), 1, "a character here and another location: offered");
    g.apply(acts[0]);
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(w as u16)], "the character from here");
    g.apply(Move::Choose(w as u16));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(z as u16)], "another location, not this one");
    g.apply(Move::Choose(z as u16));
    settle(&mut g);
    assert_eq!(g.test_at(w), z, "moved");
    assert_eq!(g.lore(0), lore + 1, "If you do, gain 1 lore");
    assert!(g.test_chosen_this_turn().iter().any(|(s, _)| *s == w), "the character is chosen");
    assert!(activations_of(&g, h).is_empty(), "fully resolved: spent");
}

/// Live classifications (classification_rules.py `classifications`, rules 6.4, 6.6). Detective's
/// Badge: "Chosen character gains Resist +1 and the Detective classification until the start of
/// your next turn." Flash - Records Specialist then quests: "you may give chosen Detective
/// character +2 ¤ this turn" finds him. Chief Bogo - Calling the Shots: "Your other characters
/// gain the Detective classification" does the same while he is in play. Only printed
/// classifications used to count (corpus-r2/c05872, guest-grok4-v4-20261117/g0116).
#[test]
fn granted_classifications_count_as_classifications() {
    let db = db();
    let badge = card(&db, "Detective's Badge");
    let flash = card(&db, "Flash - Records Specialist");
    let bogo = card(&db, "Chief Bogo - Calling the Shots");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let quest_and_pick_self = |g: &mut Game, f: u8| {
        g.apply(Move::Quest(f));
        for _ in 0..16 {
            if g.is_settled() {
                break;
            }
            let ms = g.legal().as_slice().to_vec();
            let m = ms.iter().copied().find(|m| *m == Move::Choose(f as u16)).unwrap_or(ms[0]);
            g.apply(m);
        }
    };
    // A Detective's Badge on Flash.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let b = g.test_spawn(0, badge, false, false).unwrap();
    let f = g.test_spawn(0, flash, false, false).unwrap();
    g.apply(activations_of(&g, b)[0]);
    g.apply(Move::Choose(f as u16));
    settle(&mut g);
    quest_and_pick_self(&mut g, f);
    assert_eq!(g.test_strength(f), 5, "a Detective now: +2 ¤");
    // Without one he isn't a Detective.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let f = g.test_spawn(0, flash, false, false).unwrap();
    quest_and_pick_self(&mut g, f);
    assert_eq!(g.test_strength(f), 3, "no Detective to choose");
    // Chief Bogo's static.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_spawn(0, bogo, false, false).unwrap();
    let f = g.test_spawn(0, flash, false, false).unwrap();
    quest_and_pick_self(&mut g, f);
    assert_eq!(g.test_strength(f), 5, "Your other characters gain the Detective classification");
}

/// Carl Fredricksen - On the Move, ADVENTURE AWAITS: "Whenever this character quests while at a
/// location, draw cards equal to that location's ◊." (movement_rules.py `move_draw_location`).
/// The op drew nothing (corpus-r1/c08366).
#[test]
fn carl_fredricksen_draws_that_locations_lore() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let place = card(&db, "Zootopia - Tundratown");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let z = g.test_spawn(0, place, false, false).unwrap();
    let c = g.test_spawn(0, carl, false, false).unwrap();
    g.apply(Move::Relocate { character: c, location: z });
    settle(&mut g);
    let hand = names(&player(&g, 0)["hand"]).len();
    g.apply(Move::Quest(c));
    settle(&mut g);
    assert_eq!(names(&player(&g, 0)["hand"]).len(), hand + 1, "Zootopia - Tundratown has 1 ◊");
}

/// Take `Choose(want)` whenever it is offered, else the first legal move, until settled.
fn settle_choosing(g: &mut Game, want: u8) {
    for _ in 0..64 {
        if g.is_settled() {
            return;
        }
        let ms = g.legal().as_slice().to_vec();
        let m = ms.iter().copied().find(|m| *m == Move::Choose(want as u16)).unwrap_or(ms[0]);
        g.apply(m);
    }
    panic!("did not settle");
}

/// Cast the card named `name` from player 0's hand: the play that takes one copy of it out of the
/// hand (the summary lists the hand sorted, not by index).
fn play_card(g: &mut Game, name: &str) {
    let copies = |g: &Game| names(&player(g, 0)["hand"]).iter().filter(|n| n.as_str() == name).count();
    let before = copies(g);
    let ms = g.legal().as_slice().to_vec();
    let m = ms
        .iter()
        .copied()
        .filter(|m| matches!(m, Move::Play { how: How::Cast { exerted: false }, .. }))
        .find(|m| {
            let mut probe = g.clone();
            probe.apply(*m);
            copies(&probe) + 1 == before
        })
        .unwrap_or_else(|| panic!("{name} is playable: {ms:?}"));
    g.apply(m);
}

/// When "[A] to deal 2 damage" reads Resist depends on what the discard is (docs/RULES-DECISIONS.md
/// §5).
/// - Angel - Experiment 624, GOOD AIM ("Once during your turn, you may choose and discard a card to
///   deal 2 damage to chosen character") is an activated ability: the discard is its cost
///   (1.6.1.2), paid before the effect resolves (4.4.3.4, 4.4.4). Aimed at herself with her last
///   card she has UNTOUCHABLE's Resist +2 and takes 0.
/// - David Xanatos - Steel Clan Leader ("When you play this character, you may choose and discard a
///   card to deal 2 damage to chosen character") and Sprout - Experiment 509 ("… you may choose and
///   discard an Alien character card or a location card from your hand. If you do, deal 2 damage
///   to chosen character") are triggered: the discard is part of the effect (6.1.5, 6.1.5.1). The
///   damage is calculated first, Resist included (6.7.2.2, 1.9.4.2), and dealt after the discard
///   (6.7.2.3). Aimed at your own Megavolt - Electrical Menace ("While you have no cards in your
///   hand, this character gains Resist +2") with your last card, they deal 2. Rust used to read
///   Resist after the discard for all three (0).
#[test]
fn discard_for_damage_reads_resist_as_its_ability_kind_requires() {
    let db = db();
    let angel = card(&db, "Angel - Experiment 624");
    let xanatos = card(&db, "David Xanatos - Steel Clan Leader");
    let sprout = card(&db, "Sprout - Experiment 509");
    let alien = card(&db, "Angel - Siren Singer");
    let megavolt = card(&db, "Megavolt - Electrical Menace");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    // Angel aiming at herself.
    let angel_takes = |hand: usize| {
        let cards = vec![filler; hand];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&cards[..], &[]], 0);
        let a = g.test_spawn(0, angel, false, false).unwrap();
        g.apply(activations_of(&g, a)[0]);
        settle_choosing(&mut g, a);
        assert_eq!(names(&player(&g, 0)["hand"]).len(), hand - 1, "the card was discarded");
        g.test_damage_of(a)
    };
    assert_eq!(angel_takes(1), 0, "her last card: Resist +2 once the cost is paid");
    assert_eq!(angel_takes(2), 2, "a card left: no Resist");
    // A triggered discard aimed at your own Megavolt.
    let megavolt_takes = |source: u16, discard: u16, others: usize| {
        let mut cards = vec![source];
        cards.extend(std::iter::repeat(discard).take(others));
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&cards[..], &[]], 0);
        g.test_ink(0, 5);
        let m = g.test_spawn(0, megavolt, false, false).unwrap();
        play_card(&mut g, &db.cards[source as usize].full_name);
        settle_choosing(&mut g, m);
        assert_eq!(names(&player(&g, 0)["hand"]).len(), others - 1, "the card was discarded");
        g.test_damage_of(m)
    };
    assert_eq!(megavolt_takes(xanatos, filler, 1), 2, "calculated before the discard: no Resist then");
    assert_eq!(megavolt_takes(xanatos, filler, 2), 2, "a card left: no Resist either way");
    assert_eq!(megavolt_takes(sprout, alien, 1), 2, "Sprout: calculated before the discard");
}

/// Carl Fredricksen - On the Move, ADVENTURE AWAITS: "Whenever this character quests while at a
/// location, draw cards equal to that location's ◊." "That location" is where he quested; if it
/// leaves play before the ability resolves, its last-known ◊ counts (6.7.7; Python keeps
/// `location_lore` in the event and `_remember_departure` updates it). Casa Madrigal - Courtyard
/// (2 ◊, 7 ⛉) with 9 damage triggers too ("Whenever a character quests while here, …"); resolved
/// first, it is banished by the game state check, and Carl still draws 2. Rust used to read the
/// location Carl is at when his ability resolves: none, so 0.
#[test]
fn carl_fredricksen_draws_the_last_known_lore_of_the_location_he_quested_at() {
    let db = db();
    let carl = card(&db, "Carl Fredricksen - On the Move");
    let casa = card(&db, "Casa Madrigal - Courtyard");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let l = g.test_spawn(0, casa, false, false).unwrap();
    let c = g.test_spawn(0, carl, false, false).unwrap();
    g.apply(Move::Relocate { character: c, location: l });
    settle(&mut g);
    let hand = names(&player(&g, 0)["hand"]).len();
    g.apply(Move::Quest(c));
    let picks = g.legal().as_slice().to_vec();
    assert_eq!(picks.len(), 2, "Carl's and Casa Madrigal's abilities wait in the bag: {picks:?}");
    // Carl's resolves at once (no choice); the other one is Casa Madrigal's.
    let casa_first = picks
        .iter()
        .copied()
        .find(|m| {
            let mut probe = g.clone();
            probe.apply(*m);
            names(&player(&probe, 0)["hand"]).len() == hand
        })
        .expect("Casa Madrigal's ability");
    g.test_damage(l, 9);
    g.apply(casa_first);
    settle(&mut g);
    assert!(!g.test_in_play(l), "Casa Madrigal is banished before Carl's ability resolves");
    assert_eq!(names(&player(&g, 0)["hand"]).len(), hand + 2, "its last-known 2 ◊");
}

/// Touch the Sky: "Move a character of yours to a location for free. Then, draw cards equal to
/// that location's ◊." The location is the one the move went to (`Frame::moved_to`, Python
/// `context['moved_location']`): Casa Madrigal - Courtyard, 2 ◊.
#[test]
fn touch_the_sky_draws_the_lore_of_the_location_it_moved_to() {
    let db = db();
    let sky = card(&db, "Touch the Sky");
    let casa = card(&db, "Casa Madrigal - Courtyard");
    let walker = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[sky], &[]], 0);
    g.test_ink(0, 5);
    let l = g.test_spawn(0, casa, false, false).unwrap();
    let w = g.test_spawn(0, walker, false, false).unwrap();
    play_card(&mut g, "Touch the Sky");
    settle(&mut g);
    assert_eq!(g.test_at(w), l, "moved");
    assert_eq!(names(&player(&g, 0)["hand"]).len(), 2, "Touch the Sky left the hand; 2 ◊ drawn");
}

/// Tuk Tuk - Lively Partner, ON A ROLL: "When you play this character, you may move him and one
/// of your other characters to the same location for free. The other character gets +2 ¤ this
/// turn." The group move (`lab_move_group`, which also records the location in
/// `Frame::moved_to`; no card reads it after a group move) puts both there.
#[test]
fn tuk_tuk_moves_himself_and_another_character_to_one_location() {
    let db = db();
    let tuk = card(&db, "Tuk Tuk - Lively Partner");
    let place = card(&db, "Zootopia - Tundratown");
    let other = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[tuk], &[]], 0);
    g.test_ink(0, 5);
    let z = g.test_spawn(0, place, false, false).unwrap();
    let o = g.test_spawn(0, other, false, false).unwrap();
    play_card(&mut g, "Tuk Tuk - Lively Partner");
    settle_choosing(&mut g, o);
    let t = slot_of(&g, tuk);
    assert_eq!((g.test_at(t), g.test_at(o)), (z, z), "both at Zootopia");
    assert_eq!(g.test_strength(o), 3, "the other character gets +2 ¤");
}

/// The Thunderquack, VIGILANTE JUSTICE: "All opposing characters gain the Villain
/// classification." Opposing to its controller only. Mr. Incredible - Taking Out the Trash: "When
/// you play this character, you may deal 2 damage to chosen opposing Robot or Villain character"
/// then finds an opposing character that isn't printed a Villain, and has no target without The
/// Thunderquack.
#[test]
fn the_thunderquack_makes_opposing_characters_villains() {
    let db = db();
    let quack = card(&db, "The Thunderquack");
    let incredible = card(&db, "Mr. Incredible - Taking Out the Trash");
    let poet = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let damage_dealt = |with_quack: bool| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[incredible], &[]], 0);
        g.test_ink(0, 5);
        if with_quack {
            g.test_spawn(0, quack, false, false).unwrap();
        }
        let mine = g.test_spawn(0, poet, false, false).unwrap();
        let theirs = g.test_spawn(1, poet, false, false).unwrap();
        assert_eq!(g.test_has_class(theirs, "Villain"), with_quack, "opposing characters only");
        assert!(!g.test_has_class(mine, "Villain"), "not its controller's characters");
        play_card(&mut g, "Mr. Incredible - Taking Out the Trash");
        settle_choosing(&mut g, theirs);
        g.test_damage_of(theirs)
    };
    assert_eq!(damage_dealt(true), 2, "a Villain now: chosen and dealt 2");
    assert_eq!(damage_dealt(false), 0, "no Robot or Villain to choose");
}

/// Magical Hunny Staff, GIFT OF THE HIVE: "Once during your turn, you may pay 1 ⬡ to give chosen
/// character of yours the Hunny classification until the start of your next turn." Then SPELL OF
/// SWIFTNESS ("⟳, 2 ⬡ — Chosen Hunny character of yours gains Evasive …") finds that character.
#[test]
fn magical_hunny_staff_pays_then_gives_the_hunny_classification() {
    let db = db();
    let staff = card(&db, "Magical Hunny Staff");
    let poet = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 3);
    let st = g.test_spawn(0, staff, false, false).unwrap();
    let p = g.test_spawn(0, poet, false, false).unwrap();
    assert!(!g.test_has_class(p, "Hunny"));
    assert_eq!(activations_of(&g, st).len(), 2, "GIFT OF THE HIVE and SPELL OF SWIFTNESS");
    g.apply(activations_of(&g, st)[0]);
    settle_choosing(&mut g, p);
    assert!(g.test_has_class(p, "Hunny"), "given the Hunny classification");
    assert_eq!(player(&g, 0)["ready_ink"], 2, "1 ⬡ paid");
    assert_eq!(activations_of(&g, st).len(), 1, "once during your turn: only SPELL OF SWIFTNESS is left");
    let spell = activations_of(&g, st)[0];
    g.apply(spell);
    settle_choosing(&mut g, p);
    assert!(g.test_evasive(p), "a Hunny character of yours gains Evasive");
}

/// Detective's Badge: "Chosen character gains Resist +1 and the Detective classification until
/// the start of your next turn." The classification lasts through the opponent's turn and ends at
/// the start of its controller's next turn; a new card in the same slot doesn't inherit it.
#[test]
fn detectives_badge_classification_lasts_until_the_start_of_your_next_turn() {
    let db = db();
    let badge = card(&db, "Detective's Badge");
    let poet = card(&db, "Big Nose - Lovesick Poet");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let badge_on = |g: &mut Game| {
        g.test_ink(0, 3);
        let b = g.test_spawn(0, badge, false, false).unwrap();
        let p = g.test_spawn(0, poet, false, false).unwrap();
        g.apply(activations_of(g, b)[0]);
        settle_choosing(g, p);
        assert!(g.test_has_class(p, "Detective"), "a Detective now");
        p
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let p = badge_on(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(g.test_has_class(p, "Detective"), "through the opponent's turn");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.summary()["active"], 0);
    assert!(!g.test_has_class(p, "Detective"), "ended at the start of your next turn");
    // The card leaves play; a new card takes its slot.
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let p = badge_on(&mut g);
    g.test_damage(p, 3);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_in_play(p), "banished by the game state check");
    let q = g.test_spawn(0, poet, false, false).unwrap();
    assert_eq!(q, p, "the same slot");
    assert!(!g.test_has_class(q, "Detective"), "a new card doesn't inherit the classification");
}

// ---- Timed grants and restrictions, and the moves a free move offers (round 5,
// timed-grants-and-legality; RULES-CHECK B18, B23). ----

/// End the turn and let the next one start (both players' "start of turn" steps resolve).
fn pass_turn(g: &mut Game) {
    g.apply(Move::EndTurn);
    settle(g);
}

/// Powhatan's Staff: "⟳, 1 ⬡ — The next character you play this turn enters play exerted and
/// gains Bodyguard until the start of your next turn." Rule 6.7.9 (the effect modifies how the
/// card enters play), 6.1.13.3 and 6.1.13.4; Python `next_entry_modifier` / `apply_entry`. Rust
/// used to treat it as an effect on the Staff itself, so the character entered ready.
#[test]
fn powhatans_staff_next_character_enters_exerted_with_bodyguard() {
    let db = db();
    let staff = card(&db, "Powhatan's Staff");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let nakoma = card(&db, "Nakoma - Waiting Out the Storm");
    let penumbra = card(&db, "Penumbra - Moon Alien");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[thomas, nakoma, nakoma], &[]], 0);
    g.test_ink(0, 9);
    let s = g.test_spawn(0, staff, false, false).unwrap();
    let other = g.test_spawn(0, penumbra, true, false).unwrap();
    let attacker = g.test_spawn(1, hades, false, false).unwrap();
    g.apply(activations_of(&g, s)[0]);
    settle(&mut g);
    play(&mut g, thomas);
    settle(&mut g);
    let t = slot_of(&g, thomas);
    assert!(g.test_exerted(t), "the next character enters exerted");
    play(&mut g, nakoma);
    settle(&mut g);
    assert!(!g.test_exerted(slot_of(&g, nakoma)), "only the next one");
    pass_turn(&mut g);
    // The opponent's turn: Thomas still has Bodyguard, so he is the only character Hades may
    // challenge (8.3.3); Penumbra is exerted too.
    assert_eq!(challenges(&g), vec![(attacker, t)], "Bodyguard until the start of p0's next turn");
    assert!(g.test_in_play(other));
    // A row nobody used ends with its turn.
    pass_turn(&mut g);
    g.test_ink(0, 9);
    g.apply(activations_of(&g, s)[0]);
    settle(&mut g);
    pass_turn(&mut g);
    pass_turn(&mut g);
    play(&mut g, nakoma);
    settle(&mut g);
    let n: Vec<u8> = (0..MAX_SLOTS as u8).filter(|x| g.test_card_at(*x) == Some(nakoma)).collect();
    assert!(n.iter().all(|x| !g.test_exerted(*x)), "last turn's row has ended");
}

/// One Last Hope: "Chosen character gains Resist +2 until the start of your next turn. If a Hero
/// character is chosen, they may also challenge ready characters this turn." Card text over
/// rule 4.6.4.2 (rule 1.2.1); RULES-CHECK B23; Python `linked_apply_if`. Rust's
/// `linked_apply_if` did nothing (Lilo - Snow Artist, c01998).
#[test]
fn one_last_hope_lets_a_chosen_hero_challenge_ready_characters() {
    let db = db();
    let hope = card(&db, "One Last Hope");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let nakoma = card(&db, "Nakoma - Waiting Out the Storm");
    let penumbra = card(&db, "Penumbra - Moon Alien");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (pick_hero, offered) in [(true, true), (false, false)] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hope], &[]], 0);
        g.test_ink(0, 9);
        let t = g.test_spawn(0, thomas, false, false).unwrap();
        let n = g.test_spawn(0, nakoma, false, false).unwrap();
        let foe = g.test_spawn(1, penumbra, false, false).unwrap();
        assert!(challenges(&g).is_empty(), "nothing exerted to challenge");
        play(&mut g, hope);
        drive(&mut g, &[Move::Choose(if pick_hero { t } else { n } as u16)]);
        assert_eq!(challenges(&g).contains(&(t, foe)), offered, "the chosen Hero may challenge a ready character");
        assert!(!challenges(&g).contains(&(n, foe)), "only the chosen Hero");
    }
}

/// Magical Hunny Staff: "Once during your turn, you may pay 1 ⬡ to give chosen character of
/// yours the Hunny classification until the start of your next turn. ⟳, 2 ⬡ — Chosen Hunny
/// character of yours gains Evasive until the start of your next turn." Python's timed rows carry
/// `classifications` (classification_rules.py); Rust ignored them, so no character became Hunny
/// and the Evasive had no target (c01004, c02324 and seven more).
#[test]
fn magical_hunny_staff_gives_the_hunny_classification_until_your_next_turn() {
    let db = db();
    let staff = card(&db, "Magical Hunny Staff");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let s = g.test_spawn(0, staff, false, false).unwrap();
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    let gift = activations_of(&g, s)[0];
    g.apply(gift);
    drive(&mut g, &[Move::Choose(t as u16)]);
    let spell = activations_of(&g, s);
    assert_eq!(spell.len(), 1, "the Evasive ability has a Hunny character to choose");
    g.apply(spell[0]);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(g.test_evasive(t), "Thomas is Hunny, so he gains Evasive");
    pass_turn(&mut g);
    assert!(g.test_evasive(t), "until the start of p0's next turn");
    pass_turn(&mut g);
    assert!(!g.test_evasive(t), "gone at the start of p0's next turn");
}

/// Chief Bogo - Calling the Shots, DEPUTIZE: "Your other characters gain the Detective
/// classification." With Judy Hopps - Lead Detective ("During your turn, your Detective characters
/// gain Alert"), Thomas is a Detective and may challenge an Evasive character (rule 8.2.1).
/// Python `classifications` reads continuous classification statics (6.4.2.3); Rust read printed
/// classifications only.
#[test]
fn deputize_gives_other_characters_the_detective_classification() {
    let db = db();
    let bogo = card(&db, "Chief Bogo - Calling the Shots");
    let judy = card(&db, "Judy Hopps - Lead Detective");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let dante = card(&db, "Dante - Loyal Alebrije");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    g.test_spawn(0, judy, true, false).unwrap();
    let foe = g.test_spawn(1, dante, true, false).unwrap();
    assert!(!challenges(&g).contains(&(t, foe)), "Thomas isn't a Detective yet");
    g.test_spawn(0, bogo, true, false).unwrap();
    assert!(challenges(&g).contains(&(t, foe)), "a Detective with Alert challenges an Evasive character");
}

/// Winterspell: "Chosen location of yours can't be challenged until the start of your next turn."
/// Rule 4.6.8 keeps the normal challenge rules for locations; Python `legal_actions` checks
/// `restricted(s,t,'be_challenged')` for locations too. Rust checked it for characters only
/// (c02320, c04621, c06199, c07475, c08582).
#[test]
fn winterspell_location_cannot_be_challenged() {
    let db = db();
    let spell = card(&db, "Winterspell");
    let castle = card(&db, "Castle Wyvern - Above the Clouds");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[spell], &[]], 0);
    g.test_ink(0, 9);
    let c = g.test_spawn(0, castle, false, false).unwrap();
    let h = g.test_spawn(1, hades, false, false).unwrap();
    play(&mut g, spell);
    drive(&mut g, &[Move::Choose(c as u16)]);
    pass_turn(&mut g);
    assert!(!challenges(&g).contains(&(h, c)), "the location can't be challenged");
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert!(challenges(&g).contains(&(h, c)), "the restriction ended at the start of p0's turn");
}

/// Elisa Maza - Transformed Gargoyle: "Your characters' ¤ can't be reduced below their printed
/// value." Python `rule_stat` (`printed_floor`), applied after every modifier. Goofy - Galumphing
/// Gumshoe's "each opposing character gets -1 ¤" leaves them at their printed ¤ (c08454, c07585).
#[test]
fn elisa_maza_keeps_printed_strength_under_goofy() {
    let db = db();
    let elisa = card(&db, "Elisa Maza - Transformed Gargoyle");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let goofy = card(&db, "Goofy - Galumphing Gumshoe");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[goofy]], 1);
    g.test_ink(1, 9);
    let e = g.test_spawn(0, elisa, false, false).unwrap();
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    play(&mut g, goofy);
    settle(&mut g);
    assert_eq!(g.test_strength(e), 4, "Elisa keeps her printed 4");
    assert_eq!(g.test_strength(t), 2, "so does every character of hers");
}

/// Rule 8.1.2: Ward doesn't stack; "the resolving effect that generates the keyword with the longer
/// duration applies, and the other one ceases to exist." Eeyore - Hunny Scholar gives himself Ward
/// until the start of the next turn while Aurora - Dreaming Guardian already gives him Ward; the
/// timed Ward ceases to exist, so when Aurora is banished he has no Ward (Python
/// `settle_keywords`; c00951, where John Silver - Alien Pirate then chose him).
#[test]
fn rule_8_1_2_a_shorter_ward_ceases_to_exist() {
    let db = db();
    let aurora = card(&db, "Aurora - Dreaming Guardian");
    let eeyore = card(&db, "Eeyore - Hunny Scholar");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let a = g.test_spawn(0, aurora, true, false).unwrap();
    let e = g.test_spawn(0, eeyore, false, false).unwrap();
    let h = g.test_spawn(1, hades, false, false).unwrap();
    assert!(g.test_ward(e), "Aurora's Ward");
    g.apply(Move::Quest(e));
    drive(&mut g, &[Move::Choose(e as u16)]);
    pass_turn(&mut g);
    g.apply(Move::Challenge { attacker: h, defender: a });
    settle(&mut g);
    assert!(!g.test_in_play(a), "Aurora is banished");
    assert!(!g.test_ward(e), "Eeyore's own Ward had ceased to exist");
}

/// Timed effects kept as auras ("during their next turn": This Growing Pressure's "can't challenge
/// and must quest", John Silver - Alien Pirate's Reckless). The table never reused an expired row,
/// so after 16 such effects in a game every later one was dropped.
#[test]
fn timed_auras_keep_working_after_sixteen() {
    let db = db();
    let pressure = card(&db, "This Growing Pressure");
    let penumbra = card(&db, "Penumbra - Moon Alien");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let hand = vec![pressure; 17];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    g.test_spawn(0, penumbra, true, false).unwrap();
    let h = g.test_spawn(1, hades, false, false).unwrap();
    g.test_ink(0, 60);
    for _ in 0..16 {
        play(&mut g, pressure);
        settle(&mut g);
    }
    pass_turn(&mut g);
    assert!(challenges(&g).iter().all(|(a, _)| *a != h), "Hades can't challenge");
    pass_turn(&mut g);
    g.test_ink(0, 9);
    play(&mut g, pressure);
    settle(&mut g);
    // Penumbra readied at the start of this turn: give Hades an exerted target again.
    let target = g.test_spawn(0, penumbra, true, false).unwrap();
    pass_turn(&mut g);
    assert!(g.test_exerted(target));
    assert!(challenges(&g).iter().all(|(a, _)| *a != h), "the seventeenth still applies");
}

// ---- Round 5 review of timed-grants-and-legality: rule 8.1.2 with "during" statics (RULES-CHECK
// B34), the end of each timed effect, Duo Shift, fingerprint coverage. ----

/// Rule 8.1.2 with 6.1.13.1 and 6.1.13.3 (RULES-CHECK B34). Robin Hood - Unrivaled Archer's "During
/// your turn, this character gains Evasive" has a duration: it applies only during p0's turn. Stand
/// Out's "gains Evasive until the start of your next turn" runs through the opponent's turn, so it
/// is "the keyword with the longer duration" and applies. Both engines used to delete it as soon
/// as GOOD SHOT applied, and Hades - King of Olympus (no Evasive) could challenge Robin on p1's turn.
#[test]
fn rule_8_1_2_a_during_your_turn_static_does_not_end_a_longer_grant() {
    let db = db();
    let robin = card(&db, "Robin Hood - Unrivaled Archer");
    let stand = card(&db, "Stand Out");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[stand], &[]], 0);
    g.test_ink(0, 9);
    let r = g.test_spawn(0, robin, true, false).unwrap();
    let h = g.test_spawn(1, hades, false, false).unwrap();
    assert!(g.test_evasive(r), "GOOD SHOT on p0's turn");
    play(&mut g, stand);
    drive(&mut g, &[Move::Choose(r as u16)]);
    assert!(g.test_evasive(r));
    pass_turn(&mut g);
    assert!(g.test_evasive(r), "Stand Out's Evasive lasts through the opponent's turn");
    assert!(!challenges(&g).contains(&(h, r)), "Hades has no Evasive, so he can't challenge Robin");
    pass_turn(&mut g);
    assert!(g.test_evasive(r), "p0's turn again: GOOD SHOT");
    g.apply(Move::Quest(r));
    settle(&mut g);
    pass_turn(&mut g);
    assert!(!g.test_evasive(r), "Stand Out ended at the start of p0's turn, and GOOD SHOT applies only on p0's");
    assert!(challenges(&g).contains(&(h, r)));
}

/// RULES-CHECK B34, open: a "while" static against a timed grant (rule 6.1.13.5 gives "while" no
/// end to compare with 8.1.2's "longer duration"). Both engines treat the static like one without a
/// duration, so the timed grant ceases to exist; this pins that behaviour until the question is
/// settled. Tinker Bell - Snowflake Collector: "While you have 4 or more cards in your hand, this
/// character gains Evasive"; Stand Out gives her Evasive until the start of p0's next turn while
/// p0 holds 4 cards; with the hand gone she has no Evasive.
#[test]
fn rule_8_1_2_open_a_while_static_still_ends_a_timed_grant() {
    let db = db();
    let tink = card(&db, "Tinker Bell - Snowflake Collector");
    let stand = card(&db, "Stand Out");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[stand, filler, filler, filler, filler], &[]], 0);
    g.test_ink(0, 9);
    let t = g.test_spawn(0, tink, false, false).unwrap();
    play(&mut g, stand);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(g.test_evasive(t));
    g.test_empty_hand(0);
    assert!(!g.test_evasive(t), "the timed Evasive had ceased to exist (B34, open)");
}

/// Powhatan's Staff's Bodyguard lasts "until the start of your next turn" (rules 6.1.13.3, 3.2.1.3):
/// once p0's next turn has started it is gone, so on p1's following turn Hades may challenge either
/// exerted character (8.3.3 no longer limits him).
#[test]
fn powhatans_staff_bodyguard_ends_at_the_start_of_your_next_turn() {
    let db = db();
    let staff = card(&db, "Powhatan's Staff");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let penumbra = card(&db, "Penumbra - Moon Alien");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[thomas], &[]], 0);
    g.test_ink(0, 9);
    let s = g.test_spawn(0, staff, false, false).unwrap();
    let other = g.test_spawn(0, penumbra, true, false).unwrap();
    let attacker = g.test_spawn(1, hades, false, false).unwrap();
    g.apply(activations_of(&g, s)[0]);
    settle(&mut g);
    play(&mut g, thomas);
    settle(&mut g);
    let t = slot_of(&g, thomas);
    pass_turn(&mut g);
    assert_eq!(challenges(&g), vec![(attacker, t)], "Bodyguard on p1's turn");
    pass_turn(&mut g);
    g.apply(Move::Quest(t));
    settle(&mut g);
    g.apply(Move::Quest(other));
    settle(&mut g);
    pass_turn(&mut g);
    let mut c = challenges(&g);
    c.sort_unstable();
    let mut want = vec![(attacker, t), (attacker, other)];
    want.sort_unstable();
    assert_eq!(c, want, "Bodyguard ended at the start of p0's turn");
}

/// Magical Hunny Staff's Hunny classification lasts "until the start of your next turn" (rule
/// 6.1.13.3): on p0's next turn Thomas is no longer Hunny, so SPELL OF SWIFTNESS ("Chosen Hunny
/// character of yours gains Evasive …") finds no target and he doesn't gain Evasive.
#[test]
fn magical_hunny_staff_classification_ends_at_the_start_of_your_next_turn() {
    let db = db();
    let staff = card(&db, "Magical Hunny Staff");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let s = g.test_spawn(0, staff, false, false).unwrap();
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    let first = activations_of(&g, s);
    assert_eq!(first.len(), 2, "GIFT OF THE HIVE and SPELL OF SWIFTNESS");
    let (gift, spell) = (first[0], first[1]);
    g.apply(gift);
    drive(&mut g, &[Move::Choose(t as u16)]);
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert!(!g.test_evasive(t));
    assert!(activations_of(&g, s).contains(&spell));
    g.apply(spell);
    settle(&mut g);
    assert!(!g.test_evasive(t), "Thomas stopped being Hunny at the start of p0's turn");
    // The same turn as the gift, the spell does reach him (the existing Hunny test).
}

/// One Last Hope's "they may also challenge ready characters this turn" ends with the turn (rule
/// 6.1.13.4): on p0's next turn the Hero may no longer challenge a ready character.
#[test]
fn one_last_hope_permission_ends_with_the_turn() {
    let db = db();
    let hope = card(&db, "One Last Hope");
    let thomas = card(&db, "Thomas O'Malley - Savvy Vagabond");
    let penumbra = card(&db, "Penumbra - Moon Alien");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hope], &[]], 0);
    g.test_ink(0, 9);
    let t = g.test_spawn(0, thomas, false, false).unwrap();
    let foe = g.test_spawn(1, penumbra, false, false).unwrap();
    play(&mut g, hope);
    drive(&mut g, &[Move::Choose(t as u16)]);
    assert!(challenges(&g).contains(&(t, foe)));
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert!(!g.test_exerted(foe));
    assert!(!challenges(&g).contains(&(t, foe)), "the permission ended with p0's earlier turn");
}

/// Elisa Maza - Transformed Gargoyle's floor applies after Challenger: rule 6.6.4, the value "can't
/// be less than the specified value after modifiers to determine that characteristic's value have
/// been applied". Li Shang - Solemn Son (2 ¤, Challenger +2) under Goofy - Galumphing Gumshoe's
/// -1 ¤ challenges with 2 - 1 + 2 = 3, not max(2, 2 - 1) + 2 = 4.
#[test]
fn elisa_maza_floor_applies_after_challenger() {
    let db = db();
    let elisa = card(&db, "Elisa Maza - Transformed Gargoyle");
    let li = card(&db, "Li Shang - Solemn Son");
    let goofy = card(&db, "Goofy - Galumphing Gumshoe");
    let hades = card(&db, "Hades - King of Olympus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[goofy]], 1);
    g.test_ink(1, 9);
    g.test_spawn(0, elisa, false, false).unwrap();
    let l = g.test_spawn(0, li, false, false).unwrap();
    let h = g.test_spawn(1, hades, true, false).unwrap();
    play(&mut g, goofy);
    settle(&mut g);
    assert_eq!(g.test_strength(l), 2, "floored at his printed 2");
    pass_turn(&mut g);
    g.apply(Move::Challenge { attacker: l, defender: h });
    settle(&mut g);
    assert_eq!(g.test_damage_of(h), 3, "2 - 1 + Challenger 2 = 3, at least the printed 2");
}

/// A Duo Shift character keeps the effects on both cards it is put on top of and their damage
/// (rules 8.10.5, 8.10.6; shift_rules.py `perform_variant_shift`, `uid_aliases`). Stand Out on
/// Minnie, damage on both: Mickey Mouse & Minnie Mouse - Adventuring Duo has Evasive, +3 ¤ and
/// 3 damage. `absorb_stack` used to empty the second base with its effects (`absorb_effects`; the
/// damage was already summed by `duo_onto`).
#[test]
fn duo_shift_keeps_both_bases_effects_and_damage() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - Detective");
    let minnie = card(&db, "Minnie Mouse - Ghost Hunter");
    let stand = card(&db, "Stand Out");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[stand, duo], &[]], 0);
    g.test_ink(0, 12);
    let mk = g.test_spawn(0, mickey, false, false).unwrap();
    let mn = g.test_spawn(0, minnie, false, false).unwrap();
    g.test_damage(mk, 1);
    g.test_damage(mn, 2);
    settle(&mut g);
    play(&mut g, stand);
    drive(&mut g, &[Move::Choose(mn as u16)]);
    assert!(g.test_evasive(mn));
    let duo_play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Duo { .. } } if g.hand_card(0, *hand) == duo))
        .expect("the Duo can be played onto both");
    g.apply(duo_play);
    settle(&mut g);
    let d = slot_of(&g, duo);
    assert_eq!(g.test_damage_of(d), 3, "both bases' damage (8.10.6)");
    assert!(g.test_evasive(d), "Stand Out's Evasive on Minnie (8.10.5)");
    assert_eq!(g.test_strength(d), 8, "5 + Stand Out's 3");
    assert_eq!((0..MAX_SLOTS as u8).filter(|x| g.test_in_play(*x)).count(), 1, "one character");
}

/// The fingerprint (what `bin/lockstep.rs` merges positions by) tells apart positions that differ
/// only in a pending Powhatan's Staff row, in this turn's uses of a limited ability, or in this
/// turn's history.
#[test]
fn fingerprint_tells_apart_staff_rows_limit_uses_and_history() {
    let db = db();
    let staff = card(&db, "Powhatan's Staff");
    let forest = card(&db, "The Bitterwood - Underground Forest");
    let big = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 9);
    let s = g.test_spawn(0, staff, false, false).unwrap();
    let loc = g.test_spawn(0, forest, false, false).unwrap();
    let c = g.test_spawn(0, big, false, false).unwrap();
    g.apply(activations_of(&g, s)[0]);
    settle(&mut g);
    g.apply(Move::Relocate { character: c, location: loc });
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "The Bitterwood drew: its once is used");
    assert_eq!(g.fingerprint(), g.clone().fingerprint());
    let mut no_row = g.clone();
    no_row.test_clear_entry_rows();
    assert_ne!(g.fingerprint(), no_row.fingerprint(), "a pending Staff row");
    let mut no_use = g.clone();
    no_use.test_clear_limits();
    assert_ne!(g.fingerprint(), no_use.fingerprint(), "a once-per-turn use");
    let mut no_hist = g.clone();
    no_hist.test_clear_history();
    assert_ne!(g.fingerprint(), no_hist.fingerprint(), "this turn's history");
}

// ---- Round 5 (November 18): end of turn and start of turn. ----

/// Baymax - Amped Up's SUPERCHARGE: "If you would get an ink drop, you may put the top card of
/// your deck into your inkwell facedown and exerted instead." Mickey Mouse - Best in Town's HOT
/// DOG!: "At the end of your turn, if this character is exerted, each player gets 1 ink drop."
/// Baymax's player may replace the drop the opponent's end-of-turn ability gives them (rules
/// 6.5.1, 6.5.1.1, 6.5.4; ink_rules.py `start_ink_operation`/`resume_ink`). Rust had no
/// ink-drop replacement at all and gave the drop (corpus-r2/c05385). The player is asked once
/// for the whole ability (6.5.2, 6.5.5); the other player, with no such card, just gets theirs.
#[test]
fn baymax_may_ink_the_top_card_instead_of_getting_a_drop() {
    let db = db();
    let mickey = card(&db, "Mickey Mouse - Best in Town");
    let baymax = card(&db, "Baymax - Amped Up");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for replace in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_spawn(0, mickey, true, false).unwrap();
        g.test_spawn(1, baymax, false, false).unwrap();
        let (ink, cards) = (g.ink_total(1), g.deck_len(1));
        g.apply(Move::EndTurn);
        let mut asked = 0;
        for _ in 0..32 {
            if g.is_settled() {
                break;
            }
            let moves = g.legal().as_slice().to_vec();
            if g.to_move() == 1 && moves == [Move::Choose(0), Move::Decline] {
                asked += 1;
                g.apply(if replace { Move::Choose(0) } else { Move::Decline });
            } else {
                g.apply(moves[0]);
            }
        }
        assert!(g.is_settled() && g.active() == 1, "the opponent's turn began");
        assert_eq!(asked, 1, "Baymax's player chooses once");
        assert_eq!(g.ink_drops(0), 1, "Mickey's player has no replacement");
        if replace {
            assert_eq!((g.ink_drops(1), g.ink_total(1), g.deck_len(1)), (0, ink + 1, cards - 2), "inked the top card, then drew");
        } else {
            assert_eq!((g.ink_drops(1), g.ink_total(1), g.deck_len(1)), (1, ink, cards - 1), "got the drop, then drew");
        }
    }
}

/// Drives a game to the next free move. A replacement offer (`[Choose(0), Decline]`, Baymax's
/// SUPERCHARGE) gets `replace(player)`; a "may" (`[Choose(1), Decline]`) gets yes; any other
/// decision `prefer` when it is offered, else the first move. Returns who was offered the
/// replacement, in order.
fn drive_offers(g: &mut Game, replace: &dyn Fn(u8) -> bool, prefer: Option<u8>) -> Vec<u8> {
    let mut asked = Vec::new();
    for _ in 0..64 {
        if g.is_settled() {
            return asked;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves == [Move::Choose(0), Move::Decline] {
            let p = g.to_move();
            asked.push(p);
            g.apply(if replace(p) { Move::Choose(0) } else { Move::Decline });
        } else if moves == [Move::Choose(1), Move::Decline] {
            g.apply(Move::Choose(1));
        } else {
            let m = prefer.and_then(|s| moves.iter().copied().find(|m| *m == Move::Choose(s as u16))).unwrap_or(moves[0]);
            g.apply(m);
        }
    }
    panic!("did not settle");
}

fn cast_card(g: &mut Game, card: u16) {
    let m = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == card))
        .expect("the card can be played");
    g.apply(m);
}

/// Angela - Night Warrior: "ETERNAL NIGHT Your Gargoyle characters lose the Stone by Day ability."
/// Broadway - Sturdy and Strong: "STONE BY DAY If you have 3 or more cards in your hand, this
/// character can't ready." With Angela in play Broadway has no such ability, so he readies in his
/// player's Ready step (card text, rule 1.2.1; 3.2.1.1). Rust read every STONE BY DAY and left him
/// exerted; Python's `can_ready` asks `named_ability_lost`. An opponent's Angela changes nothing:
/// she takes the ability from her own player's Gargoyles ("Your").
#[test]
fn angela_lets_her_gargoyles_ready_at_the_ready_step() {
    let db = db();
    let angela = card(&db, "Angela - Night Warrior");
    let broadway = card(&db, "Broadway - Sturdy and Strong");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    for (angela_for, readies) in [(None, false), (Some(0u8), true), (Some(1u8), false)] {
        let hand = [filler; 5];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        g.test_main(0);
        if let Some(p) = angela_for {
            g.test_spawn(p, angela, false, false).unwrap();
        }
        let b = g.test_spawn(0, broadway, true, false).unwrap();
        g.apply(Move::EndTurn);
        settle(&mut g);
        g.apply(Move::EndTurn);
        settle(&mut g);
        assert_eq!(g.active(), 0);
        assert!(g.hand_len(0) >= 3, "STONE BY DAY's condition holds");
        assert_eq!(!g.test_exerted(b), readies, "Angela for player {angela_for:?}");
    }
}

/// STONE BY DAY ("this character can't ready") stops an effect that readies him too (rule 1.2.2:
/// an effect that prevents something supersedes effects that allow it; engine.py `_ready` asks
/// `can_ready`). It's Gonna Be Great!: "Ready chosen character. They can't quest for the rest of
/// this turn." Broadway stays exerted and the second sentence still applies; with Angela in play
/// he readies. Goofy - Marley's Clumsy Spirit: "you may ready chosen character. If you do, they
/// can't quest for the rest of this turn": he isn't readied, so no "can't quest" (6.1.5.1).
#[test]
fn stone_by_day_stops_an_effect_from_readying() {
    let db = db();
    let angela = card(&db, "Angela - Night Warrior");
    let broadway = card(&db, "Broadway - Sturdy and Strong");
    let song = card(&db, "It's Gonna Be Great!");
    let goofy = card(&db, "Goofy - Marley's Clumsy Spirit");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let quests = |g: &Game, slot: u8| g.legal().as_slice().contains(&Move::Quest(slot));
    for with_angela in [false, true] {
        let hand = [song, filler, filler, filler, filler];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        g.test_main(0);
        g.test_ink(0, 2);
        if with_angela {
            g.test_spawn(0, angela, false, false).unwrap();
        }
        let b = g.test_spawn(0, broadway, true, false).unwrap();
        cast_card(&mut g, song);
        drive_offers(&mut g, &|_| false, Some(b));
        assert!(g.hand_len(0) >= 3);
        assert_eq!(g.test_exerted(b), !with_angela, "It's Gonna Be Great!, Angela {with_angela}");
        g.test_ready(b);
        assert!(!quests(&g, b), "\"They can't quest for the rest of this turn\" either way");
    }
    let hand = [goofy, filler, filler, filler, filler];
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    g.test_main(0);
    g.test_ink(0, 5);
    let b = g.test_spawn(0, broadway, true, false).unwrap();
    cast_card(&mut g, goofy);
    drive_offers(&mut g, &|_| false, Some(b));
    assert!(g.test_exerted(b), "Goofy couldn't ready Broadway");
    g.test_ready(b);
    assert!(quests(&g, b), "\"If you do\": he wasn't readied, so he may quest");
}

/// I2I: "If 2 or more characters sang this song, ready them. They can't quest for the rest of this
/// turn." Gargoyle singers with STONE BY DAY whose player holds 3 or more cards after the draw stay
/// exerted (linked_rules.py `linked_singers_ready` readies through `_ready`); with Angela they
/// ready. Either way they can't quest.
#[test]
fn i2i_singers_with_stone_by_day_stay_exerted() {
    let db = db();
    let angela = card(&db, "Angela - Night Warrior");
    let song = card(&db, "I2I");
    let singers = [
        card(&db, "Broadway - Sturdy and Strong"),
        card(&db, "Lexington - Small in Stature"),
        card(&db, "Hudson - Determined Reader"),
    ];
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    for with_angela in [false, true] {
        let hand = [song, filler, filler];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        g.test_main(0);
        if with_angela {
            // Exerted, so she doesn't sing: her ETERNAL NIGHT applies all the same.
            g.test_spawn(0, angela, true, false).unwrap();
        }
        let slots: Vec<u8> = singers.iter().map(|c| g.test_spawn(0, *c, false, false).unwrap()).collect();
        g.apply(together(&g, song));
        // Broadway 5 + Lexington 3 + Hudson 2 = 10: the only group reaching 9.
        drive_offers(&mut g, &|_| false, None);
        assert!(g.hand_len(0) >= 3, "2 left after the song, then 2 drawn");
        for &s in &slots {
            assert_eq!(g.test_exerted(s), !with_angela, "Angela {with_angela}");
            g.test_ready(s);
            assert!(!g.legal().as_slice().contains(&Move::Quest(s)), "they can't quest this turn");
        }
    }
}

/// Baymax - Amped Up's SUPERCHARGE replaces one drop of a gain: Higitus Figitus ("Get 3 ink
/// drops") gives 2 drops and the top card into the inkwell, and its player is asked once (rules
/// 6.5.1, 6.5.1.1: "an ink drop" is one of them; 6.5.2, 6.5.5: the ability is one event).
#[test]
fn baymax_replaces_one_of_three_drops_once() {
    let db = db();
    let baymax = card(&db, "Baymax - Amped Up");
    let song = card(&db, "Higitus Figitus");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for replace in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
        g.test_main(0);
        g.test_ink(0, 6);
        g.test_spawn(0, baymax, false, false).unwrap();
        let (ink, cards) = (g.ink_total(0), g.deck_len(0));
        cast_card(&mut g, song);
        let asked = drive_offers(&mut g, &|_| replace, None);
        assert_eq!(asked, vec![0], "asked once for the whole ability");
        if replace {
            assert_eq!((g.ink_drops(0), g.ink_total(0), g.deck_len(0)), (2, ink + 1, cards - 1));
        } else {
            assert_eq!((g.ink_drops(0), g.ink_total(0), g.deck_len(0)), (3, ink, cards));
        }
    }
}

/// Blinding Chem Ball: "you may get 1 ink drop. If you do, chosen character gets -2 ¤ this turn."
/// A replaced drop is never gotten (6.5.4: "When an event is replaced, it never happens"), so the
/// -2 ¤ doesn't happen (6.1.5.1); declining the replacement gets the drop and the -2 ¤.
#[test]
fn baymax_replaced_drop_fails_if_you_do() {
    let db = db();
    let baymax = card(&db, "Baymax - Amped Up");
    let ball = card(&db, "Blinding Chem Ball");
    let cetus = card(&db, "Cetus - Mighty Serpent");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for replace in [true, false] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_main(0);
        g.test_ink(0, 2);
        g.test_spawn(0, baymax, false, false).unwrap();
        let item = g.test_spawn(0, ball, false, false).unwrap();
        let c = g.test_spawn(1, cetus, false, false).unwrap();
        let act = g
            .legal()
            .as_slice()
            .iter()
            .copied()
            .find(|m| matches!(m, Move::Activate { slot, .. } if *slot == item))
            .expect("DESTABILIZE is offered");
        g.apply(act);
        let asked = drive_offers(&mut g, &|_| replace, Some(c));
        assert_eq!(asked, vec![0]);
        assert_eq!(g.ink_drops(0), if replace { 0 } else { 1 });
        assert_eq!(g.test_strength(c), if replace { 6 } else { 4 }, "-2 ¤ only after a drop gotten");
    }
}

/// Another Tale to Spin: "You and another chosen player each get 1 ink drop." With a Baymax on
/// each side, the active player decides on the replacement first, then the other player (6.7.6:
/// "the active player performs their part of the effect first, then all other players do so in
/// turn order").
#[test]
fn baymax_both_players_active_first() {
    let db = db();
    let baymax = card(&db, "Baymax - Amped Up");
    let song = card(&db, "Another Tale to Spin");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song], &[]], 0);
    g.test_main(0);
    g.test_ink(0, 2);
    g.test_spawn(0, baymax, false, false).unwrap();
    g.test_spawn(1, baymax, false, false).unwrap();
    let (i0, i1) = (g.ink_total(0), g.ink_total(1));
    cast_card(&mut g, song);
    let asked = drive_offers(&mut g, &|p| p == 0, None);
    assert_eq!(asked, vec![0, 1], "the active player's part first");
    assert_eq!((g.ink_drops(0), g.ink_drops(1)), (0, 1));
    assert_eq!((g.ink_total(0), g.ink_total(1)), (i0 + 1, i1));
}

/// Rules 3.4.1.1 then 3.4.1.2: "First, triggered abilities that would occur 'At the end of your
/// turn' ... resolve from the bag." "Second, effects that would end at the end of the active
/// player's turn end." A "this turn" effect (here Evasive from the referee) still applies while
/// Isabela Madrigal - Perfectly in Control's end-of-turn ability asks its "may"; Rust ended it
/// before the end-of-turn triggers. engine.py `_advance_phases`: 'triggers', then 'expiry'.
#[test]
fn this_turn_effects_end_after_the_end_of_turn_triggers() {
    let db = db();
    let isabela = card(&db, "Isabela Madrigal - Perfectly in Control");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    let s = g.test_spawn(0, isabela, false, false).unwrap();
    g.test_damage(s, 1);
    // This turn is player turn 1 of the game (`clock`).
    g.add_referee_effect(Some(s), 0, KW_EVASIVE, 0, 0, 0, true, 0, 1, UNTIL_END, None);
    assert!(g.test_evasive(s));
    g.apply(Move::EndTurn);
    assert_eq!(g.legal().as_slice(), [Move::Choose(1), Move::Decline], "her \"may\" at the end of the turn");
    assert!(g.test_evasive(s), "the effect hasn't ended yet (3.4.1.1 before 3.4.1.2)");
    g.apply(Move::Decline);
    settle(&mut g);
    assert_eq!(g.active(), 1);
    assert!(!g.test_evasive(s), "it ended with the turn");
}

/// After "this turn" effects end (3.4.1.2) the game state check runs before the turn passes
/// (3.4.2, 1.8.1; engine.py `_check` after the expiry): Kuzco - Wanted Llama, 2 damage, kept alive
/// by +2 ⛉ this turn, is banished at the end of his player's turn, and his "When this character is
/// banished, you may draw a card" asks while that turn is still ending. Rust ran no check there:
/// he stayed in play into the next turn.
#[test]
fn game_state_check_after_this_turn_effects_end() {
    let db = db();
    let kuzco = card(&db, "Kuzco - Wanted Llama");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    let s = g.test_spawn(0, kuzco, false, false).unwrap();
    g.add_referee_effect(Some(s), 0, 0, 0, 2, 0, true, 0, 1, UNTIL_END, None);
    g.test_damage(s, 2);
    let board = names(&player(&g, 0)["board"]);
    assert!(board[0].contains("|dmg2|") && board[0].contains("w4l"), "{board:?}");
    g.apply(Move::EndTurn);
    assert_eq!(g.legal().as_slice(), [Move::Choose(1), Move::Decline], "Kuzco's \"may\"");
    assert_eq!(g.active(), 0, "banished while his player's turn ends");
    assert!(!g.test_in_play(s));
    g.apply(Move::Decline);
    settle(&mut g);
    assert_eq!(g.active(), 1);
}

/// Rules 3.2.1.1 then 3.2.1.3: the active player readies, then effects that end at "the start of
/// your next turn" end (engine.py `finish_ready_step` expires 'start' rows after `ready_batch`).
/// A "can't ready until the start of your next turn" restriction on one's own character still
/// holds in that Ready step; Rust ended it before readying. (No catalog card makes one; the
/// referee's rows can.)
#[test]
fn until_the_start_of_your_next_turn_ends_after_the_readying() {
    let db = db();
    let cetus = card(&db, "Cetus - Mighty Serpent");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    let s = g.test_spawn(0, cetus, true, false).unwrap();
    let other = g.test_spawn(0, cetus, true, false).unwrap();
    // Player turn 1 now; player 0's next turn is player turn 3.
    g.add_referee_effect(Some(s), RESTRICT_READY, 0, 0, 0, 0, true, 0, 3, UNTIL_START, None);
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.active(), 0);
    assert!(g.test_exerted(s), "still restricted while the cards ready");
    assert!(!g.test_exerted(other));
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(!g.test_exerted(s), "the restriction ended after that Ready step");
}

/// Maui - Whale: "THIS MISSION IS CURSED This character can't ready at the start of your turn. I GOT
/// YOUR BACK 2 ⬡ — Ready this character. He can't quest for the rest of this turn." The restriction
/// is for the start of the turn only: he stays exerted in his Ready step (3.2.1.1) and his own
/// ability readies him (Python `restricted` reads `ready_start` only in the 'ready' stage). So an
/// effect's readying asks only "this character can't ready" (STONE BY DAY), not every "can't ready".
#[test]
fn start_of_turn_restrictions_dont_stop_an_effect_from_readying() {
    let db = db();
    let maui = card(&db, "Maui - Whale");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_main(0);
    let m = g.test_spawn(0, maui, true, false).unwrap();
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.active(), 0);
    assert!(g.test_exerted(m), "THIS MISSION IS CURSED");
    g.test_ink(0, 2);
    let act = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|mv| matches!(mv, Move::Activate { slot, .. } if *slot == m))
        .expect("I GOT YOUR BACK is offered");
    g.apply(act);
    settle(&mut g);
    assert!(!g.test_exerted(m), "his ability readies him");
    assert!(!g.legal().as_slice().contains(&Move::Quest(m)), "and he can't quest this turn");
}

// ---- Singing: singing value and its bonuses (RULES-CHECK B11), Sing Together through a play
// instruction. ----

/// The ways player 0 may sing `song` from the hand (every play move but casting it).
fn sing_moves(g: &Game, song: u16) -> Vec<How> {
    g.legal()
        .as_slice()
        .iter()
        .filter_map(|m| match m {
            Move::Play { hand, how } if g.hand_card(0, *hand) == song && !matches!(how, How::Cast { .. }) => Some(*how),
            _ => None,
        })
        .collect()
}

/// The summary line of player `p`'s permanent named `name` ("…|s3w2l2").
fn board_line(g: &Game, p: usize, name: &str) -> String {
    names(&player(g, p)["board"]).into_iter().find(|b| b.starts_with(name)).unwrap_or_else(|| panic!("{name} not in play"))
}

/// Atlantica - Concert Hall: "Characters count as having +2 cost to sing songs while here." The +2
/// adds to the character's cost or to its Singer number (8.11.3, and its example: Ursula - Vanessa,
/// cost 2 with Singer 4, counts as cost 6 at Atlantica). Python static_rules.py
/// `rule_singing_value`. Rust ignored the rule, so a character there was offered fewer songs
/// (lockstep "python only: sing": corpus-r1/c02148, corpus-r2/c08036 and seven more games).
#[test]
fn b11_atlantica_adds_two_to_the_singing_value() {
    let db = db();
    let atlantica = card(&db, "Atlantica - Concert Hall");
    let ursula = card(&db, "Ursula - Vanessa");
    let naveen = card(&db, "Prince Naveen - Penniless Royal");
    let (song5, song6, song7) = (card(&db, "Let It Go"), card(&db, "Trust In Me"), card(&db, "People Gonna Come Here"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song5, song6, song7], &[]], 0);
    g.test_ink(0, 4);
    let loc = g.test_spawn(0, atlantica, false, false).unwrap();
    let u = g.test_spawn(0, ursula, false, false).unwrap();
    let n = g.test_spawn(0, naveen, false, false).unwrap();
    let alone = |s: u8| How::Sing { a: s, b: 255, c: 255 };
    assert!(sing_moves(&g, song5).is_empty(), "Singer 4 and cost 3 don't reach a cost-5 song");
    for s in [u, n] {
        g.apply(Move::Relocate { character: s, location: loc });
        settle(&mut g);
        assert_eq!(g.test_at(s), loc);
    }
    assert_eq!(sing_moves(&g, song5), vec![alone(u), alone(n)], "Prince Naveen counts as cost 3 + 2");
    assert_eq!(sing_moves(&g, song6), vec![alone(u)], "Ursula counts as Singer 4 + 2 = 6 (the 8.11.3 example)");
    assert!(sing_moves(&g, song7).is_empty(), "nobody reaches 7");
}

/// Ancestral Guitar: "⟳, 1 ⬡ — Chosen character gains Singer and counts as having +2 cost to sing
/// songs this turn." The character then has the Singer keyword, so it is "a character with Singer"
/// for P.J. Pete - Devoted Fan (+1 ◊) and Speaker Stack (+1 ¤, +1 ⛉), and it counts as its cost + 2
/// to sing (8.11.3; Python `add_timed` keeps `Singer: 0` and the row's `singing_bonus`). Rust
/// dropped both (lockstep corpus-r1/c07359: P.J. Pete's lore; corpus-r2/c04235: a song only Python
/// offered). It ends with the turn.
#[test]
fn b11_ancestral_guitar_gives_singer_and_two_more_to_sing() {
    let db = db();
    let guitar = card(&db, "Ancestral Guitar");
    let goofy = card(&db, "Goofy - Knows the Band");
    let pete = card(&db, "P.J. Pete - Devoted Fan");
    let stack = card(&db, "Speaker Stack");
    let (song6, song7) = (card(&db, "Trust In Me"), card(&db, "People Gonna Come Here"));
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song6, song7], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let gf = g.test_spawn(0, goofy, false, false).unwrap();
    g.test_spawn(0, pete, false, false).unwrap();
    g.test_spawn(0, stack, false, false).unwrap();
    assert!(board_line(&g, 0, "P.J. Pete").ends_with("l2"), "no character with Singer yet");
    assert!(board_line(&g, 0, "Goofy").ends_with("s3w2l2"));
    assert!(sing_moves(&g, song6).is_empty(), "cost 4 doesn't reach a cost-6 song");
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(gf as u16)]);
    assert!(board_line(&g, 0, "P.J. Pete").ends_with("l3"), "Goofy is a character with Singer");
    assert!(board_line(&g, 0, "Goofy").ends_with("s4w3l2"), "Speaker Stack: your characters with Singer get +1 ¤ and +1 ⛉");
    assert_eq!(sing_moves(&g, song6), vec![How::Sing { a: gf, b: 255, c: 255 }], "cost 4 + 2 = 6");
    assert!(sing_moves(&g, song7).is_empty(), "not 7");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert!(board_line(&g, 0, "P.J. Pete").ends_with("l2"), "this turn only");
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.active(), 0);
    assert!(sing_moves(&g, song6).is_empty(), "the +2 to sing songs lasted that turn only: cost 4 again");
}

/// Rule 8.1.2: Singer has no "+N", so it doesn't stack; when a character with Singer gets Singer
/// again, "the resolving effect that generates the keyword with the longer duration applies, and
/// the other one ceases to exist". Mickey Mouse - Amber Champion has Singer 8 from FRIENDLY CHORUS
/// ("While you have 2 or more other Amber characters in play, this character gains Singer 8"), an
/// indefinite duration, when Ancestral Guitar gives him Singer "this turn": the Guitar's Singer
/// ceases to exist and doesn't come back when Mickey Mouse - True Friend leaves play and the static
/// ends. The Guitar's "+2 cost to sing songs" is a separate effect and stays (8.11.3): Singer 8 + 2,
/// then cost 4 + 2. Python durations.py `settle_keywords` (test_static_extensions
/// `test_shorter_singer_grant_ceases_but_independent_numeric_bonus_remains`). Rust kept the
/// Guitar's Singer, so P.J. Pete - Devoted Fan ("While you have a character with Singer in play,
/// this character gets +1 ◊") stayed at 3 lore and Speaker Stack ("Your characters with Singer get
/// +1 ¤ and +1 ⛉") kept Mickey at 3 ¤ and 6 ⛉.
#[test]
fn rule_8_1_2_a_shorter_singer_grant_ceases_and_does_not_come_back() {
    let db = db();
    let guitar = card(&db, "Ancestral Guitar");
    let champion = card(&db, "Mickey Mouse - Amber Champion");
    let friend = card(&db, "Mickey Mouse - True Friend");
    let pete = card(&db, "P.J. Pete - Devoted Fan");
    let stack = card(&db, "Speaker Stack");
    let (song6, song7) = (card(&db, "Trust In Me"), card(&db, "People Gonna Come Here"));
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[song6, song7, filler], &[]], 0);
    g.test_ink(0, 1);
    let gt = g.test_spawn(0, guitar, false, false).unwrap();
    let mk = g.test_spawn(0, champion, false, false).unwrap();
    let tf = g.test_spawn(0, friend, false, false).unwrap();
    g.test_spawn(0, pete, false, false).unwrap();
    g.test_spawn(0, stack, false, false).unwrap();
    assert!(board_line(&g, 0, "P.J. Pete").ends_with("l3"), "Mickey has Singer 8 from FRIENDLY CHORUS");
    assert!(board_line(&g, 0, "Mickey Mouse - Amber Champion").ends_with("s3w6l1"), "Speaker Stack");
    assert_eq!(sing_moves(&g, song7), vec![How::Sing { a: mk, b: 255, c: 255 }], "Singer 8 reaches 7");
    g.apply(activations_of(&g, gt)[0]);
    drive(&mut g, &[Move::Choose(mk as u16)]);
    assert!(board_line(&g, 0, "P.J. Pete").ends_with("l3"));
    assert_eq!(sing_moves(&g, song7), vec![How::Sing { a: mk, b: 255, c: 255 }], "Singer 8 + 2");
    // Mickey Mouse - True Friend leaves play (lethal damage, banished at the next check): one other
    // Amber character is left, so FRIENDLY CHORUS no longer applies.
    g.test_damage(tf, 9);
    let ink = (0..g.hand_len(0)).find(|&i| g.hand_card(0, i) == filler).unwrap();
    assert!(g.legal().as_slice().contains(&Move::Ink(ink)));
    g.apply(Move::Ink(ink));
    settle(&mut g);
    assert!(!g.test_in_play(tf));
    assert!(board_line(&g, 0, "P.J. Pete").ends_with("l2"), "the Guitar's Singer ceased to exist (8.1.2)");
    assert!(board_line(&g, 0, "Mickey Mouse - Amber Champion").ends_with("s2w5l1"), "no Singer, no Speaker Stack");
    assert_eq!(sing_moves(&g, song6), vec![How::Sing { a: mk, b: 255, c: 255 }], "cost 4 + 2 (8.11.3)");
    assert!(sing_moves(&g, song7).is_empty(), "no Singer 8 any more");
}

/// The play options Kristoff's Lute ("⟳, 2 ⬡ — Reveal the top card of your deck. You may play it as
/// if it were in your hand.") gives for `song` on top of the deck, each played out in a copy. Sing
/// Together is one option whose singers are chosen next, one at a time (`Pending::Singers`, D06),
/// while the song waits on top of the deck: every way of choosing them is played out, each up to
/// the song leaving the deck.
fn lute_outcomes(g: &Game, lute: u8) -> Vec<Game> {
    fn play_out(h: Game, deck: u8, out: &mut Vec<Game>) {
        if h.deck_len(0) < deck || h.is_settled() {
            let mut h = h;
            settle(&mut h);
            out.push(h);
            return;
        }
        for m in h.legal().as_slice() {
            let mut k = h.clone();
            k.apply(*m);
            play_out(k, deck, out);
        }
    }
    let mut g = g.clone();
    g.apply(activations_of(&g, lute)[0]);
    let deck = g.deck_len(0);
    let mut out = Vec::new();
    for m in g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Choose(_))) {
        let mut h = g.clone();
        h.apply(m);
        play_out(h, deck, &mut out);
    }
    out
}

/// Sing Together through a play instruction: any group of your ready characters whose total
/// reaches N may sing the song, extra singers included, and one character alone may (8.12.1 "one
/// or more", 8.12.2), and they sing it with Sing Together (4*Town - Hottest Band of the Year:
/// "Whenever this character sings a song with Sing Together, draw a card"). Python
/// play_rules.py `_instruction_songs` lists every such group. Rust listed only the smallest groups
/// (no four Baloos when three reach 5) and sang a lone singer's group without Sing Together.
#[test]
fn sing_together_through_an_instruction_offers_every_group() {
    let db = db();
    let lute = card(&db, "Kristoff's Lute");
    let song = card(&db, "I'm Never Not by Your Side");
    let baloo = card(&db, "Baloo - Laid-Back Bear");
    let town = card(&db, "4*Town - Hottest Band of the Year");
    let mut deck = vec![song];
    deck.extend(deck_of(card(&db, "Hen Wen's Visions")));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let l = g.test_spawn(0, lute, false, false).unwrap();
    let singers: Vec<u8> = (0..4).map(|_| g.test_spawn(0, baloo, false, false).unwrap()).collect();
    let exerted: Vec<usize> =
        lute_outcomes(&g, l).iter().map(|h| singers.iter().filter(|s| h.test_exerted(**s)).count()).collect();
    assert!(exerted.contains(&3), "three Baloos (2 + 2 + 2) sing Sing Together 5: {exerted:?}");
    assert!(exerted.contains(&4), "so may all four: {exerted:?}");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 2);
    let l = g.test_spawn(0, lute, false, false).unwrap();
    g.test_spawn(0, town, false, false).unwrap();
    let hands: Vec<u8> = lute_outcomes(&g, l).iter().map(|h| h.hand_len(0)).collect();
    assert!(hands.contains(&1), "4*Town (Singer 5) sings it with Sing Together and draws: {hands:?}");
    assert!(hands.contains(&0), "or sings it alone and doesn't: {hands:?}");
}

/// Rule 8.1.2 for the position loader's rows (RULES-CHECK B34): a timed keyword the referee lists
/// (`lasting_effects`, loaded as a `RefereeEffect`) is an applied grant like one this engine makes,
/// so it ceases to exist while a static gives the card the same keyword, and it doesn't come back
/// when the static stops applying (durations.py `settle_keywords` removes the keyword from its timed
/// rows). Tinker Bell - Snowflake Collector: "While you have 4 or more cards in your hand, this
/// character gains Evasive" (the B34 (a) case, kept in both engines), with a loaded "Evasive until
/// the start of your next turn". A row that lasts while another card stays in play (`while_slot`)
/// is not compared (B34 (c)), and a row is untouched while no static gives the keyword.
#[test]
fn rule_8_1_2_a_loaded_timed_grant_ceases_like_an_applied_one() {
    let db = db();
    let tink = card(&db, "Tinker Bell - Snowflake Collector");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let hand = vec![filler; 5];
    let loaded = |while_slot: Option<u8>, empty_first: bool| {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
        let t = g.test_spawn(0, tink, false, false).unwrap();
        let other = g.test_spawn(0, filler_character(&db), false, false).unwrap();
        g.add_referee_row(RefereeEffect {
            slot: Some(t),
            keywords: KW_EVASIVE,
            active: true,
            until_turn: 99,
            until_phase: UNTIL_START,
            while_slot: while_slot.map(|_| other),
            ..RefereeEffect::default()
        });
        if empty_first {
            g.test_empty_hand(0);
        }
        (g, t)
    };
    // The check after inking a card (4 left in hand) settles the keywords.
    let ink = |g: &mut Game| {
        let m = Move::Ink(0);
        assert!(g.legal().as_slice().contains(&m));
        g.apply(m);
        settle(g);
    };
    let (mut g, t) = loaded(None, false);
    ink(&mut g);
    assert!(g.test_evasive(t), "4 cards in hand: the static's Evasive");
    g.test_empty_hand(0);
    assert!(!g.test_evasive(t), "the loaded Evasive had ceased to exist");

    let (mut g, t) = loaded(Some(0), false);
    ink(&mut g);
    g.test_empty_hand(0);
    assert!(g.test_evasive(t), "a row lasting while its source is in play is kept (B34 (c))");

    let (g, t) = loaded(None, true);
    assert!(g.test_evasive(t), "with no static giving Evasive the loaded row applies");
}

/// A character with no text, for a second card in play.
fn filler_character(db: &CardDb) -> u16 {
    card(db, "Abigail & Amelia - Gossiping Geese")
}
