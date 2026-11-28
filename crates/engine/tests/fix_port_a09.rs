//! Port unit A09 (known issues A09 and A10): "Choose one". Rule 6.1.5.2: "If the effect is '[A] or
//! [B],' the player is required to choose [A] or [B] as part of the resolving effect. If [A] can't
//! be chosen, then [B] has to be chosen, and vice versa." A mode whose required choice has no legal
//! option (6.7.3, 6.1.3.1; Ward 8.15.1) isn't offered; with no mode open the effect resolves with
//! no effect (1.7.7). "Chosen opponent chooses one" is the opponent's choice (1.4.3: the card's
//! player decides "unless otherwise specified"). Rules references are to
//! references/rules-2026-10.txt.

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

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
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

fn activations_of(g: &Game, slot: u8) -> Vec<Move> {
    g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot: s, .. } if *s == slot)).collect()
}

/// Little John - Sir Reginald, WHAT A BEAUTIFUL BRAWL!: "When you play this character, choose one:
/// • Chosen Hero character gains Resist +2 this turn. • Deal 2 damage to chosen Villain character."
/// Rule 6.1.5.2: "If [A] can't be chosen, then [B] has to be chosen, and vice versa"; its Megara
/// example: "If the player doesn't or can't choose and discard a card, they must banish Megara." A
/// mode whose required choice has no legal option (6.7.3, 6.1.3.1) can't be chosen. With no Hero in
/// play only the Villain mode is open, so his own Black Heron takes 2 damage; with no Villain only
/// the Hero mode; with neither the ability resolves with no effect (1.7.7). Baloo - Carefree Bear
/// ("• Each player draws a card. • Each player chooses and discards a card") is Megara's case:
/// with both hands empty the discard mode can't be chosen; with a card in both hands it can. (One
/// hand empty is a mode that can be done in part: `choose_one_a_partly_performable_mode_can_be_chosen`.)
/// Both engines used to offer every mode.
#[test]
fn choose_one_little_john_a_mode_with_no_legal_choice_cannot_be_chosen() {
    let db = db();
    let john = card(&db, "Little John - Sir Reginald");
    let heron = card(&db, "Black Heron - Real Bad Egg");
    let tod = card(&db, "Tod - Playful Kit");
    let abuelita = card(&db, "Abuelita - Loving Grandmother");
    let baloo = card(&db, "Baloo - Carefree Bear");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let start = |own: Option<u16>, foe: Option<u16>| -> (Game, u8, u8) {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[john], &[]], 0);
        g.test_ink(0, 2);
        let a = own.map_or(u8::MAX, |c| g.test_spawn(0, c, false, false).unwrap());
        let b = foe.map_or(u8::MAX, |c| g.test_spawn(1, c, true, false).unwrap());
        play(&mut g, john);
        (g, a, b)
    };
    let (mut g, h, _) = start(Some(heron), None);
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(1)], "no Hero: the Villain mode has to be chosen");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.test_damage_of(h), 2, "his own Villain takes the 2 damage");
    let (mut g, a, t) = start(Some(abuelita), Some(tod));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0)], "no Villain: the Hero mode has to be chosen");
    g.apply(Move::Choose(0));
    settle(&mut g);
    g.apply(Move::Challenge { attacker: a, defender: t });
    settle(&mut g);
    assert_eq!(g.test_damage_of(t), 1, "the opposing Hero got Resist +2: 3 damage reduced by 2");
    let (g, _, _) = start(Some(heron), Some(tod));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)], "both open: the player chooses");
    let (g, _, _) = start(None, None);
    assert!(g.is_settled(), "neither mode can be chosen: no effect");

    for (own, foe, open) in [
        (vec![baloo], vec![], vec![Move::Choose(0)]),
        (vec![baloo, filler], vec![filler], vec![Move::Choose(0), Move::Choose(1)]),
    ] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&own, &foe], 0);
        g.test_ink(0, 5);
        play(&mut g, baloo);
        assert_eq!(g.legal().as_slice().to_vec(), open, "Baloo with {} card(s) in each hand", foe.len());
    }
}

