//! Unit lab_limits (issues D08, and D07's effect-machine tables). The rules set none of these
//! limits: statics are continuously active (6.4.1) and a keyword is had when an ability gives it
//! (8.1.1), effects fully resolve (1.7.2), a "once" ability checks whether it has fully resolved
//! (6.1.13.2), and "the next character you play" effects apply as it is played (6.7.9). Each limit
//! is now beyond any legal game, or the engine stops loudly; none answers silently any more.
//! Rules references are to references/rules-2026-10.txt; card texts are the current ones in
//! data/allCards.json (1.1.5).
//!
//! Several states here are synthetic (more copies than a deck holds, or a changed card program):
//! no Core card sequence is needed to reach a limit, only to show that one no longer drops.

use lorcana_engine::*;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::sync::Arc;

fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// A character with no ability text: Baloo - Laid-Back Bear, or with Evasive only (`evasive`):
/// Archimedes - Has Had Enough.
fn plain_character(db: &CardDb, evasive: bool) -> u16 {
    let c = card(db, if evasive { "Archimedes - Has Had Enough" } else { "Baloo - Laid-Back Bear" });
    let def = &db.cards[c as usize];
    assert_eq!(def.ctype, CType::Character);
    assert_eq!(def.kw.flags & KW_EVASIVE != 0, evasive);
    c
}

/// Resolve pending choices by always taking the first legal move ("yes" to every "may", paying).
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

fn deck_of(card: u16) -> Vec<u16> {
    vec![card; 40]
}

fn slot_of(g: &Game, card: u16) -> u8 {
    (0..MAX_SLOTS as u8).find(|s| g.test_card_at(*s) == Some(card)).expect("card in play")
}

/// The `Move::Activate` that uses lab ability `effect` of the card in `slot`.
fn activate(g: &Game, slot: u8, effect: u16) -> Move {
    let i = g.test_usable_lab_abilities(slot).iter().position(|e| *e == effect).expect("the ability is usable");
    Move::Activate { slot, ability: 160 + i as u8 }
}

/// The index in `db.lab.effects` of the `k`-th ability of `card`.
fn effect_of(db: &CardDb, card: u16, k: u16) -> u16 {
    db.lab.cards[db.cards[card as usize].lab_ix as usize].effects + k
}

/// Append `n` copies of Scout Ahead's "gain lore" op to the catalog, the `k`-th a step that gains
/// `amount(k)` lore whatever came before; returns the index of the first.
fn push_lore_steps(cdb: &mut CardDb, n: usize, amount: impl Fn(usize) -> i16) -> u16 {
    let scout = card(cdb, "Scout Ahead");
    let fx = cdb.lab.effects[effect_of(cdb, scout, 0) as usize];
    let src = (fx.ops..fx.ops + fx.nops)
        .find(|&k| format!("{:?}", cdb.lab.ops[k as usize].kind) == "Lore")
        .expect("Scout Ahead gains lore") as usize;
    let start = cdb.lab.ops.len();
    assert!(start + n < u16::MAX as usize, "op indexes are u16");
    for k in 0..n {
        let mut op = cdb.lab.ops[src];
        op.qty = 0;
        op.amount = amount(k);
        op.flags &= !(1 << 5);
        cdb.lab.ops.push(op);
    }
    start as u16
}

/// Make Scout Ahead's program the `n` ops from `start`, with no condition.
fn set_scout_program(cdb: &mut CardDb, start: u16, n: u16) {
    let scout = card(cdb, "Scout Ahead");
    let e = effect_of(cdb, scout, 0) as usize;
    cdb.lab.effects[e].ops = start;
    cdb.lab.effects[e].nops = n;
    cdb.lab.effects[e].cond = 0;
}

/// A game where player 0 has Scout Ahead in hand and the ink to play it; returns its play.
fn scout_game(db: Arc<CardDb>) -> (Game, Move) {
    let scout = card(&db, "Scout Ahead");
    let filler = plain_character(&db, false);
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db, [&deck, &deck], [&[scout], &[]], 0);
    g.test_ink(0, 10);
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == scout))
        .expect("Scout Ahead is playable");
    (g, play)
}

