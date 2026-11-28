//! One position per card that carries a static restriction, an entry-exerted
//! rule, a cost modifier, or a banish replacement. Built from the lab programs.

use lorcana_engine::*;
use serde_json::Value;

fn fresh(card: u16) -> Game {
    let db = db();
    let deck = vec![card; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g
}

fn dummy_foe(db: &CardDb, avoid: u16) -> u16 {
    db.cards
        .iter()
        .enumerate()
        .find(|(i, card)| {
            *i as u16 != avoid
                && card.ctype == CType::Character
                && card.willpower > 0
                && card.kw.flags & KW_EVASIVE == 0
                && !db.card_rules(*i as u16).no_be_challenged
                && db.card_rules(*i as u16).conditional_restrict == 0
        })
        .map(|(i, _)| i as u16)
        .expect("a challengable character")
}

fn dummy_attacker(db: &CardDb, avoid: u16) -> u16 {
    db.cards
        .iter()
        .enumerate()
        .find(|(i, card)| {
            *i as u16 != avoid
                && card.ctype == CType::Character
                && card.strength > 0
                && card.kw.flags & KW_RECKLESS == 0
                && !db.card_rules(*i as u16).no_challenge
                && db.card_rules(*i as u16).conditional_restrict == 0
        })
        .map(|(i, _)| i as u16)
        .expect("a character that can challenge")
}

#[test]
fn every_static_restriction_is_honored() {
    let db = db();
    let mut checked = 0u32;
    for idx in 0..db.cards.len() as u16 {
        let rules = db.card_rules(idx);
        let card = &db.cards[idx as usize];
        if card.ctype != CType::Character {
            continue;
        }
        let name = card.full_name.clone();
        if rules.no_challenge {
            let mut g = fresh(idx);
            let me = g.test_spawn(0, idx, false, false).unwrap();
            g.test_ready(me);
            let foe = dummy_foe(&db, idx);
            let them = g.test_spawn(1, foe, true, false).unwrap();
            assert!(
                !g.legal().as_slice().iter().any(|m| matches!(m, Move::Challenge { attacker, .. } if *attacker == me)),
                "{name} generated a challenge against {}",
                db.cards[foe as usize].full_name
            );
            let _ = them;
            checked += 1;
        }
        if rules.no_quest {
            let mut g = fresh(idx);
            let me = g.test_spawn(0, idx, false, false).unwrap();
            g.test_ready(me);
            assert!(
                !g.legal().as_slice().iter().any(|m| matches!(m, Move::Quest(s) if *s == me)),
                "{name} generated a quest"
            );
            checked += 1;
        }
        if rules.no_be_challenged {
            let mut g = fresh(idx);
            let me = g.test_spawn(0, idx, true, false).unwrap();
            let attacker_card = dummy_attacker(&db, idx);
            let attacker = g.test_spawn(1, attacker_card, false, false).unwrap();
            g.test_ready(attacker);
            g.test_main(1);
            assert!(
                !g.legal().as_slice().iter().any(|m| matches!(m, Move::Challenge { defender, .. } if *defender == me)),
                "{name} can be challenged"
            );
            checked += 1;
        }
        if rules.no_sing {
            let song = db
                .cards
                .iter()
                .position(|c| c.is_song)
                .expect("a song") as u16;
            let mut g = fresh(idx);
            let me = g.test_spawn(0, idx, false, false).unwrap();
            g.test_ready(me);
            g.test_ink(0, 10);
            g.test_hand(0, song);
            assert!(
                !g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Sing { a, .. }, .. } if *a == me)),
                "{name} can sing"
            );
            checked += 1;
        }
        if rules.no_ready || rules.cannot_ready_if_hand > 0 {
            let mut g = fresh(idx);
            let me = g.test_spawn(0, idx, true, false).unwrap();
            let need = rules.cannot_ready_if_hand.max(1);
            for _ in 0..need {
                g.test_hand(0, idx);
            }
            g.test_ready_step();
            assert!(g.test_exerted(me), "{name} readied despite a ready restriction");
            checked += 1;
        }
    }
    assert!(checked > 0, "the catalog should contain static restrictions");
    eprintln!("restriction positions checked: {checked}");
}

