use lorcana_engine::*;
use std::sync::Arc;

fn spec_char(name: &str, cost: u8, s: i8, w: i8, l: i8) -> CardSpec {
    let mut c = CardSpec::character(name, cost, s, w, l);
    c.inkable = true;
    c.inks = INK_AMBER;
    c
}

fn db(cards: Vec<CardSpec>) -> Arc<CardDb> {
    CardDb::from_specs(cards)
}

fn fresh(cards: Vec<CardSpec>) -> Game {
    let db = db(cards);
    let n = db.cards.len() as u16;
    let deck = vec![0u16; 12];
    let _ = n;
    let mut g = Game::begin(db, &deck, &deck, 7, Opening::Keep);
    g.test_main(0);
    g
}

#[test]
fn quest_gains_lore_and_exerts_only_when_dry() {
    let mut g = fresh(vec![spec_char("Lilo", 1, 1, 1, 2)]);
    let dry = g.test_spawn(0, 0, false, false).unwrap();
    g.apply(Move::Quest(dry));
    assert_eq!(g.lore(0), 2);
    assert!(g.test_exerted(dry));

    let wet = g.test_spawn(0, 0, false, true).unwrap();
    let before = g.lore(0);
    g.apply(Move::Quest(wet));
    assert_eq!(g.lore(0), before, "drying character cannot quest");
    assert!(!g.test_exerted(wet));
}

#[test]
fn rush_can_challenge_but_not_quest_while_drying() {
    let mut hero = spec_char("Rushy", 2, 3, 3, 2);
    hero.kw.flags |= KW_RUSH;
    let foe = spec_char("Foe", 2, 1, 2, 1);
    let mut g = fresh(vec![hero, foe]);
    let attacker = g.test_spawn(0, 0, false, true).unwrap();
    let defender = g.test_spawn(1, 1, true, false).unwrap();
    assert!(g.legal().as_slice().contains(&Move::Challenge { attacker, defender }));
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Quest(s) if *s == attacker)));
    g.apply(Move::Challenge { attacker, defender });
    assert!(!g.test_in_play(defender), "2 willpower dies to 3 strength");
    assert!(g.test_in_play(attacker));
    assert_eq!(g.test_damage_of(attacker), 1);
}

