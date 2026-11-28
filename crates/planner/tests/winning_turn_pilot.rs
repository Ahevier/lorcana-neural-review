//! Public, engine-proved winning turns must survive weak priors and exploration.
//! This suite checks played sequences and training targets, not just a score.
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Arc;

use lorcana_engine::{db, AbilitySpec, CardDb, CardSpec, Cost, Dur, Filt, Game, Instr, Move, Outcome, Stat, Trigger, Who, F_EXERTED, TYPE_ITEM};
use lorcana_planner::az::{move_dim, AzConfig, AzNet, AzPilot, Redeal, MOVES_V1, NET_FORMAT};
use lorcana_planner::encode::Encoder;
use serde_json::json;

static SERIAL: AtomicU64 = AtomicU64::new(0);

fn on_stack(test: impl FnOnce() + Send + 'static) {
    std::thread::Builder::new().stack_size(32 * 1024 * 1024).spawn(test).unwrap().join().unwrap();
}

fn tmp() -> PathBuf {
    let path = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!(
        "winning-turn-pilot-{}-{}", std::process::id(), SERIAL.fetch_add(1, Ordering::Relaxed)));
    std::fs::create_dir_all(&path).unwrap();
    path
}

/// EndTurn is deliberately preferred to every useful move. A certificate must override it.
fn pass_biased_net(enc: &Encoder) -> AzNet {
    let (d, md) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V1));
    let mut ua = vec![0.0f32; md];
    ua[16] = 100.0;
    let arrays: Vec<(&str, Vec<f32>)> = vec![
        ("mean", vec![0.0; d]), ("std", vec![1.0; d]),
        ("w1", vec![0.0; d]), ("b1", vec![0.0]),
        ("w2", vec![0.0]), ("b2", vec![0.0]),
        ("wv", vec![0.0]), ("bv", vec![0.0]),
        ("ua", ua), ("uh", vec![0.0]), ("bp", vec![0.0]),
        ("w2p", vec![1.0]), ("b2p", vec![0.0]),
    ];
    let (mut blob, mut index, mut offset) = (Vec::new(), serde_json::Map::new(), 0);
    for (name, values) in arrays {
        index.insert(name.to_string(), json!([offset, values.len()]));
        offset += values.len();
        for value in values { blob.extend_from_slice(&value.to_le_bytes()); }
    }
    let dir = tmp();
    std::fs::write(dir.join("net.bin"), blob).unwrap();
    let header = json!({"format":NET_FORMAT,"moves":MOVES_V1,"dim":d,"h1":1,"h2":1,"p":1,
        "card_dim":enc.card_dim(),"move_dim":md,"schema_id":enc.schema_id(),"arrays":index,"bin":"net.bin"});
    let path = dir.join("net.json");
    std::fs::write(&path, header.to_string()).unwrap();
    AzNet::load(&path, enc).unwrap()
}