fn panic_text(payload: Box<dyn std::any::Any + Send>) -> String {
    payload
        .downcast_ref::<String>()
        .cloned()
        .or_else(|| payload.downcast_ref::<&str>().map(|s| s.to_string()))
        .unwrap_or_default()
}

/// D08 (rules 6.4.1, 8.1.1): a keyword lookup is answered in full or the engine stops. In this
/// synthetic catalog, Game Preserve - Protected Land's EASY TO MISS ("While there's a character
/// with Evasive here, this location gains Evasive") gives Evasive to the characters here instead
/// of the location (scope 3), so its condition reads the keyword it grants without end: a cycle no
/// Core card makes. The lookup used to stop at depth 32 and answer "no aura".
#[test]
#[should_panic(expected = "recurse_enter")]
fn a_static_cycle_past_the_recursion_cap_fails_loudly() {
    let mut cdb = (*db()).clone();
    let preserve = card(&cdb, "Game Preserve - Protected Land");
    let lc = cdb.lab.cards[cdb.cards[preserve as usize].lab_ix as usize];
    assert_eq!(lc.n_statics, 1);
    cdb.lab.statics[lc.statics as usize].scope = 3;
    let ch = plain_character(&cdb, false);
    let db = Arc::new(cdb);
    let deck = deck_of(ch);
    let mut g = Game::from_setup(db, [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 10);
    let loc = g.test_spawn(0, preserve, false, false).unwrap();
    let c = g.test_spawn(0, ch, false, false).unwrap();
    g.apply(Move::Relocate { character: c, location: loc });
    settle(&mut g);
    // Not reached once the fix is in: the lookups above already stop the engine.
    let _ = g.test_evasive(c);
}

/// D08, the Core card: two Game Preserve - Protected Land, each with an Evasive character here,
/// both gain Evasive ("While there's a character with Evasive here, this location gains
/// Evasive"), and a third with a character without Evasive doesn't. The chain is two lookups deep,
/// far from the recursion cap (passes before and after the fix; it guards that the loud stop is
/// never reached by the real card).
#[test]
fn game_preserves_read_their_characters_evasive() {
    let db = db();
    let preserve = card(&db, "Game Preserve - Protected Land");
    let flyer = plain_character(&db, true);
    let walker = plain_character(&db, false);
    let deck = deck_of(walker);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 20);
    let locs: Vec<u8> = (0..3).map(|_| g.test_spawn(0, preserve, false, false).unwrap()).collect();
    let chars = [g.test_spawn(0, flyer, false, false).unwrap(), g.test_spawn(0, flyer, false, false).unwrap(), g.test_spawn(0, walker, false, false).unwrap()];
    for (c, l) in chars.iter().zip(&locs) {
        g.apply(Move::Relocate { character: *c, location: *l });
        settle(&mut g);
        assert_eq!(g.test_at(*c), *l, "the character moved");
    }
    assert!(g.test_evasive(locs[0]) && g.test_evasive(locs[1]), "a Preserve with an Evasive character here has Evasive");
    assert!(!g.test_evasive(locs[2]), "a Preserve with no Evasive character here doesn't");
}

/// D07, the restriction table (6.1.13.3: an "until" effect applies for its whole duration): a
/// ninth "can't play" restriction is kept. Eight rows of the position loader that end at the start
/// of the next turn, then a ninth that lasts a turn longer (as Toulouse - Rough and Tumble's
/// UNBECOMING BEHAVIOR does: "opponents can't play actions until the start of your next turn").
/// The table of 8 refused the ninth, and the opponent could play actions in their turn.
#[test]
fn a_ninth_play_restriction_is_kept() {
    let db = db();
    let action = card(&db, "Hen Wen's Visions");
    let filler = plain_character(&db, false);
    let universe = [action, filler];
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[action]], 0);
    // The referee clock of a new game's first player-turn (`Game::begin`); it advances each turn.
    let clock: u16 = 1;
    for _ in 0..8 {
        assert!(g.load_play_forbid(0, clock + 1, &[action], &universe));
    }
    assert!(g.load_play_forbid(0, clock + 2, &[action], &universe), "the ninth restriction is kept");
    let playable = |g: &Game| {
        g.legal().as_slice().iter().any(|m| matches!(m, Move::Play { hand, .. } if g.hand_card(1, *hand) == action))
    };
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    g.test_ink(1, 5);
    assert!(!playable(&g), "the opponent can't play the action until the ninth restriction ends");
    g.apply(Move::EndTurn);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    g.test_ink(1, 5);
    assert!(playable(&g), "the restriction has ended");
}