#[test]
fn every_forced_or_optional_entry_matches_the_play_list() {
    let db = db();
    let mut forced = 0u32;
    let mut optional = 0u32;
    for idx in 0..db.cards.len() as u16 {
        let rules = db.card_rules(idx);
        let card = &db.cards[idx as usize];
        // A card with its own play restriction can't be played in this bare position (Clawhauser -
        // Safety Officer: lockstep_fixes.rs checks its entry choices once the condition holds).
        if card.ctype == CType::Action || card.cost > 12 || rules.play_unless {
            continue;
        }
        if rules.forced_exerted {
            let mut g = fresh(idx);
            g.test_ink(0, card.cost.max(1));
            let legal = g.legal();
            assert!(
                legal.as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { exerted: false }, .. })),
                "{} should be a plain play",
                card.full_name
            );
            assert!(
                !legal.as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { exerted: true }, .. })),
                "{} offered an exerted choice",
                card.full_name
            );
            forced += 1;
        }
        if rules.optional_exerted && !rules.forced_exerted {
            let mut g = fresh(idx);
            g.test_ink(0, card.cost.max(1));
            let legal = g.legal();
            let ready = legal.as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { exerted: false }, .. }));
            let exerted = legal.as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { exerted: true }, .. }));
            assert!(ready && exerted, "{} should offer both entry choices", card.full_name);
            optional += 1;
        }
    }
    assert!(forced > 0 && optional > 0);
    eprintln!("entry positions: {forced} forced, {optional} optional");
}

fn casts(g: &Game) -> bool {
    g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. }))
}