fn fixture_db() -> Arc<CardDb> {
    let mut lore_item = CardSpec::item("Lore Device", 1);
    lore_item.abilities.push(AbilitySpec::new(Trigger::Activated, Cost::Exert, vec![Instr::GainLore(Who::Controller, 2)]));
    let mut lore_action = CardSpec::action("Lore Action", 1);
    lore_action.abilities.push(AbilitySpec::new(Trigger::Spell, Cost::None, vec![Instr::GainLore(Who::Controller, 2)]));
    let mut ready = CardSpec::action("Ready Action", 1);
    ready.abilities.push(AbilitySpec::new(Trigger::Spell, Cost::None, vec![Instr::ReadyChosen(Filt { flags: F_EXERTED, ..Filt::your_chars() })]));
    let mut buff = CardSpec::action("Lore Buff", 1);
    buff.abilities.push(AbilitySpec::new(Trigger::Spell, Cost::None, vec![Instr::BuffChosen(Stat::Lore, 2, Dur::ThisTurn, Filt::your_chars())]));
    let mut challenge_lore = CardSpec::character("Challenge Lore", 1, 3, 4, 0);
    challenge_lore.abilities.push(AbilitySpec::new(Trigger::OnChallenge, Cost::None, vec![Instr::GainLore(Who::Controller, 2)]));
    let mut optional_lore = CardSpec::item("Optional Lore", 1);
    optional_lore.abilities.push(AbilitySpec::new(Trigger::Activated, Cost::Exert, vec![Instr::Optional { else_ip: 2 }, Instr::GainLore(Who::Controller, 2)]));
    let mut draw = CardSpec::action("Draw", 0);
    draw.abilities.push(AbilitySpec::new(Trigger::Spell, Cost::None, vec![Instr::Draw(Who::Controller, 1)]));
    let mut temporary_lore = CardSpec::item("Temporary Twenty", 0);
    temporary_lore.abilities.push(AbilitySpec::new(Trigger::Activated, Cost::Exert, vec![Instr::GainLore(Who::Controller, 1), Instr::GainLore(Who::Controller, -1)]));
    let mut looping = CardSpec::item("Ready Loop", 0);
    looping.abilities.push(AbilitySpec::new(Trigger::Activated, Cost::None, vec![Instr::ReadyEach(Filt { types: TYPE_ITEM, ..Filt::your_chars() })]));
    let mut end_step = CardSpec::item("End Step Lore", 0);
    end_step.abilities.push(AbilitySpec::new(Trigger::EndTurn, Cost::None, vec![Instr::GainLore(Who::Controller, 1)]));
    let mut opponent_choice = CardSpec::action("Opponent Choice", 1);
    opponent_choice.abilities.push(AbilitySpec::new(Trigger::Spell, Cost::None, vec![Instr::OpponentDiscards, Instr::GainLore(Who::Controller, 2)]));
    let mut defender = CardSpec::character("Defender Lore", 1, 1, 4, 0);
    defender.abilities.push(AbilitySpec::new(Trigger::OnChallenged, Cost::None, vec![Instr::Optional { else_ip: 2 }, Instr::GainLore(Who::Controller, 2)]));
    CardDb::from_specs(vec![
        CardSpec::action("Filler", 1),                   // 0
        CardSpec::character("Quester", 1, 1, 3, 1),    // 1
        lore_item,                                      // 2
        lore_action,                                    // 3
        ready,                                          // 4
        buff,                                           // 5
        challenge_lore,                                  // 6
        CardSpec::character("Opponent", 1, 1, 4, 0),   // 7
        optional_lore,                                  // 8
        draw,                                           // 9
        temporary_lore,                                 // 10
        looping,                                        // 11
        end_step,                                       // 12
        opponent_choice,                                // 13
        defender,                                       // 14
    ])
}

fn synthetic(me: u8, lore: i16) -> Game {
    let deck = vec![0u16; 24];
    let mut g = Game::from_setup(fixture_db(), [&deck, &deck], [&[], &[]], me);
    g.test_main(me);
    g.test_empty_hand(0);
    g.test_empty_hand(1);
    g.test_lore(me, lore);
    g
}

/// Run only proved moves: no choice is allowed to depend on a helpful unproved search.
fn finish(g: &mut Game, p: &mut AzPilot<'_>, me: u8, max_moves: usize) -> Vec<Move> {
    let mut line = Vec::new();
    for _ in 0..max_moves {
        if g.outcome() != Outcome::Ongoing { break; }
        assert_eq!(g.to_move(), me, "a winning-turn certificate must not ask the opponent to cooperate");
        let legal = g.legal().as_slice().to_vec();
        let pick = p.choose(g, me, &legal);
        let audit = p.last_immediate_win.as_ref().expect("each move on a winning line needs its own certificate");
        assert_eq!(audit.selected_pick, pick);
        assert!(audit.winning_indices.contains(&pick));
        if legal.len() > 1 {
            let d = p.decisions.last().expect("a proof should become a consistent learning target");
            assert_eq!(d.root_value, 1.0);
            assert_eq!(d.visits.iter().map(|&v| u32::from(v)).sum::<u32>(), 60_000);
            assert_eq!(d.visits.iter().filter(|&&v| v != 0).count(), 1);
        }
        line.push(legal[pick]);
        g.apply(legal[pick]);
    }
    assert_eq!(g.outcome(), Outcome::Win(me), "proved line failed: {line:?}");
    line
}

#[test]
fn ability_and_action_finishes_override_pass_for_both_seats() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            for card in [2, 3, 8] {
                for gumbel_m in [0, 4] {
                    let mut g = synthetic(me, 18);
                    g.test_ink(me, 2);
                    if card == 3 { g.test_hand(me, card); }
                    else { g.test_spawn(me, card, false, false).unwrap(); }
                    let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, gumbel_m, ..AzConfig::default() }, 112);
                    p.record = true;
                    p.redeal = Redeal::Known;
                    p.noise = true;
                    p.temp_moves = 100;
                    let line = finish(&mut g, &mut p, me, 8);
                    if card == 3 { assert!(matches!(line[0], Move::Play { .. })); }
                    else { assert!(matches!(line[0], Move::Activate { .. })); }
                }
            }
        }
    });
}