/// Rule 6.1.5.2 in real games. Trust In Me ("• Each opposing character gets -1 ◊ until the start
/// of your next turn. • Each opponent chooses and discards 2 cards.") with the opponent's hand
/// empty: the discard can't be chosen (the Megara example), so the -1 ◊ mode has to be. Tramp -
/// Quick on His Feet ("• Exert chosen character with 1 ¤ or less. • This character gains Rush this
/// turn.") with no character of 1 ¤ or less: Rush has to be chosen. Make the Potion ("• Banish
/// chosen item. • Deal 2 damage to chosen damaged character.") with no item and no damaged
/// character: neither mode can be chosen, so the action resolves with no effect (1.7.7).
#[test]
fn choose_one_the_decided_edges_in_real_games() {
    let db = db();
    let trust = card(&db, "Trust In Me");
    let tramp = card(&db, "Tramp - Quick on His Feet");
    let potion = card(&db, "Make the Potion");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let cast = |c: u16, ink: u8, foe: Option<u16>| -> Game {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[c], &[]], 0);
        g.test_ink(0, ink);
        if let Some(f) = foe {
            g.test_spawn(1, f, false, false).unwrap();
        }
        play(&mut g, c);
        g
    };
    let g = cast(trust, 6, Some(fred));
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0)], "Trust In Me, the opponent's hand empty");

    let mut g = cast(tramp, 2, None);
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(1)], "Tramp alone: Rush has to be chosen");
    g.apply(Move::Choose(1));
    settle(&mut g);

    let g = cast(potion, 2, None);
    assert!(g.is_settled(), "Make the Potion with no item and no damaged character: no effect");
    assert_eq!(g.test_discard_len(0), 1, "the action resolved and went to the discard");
}

/// This Is Business: "Chosen opponent chooses one: • They reveal their hand and discard a card of
/// your choice. They get 2 ink drops. • You draw a card and get 2 ink drops." The text names who
/// makes the "[A] or [B]" choice: the chosen opponent (1.2.1; 1.4.3, "unless otherwise
/// specified"). Rust asked the card's player. Both modes are open, and after the first the card's
/// player picks the card to discard ("a card of your choice").
#[test]
fn choose_one_this_is_business_the_opponent_chooses_and_you_pick_the_discard() {
    let db = db();
    let business = card(&db, "This Is Business");
    let filler = card(&db, "Hen Wen's Visions");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[business], &[filler, fred]], 0);
    g.test_ink(0, 3);
    play(&mut g, business);
    assert_eq!(g.to_move(), 1, "the chosen opponent chooses the mode");
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)]);
    g.apply(Move::Choose(0));
    assert!(!g.is_settled());
    assert_eq!(g.to_move(), 0, "the card's player picks the card to discard");
    settle(&mut g);
    assert_eq!((g.hand_len(1), g.ink_drops(1), g.ink_drops(0)), (1, 2, 0), "one card discarded; they get 2 ink drops");
}

