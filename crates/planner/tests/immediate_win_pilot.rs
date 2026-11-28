//! A finishing quest must survive bad priors, tiny budgets and training exploration.
//! These are pilot regressions; the engine certificate has its own legality/privacy tests.
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use lorcana_engine::{db, Game, Move, Opening, Outcome, Rng};
use lorcana_planner::az::{move_dim, move_record, AzConfig, AzNet, AzPilot, Redeal, MOVES_V1, NET_FORMAT};
use lorcana_planner::cardnet_pilot;
use lorcana_planner::encode::Encoder;
use serde_json::json;

static SERIAL: AtomicU64 = AtomicU64::new(0);

fn on_stack(test: impl FnOnce() + Send + 'static) {
    std::thread::Builder::new().stack_size(32 * 1024 * 1024).spawn(test).unwrap().join().unwrap();
}

fn tmp() -> PathBuf {
    let path = Path::new(env!("CARGO_TARGET_TMPDIR")).join(format!(
        "immediate-win-pilot-{}-{}", std::process::id(), SERIAL.fetch_add(1, Ordering::Relaxed)));
    std::fs::create_dir_all(&path).unwrap();
    path
}

/// Deliberately wrong policy: EndTurn gets logit 100, every other move logit zero.
/// The tiny dense network is a public-format fixture, with no learned/artifact dependency.
fn pass_biased_net(enc: &Encoder) -> AzNet {
    let (d, md) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V1));
    let mut ua = vec![0.0f32; md];
    ua[16] = 100.0; // move-code kind 16 = EndTurn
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

fn position(me: u8, lore: i16) -> Game {
    let db = db();
    let card = db.get("Sergeant Tibbs - Courageous Cat").expect("pinned vanilla quester");
    let inks = db.cards[card as usize].inks;
    let deck: Vec<u16> = db.cards.iter().enumerate()
        .filter(|(_, c)| c.implemented && c.lab_ix != u16::MAX && c.inks == inks && c.max_copies >= 4)
        .take(15).flat_map(|(id, _)| std::iter::repeat(id as u16).take(4)).collect();
    assert_eq!(deck.len(), 60);
    let mut game = Game::begin(db, &deck, &deck, 940_321, Opening::Keep);
    game.test_main(me);
    game.test_lore(me, lore);
    game.test_spawn(me, card, false, false).unwrap();
    game
}

fn fingerprint(pilot: &AzPilot<'_>) -> Vec<u8> {
    let mut bytes = Vec::new();
    for d in &pilot.decisions {
        bytes.extend_from_slice(&d.root_value.to_bits().to_le_bytes());
        for x in &d.x { bytes.extend_from_slice(&x.to_bits().to_le_bytes()); }
        for (code, &visits) in d.codes.iter().zip(&d.visits) {
            bytes.extend_from_slice(&move_record(code, visits, MOVES_V1));
        }
    }
    bytes
}

#[test]
fn finishing_quest_overrides_an_end_turn_prior_and_records_the_winning_target() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let mut game = position(me, 19);
            let legal = game.legal().as_slice().to_vec();
            let cfg = AzConfig { sims: 2, ..AzConfig::default() };
            let mut unguarded = AzPilot::new(&net, &enc, cfg, 519);
            unguarded.immediate_win_guard = false;
            let original = unguarded.choose(&game, me, &legal);
            assert_eq!(legal[original], Move::EndTurn, "fixture must reproduce the old miss");
            let mut guarded = AzPilot::new(&net, &enc, cfg, 519);
            guarded.record = true;
            let pick = guarded.choose(&game, me, &legal);
            assert!(matches!(legal[pick], Move::Quest(_)));
            let audit = guarded.last_immediate_win.as_ref().expect("certified decision audit");
            assert_eq!((audit.original_pick, audit.selected_pick), (original, pick));
            assert!(audit.winning_indices.contains(&pick));
            assert_eq!(audit.policy_target, "one_hot_certified_finishing_quest_v1");
            assert!(audit.original_pick_visits > 0, "audit must retain the rejected pass's actual visits");
            assert_eq!(audit.search_winning_visits, 0, "the proof target must not masquerade as search visits");
            assert_eq!(guarded.immediate_wins.available, 1);
            assert_eq!(guarded.immediate_wins.overrides, 1);
            let d = guarded.decisions.last().expect("winning lesson must not be dropped");
            assert_eq!(d.root_value, 1.0);
            assert_eq!(d.visits.iter().map(|&n| u32::from(n)).sum::<u32>(), 60_000);
            assert_eq!(d.visits[0], 60_000);
            assert_eq!(d.codes[0].kind, 10, "the target must be a quest, not the rejected pass");
            game.apply(legal[pick]);
            assert_eq!(game.outcome(), Outcome::Win(me));
        }
    });
}