#[test]
fn challenge_damage_is_simultaneous_and_banishes_at_willpower() {
    let a = spec_char("A", 1, 2, 2, 1);
    let b = spec_char("B", 1, 2, 2, 1);
    let mut g = fresh(vec![a, b]);
    let attacker = g.test_spawn(0, 0, false, false).unwrap();
    let defender = g.test_spawn(1, 1, true, false).unwrap();
    g.apply(Move::Challenge { attacker, defender });
    assert!(!g.test_in_play(attacker));
    assert!(!g.test_in_play(defender));
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn resist_reduces_damage_and_zero_means_no_counters() {
    let mut attacker = spec_char("Hitter", 1, 3, 4, 1);
    let mut defender = spec_char("Tank", 1, 1, 5, 1);
    defender.kw.resist = 2;
    attacker.inks = INK_RUBY;
    let mut g = fresh(vec![attacker, defender]);
    let a = g.test_spawn(0, 0, false, false).unwrap();
    let d = g.test_spawn(1, 1, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    assert_eq!(g.test_damage_of(d), 1);
    assert!(g.test_in_play(d));

    let mut big = spec_char("Wall", 1, 1, 5, 1);
    big.kw.resist = 3;
    let db = db(vec![spec_char("Hitter", 1, 3, 4, 1), big]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let a = g.test_spawn(0, 0, false, false).unwrap();
    let d = g.test_spawn(1, 1, true, false).unwrap();
    g.apply(Move::Challenge { attacker: a, defender: d });
    assert_eq!(g.test_damage_of(d), 0);
}

#[test]
fn evasive_and_alert_and_bodyguard() {
    let mut evasive = spec_char("Bird", 1, 2, 2, 1);
    evasive.kw.flags |= KW_EVASIVE;
    let mut alert = spec_char("Lookout", 1, 2, 2, 1);
    alert.kw.flags |= KW_ALERT;
    let plain = spec_char("Plain", 1, 2, 2, 1);
    let mut guard = spec_char("Guard", 1, 2, 3, 1);
    guard.kw.flags |= KW_BODYGUARD;
    let other = spec_char("Other", 1, 1, 1, 1);
    let db = db(vec![evasive, alert, plain, guard, other]);
    let deck = vec![2u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 3, Opening::Keep);
    g.test_main(0);
    let plain_a = g.test_spawn(0, 2, false, false).unwrap();
    let alert_a = g.test_spawn(0, 1, false, false).unwrap();
    let bird = g.test_spawn(1, 0, true, false).unwrap();
    let legal = g.legal();
    assert!(!legal.as_slice().contains(&Move::Challenge {
        attacker: plain_a,
        defender: bird
    }));
    assert!(legal.as_slice().contains(&Move::Challenge {
        attacker: alert_a,
        defender: bird
    }));

    g.test_main(0);
    let attacker = g.test_spawn(0, 2, false, false).unwrap();
    let guard_s = g.test_spawn(1, 3, true, false).unwrap();
    let other_s = g.test_spawn(1, 4, true, false).unwrap();
    let legal = g.legal();
    assert!(legal.as_slice().contains(&Move::Challenge {
        attacker,
        defender: guard_s
    }));
    assert!(!legal.as_slice().contains(&Move::Challenge {
        attacker,
        defender: other_s
    }));
}

#[test]
fn bodyguard_may_enter_exerted() {
    let mut guard = spec_char("Guard", 2, 2, 3, 1);
    guard.kw.flags |= KW_BODYGUARD;
    let mut g = fresh(vec![guard]);
    g.test_ink(0, 4);
    g.test_hand(0, 0);
    let legal = g.legal();
    assert!(legal.as_slice().contains(&Move::Play {
        hand: 0,
        how: How::Cast { exerted: true }
    }));
    assert!(legal.as_slice().contains(&Move::Play {
        hand: 0,
        how: How::Cast { exerted: false }
    }));
    g.apply(Move::Play {
        hand: 0,
        how: How::Cast { exerted: true },
    });
    let slot = (0..8).find(|s| g.test_in_play(*s)).unwrap();
    assert!(g.test_exerted(slot));
    assert!(g.test_drying(slot));
}

#[test]
fn ward_blocks_effect_targeting_not_challenges() {
    let mut smash = CardSpec::action("Smash", 1);
    smash.abilities.push(AbilitySpec::new(
        Trigger::Spell,
        Cost::None,
        vec![Instr::DealChosen(2, Filt::chars())],
    ));
    smash.inkable = true;
    smash.inks = INK_STEEL;
    let mut warded = spec_char("Wardy", 2, 2, 4, 1);
    warded.kw.flags |= KW_WARD;
    let plain = spec_char("Plain", 2, 2, 4, 1);
    let db = db(vec![smash, warded, plain]);
    let deck = vec![2u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 3);
    g.test_hand(0, 0);
    let smash = g.hand_len(0) - 1;
    let ward = g.test_spawn(1, 1, true, false).unwrap();
    let open = g.test_spawn(1, 2, true, false).unwrap();
    g.apply(Move::Play {
        hand: smash,
        how: How::Cast { exerted: false },
    });
    let choices: Vec<_> = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .filter(|m| matches!(m, Move::Choose(_)))
        .collect();
    assert_eq!(choices.len(), 1, "ward cannot be chosen by an action");
    g.apply(choices[0]);
    assert_eq!(g.test_damage_of(open), 2);
    assert_eq!(g.test_damage_of(ward), 0);
    let attacker = g.test_spawn(0, 2, false, false).unwrap();
    assert!(g.legal().as_slice().contains(&Move::Challenge {
        attacker,
        defender: ward
    }));
}

#[test]
fn vanish_banishes_after_an_action_chooses_it() {
    let mut peck = CardSpec::action("Peck", 1);
    peck.abilities.push(AbilitySpec::new(
        Trigger::Spell,
        Cost::None,
        vec![Instr::DealChosen(1, Filt::chars())],
    ));
    peck.inks = INK_STEEL;
    let mut ghost = spec_char("Ghost", 2, 1, 5, 1);
    ghost.kw.flags |= KW_VANISH;
    let db = db(vec![peck, ghost]);
    let deck = vec![1u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 2);
    g.test_hand(0, 0);
    let peck = g.hand_len(0) - 1;
    let slot = g.test_spawn(1, 1, false, false).unwrap();
    g.apply(Move::Play {
        hand: peck,
        how: How::Cast { exerted: false },
    });
    let choose = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Choose(_)));
    g.apply(choose.expect("a target"));
    assert!(!g.test_in_play(slot), "vanish banishes the chosen character");
    let _ = slot;
}

#[test]
fn shift_onto_same_name_keeps_damage_exert_and_dryness() {
    let mut snow = spec_char("Elsa - Snow Queen", 2, 2, 4, 1);
    snow.name = "Elsa".into();
    snow.names = vec!["Elsa".into()];
    let mut spirit = spec_char("Elsa - Spirit of Winter", 6, 4, 6, 3);
    spirit.name = "Elsa".into();
    spirit.names = vec!["Elsa".into()];
    spirit.kw.shift = ShiftKind::Name;
    spirit.kw.shift_cost = 3;
    spirit.inkable = false;
    let db = db(vec![snow, spirit]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 4);
    let base = g.test_spawn(0, 0, true, false).unwrap();
    g.test_damage(base, 2);
    g.test_hand(0, 1);
    let hand = g.hand_len(0) - 1;
    assert!(g.legal().as_slice().iter().any(|m| matches!(
        m,
        Move::Play { how: How::Shift { onto, .. }, .. } if *onto == base
    )));
    g.apply(Move::Play {
        hand,
        how: How::Shift {
            onto: base,
            exerted: false,
        },
    });
    assert_eq!(g.test_card_at(base), Some(1));
    assert_eq!(g.test_damage_of(base), 2);
    assert!(g.test_exerted(base));
    assert!(!g.test_drying(base), "shifting onto a dry character enters dry");
    g.test_ready(base);
    g.apply(Move::Quest(base));
    assert_eq!(g.lore(0), 3);
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn shift_rejects_a_different_name() {
    let mut elsa = spec_char("Elsa - Snow Queen", 2, 2, 3, 1);
    elsa.name = "Elsa".into();
    elsa.names = vec!["Elsa".into()];
    let mut hades = spec_char("Hades - King", 6, 5, 5, 1);
    hades.name = "Hades".into();
    hades.names = vec!["Hades".into()];
    hades.kw.shift = ShiftKind::Name;
    hades.kw.shift_cost = 1;
    let db = db(vec![elsa, hades]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_ink(0, 4);
    let base = g.test_spawn(0, 0, false, false).unwrap();
    g.test_hand(0, 1);
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { how: How::Shift { .. }, .. })));
    let _ = base;
}