/// Self discounts with no condition. The ones in the card pool all count something ("For each …,
/// you pay 1 ⬡ less to play this character"; Python `play_cost` evaluates the amount when the card
/// is played), and `CardRules::self_discount` holds fixed amounts only, of which the pool has
/// none, so this test used to check nothing. Each counted discount is checked with 2 of what it
/// counts, and the program export must list no unconditional self discount left unchecked.
#[test]
fn unconditional_self_discounts_change_the_play_cost() {
    let db = db();
    let mut checked = 0u32;
    let pedro = db.require("Pedro Madrigal - Family Patriarch");
    let action = db.require("Hen Wen's Visions");
    let item = db.require("Dinner Bell");
    // Each card and how to put 2 of what it counts in place (`me` is the card itself).
    type Two = Box<dyn Fn(&mut Game, u16)>;
    let counted: Vec<(&str, Two)> = vec![
        // REJECTED TOYS: Toy character cards in your discard (Bouncing Ducky is one).
        ("Bouncing Ducky - Sid's Toy", Box::new(|g: &mut Game, me: u16| (0..2).for_each(|_| g.test_discard(0, me)))),
        // CONTROLLED VARIABLES: Alien character cards in your discard (Dr. Hamsterviel is one).
        ("Dr. Hamsterviel - Infamous Scientist", Box::new(|g: &mut Game, me: u16| (0..2).for_each(|_| g.test_discard(0, me)))),
        // THANKS FOR NOTICIN' ME: exerted characters in play, either player's.
        (
            "Eeyore - In the Way",
            Box::new(move |g: &mut Game, _| {
                g.test_spawn(0, pedro, true, false).unwrap();
                g.test_spawn(1, pedro, true, false).unwrap();
            }),
        ),
        // WELCOMING CROWD: characters you have in play.
        (
            "Jumba Jookiba - Prolific Inventor",
            Box::new(move |g: &mut Game, _| {
                g.test_spawn(0, pedro, false, false).unwrap();
                g.test_spawn(0, pedro, true, false).unwrap();
            }),
        ),
        // ABOUT TIME!: action cards in your discard.
        ("Olaf - Snowman of Action", Box::new(move |g: &mut Game, _| (0..2).for_each(|_| g.test_discard(0, action)))),
        // WAKE OF DESTRUCTION: item cards in your discard.
        ("Stegmutt - Clumsy Dinosaur", Box::new(move |g: &mut Game, _| (0..2).for_each(|_| g.test_discard(0, item)))),
    ];
    for (name, two) in &counted {
        let idx = db.require(name);
        let cost = db.cards[idx as usize].cost;
        let mut g = fresh(idx);
        g.test_ink(0, cost - 1);
        assert!(!casts(&g), "{name}: nothing counted, so it still costs {cost}");
        let mut g = fresh(idx);
        two(&mut g, idx);
        g.test_ink(0, cost - 2);
        assert!(casts(&g), "{name}: 2 counted, so it costs {}", cost - 2);
        let mut g = fresh(idx);
        two(&mut g, idx);
        g.test_ink(0, cost - 3);
        assert!(!casts(&g), "{name}: 2 counted is not 3");
        checked += 1;
    }
    // ANCESTORS' GIFT: each card in your inkwell, so Gramma Tala (12) is cast once there are 6.
    let tala = db.require("Gramma Tala - Connected to Nature");
    assert_eq!(db.cards[tala as usize].cost, 12);
    let mut g = fresh(tala);
    g.test_ink(0, 6);
    assert!(casts(&g), "Gramma Tala costs 12 less 6 with 6 cards in the inkwell");
    let mut g = fresh(tala);
    g.test_ink(0, 5);
    assert!(!casts(&g), "Gramma Tala costs 12 less 5 = 7 with 5 cards in the inkwell");
    checked += 1;
    // The export has no other unconditional self discount.
    let export: Value = serde_json::from_str(include_str!("../../../data/executable.min.json")).unwrap();
    let mut listed: Vec<String> = export["cards"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|c| {
            c["statics"].as_array().map_or(false, |rows| {
                rows.iter().any(|st| {
                    st["static"] == "payment_modifier"
                        && st.get("scope").map_or(true, |s| s == "self")
                        && st.get("condition").map_or(true, Value::is_null)
                        && st["shift_only"] != true
                })
            })
        })
        .map(|c| c["label"].as_str().unwrap().to_string())
        .collect();
    listed.sort();
    let mut covered: Vec<String> = counted.iter().map(|(n, _)| n.to_string()).collect();
    covered.push("Gramma Tala - Connected to Nature".to_string());
    covered.sort();
    assert_eq!(listed, covered, "every unconditional self discount in the export has a position here");
    // Fixed amounts, should the pool get one.
    for idx in 0..db.cards.len() as u16 {
        let rules = db.card_rules(idx);
        if rules.self_discount == 0 {
            continue;
        }
        let card = &db.cards[idx as usize];
        if card.ctype == CType::Action || card.cost <= rules.self_discount {
            continue;
        }
        let mut g = fresh(idx);
        let affordable = card.cost - rules.self_discount;
        g.test_ink(0, affordable);
        assert!(
            g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { .. })),
            "{} did not play at cost {} with discount {}",
            card.full_name,
            card.cost,
            rules.self_discount
        );
        let mut broke = fresh(idx);
        broke.test_ink(0, affordable - 1);
        assert!(
            !broke.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. })),
            "{} played below its discounted cost",
            card.full_name
        );
        checked += 1;
    }
    assert!(checked >= 7, "checked {checked}");
    eprintln!("unconditional self-discounts checked: {checked}");
}

#[test]
fn banish_replacements_send_the_card_to_ink() {
    let db = db();
    let mut checked = 0u32;
    for idx in 0..db.cards.len() as u16 {
        if !db.card_rules(idx).banish_to_ink {
            continue;
        }
        let card = &db.cards[idx as usize];
        if card.ctype != CType::Character || card.willpower <= 0 {
            continue;
        }
        let mut g = fresh(idx);
        let me = g.test_spawn(0, idx, true, false).unwrap();
        g.test_damage(me, 30);
        let before_ink = g.ink_total(0);
        let before_discard = g.test_discard_len(0);
        g.apply(Move::EndTurn);
        assert!(!g.test_in_play(me), "{} stayed in play at lethal damage", card.full_name);
        assert!(g.ink_total(0) > before_ink, "{} was not put into the inkwell", card.full_name);
        assert_eq!(g.test_discard_len(0), before_discard, "{} went to the discard", card.full_name);
        checked += 1;
    }
    assert!(checked > 0);
    eprintln!("banish-to-ink replacements checked: {checked}");
}