#[test]
fn several_quests_are_proved_as_a_complete_winning_turn() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let mut g = synthetic(me, 17);
            for _ in 0..3 { g.test_spawn(me, 1, false, false).unwrap(); }
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 8);
            p.record = true;
            let line = finish(&mut g, &mut p, me, 5);
            assert_eq!(line.len(), 3);
            assert!(line.iter().all(|m| matches!(m, Move::Quest(_))));
        }
    });
}

#[test]
fn solver_sequences_quest_ready_target_and_quest_again() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let mut g = synthetic(me, 18);
            g.test_ink(me, 1);
            let quester = g.test_spawn(me, 1, false, false).unwrap();
            g.test_hand(me, 4);
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 7);
            p.record = true;
            let line = finish(&mut g, &mut p, me, 8);
            assert_eq!(line.first(), Some(&Move::Quest(quester)));
            assert_eq!(line.iter().filter(|m| **m == Move::Quest(quester)).count(), 2);
            assert!(line.iter().any(|m| matches!(m, Move::Play { .. })));
            assert!(line.iter().any(|m| matches!(m, Move::Choose(_))));
        }
    });
}

#[test]
fn solver_buffs_the_eligible_quester_instead_of_wasting_the_payoff() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let mut g = synthetic(0, 17);
        g.test_ink(0, 1);
        let q = g.test_spawn(0, 1, false, false).unwrap();
        g.test_spawn(0, 1, true, false).unwrap();
        g.test_hand(0, 5);
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 4);
        p.record = true;
        let line = finish(&mut g, &mut p, 0, 8);
        assert!(matches!(line[0], Move::Play { .. }));
        assert_eq!(line.last(), Some(&Move::Quest(q)));
    });
}

#[test]
fn a_challenge_trigger_can_finish_without_questing() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let mut g = synthetic(me, 18);
            let attacker = g.test_spawn(me, 6, false, false).unwrap();
            let defender = g.test_spawn(1 - me, 7, true, false).unwrap();
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 3);
            p.record = true;
            let line = finish(&mut g, &mut p, me, 6);
            assert_eq!(line[0], Move::Challenge { attacker, defender });
        }
    });
}

#[test]
fn reaching_twenty_mid_ability_does_not_prove_a_win_if_the_ability_loses_it_again() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let mut g = synthetic(0, 19);
        g.test_spawn(0, 10, false, false).unwrap();
        let legal = g.legal().as_slice().to_vec();
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 6);
        p.choose(&g, 0, &legal);
        assert!(p.last_immediate_win.is_none());
    });
}

#[test]
fn drawing_an_unknown_lore_card_is_not_certified_as_a_guaranteed_winning_line() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let db = fixture_db();
        let mut a = vec![3u16];
        a.extend(vec![0u16; 23]);
        let mut b = a.clone();
        b.reverse();
        let other = vec![0u16; 24];
        let make = |deck: &[u16]| {
            let mut g = Game::from_setup(db.clone(), [deck, &other], [&[], &[]], 0);
            g.test_main(0);
            g.test_empty_hand(0);
            g.test_ink(0, 1);
            g.test_hand(0, 9);
            g.test_lore(0, 18);
            g
        };
        for deck in [&a[..], &b[..]] {
            let g = make(deck);
            let legal = g.legal().as_slice().to_vec();
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 4);
            p.redeal = Redeal::Known;
            p.choose(&g, 0, &legal);
            assert!(p.last_immediate_win.is_none(), "a sampled lucky draw is not a proof");
        }
    });
}

#[test]
fn an_unproductive_ready_cycle_does_not_fabricate_a_win_or_loop_forever() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let mut g = synthetic(0, 9);
        g.test_spawn(0, 11, false, false).unwrap();
        let legal = g.legal().as_slice().to_vec();
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 7);
        p.choose(&g, 0, &legal);
        assert!(p.last_immediate_win.is_none());
    });
}

#[test]
fn real_card_tod_choice_and_goofy_challenge_are_winning_finishes() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let db = db();
        let filler = db.require("Hen Wen's Visions");
        let deck = vec![filler; 24];
        for (name, lore) in [("Tod - Playful Kit", 17), ("Goofy - Super Goof", 18)] {
            let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
            g.test_main(0);
            g.test_empty_hand(0);
            g.test_empty_hand(1);
            let slot = g.test_spawn(0, db.require(name), false, false).unwrap();
            if name.starts_with("Goofy") {
                g.test_spawn(1, db.require("Sergeant Tibbs - Courageous Cat"), true, false).unwrap();
            }
            g.test_lore(0, lore);
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 8);
            p.record = true;
            let line = finish(&mut g, &mut p, 0, 12);
            if name.starts_with("Goofy") { assert!(matches!(line[0], Move::Challenge { attacker, .. } if attacker == slot)); }
            else { assert_eq!(line[0], Move::Quest(slot)); }
        }
    });
}

