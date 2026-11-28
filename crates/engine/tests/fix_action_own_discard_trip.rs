//! Unit action_own_discard_trip (issue D04 part (a); RULES-CHECK B32). Firefly Swarm: "Choose one:
//! • Banish chosen character with 2 ¤ or less. • If 2 or more other cards were put into your discard
//! this turn, banish chosen character." Rule 6.1.6: "other" is "any card that effect or ability
//! doesn't originate from". The same physical Swarm can go to the discard, come back (Buzz Lightyear
//! - Jungle Ranger's TAKE CHARGE, Hercules - Young Rescuer's HEROIC SACRIFICE, Lady Tremaine -
//! Sinister Socialite's EXPEDIENT SCHEMES) and be cast again in the same turn: its own earlier trips
//! to the discard are the card the effect originates from, not other cards. Another copy's trip is
//! another card. Rust's turn history named cards outside play by card id only, so for an action
//! "other" left nothing out and the Swarm counted its own trips. Rules references are to
//! references/rules-2026-10.txt; card texts are the current ones in data/allCards.json (1.1.5).

use lorcana_engine::*;
use serde_json::Value;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// Resolve pending choices by always taking the first legal move ("yes" to every "may").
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

fn count_in(g: &Game, p: usize, zone: &str, name: &str) -> usize {
    names(&player(g, p)[zone]).iter().filter(|c| c.as_str() == name).count()
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

/// Take the scripted moves when they are offered and the first legal move otherwise; with
/// `strict`, every scripted move must have been offered.
fn drive(g: &mut Game, script: &[Move], strict: bool) {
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
    if strict {
        assert_eq!(k, script.len(), "a scripted choice was never offered");
    }
}

/// Until `want` holds, take at each decision a move after which it does, if one does, and the
/// first legal move otherwise; stops as soon as it holds (or the game settles).
fn settle_until(g: &mut Game, want: &dyn Fn(&Game) -> bool) {
    for _ in 0..64 {
        if g.is_settled() || want(g) {
            return;
        }
        let moves = g.legal().as_slice().to_vec();
        let m = moves
            .iter()
            .copied()
            .find(|m| {
                let mut h = g.clone();
                h.apply(*m);
                want(&h)
            })
            .unwrap_or(moves[0]);
        g.apply(m);
    }
    panic!("did not settle");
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

const SWARM: &str = "Firefly Swarm";

struct Table {
    g: Game,
    swarm: u16,
    /// Player 1's Mayor Winddancer - Actor-Turned-Politician (5 ¤): the second mode's target.
    mayor: u8,
}

/// Player 0 holds `hand`, with `ink` ready ink and Minnie Mouse - Beloved Princess (2 ¤) in play;
/// player 1 has three Mayor Winddancers (5 ¤, so never a first-mode target), the target in the
/// third place, so the mode choice (Choose 0 / Choose 1) never looks like choosing it.
fn table(hand: &[&str], ink: u8) -> Table {
    let db = db();
    let swarm = card(&db, SWARM);
    let hand: Vec<u16> = hand.iter().map(|n| card(&db, n)).collect();
    let deck = deck_of(card(&db, "Hen Wen's Visions"));
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&hand, &[]], 0);
    g.test_ink(0, ink);
    let mayor = card(&db, "Mayor Winddancer - Actor-Turned-Politician");
    g.test_spawn(1, mayor, false, false).unwrap();
    g.test_spawn(1, mayor, false, false).unwrap();
    let target = g.test_spawn(1, mayor, false, false).unwrap();
    assert!(target >= 2);
    g.test_spawn(0, card(&db, "Minnie Mouse - Beloved Princess"), false, false).unwrap();
    Table { g, swarm, mayor: target }
}

impl Table {
    fn slot_of(&self, name: &str) -> u8 {
        let c = card(&db(), name);
        (0..MAX_SLOTS as u8).find(|s| self.g.test_card_at(*s) == Some(c)).expect("card in play")
    }

    /// Cast Firefly Swarm with its first mode on player 0's Minnie Mouse - Beloved Princess (2 ¤):
    /// she is banished, one other card put into player 0's discard; then the Swarm goes there.
    fn swarm_banishes_minnie(&mut self) {
        let minnie = self.slot_of("Minnie Mouse - Beloved Princess");
        play(&mut self.g, self.swarm);
        drive(&mut self.g, &[Move::Choose(0), Move::Choose(minnie as u16)], true);
        assert!(!self.g.test_in_play(minnie), "the first mode banished Minnie");
    }