/// A mode that can be done in part can be chosen, and it is done as far as possible
/// (docs/RULES-DECISIONS.md section 8, decision 4): rule 6.1.5.2 makes a mode unavailable only when
/// it "can't be chosen", with no "completely" (unlike 6.1.5.1), and an effect is done as much as
/// possible (1.2.3, 6.1.2). Baloo - Carefree Bear ("Each player chooses and discards a card") with
/// only his player holding a card; Trust In Me ("Each opponent chooses and discards 2 cards") with
/// 1 card in the opponent's hand; This Is Business with the opponent's hand empty (they still get
/// 2 ink drops); Education or Elimination ("Draw a card. Chosen character of yours gets +1 ◊ and
/// gains Evasive …") with no character of yours: the draw happens (no damaged character, so the
/// banish mode can't be chosen).
#[test]
fn choose_one_a_partly_performable_mode_can_be_chosen() {
    let db = db();
    let baloo = card(&db, "Baloo - Carefree Bear");
    let trust = card(&db, "Trust In Me");
    let business = card(&db, "This Is Business");
    let education = card(&db, "Education or Elimination");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let both = vec![Move::Choose(0), Move::Choose(1)];
    let cast = |own: &[u16], foe: &[u16], ink: u8| -> Game {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [own, foe], 0);
        g.test_ink(0, ink);
        // An opposing character, so Trust In Me's "each opposing character" has one to act on.
        g.test_spawn(1, fred, false, false).unwrap();
        play(&mut g, own[0]);
        g
    };
    assert_eq!(cast(&[baloo, filler], &[], 5).legal().as_slice().to_vec(), both, "Baloo, only his player holds a card");
    assert_eq!(cast(&[trust], &[filler], 6).legal().as_slice().to_vec(), both, "Trust In Me, 1 card in the opponent's hand");
    let g = cast(&[business], &[], 3);
    assert_eq!((g.to_move(), g.legal().as_slice().to_vec()), (1, both.clone()), "This Is Business, the opponent's hand empty");
    let mut g = cast(&[education], &[], 4);
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(0)], "Education or Elimination, no character of yours");
    g.apply(Move::Choose(0));
    settle(&mut g);
    assert_eq!(g.hand_len(0), 1, "the draw happens");
}

/// Who decides, for the opponent's choices besides `choice_mode` (lockstep compares the moves, not
/// who makes them). Shere Khan - Opportunistic Tycoon: "each opponent may choose and discard a
/// card". Laugh Canister: "Chosen opponent may put the top card of their deck into their inkwell".
/// Hades - Looking for a Deal: "draw 2 cards unless that character's player puts that card on the
/// bottom of their deck". Each of those decisions is the opponent's (1.4.3, "unless otherwise
/// specified"; Python choice_rules.py).
#[test]
fn opponent_choices_are_made_by_the_opponent() {
    let db = db();
    let shere = card(&db, "Shere Khan - Opportunistic Tycoon");
    let canister = card(&db, "Laugh Canister");
    let hades = card(&db, "Hades - Looking for a Deal");
    let fred = card(&db, "Donald Duck - Nephew Fred");
    let filler = card(&db, "Hen Wen's Visions");
    let deck = deck_of(filler);
    let movers = |g: &mut Game| -> Vec<u8> {
        let mut who = Vec::new();
        for _ in 0..64 {
            if g.is_settled() {
                break;
            }
            who.push(g.to_move());
            let m = g.legal().as_slice()[0];
            g.apply(m);
        }
        assert!(g.is_settled(), "did not settle");
        who
    };
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[shere], &[filler]], 0);
    g.test_ink(0, 4);
    play(&mut g, shere);
    assert!(movers(&mut g).contains(&1), "Shere Khan: the opponent decides whether to discard");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    let can = g.test_spawn(0, canister, false, false).unwrap();
    g.apply(activations_of(&g, can)[0]);
    assert!(movers(&mut g).contains(&1), "Laugh Canister: the chosen opponent decides");

    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[hades], &[]], 0);
    g.test_ink(0, 5);
    g.test_spawn(1, fred, false, false).unwrap();
    play(&mut g, hades);
    assert!(movers(&mut g).contains(&1), "Hades: that character's player decides");
}

/// Ward (8.15.1): "Your opponents can't choose this card when resolving an effect." Hades -
/// Meticulous Schemer is a Villain with Ward: on the opposing side Little John - Sir Reginald's
/// Villain mode has no legal choice, so only the Hero mode can be chosen (6.1.5.2); on his own side
/// Hades can be chosen and both modes are open. With no Hero either, nothing happens (1.7.7).
#[test]
fn choose_one_a_mode_whose_only_candidates_have_ward_cannot_be_chosen() {
    let db = db();
    let john = card(&db, "Little John - Sir Reginald");
    let hades = card(&db, "Hades - Meticulous Schemer");
    let tod = card(&db, "Tod - Playful Kit");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let start = |own: &[u16], foe: &[u16]| -> Game {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[john], &[]], 0);
        g.test_ink(0, 2);
        for (p, cards) in [(0, own), (1, foe)] {
            for c in cards {
                g.test_spawn(p, *c, false, false).unwrap();
            }
        }
        play(&mut g, john);
        g
    };
    assert_eq!(start(&[tod], &[hades]).legal().as_slice().to_vec(), vec![Move::Choose(0)]);
    assert_eq!(start(&[tod, hades], &[]).legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)]);
    let g = start(&[], &[hades]);
    assert!(g.is_settled(), "no Hero and only an opposing Ward Villain: no effect");
    assert_eq!(g.test_damage_of(slot_of(&g, hades)), 0);
}