#[test]
fn shift_discount_lowers_only_the_shift_cost() {
    let db = db();
    let base = db.require("Belle - Always Reading");
    let flood = db.require("Belle - Accomplished Mystic");
    assert_eq!(db.cards[flood as usize].kw.shift_cost, 3);
    let shifts = |ink: u8, with_base: bool| {
        let mut g = fresh(flood);
        if with_base {
            g.test_spawn(0, base, false, false).unwrap();
        }
        g.test_ink(0, ink);
        g.legal()
            .as_slice()
            .iter()
            .any(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. }))
    };
    assert!(shifts(2, true), "Belle's 1-ink shift discount should make Shift 3 cost 2");
    assert!(!shifts(1, true), "1 ready ink is still short of the discounted shift");
    assert!(!shifts(2, false), "without the discount a Shift 3 is not payable with 2");
}

fn challenges_with(g: &Game, attacker: u8) -> bool {
    g.legal()
        .as_slice()
        .iter()
        .any(|m| matches!(m, Move::Challenge { attacker: a, .. } if *a == attacker))
}

#[test]
fn hamsterviel_challenge_ban_expires_at_the_named_turn_start() {
    let db = db();
    let gosalyn = db.require("Gosalyn Mallard - Curious Child");
    let foe = db.require("Dewey - Showy Nephew");
    let deck = vec![gosalyn, foe, gosalyn, foe, gosalyn, foe, gosalyn, foe, gosalyn, foe, gosalyn, foe];
    let character = |card, uid, ready, restricted| SeenPermanent {
        uid,
        card,
        ready,
        dry: true,
        damage: 0,
        strength: 1,
        willpower: 3,
        lore: 1,
        location: None,
        under: Vec::new(),
        facedown: 0,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted,
    };
    let seat = |board| SeenPlayer {
        lore: 0,
        ink: 4,
        ready_ink: 4,
        ink_drops: 0,
        inked_this_turn: 0,
        hand: Vec::new(),
        hand_hidden: false,
        hand_size: 0,
        deck_size: 8,
        discard: Vec::new(),
        board,
        public_top: None,
    };
    let (mut g, map) = Game::from_visible(
        db,
        0,
        0,
        0,
        12,
        [deck.clone(), deck],
        [
            seat(vec![character(gosalyn, 4, true, RESTRICT_CHALLENGE)]),
            seat(vec![character(foe, 8, false, 0)]),
        ],
        3,
    )
    .unwrap();
    let mine = map[&4];
    let theirs = map[&8];
    // He is exerted now. Without this he would ready on his turn and could no longer be challenged.
    g.add_referee_effect(Some(theirs), RESTRICT_READY, 0, 0, 0, 0, true, 0, 40, UNTIL_START, None);
    g.add_referee_effect(
        Some(mine),
        RESTRICT_CHALLENGE,
        0,
        0,
        0,
        0,
        true,
        0,
        13,
        UNTIL_START,
        None,
    );
    assert!(!challenges_with(&g, mine), "Gosalyn cannot challenge on the turn Hamsterviel named");
    g.apply(Move::EndTurn);
    g.apply(Move::EndTurn);
    assert!(challenges_with(&g, mine), "the ban ends when turn 13 starts, so her following turn is open");
}

