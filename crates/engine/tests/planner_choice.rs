//! game/planner_choice.rs: what a `Move::Choose` / `Move::Decline` answer names, read with real Core cards (card
//! texts as in data/cards.json). One test per main bucket: a chosen target, a "may", the bag's order, a pick from a
//! look at the top of the deck, a pick from the mover's own hand; and two main-phase moves whose extra cards and
//! target state version 2 of the planner's move features reads: a Duo Shift's second base and a challenge's defender.
//! Cards the viewer can't see must come back hidden (`card: None`).

use lorcana_engine::choice::*;
use lorcana_engine::*;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

fn slot_of(g: &Game, c: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(c)).expect("card in play")
}

fn legal(g: &Game) -> Vec<Move> {
    g.legal().as_slice().to_vec()
}

/// Play `c` from the mover's hand (a cast, ready).
fn cast(g: &mut Game, c: u16) {
    let me = g.to_move();
    let m = legal(g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { exerted: false } } if g.hand_card(me, *hand) == c))
        .expect("the card can be played");
    g.apply(m);
}

/// Player 0 to act in their main phase, both decks `filler` with `top` (player 0's) on top, player 0's hand `hand`.
fn game(db: &std::sync::Arc<CardDb>, top: &[u16], hand: &[u16], filler: u16, ink: u8) -> Game {
    let mut deck0: Vec<u16> = top.to_vec();
    deck0.resize(40, filler);
    let deck1 = vec![filler; 40];
    let mut g = Game::from_setup(db.clone(), [&deck0, &deck1], [hand, &[]], 0);
    g.test_ink(0, ink);
    assert_eq!(g.to_move(), 0);
    assert_eq!(g.choice_context(), CTX_NONE, "the main phase is no Choose/Decline decision");
    g
}

#[test]
fn a_chosen_target_names_the_permanent_its_state_and_the_action() {
    let db = db();
    let cannons = card(&db, "Fire the Cannons!");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[], &[cannons], filler, 1);
    let theirs = g.test_spawn(1, olaf, true, false).unwrap();
    g.test_damage(theirs, 1);
    cast(&mut g, cannons);
    // "Deal 2 damage to chosen character."
    assert_eq!(g.choice_context(), CTX_TARGET_HARM);
    let pick = Move::Choose(u16::from(theirs));
    assert!(legal(&g).contains(&pick));
    let t = g.choice_target(0, pick);
    let p = t.pick.expect("a permanent is picked");
    assert_eq!((p.card, p.zone, p.owner, p.slot), (Some(olaf), CZ_PLAY, 1, theirs));
    let s = t.state.expect("the target's state");
    assert_eq!((s.slot, s.owner, s.damage, s.exerted, s.at_location), (theirs, 1, 1, true, false));
    assert_eq!(s.willpower, db.cards[olaf as usize].willpower as i16);
    // The action resolving, in the Play zone, is what the decision is about.
    assert_eq!(t.about.map(|a| (a.card, a.zone)), Some((Some(cannons), CZ_OTHER)));
    // The same answer read by the other player: everything here is public.
    assert_eq!(g.choice_target(1, pick).pick, t.pick);
    // Not a move of this decision: nothing.
    assert_eq!(g.choice_target(0, Move::EndTurn), ChoiceTarget::default());
}

#[test]
fn a_may_is_about_its_ability_and_numbers_yes() {
    let db = db();
    let elsa = card(&db, "Elsa - Exploring the Unknown");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[], &[elsa], filler, 3);
    cast(&mut g, elsa);
    // CLOSER LOOK "When you play this character, you may draw a card."
    assert_eq!(legal(&g), vec![Move::Choose(1), Move::Decline]);
    assert_eq!(g.choice_context(), CTX_MAY);
    let s = slot_of(&g, elsa);
    for (m, num) in [(Move::Choose(1), 1), (Move::Decline, 0)] {
        let t = g.choice_target(0, m);
        assert_eq!(t.about.map(|a| (a.card, a.zone, a.slot)), Some((Some(elsa), CZ_PLAY, s)), "{m:?}");
        assert_eq!((t.pick, t.num), (None, num), "{m:?}");
    }
}

#[test]
fn the_bag_names_each_waiting_abilitys_card() {
    let db = db();
    let ariel = card(&db, "Ariel - Determined Mermaid");
    let song = card(&db, "One Jump Ahead");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[], &[song], filler, 2);
    let a = g.test_spawn(0, ariel, false, false).unwrap();
    let b = g.test_spawn(0, ariel, false, false).unwrap();
    cast(&mut g, song);
    // I WANT MORE "Whenever you play a song, …" twice: player 0 orders them.
    assert_eq!(g.choice_context(), CTX_BAG);
    let moves = legal(&g);
    assert_eq!(moves.len(), 2, "{moves:?}");
    let targets = g.choice_targets(0, &moves);
    let mut slots: Vec<u8> = targets.iter().map(|t| t.pick.expect("each row names its card").slot).collect();
    slots.sort_unstable();
    assert_eq!(slots, vec![a.min(b), a.max(b)]);
    for t in &targets {
        let p = t.pick.unwrap();
        assert_eq!((p.card, p.zone, p.owner), (Some(ariel), CZ_PLAY, 0));
        assert_eq!(t.state.map(|s| s.slot), Some(p.slot));
        assert_eq!(t.about, None);
    }
}

