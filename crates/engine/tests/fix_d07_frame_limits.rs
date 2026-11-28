//! Unit d07_frame_limits (issue D07, the rest): the effect machine's last silent fixed-size limit.
//! Effects must fully resolve (rule 1.7.2; an action's effect, 6.7.1.2): no rule caps the steps an
//! effect takes, so a step limit may only stop the engine loudly, and only where no legal game can
//! reach it.
//!
//! The unit's other two limits were fixed on main by 47505f7 (lab_limits) before it started, and
//! their tests are in fix_lab_limits.rs: the effect frame's 8 return addresses (`enter_ops` stops
//! loudly; `no_card_program_nests_past_the_frame_stack` shows no card program nests past them) and
//! Remember Me's name lock (`PlayPerm::used` is a list; `a_ninth_name_played_through_remember_me_is_locked`).
//! The third is here: the legacy program path (`run_frame`) ended an effect silently after 48
//! steps.
//!
//! No Core card reaches that path's limit: every Core card runs its effects on the lab path, and
//! the legacy path runs only Support (8.13.1), one instruction (the guard at the end). So the cards
//! of the first two tests are synthetic (`CardDb::from_specs`), the closest constructed case.
//! Rules references are to references/rules-2026-10.txt.

use lorcana_engine::*;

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

/// A catalog of two synthetic cards: an action (card 0) whose effect is `ops` on the legacy
/// program path, and a vanilla character (card 1) to fill the decks. Player 0 has the action in
/// hand and the ink to play it; returns the game and the action's play.
fn action_game(ops: Vec<Instr>) -> (Game, Move) {
    let mut action = CardSpec::action("Long Effect", 1);
    action.abilities.push(AbilitySpec::new(Trigger::Spell, Cost::None, ops));
    let filler = CardSpec::character("Filler", 1, 1, 1, 1);
    let db = CardDb::from_specs(vec![action, filler]);
    assert_eq!(db.cards[0].lab_ix, u16::MAX, "the action runs on the legacy program path");
    let deck = vec![1u16; 40];
    let mut g = Game::from_setup(db, [&deck, &deck], [&[0], &[]], 0);
    g.test_ink(0, 3);
    let play = Move::Play { hand: 0, how: How::Cast { exerted: false } };
    assert!(g.legal().as_slice().contains(&play), "the action is playable");
    (g, play)
}

/// D07, run_frame's step limit (1.7.2, 6.7.1.2: an action's effect resolves completely). The
/// action's effect is 59 "gain 0 lore" steps and then "gain 1 lore", with no choice anywhere. The
/// effect used to stop after 48 steps, before the last one (0 lore).
#[test]
fn a_legacy_effect_longer_than_48_steps_finishes() {
    let mut ops = vec![Instr::GainLore(Who::Controller, 0); 59];
    ops.push(Instr::GainLore(Who::Controller, 1));
    let (mut g, play) = action_game(ops);
    g.apply(play);
    settle(&mut g);
    assert_eq!(g.lore(0), 1, "the effect's last step happened");
}

/// A program that never ends stops the engine loudly instead of being cut short silently (1.7.2:
/// an effect isn't over until it has fully resolved). The action's program is "gain 0 lore", then
/// go back to it: a loop no compiled card makes (the compiler emits no `Goto`). It used to end
/// silently after 48 steps, as if the effect had resolved.
#[test]
#[should_panic(expected = "run_frame")]
fn a_looping_legacy_program_fails_loudly() {
    // Card 0's ability is the first program in the catalog, so it starts at instruction 0.
    let (mut g, play) = action_game(vec![Instr::GainLore(Who::Controller, 0), Instr::Goto(0)]);
    g.apply(play);
    settle(&mut g);
}

/// A guard for the loud stop above (passes before and after the fix by design): no legal game
/// reaches it. Every card in the lab catalog (every Core card, `lab_programs.rs`) keeps only
/// Support on the legacy path, one instruction (8.13.1); and every legacy program in the catalog,
/// Core or not, only jumps forward (no `Goto` or `ChooseBranch`; `Optional` and `If` skip ahead
/// inside their ability), so one call of `run_frame` runs each instruction at most once, plus a
/// repeat after a choice and the step that asks for the next one: far below its 10,000 steps.
#[test]
fn no_legal_effect_reaches_the_legacy_step_limit() {
    let db = db();
    let mut longest = 0u16;
    for card in &db.cards {
        for ab in &card.abilities[..card.ability_len as usize] {
            let (start, end) = (ab.ip, ab.ip + ab.len);
            assert!(end as usize <= db.program.len(), "{}: ability outside the program", card.full_name);
            if card.lab_ix != u16::MAX {
                assert!(ab.len == 1 && db.program[start as usize] == Instr::Support, "{} keeps a legacy ability other than Support", card.full_name);
            }
            for ip in start..end {
                match db.program[ip as usize] {
                    Instr::Goto(_) | Instr::ChooseBranch { .. } => panic!("{}: a jump the compiler doesn't make", card.full_name),
                    Instr::Optional { else_ip } | Instr::If { else_ip, .. } => {
                        assert!(else_ip > ip && else_ip <= end, "{}: a skip that doesn't go forward inside its ability", card.full_name)
                    }
                    _ => {}
                }
            }
            longest = longest.max(ab.len);
        }
    }
    assert!((longest as u32) + 2 < 10_000, "a legacy program of {longest} instructions");
    assert_eq!(db.program[db.support_ip as usize], Instr::Support, "granted Support is one instruction");
}