#[test]
fn quoted_payment_is_the_cost_the_referee_already_discounted() {
    let db = db();
    let card = db.require("Kida - Guardian of the Path");
    assert_eq!(db.cards[card as usize].cost, 2);
    let mut open = fresh(card);
    open.test_ink(0, 1);
    assert!(
        !open.legal().as_slice().iter().any(|m| matches!(m, Move::Play { .. })),
        "printed cost is still above 1 ready ink"
    );
    let mut discounted = fresh(card);
    discounted.test_ink(0, 1);
    let hand = discounted.hand_len(0) - 1;
    discounted.quote_payment(0, hand, card, false, 1);
    assert!(
        discounted.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Cast { .. }, .. })),
        "payment.ready_ink is enough even when the printed cost is higher"
    );
}

#[test]
fn referee_state_rebuilds_ink_drying_and_exert() {
    let db = db();
    let kida = db.require("Kida - Guardian of the Path");
    let belle = db.require("Belle - Always Reading");
    let deck = vec![kida, belle, kida, belle, kida, belle, kida, belle, kida, belle, kida, belle];
    let character = |card, uid, ready, dry| SeenPermanent {
        uid,
        card,
        ready,
        dry,
        damage: 0,
        strength: 1,
        willpower: 1,
        lore: 1,
        location: None,
        under: Vec::new(),
        facedown: 0,
        no_quest: false,
        no_challenge: false,
        boosted: false,
        keywords: 0,
        restricted: 0,
    };
    let seat = |hand, ink, ready, board| SeenPlayer {
        lore: 4,
        ink,
        ready_ink: ready,
        ink_drops: 0,
        inked_this_turn: 1,
        hand,
        hand_hidden: false,
        hand_size: 1,
        deck_size: 8,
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
        [deck.clone(), deck.clone()],
        [
            seat(vec![kida], 3, 1, vec![character(belle, 10, true, true)]),
            seat(vec![], 2, 0, vec![character(belle, 11, false, false)]),
        ],
        4,
    )
    .unwrap();
    assert_eq!(g.ink_total(0), 3);
    assert_eq!(g.ink_ready(0), 1);
    assert_eq!(g.ink_total(1), 2);
    assert_eq!(g.ink_ready(1), 0);
    assert!(
        !g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { .. })),
        "1 ready ink cannot pay Kida's 2"
    );
    let drying = (0..40u8).find(|s| g.test_in_play(*s) && g.test_drying(*s));
    assert!(drying.is_some(), "dry:false in the referee state is still drying");
    let ready_belle = (0..40u8).find(|s| g.test_in_play(*s) && !g.test_drying(*s) && !g.test_exerted(*s));
    assert!(ready_belle.is_some());
    assert!(g.legal().as_slice().iter().any(|m| matches!(m, Move::Quest(_))));
}

/// Boo - In Disguise: "While you have an exerted character named Sulley in play, this character
/// can't be challenged." The restriction holds only while its condition does. The engine used to
/// apply it always; planner/engine_check.py found that on November 17.
#[test]
fn boo_is_protected_only_by_an_exerted_sulley() {
    let db = db();
    let boo = db.cards.iter().position(|c| c.full_name == "Boo - In Disguise").expect("Boo - In Disguise") as u16;
    let sulley = db
        .cards
        .iter()
        .position(|c| c.ctype == CType::Character && c.full_name.starts_with("Sulley - "))
        .expect("a Sulley") as u16;
    let attacker_card = dummy_attacker(&db, boo);
    let boo_challengeable = |sulley_state: Option<bool>| {
        let mut g = fresh(boo);
        let me = g.test_spawn(0, boo, true, false).unwrap();
        if let Some(exerted) = sulley_state {
            g.test_spawn(0, sulley, exerted, false).unwrap();
        }
        let attacker = g.test_spawn(1, attacker_card, false, false).unwrap();
        g.test_ready(attacker);
        g.test_main(1);
        g.legal().as_slice().iter().any(|m| matches!(m, Move::Challenge { defender, .. } if *defender == me))
    };
    assert!(boo_challengeable(None), "with no Sulley, an exerted Boo can be challenged");
    assert!(!boo_challengeable(Some(true)), "an exerted Sulley protects Boo");
    assert!(boo_challengeable(Some(false)), "a ready Sulley does not protect Boo");
}