#[test]
fn a_look_at_the_top_of_the_deck_is_seen_by_its_player_only() {
    let db = db();
    let judy = card(&db, "Judy Hopps - Uncovering Clues");
    let detective = card(&db, "Higgins - Undercover Officer");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[olaf, detective, filler], &[judy], filler, 4);
    cast(&mut g, judy);
    // THOROUGH INVESTIGATION "look at the top 3 cards of your deck. You may reveal a Detective character card and put
    // it into your hand."
    assert_eq!(g.choice_context(), CTX_DECK_TAKE);
    let moves = legal(&g);
    let take = *moves.iter().find(|m| matches!(m, Move::Choose(k) if k & 0xff == 1)).expect("the Detective, 2nd from the top");
    let t = g.choice_target(0, take);
    let p = t.pick.expect("a deck card");
    assert_eq!((p.card, p.zone, p.owner), (Some(detective), CZ_DECK, 0));
    assert_eq!(t.about.map(|a| a.card), Some(Some(judy)));
    // The opponent didn't look: the same answer names a card they can't see.
    let hidden = g.choice_target(1, take).pick.expect("still a deck card");
    assert_eq!((hidden.card, hidden.zone, hidden.owner), (None, CZ_DECK, 0));
    // Declining names no card.
    if moves.contains(&Move::Decline) {
        assert_eq!(g.choice_target(0, Move::Decline).pick, None);
    }
}

#[test]
fn an_own_hand_pick_is_hidden_from_the_opponent() {
    let db = db();
    let strike = card(&db, "Strike a Good Match");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[olaf, filler], &[strike], filler, 2);
    cast(&mut g, strike);
    // "Draw 2 cards, then choose and discard a card."
    assert_eq!(g.choice_context(), CTX_HAND_DISCARD);
    let moves = legal(&g);
    let mut seen = Vec::new();
    for m in &moves {
        let Move::Choose(i) = *m else { continue };
        let t = g.choice_target(0, *m);
        let p = t.pick.expect("a hand card");
        assert_eq!((p.zone, p.owner), (CZ_HAND, 0));
        assert_eq!(p.card, Some(g.hand_card(0, i as u8)));
        seen.push(p.card.unwrap());
        assert_eq!(t.about.map(|a| a.card), Some(Some(strike)));
        assert_eq!(g.choice_target(1, *m).pick.map(|p| p.card), Some(None), "the opponent can't see the hand");
    }
    seen.sort_unstable();
    assert_eq!(seen, { let mut v = vec![olaf, filler]; v.sort_unstable(); v });
}

#[test]
fn a_duo_shift_names_its_second_base() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Spinning Skater");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[], &[duo], filler, 7);
    let a = g.test_spawn(0, mickey, false, false).unwrap();
    let b = g.test_spawn(0, minnie, true, false).unwrap();
    g.test_damage(a, 2);
    let m = legal(&g)
        .into_iter()
        .find(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. }))
        .expect("Duo Shift onto Mickey and Minnie");
    let Move::Play { how: How::Duo { a: first, b: second }, .. } = m else { unreachable!() };
    assert_eq!((first, second), (a.min(b), a.max(b)));
    let t = g.choice_target(0, m);
    let aux = t.aux.expect("the second base");
    assert_eq!((aux.card, aux.slot, aux.zone), (g.test_card_at(second), second, CZ_PLAY));
    // The state is the first base's (`How::Duo`'s a, MoveCode v1's dst).
    let s = t.state.expect("the first base's state");
    assert_eq!((s.slot, s.damage, s.exerted), (first, if first == a { 2 } else { 0 }, first == b));
    assert_eq!((t.pick, t.about), (None, None));
}

