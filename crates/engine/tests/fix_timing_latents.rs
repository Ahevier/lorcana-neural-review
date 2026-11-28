//! Unit timing_latents (known issues D15 and D21). Latent timing paths no Core card reaches,
//! made to follow the rules, each driven directly with the engine's test helpers.
//!
//! Rules, references/rules-2026-10.txt:
//! - 6.1.13.1: "During – An ability with this duration applies only at the specified moment or
//!   within a specific period listed after the word 'during.' If the current moment or specific
//!   period doesn't match the one listed after 'during' in the ability or effect, then that ability
//!   or effect doesn't apply." (Contrast 6.1.13.3: an "until" effect "applies as soon as it's
//!   generated".)
//! - 3.2.1.1 "The active player readies all their cards in play and in their inkwell." 3.2.1.2
//!   "Effects that apply 'during your turn' start applying." 3.2.1.3 "Effects that end at 'the start
//!   of your turn' or at 'the start of your next turn' end." 3.2.1.4 "Triggered abilities that happen
//!   'at the start of your turn' or that occur at any time during the Ready step are added to the bag
//!   but don't yet resolve." 3.2.2.3 "The active player resolves any triggered abilities in the bag
//!   that were added during the Set step or the Ready step." 1.8.1: a game state check "at the end of
//!   every step of the Start-of-Turn Phase".
//! - B03 (open question, both engines on reading (A)): "can't gain" is checked when the keyword is
//!   gained, not for as long as the grant lasts. These tests keep reading (A); they only move the
//!   check of a grant "during their next turn" to the moment the card gains the keyword, the start
//!   of that turn (6.1.13.1), from the moment the effect resolved.
//!
//! D15: the engine's own effect code (the "native" path, for cards with no lab program; no Core card
//! uses it) kept a stat change or Resist "during their next turn" in the stores of "until the start
//! of your next turn" for the target's player: in force at once, gone at that turn's Ready step,
//! the reverse of the period. And both engines checked "can't gain" for such a grant when the effect
//! resolved, a turn before the card gains the keyword.
//!
//! D21: the Ready step's readying noted no "readied" events (Python's `ready_batch` emits them);
//! "at the start of your turn" abilities were added at the start of the Set step, after the Ready
//! step's game state check, instead of in the Ready step (3.2.1.4); and the rest of the Ready step
//! (`finish_ready_step`) ran in `Phase::Ready` after an uncapped readying but in `Phase::Set` after a
//! capped one, so "during your turn" read differently there. No Core card listens to "readied", no
//! Core turn-start listener reads "during your turn", and nothing in Core changes at the Ready step's
//! game state check, so no Core game changes.
//!
//! Cards (current text): Abigail & Amelia - Gossiping Geese (no text), Flash - Efficient Clerk
//! (TAKE...YOUR...TIME: "All characters lose Rush and can't gain Rush."), Maui - Whale (THIS MISSION
//! IS CURSED: "This character can't ready at the start of your turn."), Marshmallow - Cranky Climber
//! (ICY BLAST: "Whenever this character quests, each opponent can't ready more than 1 of their
//! characters at the start of their next turn."), Remote Inklands - Desert Ruins (ERODING WINDS: "At
//! the start of your turn, put the top card of your deck into your discard."), Graveyard of Christmas
//! Future - Lonely Resting Place (1 ◊; ANOTHER CHANCE: "At the start of your turn, you may put all
//! cards from under this location into your hand. If you do, banish this location."). Hen Wen's
//! Visions only fills the decks.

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

/// End the turn and let the next one start.
fn pass_turn(g: &mut Game) {
    g.apply(Move::EndTurn);
    settle(g);
}

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn new_game(db: &std::sync::Arc<CardDb>) -> Game {
    let deck = deck_of(card(db, "Hen Wen's Visions"));
    Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0)
}

fn geese(db: &CardDb) -> u16 {
    card(db, "Abigail & Amelia - Gossiping Geese")
}

fn flash(db: &CardDb) -> u16 {
    card(db, "Flash - Efficient Clerk")
}

fn clock(g: &Game) -> u16 {
    g.summary()["turn"].as_u64().unwrap() as u16
}

fn rush(g: &Game, slot: u8) -> bool {
    g.test_keywords(slot) & KW_RUSH != 0
}