#[test]
fn singer_sings_a_song_by_exerting() {
    let mut singer = spec_char("Ariel", 1, 1, 2, 1);
    singer.kw.singer = 5;
    let mut song = CardSpec::action("Friends on the Other Side", 3);
    song.is_song = true;
    song.classes = vec!["Song".into()];
    song.abilities.push(AbilitySpec::new(
        Trigger::Spell,
        Cost::None,
        vec![Instr::Draw(Who::Controller, 2)],
    ));
    song.inks = INK_AMETHYST;
    let db = db(vec![singer, song]);
    let deck = vec![0u16; 20];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let ariel = g.test_spawn(0, 0, false, false).unwrap();
    let before = g.hand_len(0);
    g.test_hand(0, 1);
    g.apply(Move::Play {
        hand: g.hand_len(0) - 1,
        how: How::Sing {
            a: ariel,
            b: 255,
            c: 255,
        },
    });
    assert!(g.test_exerted(ariel));
    assert_eq!(g.hand_len(0), before + 2);
}

#[test]
fn sing_together_exerts_a_covering_set() {
    let mut a = spec_char("A", 2, 1, 1, 1);
    let mut b = spec_char("B", 2, 1, 1, 1);
    let mut song = CardSpec::action("Under the Sea", 4);
    song.is_song = true;
    song.kw.sing_together = 4;
    song.abilities.push(AbilitySpec::new(
        Trigger::Spell,
        Cost::None,
        vec![Instr::GainLore(Who::Controller, 1)],
    ));
    a.inks = INK_EMERALD;
    b.inks = INK_EMERALD;
    song.inks = INK_EMERALD;
    let db = db(vec![a, b, song]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let s0 = g.test_spawn(0, 0, false, false).unwrap();
    let s1 = g.test_spawn(0, 1, false, false).unwrap();
    g.test_hand(0, 2);
    let hand = g.hand_len(0) - 1;
    // Sing Together is chosen first, then its singers one at a time (Python `begin_singing`,
    // `choose_singer`), then the finish (`finish_singing`): `Choose(slot)` adds a singer and
    // `Decline` finishes once they reach the number (rules 8.12.1, 8.12.2).
    let begin = Move::Play { hand, how: How::Together };
    assert!(g.legal().as_slice().contains(&begin));
    g.apply(begin);
    // Only both together reach 4: B alone can't, so the first singer is A, and no finish yet.
    assert_eq!(g.legal().as_slice(), &[Move::Choose(s0 as u16)], "only both together reach 4");
    g.apply(Move::Choose(s0 as u16));
    assert_eq!(g.legal().as_slice(), &[Move::Choose(s1 as u16)], "2 doesn't reach 4: no finish yet");
    g.apply(Move::Choose(s1 as u16));
    assert_eq!(g.legal().as_slice(), &[Move::Decline], "2 + 2 reaches 4: finish");
    assert!(!g.test_exerted(s0) && !g.test_exerted(s1), "they exert as the song is sung");
    g.apply(Move::Decline);
    assert!(g.test_exerted(s0) && g.test_exerted(s1));
    assert_eq!(g.lore(0), 1);
}

#[test]
fn reckless_cannot_quest_and_blocks_ending_the_turn() {
    let mut reckless = spec_char("Gaston", 2, 4, 2, 0);
    reckless.kw.flags |= KW_RECKLESS;
    let foe = spec_char("Foe", 1, 1, 1, 1);
    let db = db(vec![reckless, foe]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let gaston = g.test_spawn(0, 0, false, false).unwrap();
    let foe = g.test_spawn(1, 1, true, false).unwrap();
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Quest(s) if *s == gaston)));
    assert!(!g.legal().as_slice().contains(&Move::EndTurn));
    assert!(g.legal().as_slice().contains(&Move::Challenge {
        attacker: gaston,
        defender: foe
    }));
}