/// D07, the next-entry table (6.7.9: effects that modify how a card enters play apply as it is
/// played): five "the next character you play this turn …" effects all apply. Powhatan's Staff's
/// STEP FORWARD gives Bodyguard, which doesn't stack (8.1.2); in this synthetic catalog it gives
/// Resist +1, which does, so each row shows. Five Staffs (a deck holds four) are used, then a
/// character is played: it has Resist +5. The table of 4 dropped the fifth row (Resist +4).
#[test]
fn a_fifth_next_entry_row_is_kept() {
    let mut cdb = (*db()).clone();
    let staff = card(&cdb, "Powhatan's Staff");
    let fx = cdb.lab.effects[effect_of(&cdb, staff, 0) as usize];
    let mut changed = 0;
    for k in fx.ops..fx.ops + fx.nops {
        let op = &mut cdb.lab.ops[k as usize];
        if op.kw & KW_BODYGUARD != 0 {
            op.kw = 1 << 11; // Resist (lab.rs `kw_flag`)
            op.kw_n = 1;
            changed += 1;
        }
    }
    assert_eq!(changed, 1, "STEP FORWARD's next-entry op");
    let ch = plain_character(&cdb, false);
    let db = Arc::new(cdb);
    let deck = deck_of(ch);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[ch], &[]], 0);
    g.test_ink(0, 12);
    let staffs: Vec<u8> = (0..5).map(|_| g.test_spawn(0, staff, false, false).unwrap()).collect();
    let step_forward = effect_of(&db, staff, 0);
    for s in staffs {
        let m = activate(&g, s, step_forward);
        g.apply(m);
        settle(&mut g);
    }
    let play = g
        .legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::Play { hand, how: How::Cast { .. } } if g.hand_card(0, *hand) == ch))
        .expect("the character is playable");
    g.apply(play);
    settle(&mut g);
    assert_eq!(g.test_resist(slot_of(&g, ch)), 5, "all five rows apply as the character is played");
}

/// D07, the play-permission table: five The Black Cauldrons each put a character card from the
/// discard under them (THE CAULDRON CALLS) and are readied, then each uses RISE AND JOIN ME! ("This
/// turn, you may play characters from under this item."). A deck holds four Cauldrons, but a
/// readied one (Edna Mode - Super Suit Designer readies an item) or Remember Me makes a fifth
/// permission just the same. The table of 4 dropped the fifth: that Cauldron's card couldn't be
/// played.
#[test]
fn a_fifth_play_permission_is_kept() {
    let db = db();
    let cauldron = card(&db, "The Black Cauldron");
    let ch = plain_character(&db, false);
    let deck = deck_of(ch);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 30);
    for _ in 0..5 {
        g.test_discard(0, ch);
    }
    let (calls, rise) = (effect_of(&db, cauldron, 0), effect_of(&db, cauldron, 1));
    let cauldrons: Vec<u8> = (0..5).map(|_| g.test_spawn(0, cauldron, false, false).unwrap()).collect();
    for &c in &cauldrons {
        let m = activate(&g, c, calls);
        g.apply(m);
        settle(&mut g);
        g.test_ready(c);
        let m = activate(&g, c, rise);
        g.apply(m);
        settle(&mut g);
    }
    let mut perms: Vec<u8> = g
        .legal()
        .as_slice()
        .iter()
        .filter_map(|m| match m {
            Move::PlayRule { zone: 2, perm, .. } => Some(*perm),
            _ => None,
        })
        .collect();
    perms.sort_unstable();
    perms.dedup();
    assert_eq!(perms.len(), 5, "the card under each of the five Cauldrons can be played");
}