/// (¤, ⛉, ◊) of the only card named `name` on `player`'s board, from the board summary.
fn stats(g: &Game, player: usize, name: &str) -> (i64, i64, i64) {
    let board = g.summary()["players"][player]["board"].as_array().unwrap().clone();
    let row: Vec<String> =
        board.iter().map(|b| b.as_str().unwrap().to_string()).filter(|b| b.starts_with(&format!("{name}|"))).collect();
    assert_eq!(row.len(), 1, "one {name} on the board: {board:?}");
    let tail = row[0].rsplit('|').next().unwrap().to_string();
    let s = tail.trim_start_matches('s');
    let (st, rest) = s.split_once('w').unwrap();
    let (wp, lore) = rest.split_once('l').unwrap();
    (st.parse().unwrap(), wp.parse().unwrap(), lore.parse().unwrap())
}

/// D15 (1), rule 6.1.13.1. The engine's own effect code (`apply_buff`) gives Abigail & Amelia -
/// Gossiping Geese (2 ¤, 2 ⛉, 2 ◊) +1 to each stat "during their next turn", on her player's own
/// turn: their next turn is her player's next one. Not during this turn, nor during the opponent's;
/// in force during that turn; gone after it. Rust kept the changes in `*_long[owner]`: in force at
/// once, and gone at the Ready step of the very turn they were for.
#[test]
fn d15_native_stat_changes_during_their_next_turn_apply_only_within_it() {
    let db = db();
    let mut g = new_game(&db);
    let s = g.test_spawn(0, geese(&db), false, false).unwrap();
    for stat in [Stat::Strength, Stat::Willpower, Stat::Lore] {
        g.test_native_buff(0, s, stat, 1, Dur::TheirNextTurn);
    }
    let name = "Abigail & Amelia - Gossiping Geese";
    assert_eq!(stats(&g, 0, name), (2, 2, 2), "6.1.13.1: not during the turn the effect resolved in");
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert_eq!(stats(&g, 0, name), (2, 2, 2), "nor during the opponent's turn");
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert_eq!(stats(&g, 0, name), (3, 3, 3), "during her player's next turn");
    assert_eq!(g.test_strength(s), 3);
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert_eq!(stats(&g, 0, name), (2, 2, 2), "the period ended with that turn (3.4.1.2)");
    pass_turn(&mut g);
    assert_eq!(stats(&g, 0, name), (2, 2, 2), "and doesn't come back");
}

/// D15 (1), rule 6.1.13.1. `apply_grant` gives an opposing Abigail & Amelia - Gossiping Geese
/// Resist +2 "during their next turn": nothing during the granting turn, Resist +2 during her
/// player's next turn, nothing after it. Rust kept it in `resist_long[owner]`: Resist +2 at once,
/// gone at the Ready step of the turn it was for.
#[test]
fn d15_native_resist_during_their_next_turn_applies_only_within_it() {
    let db = db();
    let mut g = new_game(&db);
    let s = g.test_spawn(1, geese(&db), false, false).unwrap();
    g.test_native_grant(0, s, KwGrant::Resist(2), Dur::TheirNextTurn);
    assert_eq!(g.test_resist(s), 0, "6.1.13.1: no Resist during the granting turn");
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert_eq!(g.test_resist(s), 2, "Resist +2 during their next turn");
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert_eq!(g.test_resist(s), 0, "gone after that turn");
}

/// D15 (2), rule 6.1.13.1 with B03 reading (A). A grant of Rush "during their next turn" (a timed
/// row, as a lab grant with that duration makes it) is checked against Flash - Efficient Clerk's
/// "can't gain Rush" when the card gains Rush, as that turn starts:
/// - Flash is in play when the effect resolves and leaves play before that turn: the card gains
///   Rush in its turn. Rust and Python left Rush out of the row at once.
/// - Flash isn't in play when the effect resolves and is by that turn: the card can't gain Rush
///   then, so it never has it that turn, even after Flash leaves play. Rust and Python kept Rush on
///   the row, and the card had it as soon as Flash left.
#[test]
fn d15_a_next_turn_grant_is_checked_for_cant_gain_when_its_turn_starts() {
    let db = db();
    // Flash in play only while the effect resolves.
    let mut g = new_game(&db);
    let f = g.test_spawn(0, flash(&db), false, false).unwrap();
    let s = g.test_spawn(1, geese(&db), false, true).unwrap();
    g.test_next_turn_aura(s, KW_RUSH);
    g.test_banish(f);
    settle(&mut g);
    assert!(!rush(&g, s), "6.1.13.1: nothing during the granting turn");
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(rush(&g, s), "no 'can't gain Rush' as its turn starts: it gains Rush then");

    // Flash in play only from before that turn.
    let mut g = new_game(&db);
    let s = g.test_spawn(1, geese(&db), false, true).unwrap();
    g.test_next_turn_aura(s, KW_RUSH);
    let f = g.test_spawn(0, flash(&db), false, false).unwrap();
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(!rush(&g, s), "Flash: it can't gain Rush as its turn starts");
    g.test_banish(f);
    settle(&mut g);
    assert!(!rush(&g, s), "the grant gave it nothing then, so Flash leaving play gives it nothing (B03 reading (A))");
}