#[test]
fn zero_and_tiny_budgets_temperature_and_noise_cannot_discard_a_certified_win() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            for gumbel_m in [0, 4] {
                for sims in [0, 1, 2] {
                    for seed in 0..8 {
                        let mut game = position(me, 19);
                        let legal = game.legal().as_slice().to_vec();
                        let cfg = AzConfig { sims, gumbel_m, ..AzConfig::default() };
                        let mut pilot = AzPilot::new(&net, &enc, cfg, seed);
                        pilot.redeal = Redeal::Known;
                        pilot.record = true;
                        pilot.noise = true;
                        pilot.temp_moves = 1_000;
                        let pick = pilot.choose(&game, me, &legal);
                        let audit = pilot.last_immediate_win.as_ref().unwrap();
                        assert!(audit.winning_indices.contains(&pick), "seat={me}, gumbel={gumbel_m}, sims={sims}, seed={seed}");
                        if sims == 0 {
                            assert_eq!(audit.original_pick_visits, 0);
                            assert_eq!(audit.search_winning_visits, 0);
                        }
                        assert_eq!(pilot.immediate_wins.overrides + pilot.immediate_wins.already_winning_picks, 1);
                        let d = pilot.decisions.last().expect("even zero raw visits need a proof target");
                        assert_eq!(d.root_value, 1.0);
                        assert_eq!(d.visits[0], 60_000);
                        assert_eq!(d.visits.iter().filter(|&&v| v > 0).count(), 1);
                        game.apply(legal[pick]);
                        assert_eq!(game.outcome(), Outcome::Win(me));
                    }
                }
            }
        }
    });
}

#[test]
fn a_no_hit_guard_preserves_seeded_choices_searches_and_training_bytes() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for gumbel_m in [0, 4] {
            for me in 0..2 {
                let game = position(me, 9);
                let legal = game.legal().as_slice().to_vec();
                let cfg = AzConfig { sims: 8, gumbel_m, ..AzConfig::default() };
                let make = |enabled| {
                    let mut p = AzPilot::new(&net, &enc, cfg, 381);
                    p.immediate_win_guard = enabled;
                    p.redeal = Redeal::Known;
                    p.record = true;
                    p.noise = true;
                    p.temp_moves = 10;
                    p
                };
                let (mut off, mut on) = (make(false), make(true));
                assert_eq!(off.choose(&game, me, &legal), on.choose(&game, me, &legal));
                assert_eq!(off.searches, on.searches);
                assert_eq!(off.evals(), on.evals());
                assert_eq!(fingerprint(&off), fingerprint(&on));
                assert!(on.last_immediate_win.is_none());
                assert_eq!((off.immediate_wins.checked, on.immediate_wins.checked), (0, 1));
                assert_eq!(on.immediate_wins.available, 0);
            }
        }
    });
}

#[test]
fn certified_quest_is_invariant_to_unknown_hands_and_deck_order() {
    on_stack(|| {
        let enc = Encoder::v4();
        let net = pass_biased_net(&enc);
        for me in 0..2 {
            let game = position(me, 19);
            let mut hidden_twin = game.clone();
            assert!(hidden_twin.test_permute_unknown(me, &mut Rng::new(883), true), "fixture must really permute hidden cards");
            let legal = game.legal().as_slice().to_vec();
            assert_eq!(legal, hidden_twin.legal().as_slice());
            let cfg = AzConfig { sims: 2, ..AzConfig::default() };
            let (mut a, mut b) = (AzPilot::new(&net, &enc, cfg, 12), AzPilot::new(&net, &enc, cfg, 12));
            a.redeal = Redeal::Known;
            b.redeal = Redeal::Known;
            assert_eq!(a.choose(&game, me, &legal), b.choose(&hidden_twin, me, &legal));
            assert_eq!(a.last_immediate_win.as_ref().unwrap().winning_indices,
                       b.last_immediate_win.as_ref().unwrap().winning_indices);
        }
    });
}

#[test]
#[ignore = "requires IMMEDIATE_WIN_CARDNET and IMMEDIATE_WIN_ENCODER pinned local artifacts"]
fn cardnet_records_the_guarded_action_as_the_winning_training_move() {
    on_stack(|| {
        let net_path = PathBuf::from(std::env::var("IMMEDIATE_WIN_CARDNET").expect("set IMMEDIATE_WIN_CARDNET"));
        let enc_path = PathBuf::from(std::env::var("IMMEDIATE_WIN_ENCODER").expect("set IMMEDIATE_WIN_ENCODER"));
        let cp = cardnet_pilot::load_static(&net_path, &enc_path).unwrap();
        for me in 0..2 {
            for gumbel_m in [0, 4] {
                let mut game = position(me, 19);
                let legal = game.legal().as_slice().to_vec();
                let mut pilot = AzPilot::card(cp, AzConfig { sims: 1, gumbel_m, ..AzConfig::default() }, 67);
                pilot.record = true;
                pilot.noise = true;
                pilot.temp_moves = 100;
                let pick = pilot.choose(&game, me, &legal);
                let d = pilot.card_decisions.last_mut().expect("CardNet winning lesson");
                d.set_played(pick, false);
                assert_eq!(d.root_value, 1.0);
                assert_eq!(d.legal_index[d.played as usize] as usize, pick);
                assert_eq!(d.visits[d.played as usize], 60_000);
                assert_eq!(d.visits.iter().filter(|&&v| v > 0).count(), 1);
                game.apply(legal[pick]);
                assert_eq!(game.outcome(), Outcome::Win(me));
            }
        }
    });
}

