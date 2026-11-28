use lorcana_engine::*;

#[test]
fn core_pool_programs_are_embedded() {
    let db = db();
    let text = include_str!("../../../data/core_pool.txt");
    let mut playable = 0;
    let mut missing = 0;
    for name in text.lines().map(str::trim).filter(|l| !l.is_empty()) {
        match db.get(name) {
            Some(ix) => {
                let card = &db.cards[ix as usize];
                assert_ne!(card.lab_ix, u16::MAX, "{name} has no embedded program");
                assert!(card.implemented, "{name} is not marked executable");
                playable += 1;
            }
            None => missing += 1,
        }
    }
    assert_eq!(missing, 0);
    assert_eq!(playable, 1227);
    assert!(!lorcana_engine::narrowed_ops().is_empty());
}

#[test]
fn on_play_draw_comes_from_the_lab_program() {
    let db = db();
    let guitar = db.require("Ancestral Guitar");
    let deck = vec![guitar; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 10);
    let before = g.hand_len(0);
    g.apply(Move::Play {
        hand: 0,
        how: How::Cast { exerted: false },
    });
    assert_eq!(g.hand_len(0), before, "playing Ancestral Guitar draws a card");
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn on_play_ink_drop_is_spendable() {
    let db = db();
    let merlin = db.require("Merlin - Profoundly Curious");
    let deck = vec![merlin; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 10);
    assert_eq!(g.ink_drops(0), 0);
    g.apply(Move::Play {
        hand: 0,
        how: How::Cast { exerted: false },
    });
    assert_eq!(g.ink_drops(0), 1);
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn forced_entry_is_a_normal_play_and_still_enters_exerted() {
    let db = db();
    let flash = db.require("Flash - Records Specialist");
    assert!(db.cards[flash as usize].forced_exerted);
    assert!(!db.cards[flash as usize].enters_exerted);
    let deck = vec![flash; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 10);
    let legal = g.legal();
    assert!(legal.as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { exerted: false }, .. })));
    assert!(
        !legal.as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { exerted: true }, .. })),
        "referee does not offer an exerted play for a forced entry rule"
    );
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    let slot = (0..40u8).find(|s| g.test_in_play(*s)).unwrap();
    assert!(g.test_exerted(slot), "Flash still enters exerted");
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn keyword_continuous_does_not_overflow_the_stack() {
    let db = db();
    let aladdin = db.require("Aladdin - Barreling Through");
    let gaston = db.require("Gaston - Arrogant Hunter");
    let deck = vec![aladdin; 20];
    let mut g = Game::begin(db, &deck, &deck, 3, Opening::Keep);
    g.test_main(0);
    let hero = g.test_spawn(0, aladdin, false, false).unwrap();
    let reckless = g.test_spawn(0, gaston, false, false).unwrap();
    for _ in 0..20 {
        let _ = g.test_strength(hero);
        let _ = g.test_strength(reckless);
        let _ = g.legal();
    }
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn powhatan_cannot_challenge() {
    let db = db();
    let powhatan = db.require("Chief Powhatan - Protective Leader");
    let dewey = db.require("Dewey - Showy Nephew");
    let deck = vec![powhatan; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let attacker = g.test_spawn(0, powhatan, false, false).unwrap();
    g.test_ready(attacker);
    let defender = g.test_spawn(1, dewey, true, false).unwrap();
    assert!(
        !g.legal().as_slice().iter().any(|m| matches!(m, Move::Challenge { attacker: a, defender: d } if *a == attacker && *d == defender)),
        "STANDS HIS GROUND: Powhatan cannot challenge"
    );
}

#[test]
fn ready_ink_limits_what_can_be_played() {
    let db = db();
    let kida = db.require("Kida - Guardian of the Path");
    assert_eq!(db.cards[kida as usize].cost, 2);
    let filler = db.require("Baloo - Carefree Bear");
    let mut deck = vec![filler; 30];
    deck.push(kida);
    let seat = |hand: Vec<u16>, ink: u8, ready: u8| SeenPlayer {
        lore: 0,
        ink,
        ready_ink: ready,
        ink_drops: 0,
        inked_this_turn: 0,
        hand,
        hand_hidden: false,
        hand_size: 1,
        deck_size: 20,
        discard: Vec::new(),
        board: Vec::new(),
        public_top: None,
    };
    let (g, _) = Game::from_visible(
        db.clone(),
        0,
        0,
        0,
        5,
        [deck.clone(), deck],
        [seat(vec![kida], 3, 1), seat(vec![], 0, 0)],
        1,
    )
    .unwrap();
    assert_eq!(g.ink_total(0), 3);
    assert_eq!(g.ink_ready(0), 1, "two of the three ink cards are exerted");
    assert!(
        !g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { .. })),
        "Kida costs 2 and only 1 ink is ready"
    );
}

#[test]
fn continuous_strength_counts_cards_in_hand() {
    let db = db();
    let jafar = db.require("Jafar - Keeper of Secrets");
    let printed = db.cards[jafar as usize].strength as i16;
    let deck = vec![jafar; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let slot = g.test_spawn(0, jafar, false, false).unwrap();
    let hand = g.hand_len(0) as i16;
    assert!(hand > 0);
    assert_eq!(g.test_strength(slot), printed + hand);
}