/// D15 (2) on the engine's own effect code: `apply_grant`'s Rush "during their next turn"
/// (`grant_next`) is checked when it starts, as above. Flash - Efficient Clerk enters play after the
/// grant and leaves during the turn the grant is for: the card never has Rush that turn. Rust moved
/// `grant_next` into the turn's grants unchecked (the native path checked nothing), so the card had
/// Rush once Flash left.
#[test]
fn d15_a_native_next_turn_grant_is_checked_for_cant_gain_when_its_turn_starts() {
    let db = db();
    let mut g = new_game(&db);
    let s = g.test_spawn(1, geese(&db), false, true).unwrap();
    g.test_native_grant(0, s, KwGrant::Rush, Dur::TheirNextTurn);
    let f = g.test_spawn(0, flash(&db), false, false).unwrap();
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(!rush(&g, s), "it can't gain Rush as its turn starts");
    g.test_banish(f);
    settle(&mut g);
    assert!(!rush(&g, s), "and Flash leaving play gives it nothing");

    // Control: no Flash, and the grant applies in that turn only.
    let mut g = new_game(&db);
    let s = g.test_spawn(1, geese(&db), false, true).unwrap();
    g.test_native_grant(0, s, KwGrant::Rush, Dur::TheirNextTurn);
    assert!(!rush(&g, s));
    pass_turn(&mut g);
    assert!(rush(&g, s), "Rush during their next turn");
}

/// D15 (2) on a guest position's row "during their next turn" (a referee row waiting for its turn,
/// Python's `target_next_turn` row, which Python now checks as it starts, `start_waiting_rows`):
/// Flash - Efficient Clerk is in play when the row starts and leaves play during that turn, and the
/// card never has the row's Rush that turn. Rust started the row unchecked.
#[test]
fn d15_a_loaded_next_turn_row_is_checked_for_cant_gain_when_its_turn_starts() {
    let db = db();
    let mut g = new_game(&db);
    let s = g.test_spawn(1, geese(&db), false, true).unwrap();
    let next = clock(&g) + 1;
    g.add_referee_row(RefereeEffect {
        slot: Some(s),
        keywords: KW_RUSH,
        active: false,
        from_turn: next,
        until_turn: next,
        until_phase: UNTIL_END,
        ..RefereeEffect::default()
    });
    let f = g.test_spawn(0, flash(&db), false, false).unwrap();
    assert!(!rush(&g, s), "the row waits for its turn");
    pass_turn(&mut g);
    assert_eq!(g.active(), 1);
    assert!(!rush(&g, s), "it can't gain Rush as the row starts");
    g.test_banish(f);
    settle(&mut g);
    assert!(!rush(&g, s), "and Flash leaving play gives it nothing");
}

/// D21, rule 3.2.1.1 with 3.2.1.4: each card the Ready step's readying readies is a "readied" event
/// (Python's `ready_batch` emits one per card it readied). An exerted Abigail & Amelia - Gossiping
/// Geese readies and is readied; a ready one isn't (nothing changed); an exerted Maui - Whale can't
/// ready at the start of his turn and isn't. Rust noted none.
#[test]
fn d21_the_ready_steps_readying_notes_readied() {
    let db = db();
    let mut g = new_game(&db);
    let exerted = g.test_spawn(0, geese(&db), true, false).unwrap();
    let _ready = g.test_spawn(0, geese(&db), false, false).unwrap();
    let maui = g.test_spawn(0, card(&db, "Maui - Whale"), true, false).unwrap();
    pass_turn(&mut g);
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(!g.test_exerted(exerted) && g.test_exerted(maui));
    assert_eq!(g.test_readied_this_turn(), vec![exerted], "only the card the readying readied");
}