/// D07, the once table (6.1.13.2: "The ability checks to see if it has fully resolved previously.
/// If it has, it resolves with no effect"; each copy checks independently). Thirty-three Kronk -
/// Meat Hut Cook each use their once-a-turn ability. The table of 32 didn't record the 33rd, which
/// could then be used again the same turn.
#[test]
fn a_33rd_once_record_is_kept() {
    let db = db();
    let kronk = card(&db, "Kronk - Meat Hut Cook");
    let filler = plain_character(&db, false);
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[filler, filler], &[]], 0);
    g.test_ink(0, 40);
    let ability = effect_of(&db, kronk, 0);
    let kronks: Vec<u8> = (0..33).map(|_| g.test_spawn(0, kronk, false, false).unwrap()).collect();
    for &k in &kronks {
        let m = activate(&g, k, ability);
        g.apply(m);
        settle(&mut g);
        assert!(g.test_usable_lab_abilities(k).is_empty(), "Kronk in slot {k} has used its once-a-turn ability");
    }
}

/// D07, run_lab's step limit (1.7.2: effects must fully resolve). In this synthetic catalog Scout
/// Ahead's program is 89 "gain 0 lore" steps and then "gain 1 lore" (its condition removed). The
/// effect used to stop after 80 steps, before the last one.
#[test]
fn an_effect_longer_than_80_steps_finishes() {
    let mut cdb = (*db()).clone();
    let start = push_lore_steps(&mut cdb, 90, |k| if k == 89 { 1 } else { 0 });
    set_scout_program(&mut cdb, start, 90);
    let (mut g, play) = scout_game(Arc::new(cdb));
    g.apply(play);
    settle(&mut g);
    assert_eq!(g.lore(0), 1, "the effect's last step happened");
}

/// A caught panic leaves no nesting depth behind for the next game. The engine's loud stops fire
/// inside an effect, with the keyword and effect nesting counters raised, and the lockstep runner
/// catches the panic and plays its next game on the same thread. The counters used to stay raised,
/// so after enough caught panics a later game stopped with a "recurse_enter" panic that wasn't its
/// own. In this synthetic catalog Scout Ahead's program is 10,001 "gain 0 lore" steps, past
/// run_lab's limit between choices (no Core program comes near it); each of 34 games (more than
/// the 32 levels the counter allows) plays it, and each must stop with run_lab's own panic.
#[test]
fn a_caught_panic_leaves_no_nesting_depth_for_the_next_game() {
    let mut cdb = (*db()).clone();
    let start = push_lore_steps(&mut cdb, 10_001, |_| 0);
    set_scout_program(&mut cdb, start, 10_001);
    let db = Arc::new(cdb);
    for game in 0..34 {
        let db = db.clone();
        let caught = catch_unwind(AssertUnwindSafe(move || {
            let (mut g, play) = scout_game(db);
            g.apply(play);
        }));
        let text = panic_text(caught.expect_err("an effect that never ends stops the engine"));
        assert!(text.starts_with("run_lab"), "game {game} stopped with another game's depth: {text}");
    }
}