#[test]
fn solver_reports_search_limits_instead_of_claiming_there_is_no_winning_turn() {
    on_stack(|| {
        use lorcana_planner::winning_turn::{winning_turn, WinningTurnConfig};
        let mut g = synthetic(0, 17);
        for _ in 0..3 { g.test_spawn(0, 1, false, false).unwrap(); }
        let legal = g.legal().as_slice().to_vec();
        let node_limited = winning_turn(&g, 0, &legal, WinningTurnConfig { max_nodes: 0, max_depth: 16 });
        assert!(!node_limited.proven());
        assert!(node_limited.node_limited);
        let depth_limited = winning_turn(&g, 0, &legal, WinningTurnConfig { max_nodes: 1024, max_depth: 1 });
        assert!(!depth_limited.proven());
        assert!(depth_limited.depth_limited);
        let enough = winning_turn(&g, 0, &legal, WinningTurnConfig { max_nodes: 1024, max_depth: 8 });
        assert!(enough.proven());
        assert_eq!(enough.sequence.len(), 3);
        assert!(enough.visited_nodes <= 1024);
    });
}

#[test]
fn solver_is_invariant_to_unknown_order_and_preserves_the_referee_state_and_rng() {
    on_stack(|| {
        use lorcana_engine::Rng;
        use lorcana_planner::winning_turn::{winning_turn, WinningTurnConfig};
        let db = fixture_db();
        let deck: Vec<u16> = (0..24).map(|i| (i % 4) as u16).collect();
        let mut a = Game::from_setup(db, [&deck, &deck], [&[3], &[1, 2]], 0);
        a.test_main(0);
        a.test_empty_hand(0);
        a.test_ink(0, 2);
        a.test_hand(0, 4);
        a.test_spawn(0, 1, false, false).unwrap();
        a.test_lore(0, 18);
        let mut b = a.clone();
        assert!(b.test_permute_unknown(0, &mut Rng::new(902), true));
        let legal = a.legal().as_slice().to_vec();
        assert_eq!(legal, b.legal().as_slice());
        let mut before = Vec::new();
        a.search_key(&mut before);
        let next_rng = a.seed_rng().next_u64();
        let x = winning_turn(&a, 0, &legal, WinningTurnConfig::default());
        let y = winning_turn(&b, 0, &legal, WinningTurnConfig::default());
        assert!(x.proven());
        assert_eq!(x.winning_indices, y.winning_indices);
        assert_eq!(x.sequence, y.sequence);
        let mut after = Vec::new();
        a.search_key(&mut after);
        assert_eq!(before, after);
        assert_eq!(a.seed_rng().next_u64(), next_rng);
    });
}

#[test]
fn stale_or_illegal_supplied_root_moves_are_never_a_certificate() {
    on_stack(|| {
        use lorcana_planner::winning_turn::{winning_turn, WinningTurnConfig};
        let mut g = synthetic(0, 18);
        let slot = g.test_spawn(0, 2, true, false).unwrap();
        let supplied = [Move::Activate { slot, ability: 0 }, Move::Quest(255)];
        let report = winning_turn(&g, 0, &supplied, WinningTurnConfig::default());
        assert!(!report.proven());
        assert!(report.winning_indices.is_empty());
        for wrong in [1, 2] {
            assert!(!winning_turn(&g, wrong, &supplied, WinningTurnConfig::default()).proven());
        }
    });
}

#[test]
fn reversible_no_progress_ability_cannot_postpone_a_proved_winning_setup_forever() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let mut g = synthetic(0, 17);
        g.test_ink(0, 1);
        let q = g.test_spawn(0, 1, false, false).unwrap();
        // This legal, free ready ability can be repeated. A DFS may discover
        // "ready 12 times, buff, quest"; recomputing that plan at every decision
        // must not cause the pilot to ready forever instead of taking the win.
        g.test_spawn(0, 11, false, false).unwrap();
        g.test_hand(0, 5);
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 17);
        p.record = true;
        let line = finish(&mut g, &mut p, 0, 8);
        assert_eq!(line.last(), Some(&Move::Quest(q)));
    });
}

#[test]
fn an_end_step_ability_win_is_taken_before_passing_to_the_opponent() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let mut g = synthetic(me, 19);
            g.test_spawn(me, 12, false, false).unwrap();
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 88);
            p.record = true;
            let line = finish(&mut g, &mut p, me, 4);
            assert_eq!(line, vec![Move::EndTurn]);
        }
    });
}