    /// Cast Firefly Swarm asking for its second mode on the Mayor; whether he is still in play.
    /// When the condition is false the mode has no target to choose (or isn't offered at all), and
    /// a later choice of the Mayor (Buzz Lightyear's ADVANCED TRAINING: +1 ◊) leaves him in play.
    fn swarm_second_mode(&mut self) -> bool {
        play(&mut self.g, self.swarm);
        drive(&mut self.g, &[Move::Choose(1), Move::Choose(self.mayor as u16)], false);
        self.g.test_in_play(self.mayor)
    }

    /// Play a character, taking the Firefly Swarm into player 0's hand where its ability may.
    fn play_returning_swarm(&mut self, name: &str) {
        let c = card(&db(), name);
        let before = count_in(&self.g, 0, "hand", SWARM);
        play(&mut self.g, c);
        settle_until(&mut self.g, &|h: &Game| count_in(h, 0, "hand", SWARM) > before);
        settle(&mut self.g);
        assert_eq!(count_in(&self.g, 0, "hand", SWARM), before + 1, "{name} returned the Swarm to the hand");
    }
}

/// Firefly Swarm (6.1.6; RULES-CHECK B32) cast, returned to the hand by Buzz Lightyear - Jungle
/// Ranger's TAKE CHARGE ("you may return an action card with cost 7 or less from your discard to
/// your hand") and cast again. This turn Minnie and the Swarm itself went to player 0's discard:
/// the Swarm's own trip isn't another card, so only 1 other card, not "2 or more": the Mayor stays.
/// Rust counted the Swarm's own trip and banished him.
#[test]
fn firefly_swarm_cast_again_leaves_out_its_own_trip_to_the_discard() {
    let mut t = table(&[SWARM, "Buzz Lightyear - Jungle Ranger"], 13);
    t.swarm_banishes_minnie();
    t.play_returning_swarm("Buzz Lightyear - Jungle Ranger");
    assert!(t.swarm_second_mode(), "1 other card (Minnie) is not 2 or more: the Mayor stays");
    assert_eq!(count_in(&t.g, 0, "discard", SWARM), 1, "the Swarm is in the discard again");
}

/// The same, with Startle cast after the Swarm came back: Minnie and Startle are 2 other cards,
/// so the second mode banishes the Mayor.
#[test]
fn firefly_swarm_cast_again_counts_two_other_cards() {
    let mut t = table(&[SWARM, "Buzz Lightyear - Jungle Ranger", "Startle"], 14);
    t.swarm_banishes_minnie();
    t.play_returning_swarm("Buzz Lightyear - Jungle Ranger");
    let startle = card(&db(), "Startle");
    play(&mut t.g, startle);
    settle(&mut t.g);
    assert!(!t.swarm_second_mode(), "Minnie and Startle are 2 other cards: the Mayor is banished");
}

/// Two copies of Firefly Swarm: the first one's trip to the discard is another card for the second
/// (6.1.6: a card the effect doesn't originate from). With Minnie that is 2 other cards.
#[test]
fn another_firefly_swarm_is_another_card() {
    let mut t = table(&[SWARM, SWARM], 6);
    t.swarm_banishes_minnie();
    assert!(!t.swarm_second_mode(), "Minnie and the first Swarm are 2 other cards: the Mayor is banished");
}

/// The chain of trips (6.1.6): the Swarm cast, returned by one Buzz Lightyear - Jungle Ranger, cast
/// again (first mode on player 1's Minnie, whose trip is to player 1's discard), returned by a second
/// Buzz Lightyear and cast a third time. Both earlier trips are the Swarm's own: only Minnie is
/// another card. Leaving out only the latest trip would still count 2.
#[test]
fn firefly_swarm_leaves_out_every_earlier_trip_of_its_own() {
    let mut t = table(&[SWARM, "Buzz Lightyear - Jungle Ranger", "Buzz Lightyear - Jungle Ranger"], 23);
    let theirs = t.g.test_spawn(1, card(&db(), "Minnie Mouse - Beloved Princess"), false, false).unwrap();
    t.swarm_banishes_minnie();
    t.play_returning_swarm("Buzz Lightyear - Jungle Ranger");
    play(&mut t.g, t.swarm);
    drive(&mut t.g, &[Move::Choose(0), Move::Choose(theirs as u16)], true);
    assert!(!t.g.test_in_play(theirs), "the first mode banished player 1's Minnie");
    t.play_returning_swarm("Buzz Lightyear - Jungle Ranger");
    assert!(t.swarm_second_mode(), "the Swarm's two earlier trips are its own: 1 other card, the Mayor stays");
}