#[test]
fn a_duo_shift_from_two_positions_names_where_it_may_enter() {
    let db = db();
    let duo = card(&db, "Mickey Mouse & Minnie Mouse - Adventuring Duo");
    let mickey = card(&db, "Mickey Mouse - True Friend");
    let minnie = card(&db, "Minnie Mouse - Spinning Skater");
    // A location with no text (move cost 1).
    let tundratown = card(&db, "Zootopia - Tundratown");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[], &[duo], filler, 8);
    let loc = g.test_spawn(0, tundratown, false, false).unwrap();
    let a = g.test_spawn(0, mickey, false, false).unwrap();
    let b = g.test_spawn(0, minnie, false, false).unwrap();
    g.apply(Move::Relocate { character: a, location: loc });
    assert_eq!(g.test_at(a), loc, "setup: Mickey moved to Tundratown");
    assert_ne!(g.test_at(b), loc, "setup: Minnie at no location");
    let m = legal(&g).into_iter().find(|m| matches!(m, Move::Play { how: How::Duo { .. }, .. })).expect("Duo Shift");
    g.apply(m);
    // One base at a location, one at none: its player chooses where it enters (the Takara Tomy Q&A).
    assert_eq!(g.choice_context(), CTX_DUO_AT);
    let stack = slot_of(&g, duo);
    let at = g.choice_target(0, Move::Choose(u16::from(loc)));
    assert_eq!(at.pick.map(|p| (p.card, p.slot, p.zone)), Some((Some(tundratown), loc, CZ_PLAY)));
    assert_eq!((at.num, at.state.map(|s| s.slot)), (0, Some(loc)));
    let none = g.choice_target(0, Move::Choose(255));
    assert_eq!((none.pick, none.num), (None, 1));
    for t in [at, none] {
        assert_eq!(t.about.map(|c| (c.card, c.slot)), Some((Some(duo), stack)));
    }
}

/// "Move him and one of your other characters to the same location" (`move_group`: Tuk Tuk - Lively Partner's ON A
/// ROLL, Roxanne - Concert Lover's TODAY'S THE DAY): at the location choice the other character is the answer's
/// `aux` (the instruction keeps it in `Frame::lk_step`), and the ability's card is `about`.
#[test]
fn moving_him_and_another_names_the_other_at_the_location_choice() {
    let db = db();
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let places = [card(&db, "Zootopia - Tundratown"), card(&db, "Agrabah - Marketplace")];
    for mover in ["Tuk Tuk - Lively Partner", "Roxanne - Concert Lover"] {
        let him = card(&db, mover);
        for with_other in [true, false] {
            let mut g = game(&db, &[], &[him], filler, 3);
            let locs = places.map(|l| g.test_spawn(0, l, false, false).unwrap());
            let other = with_other.then(|| g.test_spawn(0, olaf, false, false).unwrap());
            cast(&mut g, him);
            // "you may move …": yes.
            assert_eq!(g.choice_context(), CTX_MAY, "{mover}");
            g.apply(Move::Choose(1));
            let s = slot_of(&g, him);
            if let Some(o) = other {
                assert_eq!(g.choice_context(), CTX_MOVE_CHAR, "{mover}: the other character first");
                let t = g.choice_target(0, Move::Choose(u16::from(o)));
                assert_eq!((t.pick.map(|p| p.card), t.about.map(|a| a.card)), (Some(Some(olaf)), Some(Some(him))), "{mover}");
                g.apply(Move::Choose(u16::from(o)));
            }
            assert_eq!(g.choice_context(), CTX_MOVE_LOC, "{mover}");
            for l in locs {
                let m = Move::Choose(u16::from(l));
                assert!(legal(&g).contains(&m), "{mover}: {m:?}");
                let t = g.choice_target(0, m);
                assert_eq!(t.pick.map(|p| (p.card, p.slot)), Some((g.test_card_at(l), l)), "{mover}");
                assert_eq!(t.about.map(|a| (a.card, a.slot)), Some((Some(him), s)), "{mover}");
                assert_eq!(t.aux.map(|a| (a.card, a.slot)), other.map(|o| (Some(olaf), o)), "{mover}, other {with_other}");
            }
        }
    }
}

#[test]
fn a_challenge_names_the_defenders_damage_and_exerted_state() {
    let db = db();
    let aurora = card(&db, "Aurora - Regal Princess");
    let olaf = card(&db, "Olaf - Friendly Snowman");
    let filler = card(&db, "Tiana - Diligent Waitress");
    let mut g = game(&db, &[], &[], filler, 0);
    let attacker = g.test_spawn(0, aurora, false, false).unwrap();
    let defender = g.test_spawn(1, olaf, true, false).unwrap();
    g.test_damage(defender, 2);
    let m = Move::Challenge { attacker, defender };
    assert!(legal(&g).contains(&m));
    let s = g.choice_target(0, m).state.expect("the defender's state");
    assert_eq!((s.slot, s.owner, s.damage, s.exerted), (defender, 1, 2, true));
    assert_eq!(s.willpower, db.cards[olaf as usize].willpower as i16);
    // A quest acts on no other permanent.
    assert_eq!(g.choice_target(0, Move::Quest(attacker)), ChoiceTarget::default());
}

#[test]
fn bucket_names_cover_every_bucket() {
    assert_eq!(CHOICE_CONTEXT_NAMES.len(), CHOICE_CONTEXTS);
    assert_eq!(CHOICE_CONTEXTS, 32);
    assert_eq!(CHOICE_CONTEXT_NAMES[CTX_PLAY_OPTION as usize], "play_option");
}