#[test]
fn location_lore_at_set_and_move_cost_and_no_retaliation() {
    let mut loc = CardSpec::location("Castle", 3, 1, 5, 2);
    loc.inks = INK_AMBER;
    let hero = spec_char("Hero", 1, 3, 3, 1);
    let db = db(vec![loc, hero]);
    let deck = vec![1u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let castle = g.test_spawn(0, 0, false, false).unwrap();
    let hero = g.test_spawn(0, 1, false, false).unwrap();
    g.test_ink(0, 2);
    g.apply(Move::Relocate {
        character: hero,
        location: castle,
    });
    assert_eq!(g.test_at(hero), castle);
    assert_eq!(g.ink_ready(0), 1);
    g.apply(Move::EndTurn);
    // Opponent has nothing forcing them. End their turn too.
    if g.outcome() == Outcome::Ongoing && g.to_move() == 1 {
        g.apply(Move::EndTurn);
    }
    assert_eq!(g.lore(0), 2, "location lore is gained when its controller's turn sets");

    g.test_main(1);
    let foe = g.test_spawn(1, 1, false, false).unwrap();
    g.apply(Move::Challenge {
        attacker: foe,
        defender: castle,
    });
    assert_eq!(g.test_damage_of(castle), 3);
    assert_eq!(g.test_damage_of(foe), 0, "locations do not hit back");
    assert!(g.test_in_play(castle));
}

#[test]
fn lore_win_is_immediate() {
    let hero = spec_char("Closer", 1, 1, 1, 2);
    let mut g = fresh(vec![hero]);
    g.test_lore(0, 18);
    let s = g.test_spawn(0, 0, false, false).unwrap();
    g.apply(Move::Quest(s));
    assert_eq!(g.outcome(), Outcome::Win(0));
    assert_eq!(g.lore(0), 20);
    let legal = g.legal();
    assert_eq!(legal.len, 0);
}

#[test]
fn empty_deck_at_end_of_turn_loses_but_lore_wins_first() {
    let hero = spec_char("Hero", 1, 1, 1, 1);
    let db = db(vec![hero]);
    let deck = vec![0u16; 7];
    let mut g = Game::begin(db.clone(), &deck, &deck, 1, Opening::Keep);
    assert_eq!(g.deck_len(g.starting_player()), 0);
    let starter = g.starting_player();
    g.test_main(starter);
    g.apply(Move::EndTurn);
    assert_eq!(g.outcome(), Outcome::Win(1 - starter));

    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    let starter = g.starting_player();
    g.test_main(starter);
    g.test_lore(starter, 19);
    let s = g.test_spawn(starter, 0, false, false).unwrap();
    g.apply(Move::Quest(s));
    assert_eq!(g.outcome(), Outcome::Win(starter));
}

#[test]
fn first_player_skips_the_opening_draw() {
    let hero = spec_char("Hero", 1, 1, 1, 1);
    let db = db(vec![hero]);
    let deck = vec![0u16; 20];
    let g = Game::begin(db, &deck, &deck, 11, Opening::Keep);
    let starter = g.starting_player();
    let other = 1 - starter;
    // Both drew 7. Only the second player draws on the first round, and that
    // happens after the starter ends. At the opener, both still have 13 left.
    assert_eq!(g.deck_len(starter), 13);
    assert_eq!(g.deck_len(other), 13);
    assert_eq!(g.active(), starter);
}

#[test]
fn mulligan_returns_to_seven_and_shuffles() {
    let hero = spec_char("Hero", 1, 1, 1, 1);
    let db = db(vec![hero]);
    let deck = vec![0u16; 20];
    let mut g = Game::begin(db, &deck, &deck, 5, Opening::Mulligan);
    assert_eq!(g.hand_len(g.to_move()), 7);
    let mask = 0b0010_1010;
    g.apply(Move::Mulligan(mask));
    assert_eq!(g.hand_len(g.to_move()), 7);
    g.apply(Move::Mulligan(0));
    assert!(g.legal().as_slice().contains(&Move::EndTurn));
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn ink_once_per_turn_and_only_inkable_cards() {
    let mut inkable = spec_char("Inkable", 1, 1, 1, 1);
    inkable.inkable = true;
    let mut rock = spec_char("Rock", 1, 1, 1, 1);
    rock.inkable = false;
    let db = db(vec![inkable, rock]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    g.test_hand(0, 0);
    g.test_hand(0, 1);
    let ink_hand = g.hand_len(0) - 2;
    let rock_hand = g.hand_len(0) - 1;
    assert!(g.legal().as_slice().contains(&Move::Ink(ink_hand)));
    assert!(!g.legal().as_slice().contains(&Move::Ink(rock_hand)));
    g.apply(Move::Ink(ink_hand));
    assert_eq!(g.ink_total(0), 1);
    assert!(!g.legal().as_slice().iter().any(|m| matches!(m, Move::Ink(_))));
    assert!(g.audit().is_ok(), "{}", g.audit().unwrap_err());
}

#[test]
fn support_adds_the_quester_strength_this_turn() {
    let mut helper = spec_char("Heihei", 1, 3, 2, 1);
    helper.kw.flags |= KW_SUPPORT;
    let friend = spec_char("Friend", 1, 1, 3, 1);
    let db = db(vec![helper, friend]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let h = g.test_spawn(0, 0, false, false).unwrap();
    let f = g.test_spawn(0, 1, false, false).unwrap();
    g.apply(Move::Quest(h));
    assert_eq!(g.lore(0), 1);
    let choice = g.legal().as_slice().iter().copied().find(|m| matches!(m, Move::Choose(_)));
    g.apply(choice.expect("support target"));
    assert_eq!(g.test_strength(f), 4);
}

#[test]
fn challenger_bonus_only_while_attacking() {
    let mut ch = spec_char("Jafar", 1, 2, 3, 1);
    ch.kw.challenger = 3;
    let foe = spec_char("Foe", 1, 2, 6, 1);
    let db = db(vec![ch, foe]);
    let deck = vec![0u16; 12];
    let mut g = Game::begin(db, &deck, &deck, 1, Opening::Keep);
    g.test_main(0);
    let a = g.test_spawn(0, 0, false, false).unwrap();
    let d = g.test_spawn(1, 1, true, false).unwrap();
    assert_eq!(g.test_strength(a), 2, "challenger is not a standing strength buff");
    g.apply(Move::Challenge { attacker: a, defender: d });
    assert_eq!(g.test_damage_of(d), 5);
    assert_eq!(g.test_damage_of(a), 2);
}