/// Hidden Trap, SNAP!: "⟳, Banish this item — Choose one: • Banish chosen item. • Chosen opposing
/// character gets -2 ¤ this turn." The trap is banished to pay the cost (6.3.3), so with no other
/// item "Banish chosen item" can't be chosen and the -2 ¤ mode has to be (6.1.5.2). With only an
/// opposing Ward character neither mode can be: the effect resolves with no effect (1.7.7, 8.15.1).
#[test]
fn choose_one_hidden_trap_with_no_item_must_give_minus_2_strength() {
    let db = db();
    let trap = card(&db, "Hidden Trap");
    let potato = card(&db, "Potato");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let ali = card(&db, "Aladdin - Prince Ali");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let snap = |opposing: u16, item: bool| -> (Game, u8) {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        let t = g.test_spawn(0, trap, false, false).unwrap();
        if item {
            g.test_spawn(0, potato, false, false).unwrap();
        }
        let f = g.test_spawn(1, opposing, false, false).unwrap();
        g.apply(activations_of(&g, t)[0]);
        assert!(!g.test_in_play(t), "banished to pay the cost");
        (g, f)
    };
    let (mut g, f) = snap(foe, false);
    let before = g.test_strength(f);
    assert_eq!(g.legal().as_slice().to_vec(), vec![Move::Choose(1)], "no item: the -2 ¤ mode has to be chosen");
    g.apply(Move::Choose(1));
    settle(&mut g);
    assert_eq!(g.test_strength(f), before - 2);
    assert_eq!(snap(foe, true).0.legal().as_slice().to_vec(), vec![Move::Choose(0), Move::Choose(1)]);
    assert_eq!(snap(ali, true).0.legal().as_slice().to_vec(), vec![Move::Choose(0)], "Ward: no opposing character to choose");
    let (g, f) = snap(ali, false);
    assert!(g.is_settled(), "neither mode can be chosen: no effect");
    assert_eq!(g.test_strength(f), 2);
}

/// Do You Want to Build A Snowman?: "Chosen opponent chooses YES! or NO!: • YES! You gain 3 lore.
/// • NO! They choose a character of theirs and put that card on the bottom of their deck." The
/// opponent makes the "[A] or [B]" choice (1.2.1, 1.4.3; Python `choice_mode`, selection player =
/// opponent); Rust asked the card's player. With no character of theirs NO can't be chosen
/// (6.1.5.2), so YES.
#[test]
fn choose_one_snowman_the_opponent_chooses_and_no_needs_a_character() {
    let db = db();
    let snowman = card(&db, "Do You Want to Build A Snowman?");
    let foe = card(&db, "Abigail Callaghan - Seasoned Test Pilot");
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    for (with_foe, open) in [(false, vec![Move::Choose(0)]), (true, vec![Move::Choose(0), Move::Choose(1)])] {
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[snowman], &[]], 0);
        g.test_ink(0, 3);
        if with_foe {
            g.test_spawn(1, foe, false, false).unwrap();
        }
        play(&mut g, snowman);
        assert_eq!(g.to_move(), 1, "the chosen opponent chooses");
        assert_eq!(g.legal().as_slice().to_vec(), open);
        g.apply(Move::Choose(0));
        settle(&mut g);
        assert_eq!((g.lore(0), g.lore(1)), (3, 0), "YES: the card's player gains 3 lore");
    }
}