/// The effect frame's return addresses (1.7.2: effects fully resolve). In this synthetic catalog
/// Scout Ahead's program is nine effect blocks, each inside the one before and each followed in
/// its parent by a "gain 1 lore" step. The frame holds 8 return addresses: the ninth was dropped
/// silently, and leaving the innermost block skipped the eighth block's "gain 1 lore" (8 lore, not
/// 9). The engine now stops. No Core program nests that deep (see the next test).
#[test]
#[should_panic(expected = "enter_ops")]
fn blocks_nested_past_the_frame_stack_fail_loudly() {
    let mut cdb = (*db()).clone();
    let kind = cdb.lab.ops.iter().find(|op| format!("{:?}", op.kind) == "EffectBlock").expect("an effect block in the catalog").kind;
    // Eighteen "gain 1 lore" steps, nine of them made blocks: B1 (base) = [B2, L1]; for k = 1 to
    // 7, B(k+1) (base + 2k - 1) = [B(k+2), L(k+1)]; B9 (base + 15) = [L9] (base + 17). Lj is at
    // base + 2j.
    let base = push_lore_steps(&mut cdb, 18, |_| 1);
    let mut nest = |at: u16, child: u16, n: u16| {
        let op = &mut cdb.lab.ops[at as usize];
        op.kind = kind;
        op.child = child;
        op.nchild = n;
    };
    nest(base, base + 1, 2);
    for k in 1..=8u16 {
        nest(base + 2 * k - 1, base + 2 * k + 1, if k < 8 { 2 } else { 1 });
    }
    set_scout_program(&mut cdb, base, 1);
    let (mut g, play) = scout_game(Arc::new(cdb));
    g.apply(play);
    settle(&mut g);
    // Not reached once the fix is in: entering the ninth block stops the engine.
    assert_eq!(g.lore(0), 9, "every step of the effect happened");
}

/// How deeply the blocks of the ops `at .. at + n` nest (0: no block).
fn nesting(db: &CardDb, at: u16, n: u16, depth: usize) -> usize {
    assert!(depth < 64, "a program's blocks contain each other");
    let mut most = depth;
    for k in at..at + n {
        let op = db.lab.ops[k as usize];
        let blocks = [
            (op.child, op.nchild),
            (op.else_at, op.else_n),
            (op.b_char, op.n_char as u16),
            (op.b_item, op.n_item as u16),
            (op.b_loc, op.n_loc as u16),
            (op.b_act, op.n_act as u16),
        ];
        for (c, m) in blocks {
            if m > 0 {
                most = most.max(nesting(db, c, m, depth + 1));
            }
        }
    }
    most
}

/// A guard for the loud stop above: no card program in the catalog nests its blocks deeper than
/// the effect frame's 8 return addresses, counting every child block an op can enter. Passes
/// before and after the fix by design.
#[test]
fn no_card_program_nests_past_the_frame_stack() {
    let db = db();
    let deepest = db.lab.effects.iter().map(|e| nesting(&db, e.ops, e.nops, 0)).max().unwrap_or(0);
    assert!(deepest <= 8, "a program nests {deepest} blocks deep");
}

/// Characters with no abilities or keywords, each with one printed name in the catalog (what a
/// name-locking permission records) and all of them different, cheapest first.
fn plain_characters(db: &CardDb, n: usize) -> Vec<u16> {
    let mut list: Vec<(u16, u16)> = (0..db.cards.len() as u16)
        .filter_map(|c| {
            let d = &db.cards[c as usize];
            let plain = d.ctype == CType::Character
                && d.ability_len == 0
                && d.static_len == 0
                && d.kw.flags == 0
                && d.kw.shift_cost == 0
                && !d.enters_exerted
                && d.lab_ix != u16::MAX;
            if !plain {
                return None;
            }
            let lc = db.lab.cards[d.lab_ix as usize];
            (lc.n_effects == 0 && lc.n_statics == 0 && lc.kw_mask == 0 && lc.n_names == 1).then(|| (c, db.lab.card_names[lc.names_at as usize]))
        })
        .collect();
    list.sort_by_key(|&(c, _)| (db.cards[c as usize].cost, c));
    let (mut out, mut names): (Vec<u16>, Vec<u16>) = (Vec::new(), Vec::new());
    for (c, name) in list {
        if !names.contains(&name) {
            names.push(name);
            out.push(c);
        }
    }
    assert!(out.len() >= n, "only {} plain characters with different names", out.len());
    out.truncate(n);
    out
}