/// D21 with Marshmallow - Cranky Climber's ICY BLAST (a capped readying, 3.2.1.1): the opponent's
/// readying waits for their choice of one of two exerted characters; once it is made, the chosen
/// one is readied, the other stays exerted and isn't. Python readies them in one `ready_batch` after
/// the choice. Rust noted none.
#[test]
fn d21_a_capped_readying_notes_readied_once_the_choice_is_made() {
    let db = db();
    let mut g = new_game(&db);
    let m = g.test_spawn(0, card(&db, "Marshmallow - Cranky Climber"), false, false).unwrap();
    let a = g.test_spawn(1, geese(&db), true, false).unwrap();
    let b = g.test_spawn(1, geese(&db), true, false).unwrap();
    g.apply(Move::Quest(m));
    settle(&mut g);
    g.apply(Move::EndTurn);
    assert_eq!(g.to_move(), 1, "the opponent chooses which character readies");
    assert!(g.test_readied_this_turn().is_empty(), "nothing is readied before the choice completes the readying");
    g.apply(Move::Choose(b as u16));
    settle(&mut g);
    assert!(!g.test_exerted(b) && g.test_exerted(a));
    assert_eq!(g.test_readied_this_turn(), vec![b], "the chosen one is readied, the other isn't");
}

/// D21, rule 3.2.1.4 before the game state check at the end of the Ready step (1.8.1). Remote
/// Inklands - Desert Ruins (6 ⛉) has 6 damage and +1 ⛉ that lasts until the start of its player's
/// turn (built with a referee row: no Core card makes it). At that turn's Ready step the +1 ends
/// (3.2.1.3), ERODING WINDS is added to the bag (3.2.1.4), and the check at the end of the step
/// banishes the location (1.8.1.4); the ability in the bag still resolves in the Set step (3.2.2.3),
/// putting the top card of the deck into the discard. Rust added "at the start of your turn"
/// abilities at the start of the Set step, after that check, so the banished location's ability
/// never triggered.
#[test]
fn d21_start_of_turn_abilities_are_added_before_the_ready_steps_check() {
    let db = db();
    let mut g = new_game(&db);
    let inklands = g.test_spawn(0, card(&db, "Remote Inklands - Desert Ruins"), false, false).unwrap();
    g.test_damage(inklands, 6);
    let own_next = clock(&g) + 2;
    g.add_referee_row(RefereeEffect {
        slot: Some(inklands),
        d_wp: 1,
        active: true,
        until_turn: own_next,
        until_phase: UNTIL_START,
        ..RefereeEffect::default()
    });
    pass_turn(&mut g);
    assert!(g.test_in_play(inklands), "the +1 ⛉ holds until the start of its player's turn");
    assert_eq!(g.test_discard_len(0), 0);
    pass_turn(&mut g);
    assert_eq!(g.active(), 0);
    assert!(!g.test_in_play(inklands), "banished at the end of the Ready step (1.8.1.4)");
    assert_eq!(
        g.test_discard_len(0),
        2,
        "the location and the card ERODING WINDS put there: the ability was added before the check (3.2.1.4)"
    );
}

/// D21, rule 3.2.2.3: abilities added in the Ready step wait for the Set step's 3.2.2.1 and 3.2.2.2.
/// Graveyard of Christmas Future - Lonely Resting Place (1 ◊) has a card under it; ANOTHER CHANCE
/// is added in the Ready step (3.2.1.4) and resolves only after the location's lore is gained
/// (3.2.2.2): its player takes the card, banishes the location, and has gained its 1 lore. Had the
/// ability resolved before the Set step, the location would have left play first and given no lore.
/// (Rust used to add the ability in the Set step itself; this guards the Ready step's adding.)
#[test]
fn d21_ready_step_abilities_wait_for_the_set_steps_lore() {
    let db = db();
    let mut g = new_game(&db);
    let grave = g.test_spawn(0, card(&db, "Graveyard of Christmas Future - Lonely Resting Place"), false, false).unwrap();
    g.test_put_under(grave, 1);
    pass_turn(&mut g);
    assert_eq!(g.lore(0), 0);
    g.apply(Move::EndTurn);
    for _ in 0..16 {
        if g.is_settled() {
            break;
        }
        let moves = g.legal().as_slice().to_vec();
        if moves.contains(&Move::Decline) {
            assert_eq!(g.lore(0), 1, "the location's lore was gained before ANOTHER CHANCE resolves (3.2.2.2, 3.2.2.3)");
            let yes = *moves.iter().find(|m| **m != Move::Decline).unwrap();
            g.apply(yes);
        } else {
            g.apply(moves[0]);
        }
    }
    assert!(g.is_settled());
    assert_eq!(g.active(), 0);
    assert!(!g.test_in_play(grave), "ANOTHER CHANCE banished it");
    assert_eq!(g.lore(0), 1, "after gaining its 1 lore in the Set step");
}