#[test]
fn seventeen_plain_quests_are_not_lost_to_the_old_sixteen_decision_bound() {
    on_stack(|| {
        use lorcana_planner::winning_turn::{winning_turn, WinningTurnConfig};
        let mut g = synthetic(0, 3);
        for _ in 0..17 { g.test_spawn(0, 1, false, false).unwrap(); }
        let legal = g.legal().as_slice().to_vec();
        let report = winning_turn(&g, 0, &legal, WinningTurnConfig::default());
        assert!(report.proven(), "a simple public quest sweep should fit the normal budget: {report:?}");
        assert_eq!(report.sequence.len(), 17);
        assert!(report.visited_nodes <= 1024);
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 89);
        p.record = true;
        let line = finish(&mut g, &mut p, 0, 18);
        assert_eq!(line.len(), 17);
    });
}

#[test]
fn opponent_controlled_choices_are_not_solved_as_if_the_opponent_were_us() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let mut g = synthetic(0, 18);
        g.test_ink(0, 1);
        g.test_hand(0, 13);
        g.test_hand(1, 0);
        let legal = g.legal().as_slice().to_vec();
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 98);
        p.choose(&g, 0, &legal);
        assert!(p.last_immediate_win.is_none(), "universal opponent-choice proofs are unsupported");
    });
}

#[test]
fn current_core_activated_and_action_lore_finishes_use_real_programs() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let db = db();
        let filler = db.require("Hen Wen's Visions");
        let deck = vec![filler; 24];
        for (name, starting_lore) in [("Source of the Vine", 19), ("Scout Ahead", 18)] {
            let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
            g.test_main(0);
            g.test_ink(0, 2);
            g.test_empty_hand(0);
            g.test_empty_hand(1);
            if name == "Source of the Vine" {
                g.test_spawn(0, db.require(name), false, false).unwrap();
            } else {
                g.test_hand(0, db.require(name));
                g.test_lore(1, 19);
            }
            g.test_lore(0, starting_lore);
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 111);
            p.record = true;
            let line = finish(&mut g, &mut p, 0, 8);
            if name == "Source of the Vine" { assert!(matches!(line[0], Move::Activate { .. })); }
            else { assert!(matches!(line[0], Move::Play { .. })); }
        }
    });
}

#[test]
fn current_core_next_stop_readies_a_challenge_combo_for_the_finish() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        let db = db();
        let filler = db.require("Hen Wen's Visions");
        let deck = vec![filler; 24];
        let mut g = Game::from_setup(db.clone(), [&deck, &deck], [&[], &[]], 0);
        g.test_main(0);
        g.test_ink(0, 2);
        g.test_empty_hand(0);
        g.test_empty_hand(1);
        let hook = g.test_spawn(0, db.require("Captain Hook - Conniving Pirate"), true, false).unwrap();
        let target = g.test_spawn(1, db.require("Sergeant Tibbs - Courageous Cat"), true, false).unwrap();
        g.test_hand(0, db.require("Next Stop, Olympus"));
        g.test_lore(0, 18);
        let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 113);
        p.record = true;
        let line = finish(&mut g, &mut p, 0, 12);
        assert!(matches!(line[0], Move::Play { .. }));
        assert!(line.iter().any(|m| *m == Move::Challenge { attacker: hook, defender: target }));
    });
}

#[test]
fn our_optional_defender_ability_can_finish_during_the_opponents_turn() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let active = 1 - me;
            let mut g = synthetic(active, 0);
            let defender = g.test_spawn(me, 14, true, false).unwrap();
            let attacker = g.test_spawn(active, 7, false, false).unwrap();
            g.test_lore(me, 18);
            let turn = g.turn();
            let challenge = Move::Challenge { attacker, defender };
            assert!(g.legal().as_slice().contains(&challenge));
            g.apply(challenge);
            assert_eq!(g.outcome(), Outcome::Ongoing);
            assert_eq!(g.active(), active);
            assert_eq!(g.to_move(), me, "the defender's controller chooses its own optional trigger");
            let mut p = AzPilot::new(&net, &enc, AzConfig { sims: 1, ..AzConfig::default() }, 118);
            p.record = true;
            let line = finish(&mut g, &mut p, me, 5);
            assert!(line.iter().all(|m| matches!(m, Move::Choose(_))));
            assert_eq!(g.active(), active, "the proof must not advance to our turn");
            assert_eq!(g.turn(), turn);
        }
    });
}