/// The `PlayRule` move that plays `card` from player 0's discard.
fn discard_play(g: &Game, card: u16) -> Option<Move> {
    g.legal()
        .as_slice()
        .iter()
        .copied()
        .find(|m| matches!(m, Move::PlayRule { zone: 1, index, .. } if g.zone_card(0, 1, *index) == Some(card)))
}

/// D07, a name-locking permission's names. Remember Me: "For the rest of this turn, you may play
/// characters from your discard. If you do, they enter play exerted and you can't play characters
/// with the same name as characters you played this way this turn." Nine characters with
/// different names are played this way (a late turn with the ink for nine cheap characters: a
/// legal game), then a second copy of the ninth can't be played and a tenth name still can. The
/// permission kept 8 names and dropped the ninth, so the second copy could be played. (The
/// characters are ones the catalog prints a name for: the permission records those names.)
#[test]
fn a_ninth_name_played_through_remember_me_is_locked() {
    let db = db();
    let remember = card(&db, "Remember Me");
    let filler = card(&db, "Hen Wen's Visions");
    let chars = plain_characters(&db, 10);
    let deck = deck_of(filler);
    let mut discard = chars.clone();
    discard.insert(9, chars[8]);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[remember], &[]], 0);
    g.set_zone_cards(0, &deck, &[remember], Some(&discard));
    g.test_ink(0, 60);
    g.apply(Move::Play { hand: 0, how: How::Cast { exerted: false } });
    settle(&mut g);
    for (i, &c) in chars[..9].iter().enumerate() {
        let m = discard_play(&g, c).unwrap_or_else(|| panic!("character {i} ({}) is playable", db.cards[c as usize].full_name));
        g.apply(m);
        settle(&mut g);
        assert!(g.test_in_play(slot_of(&g, c)), "character {i} entered play");
    }
    assert!(discard_play(&g, chars[8]).is_none(), "a second card with the ninth name can't be played this turn");
    assert!(discard_play(&g, chars[9]).is_some(), "a tenth name still can");
}

/// D07, lab_acts and do_activate (1.7.2: effects fully resolve): every usable ability of a card is
/// a move, and the move uses it. Dumbo - Ninth Wonder of the Universe has BREAKING RECORDS ("⟳, 1
/// ⬡ — Draw a card and gain 1 lore.") and MAKING HISTORY ("Your other characters with Evasive gain
/// “⟳, 1 ⬡ — Draw a card and gain 1 lore.”"); with 21 Dumbos (a deck holds four) each has its own
/// and twenty given ones. Only the first 20 used to be listed; and once listed, the 21st
/// (`Move::Activate` code 180) did nothing, since lab abilities were used for codes 160 to 179
/// only.
#[test]
fn every_usable_ability_of_a_card_is_a_move() {
    let db = db();
    let dumbo = card(&db, "Dumbo - Ninth Wonder of the Universe");
    let filler = plain_character(&db, false);
    let deck = deck_of(filler);
    let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
    g.test_ink(0, 5);
    let dumbos: Vec<u8> = (0..21).map(|_| g.test_spawn(0, dumbo, false, false).unwrap()).collect();
    let first = dumbos[0];
    assert_eq!(g.test_usable_lab_abilities(first).len(), 21);
    let listed: Vec<Move> = g.legal().as_slice().iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == first)).collect();
    assert_eq!(listed.len(), 21, "each usable ability is listed");
    let twenty_first = Move::Activate { slot: first, ability: 180 };
    assert!(listed.contains(&twenty_first), "the 21st is code 180: {listed:?}");
    let (lore, hand, deck_n, ink) = (g.lore(0), g.hand_len(0), g.deck_len(0), g.ink_ready(0));
    g.apply(twenty_first);
    settle(&mut g);
    assert!(g.test_exerted(first), "the Dumbo is exerted to pay ⟳");
    assert_eq!(g.ink_ready(0), ink - 1, "1 ⬡ is paid");
    assert_eq!((g.hand_len(0), g.deck_len(0)), (hand + 1, deck_n - 1), "a card is drawn");
    assert_eq!(g.lore(0), lore + 1, "1 lore is gained");
}