/// Lady Tremaine - Sinister Socialite, EXPEDIENT SCHEMES: "Whenever this character quests, if you've
/// put a card under her this turn, you may play an action with cost 5 or less from your discard for
/// free, then put that action card on the bottom of your deck instead of into your discard." The
/// Swarm played from the discard is the card that went there (6.1.6): only Minnie is another card.
#[test]
fn firefly_swarm_played_from_the_discard_leaves_out_its_own_trip() {
    let mut t = table(&[SWARM], 5);
    let lady = t.g.test_spawn(0, card(&db(), "Lady Tremaine - Sinister Socialite"), false, false).unwrap();
    t.swarm_banishes_minnie();
    t.g.apply(Move::Boost(lady));
    settle(&mut t.g);
    t.g.apply(Move::Quest(lady));
    settle_until(&mut t.g, &|h: &Game| count_in(h, 0, "discard", SWARM) == 0);
    assert_eq!(count_in(&t.g, 0, "discard", SWARM), 0, "EXPEDIENT SCHEMES played the Swarm from the discard");
    // The Swarm resolves once EXPEDIENT SCHEMES is done (6.7.8): its second mode, if offered.
    drive(&mut t.g, &[Move::Choose(1), Move::Choose(t.mayor as u16)], false);
    assert!(t.g.test_in_play(t.mayor), "1 other card (Minnie) is not 2 or more: the Mayor stays");
    assert_eq!(names(&player(&t.g, 0)["deck"]).last().map(String::as_str), Some(SWARM), "then the bottom of the deck");
}

/// Hercules - Young Rescuer, HEROIC SACRIFICE: "When you play this character, you may discard your
/// hand. If you do, return a card from your discard to your hand." The Swarm, cast and returned by
/// Buzz Lightyear - Jungle Ranger, is discarded from the hand and returned again: both trips are its
/// own (6.1.6), so only Minnie is another card when it is cast again.
#[test]
fn firefly_swarm_discarded_from_the_hand_keeps_its_earlier_trip() {
    let mut t = table(&[SWARM, "Buzz Lightyear - Jungle Ranger", "Hercules - Young Rescuer"], 15);
    t.swarm_banishes_minnie();
    t.play_returning_swarm("Buzz Lightyear - Jungle Ranger");
    let hercules = card(&db(), "Hercules - Young Rescuer");
    play(&mut t.g, hercules);
    // "You may discard your hand": the Swarm goes to the discard again ...
    settle_until(&mut t.g, &|h: &Game| count_in(h, 0, "discard", SWARM) == 1);
    assert_eq!(count_in(&t.g, 0, "discard", SWARM), 1, "HEROIC SACRIFICE discarded the hand");
    // ... "If you do, return a card from your discard to your hand": the Swarm.
    settle_until(&mut t.g, &|h: &Game| count_in(h, 0, "hand", SWARM) == 1);
    settle(&mut t.g);
    assert_eq!(count_in(&t.g, 0, "hand", SWARM), 1, "HEROIC SACRIFICE returned the Swarm");
    assert!(t.swarm_second_mode(), "the Swarm's two trips are its own: 1 other card, the Mayor stays");
}

/// The lockstep harness keeps one position per fingerprint. Discard serials only name cards: the
/// same position reached with other serial numbers (here one serial used up before the game's
/// first discard) has the same fingerprint, the Swarm's own trip included.
#[test]
fn discard_serial_numbers_are_not_part_of_the_position() {
    let run = |burn: bool| -> Game {
        let mut t = table(&[SWARM, "Buzz Lightyear - Jungle Ranger"], 13);
        if burn {
            let db = db();
            let deck: Vec<u16> = names(&player(&t.g, 0)["deck"]).iter().map(|n| card(&db, n)).collect();
            let hand: Vec<u16> = (0..t.g.hand_len(0)).map(|i| t.g.hand_card(0, i)).collect();
            t.g.test_discard(0, t.swarm);
            t.g.set_zone_cards(0, &deck, &hand, Some(&[]));
        }
        t.swarm_banishes_minnie();
        t.play_returning_swarm("Buzz Lightyear - Jungle Ranger");
        t.g
    };
    let (a, b) = (run(false), run(true));
    assert_eq!(a.summary(), b.summary(), "the same position");
    assert_eq!(a.fingerprint(), b.fingerprint(), "serial numbers aren't part of it");
}