#[test]
#[ignore = "requires IMMEDIATE_WIN_SMOKE_DIR containing completed engineering-only self-play output"]
fn completed_selfplay_proofs_join_the_actual_moves_and_serialized_cardnet_targets() {
    use std::collections::BTreeMap;
    use lorcana_planner::cardnet::record::{read_file, NO_MOVE};

    let dir = PathBuf::from(std::env::var("IMMEDIATE_WIN_SMOKE_DIR").expect("set IMMEDIATE_WIN_SMOKE_DIR"));
    let read_json = |name: &str| -> serde_json::Value {
        serde_json::from_str(&std::fs::read_to_string(dir.join(name)).unwrap()).unwrap()
    };
    let run = read_json("run.json");
    assert_eq!(run["made_by"], "immediate-win-safety-engineering-smoke", "read only the separately labelled engineering run");
    assert_eq!(run["search"]["immediate_win_guard"]["enabled"], true);
    assert!(run["search"]["immediate_win_guard"]["policy_target"].as_str().unwrap().contains("one_hot_certified"));
    let summary = read_json("summary.json");
    assert_eq!(summary["errors"], 0);
    assert_eq!(summary["ply_limit"], 0);
    assert_eq!(summary["verify_failed"], 0);
    let records = read_file(dir.join("obs-00.cnr")).unwrap();
    assert_eq!(records.len() as u64, summary["decisions_recorded"].as_u64().unwrap());
    let mut by_decision = BTreeMap::new();
    for record in &records {
        assert!(by_decision.insert((record.game, record.ply, record.mover), record).is_none(), "duplicate serialized decision");
    }
    let games: Vec<serde_json::Value> = std::fs::read_to_string(dir.join("games-00.jsonl")).unwrap()
        .lines().map(|line| serde_json::from_str(line).unwrap()).collect();
    assert_eq!(games.len() as u64, run["games"].as_u64().unwrap());
    let (mut proofs, mut recorded_proofs, mut overrides) = (0u64, 0u64, 0u64);
    for game in games {
        assert_eq!(game["verified"], true);
        assert_eq!(game["status"], "completed");
        let game_id = game["game"].as_u64().unwrap();
        for decision in game["immediate_win_guard"]["decisions"].as_array().unwrap() {
            proofs += 1;
            let mover = decision["mover"].as_u64().unwrap() as u8;
            let ply = decision["ply"].as_u64().unwrap() as u32;
            let proof = &decision["proof"];
            let selected = proof["selected_pick"].as_u64().unwrap();
            assert!(["one_hot_certified_finishing_quest_v1", "one_hot_certified_winning_turn_v2"].contains(&proof["policy_target"].as_str().unwrap()));
            assert!(proof["winning_indices"].as_array().unwrap().iter().any(|v| v.as_u64() == Some(selected)));
            assert_eq!(game["moves"][ply as usize].as_u64(), Some(selected), "proof must identify the move actually played");
            assert_eq!(game["winner"].as_u64(), Some(u64::from(mover)), "physical actor must win");
            if proof["original_pick"].as_u64() != Some(selected) { overrides += 1; }
            if decision["recorded"] != true { continue; }
            recorded_proofs += 1;
            let record = by_decision.get(&(game_id, ply, mover)).expect("recorded proof must have an actual binary record");
            assert_eq!((record.root_value, record.z), (1.0, 1.0));
            assert_ne!(record.played, NO_MOVE);
            let played = usize::from(record.played);
            assert!(played < record.moves.len());
            if proof["proof_kind"] == "finishing_quest" { assert_eq!(record.moves[played].kind, 10, "a finishing quest record must store a quest"); }
            assert_eq!(record.visits[played], 60_000);
            assert_eq!(record.visits.iter().filter(|&&n| n > 0).count(), 1);
            assert_eq!(record.visits.iter().map(|&n| u64::from(n)).sum::<u64>(), 60_000);
        }
    }
    assert!(recorded_proofs > 0, "smoke output must actually exercise proof training targets");
    assert_eq!(recorded_proofs, proofs, "this smoke fixture records every certified finish");
    assert_eq!(proofs, summary["immediate_win_guard"]["available"].as_u64().unwrap());
    assert_eq!(overrides, summary["immediate_win_guard"]["overrides"].as_u64().unwrap());
}
