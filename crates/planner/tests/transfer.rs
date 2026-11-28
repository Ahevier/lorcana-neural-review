//! The transfer measurements and experience counts (docs/CARDNET.md 9.3, 9.5.2, 9.6; crates/planner/src/transfer.rs,
//! src/experience.rs, bins scenario_suite --transfer, transfer_compare, transfer_regress, cardnet_counts):
//! * the blind-spot rule: which teacher labels prefer X reliably, the 10% prior bound, and a transfer line's fields;
//! * the paired comparison on fixture rows: ABOVE / BELOW / NOT SHOWN by pair and by combination, counts, a fixed seed;
//! * the regression flags: a drop beyond twice its noise is flagged, by pair within a combination and by combination
//!   overall;
//! * the kept list: its round trip, and a changed pair refused;
//! * the experience counts on synthetic records: opportunities, attempts, visit shares, the absent contrast, per-card
//!   thresholds, self reads, origins, reads not counted;
//! * the bins: scenario_suite --transfer writes the kept list and the transfer files, --kept rebuilds the same pairs
//!   and results, the final set needs --open-final; transfer_compare, transfer_regress and cardnet_counts run.

use std::path::{Path, PathBuf};
use std::process::{Command, Output};

use lorcana_engine::{db, Rng};
use lorcana_planner::az::{move_dim, MOVES_V4, NET_FORMAT};
use lorcana_planner::cardnet::obs::{D_DAMAGE, D_READY, D_TYPE_CHARACTER, D_UNDER, N_SCALARS, Z_DISCARD_ME};
use lorcana_planner::cardnet::record::{self, ObsRecord, Origin, NO_MOVE};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{CardIx, Entity, MoveObs, Obs, ENTITY_DYN, NO_CARD, NO_ENTITY};
use lorcana_planner::encode::Encoder;
use lorcana_planner::experience::{Counts, MechTable};
use lorcana_planner::scenarios::harness::{PairResult, SideRun};
use lorcana_planner::scenarios::{self, Catalog, Family};
use lorcana_planner::teacher::{Label, Teaching};
use lorcana_planner::transfer::{self, Kept, KeptPair, Row};
use serde_json::{json, Value};

const ENCODER: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/data/encoder-v4.json");
const STUB_MECHANISMS: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/tests/data/combos/mechanisms.json");
const STUB_SPLIT: &str = include_str!("data/combos/split.json");

fn tmp(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn ok(o: Output) -> Output {
    assert!(o.status.success(), "status {}\nstdout:\n{}\nstderr:\n{}", o.status, String::from_utf8_lossy(&o.stdout), String::from_utf8_lossy(&o.stderr));
    o
}

// ------------------------------------------------------------------ the blind-spot rule
#[test]
fn the_blind_spot_rule() {
    // reliably prefers X: reliable or target_disagrees (a reliable gap whose pruned target trails it), with a positive gap
    for (label, gap, want) in [
        (Label::Reliable, 0.2, true),
        (Label::TargetDisagrees, 0.2, true),
        (Label::Reliable, -0.2, false),
        (Label::Reliable, 0.0, false),
        (Label::Unsure, 0.4, false),
        (Label::SmallGap, 0.04, false),
        (Label::Saturated, 0.3, false),
        (Label::OneSided, 0.0, false),
    ] {
        assert_eq!(transfer::teacher_prefers_x(label, gap), want, "{label:?} gap {gap}");
    }
    // the prior on X at the X side under 10%
    assert!(transfer::blind_spot(true, 0.0999));
    assert!(transfer::blind_spot(true, 0.0));
    assert!(!transfer::blind_spot(true, 0.10));
    assert!(!transfer::blind_spot(true, 0.6));
    assert!(!transfer::blind_spot(false, 0.01));
}

fn side(px: f64, py: f64, value: f64) -> SideRun {
    SideRun { pref: px - py, px, py, in_x: 0.0, in_y: 0.0, value, chosen: Vec::new() }
}

fn result(id: &str, x_side: usize, sides: [SideRun; 2]) -> PairResult {
    let (xs, os) = (x_side, 1 - x_side);
    PairResult { id: id.into(), family: Family::Copy, recipe: "r".into(), held_out: false, x_side, flip: false, shift: sides[xs].pref - sides[os].pref,
                 decision: sides[xs].in_x - sides[os].in_x, sides, same_position: None, same_inputs: None, combo: None }
}

fn teaching(label: Label, gap: f32, value: f32) -> Teaching {
    Teaching { me: 0, legal: Vec::new(), candidates: Vec::new(), d: vec![gap; 4], gap, se: 0.01, label, visits: Vec::new(), target: Vec::new(), value,
               searched_value: value, net_value: value, evals: 0, unmatched: 0 }
}

#[test]
fn a_transfer_line_records_the_prior_the_teacher_and_the_blind_spot() {
    let cat = Catalog::new(db(), &CardTokens::builtin());
    let (scs, _) = scenarios::generate(&cat, &[Family::Copy, Family::Counted], 4, 20_261_124);
    let sc = scs.iter().find(|s| s.x_side == 1).or(scs.first()).expect("a pair");
    let (xs, os) = (sc.x_side, 1 - sc.x_side);
    let mut prior_sides = [side(0.5, 0.1, 0.2), side(0.5, 0.1, -0.3)];
    prior_sides[xs] = side(0.04, 0.6, 0.2);
    prior_sides[os] = side(0.02, 0.7, -0.3);
    let prior = result(&sc.id, xs, prior_sides);
    let run = result(&sc.id, xs, [side(0.3, 0.5, 0.0), side(0.3, 0.5, 0.0)]);
    let good: Result<Teaching, String> = Ok(teaching(Label::TargetDisagrees, 0.3, 0.1));
    let other: Result<Teaching, String> = Ok(teaching(Label::Unsure, -0.05, 0.4));
    let mut teach = [&other, &other];
    teach[xs] = &good;
    let j = transfer::row_json("net", sc, &run, &prior, teach, "own", &Value::Null);
    let r = Row::from_json(&j).unwrap();
    assert_eq!(r.prior_x, Some(0.04));
    assert_eq!(r.teacher_prefers_x, Some(true));
    assert_eq!(r.blind_spot, Some(true), "the teacher prefers X, the prior on X is 4%");
    assert!((j["prior"]["x_ab"].as_f64().unwrap() - (prior.sides[0].px - prior.sides[1].px)).abs() < 1e-12);
    assert!((j["prior"]["value_ab"].as_f64().unwrap() - (prior.sides[0].value - prior.sides[1].value)).abs() < 1e-12);
    let tv = if xs == 0 { 0.1 - 0.4 } else { 0.4 - 0.1 };
    assert!((j["teacher"]["value_ab"].as_f64().unwrap() - tv).abs() < 1e-6, "the teacher's values, A minus B");
    assert_eq!(j["teacher"]["x_side_label"], "target_disagrees");
    // the same prior on X at 12%: no blind spot
    let mut p2 = prior.clone();
    p2.sides[xs].px = 0.12;
    let r2 = Row::from_json(&transfer::row_json("net", sc, &run, &p2, teach, "own", &Value::Null)).unwrap();
    assert_eq!(r2.blind_spot, Some(false));
    // no teaching on the X side: no reading
    let missing: Result<Teaching, String> = Err("too many candidates".into());
    let mut t3 = [&other, &other];
    t3[xs] = &missing;
    let j3 = transfer::row_json("net", sc, &run, &prior, t3, "own", &Value::Null);
    assert_eq!(j3["blind_spot"], Value::Null);
    assert_eq!(Row::from_json(&j3).unwrap().blind_spot, None);
}

// ------------------------------------------------------------------ comparisons on fixtures
/// A fixture row: pair `i` of combination `c`.
fn row(c: usize, i: usize, ed: bool, dec: bool, blind: Option<bool>, prior: f64) -> Row {
    Row {
        id: format!("c{c}/p{i}"),
        family: format!("combo{c}"),
        kind: if i % 2 == 0 { "help".into() } else { "waste".into() },
        set: "validation".into(),
        expected_direction: ed,
        decision_expected: dec,
        shift: if ed { 0.1 } else { -0.1 },
        decision: if dec { 0.5 } else { 0.0 },
        blind_spot: blind,
        teacher_prefers_x: blind.map(|_| true),
        prior_x: Some(prior),
        ..Row::default()
    }
}

#[test]
fn the_percentile_is_numpys_linear_interpolation() {
    let v = [1.0, 2.0, 3.0, 4.0];
    assert!((transfer::percentile(&v, 2.5) - 1.075).abs() < 1e-12);
    assert!((transfer::percentile(&v, 97.5) - 3.925).abs() < 1e-12);
    assert!((transfer::percentile(&v, 50.0) - 2.5).abs() < 1e-12);
    assert_eq!(transfer::percentile(&[7.0], 2.5), 7.0);
    assert_eq!(transfer::verdict(0.01, 0.2), "ABOVE");
    assert_eq!(transfer::verdict(-0.2, -0.01), "BELOW");
    assert_eq!(transfer::verdict(-0.01, 0.2), "NOT SHOWN");
    assert_eq!(transfer::verdict(f64::NAN, f64::NAN), "NOT SHOWN");
}

#[test]
fn the_paired_comparison_on_fixtures() {
    // 8 combinations x 6 pairs; A moves in the expected direction everywhere, B nowhere; A has blind spots on 2 pairs
    // of every combination, B on none
    let a: Vec<Row> = (0..8).flat_map(|c| (0..6).map(move |i| row(c, i, true, i < 3, Some(i < 2), 0.3))).collect();
    let b: Vec<Row> = (0..8).flat_map(|c| (0..6).map(move |i| row(c, i, false, i < 3, Some(false), 0.3))).collect();
    let v = transfer::compare(&a, &b, 2000, 20_261_124);
    assert_eq!(v["pairs"], 48);
    let ed = &v["overall"]["expected_direction"];
    assert_eq!(ed["verdict"], "ABOVE");
    assert_eq!(ed["verdict_combinations"], "ABOVE");
    assert!((ed["difference"].as_f64().unwrap() - 1.0).abs() < 1e-12);
    assert_eq!((ed["count_a"].as_u64(), ed["count_b"].as_u64()), (Some(48), Some(0)));
    // the same decisions: no difference, NOT SHOWN
    let dec = &v["overall"]["decision"];
    assert_eq!(dec["verdict"], "NOT SHOWN");
    assert_eq!(dec["difference"].as_f64(), Some(0.0));
    // blind spots: more in A (16 against 0)
    let bl = &v["overall"]["blind_spot"];
    assert_eq!((bl["count_a"].as_u64(), bl["count_b"].as_u64()), (Some(16), Some(0)));
    assert_eq!(bl["verdict"], "ABOVE");
    // B against A: BELOW
    let w = transfer::compare(&b, &a, 2000, 20_261_124);
    assert_eq!(w["overall"]["expected_direction"]["verdict"], "BELOW");
    assert_eq!(w["overall"]["blind_spot"]["verdict"], "BELOW");
    // per kind as well
    assert_eq!(v["kinds"]["help"]["expected_direction"]["pairs"], 24);
    // reproducible: the same seed, the same intervals
    assert_eq!(transfer::compare(&a, &b, 2000, 20_261_124), v);
    // pairs only one file holds are left out
    let v2 = transfer::compare(&a, &b[..40], 500, 1);
    assert_eq!((v2["pairs"].as_u64(), v2["only_a"].as_u64(), v2["only_b"].as_u64()), (Some(40), Some(8), Some(0)));
    // one pair: no verdict
    let v1 = transfer::compare(&a[..1], &b[..1], 500, 1);
    assert_eq!(v1["overall"]["expected_direction"]["verdict"], "NOT SHOWN");
}

#[test]
fn clustered_pairs_widen_the_interval_by_combination() {
    // A differs from B on every pair of combinations 0-3 and on none of 4-7: by pair the difference (0.5) is clear, by
    // combination the four combinations that differ could be any number of the eight
    let a: Vec<Row> = (0..8).flat_map(|c| (0..10).map(move |i| row(c, i, c < 4, false, None, 0.3))).collect();
    let b: Vec<Row> = (0..8).flat_map(|c| (0..10).map(move |i| row(c, i, false, false, None, 0.3))).collect();
    let v = transfer::compare(&a, &b, 2000, 7);
    let ed = &v["overall"]["expected_direction"];
    let w = |k: &str| ed[k][1].as_f64().unwrap() - ed[k][0].as_f64().unwrap();
    assert!(w("interval95_combinations") > w("interval95") + 0.2, "by combination {:?} vs by pair {:?}", ed["interval95_combinations"], ed["interval95"]);
    assert_eq!(ed["verdict"], "ABOVE");
    assert_eq!(ed["combinations"], 8);
    // a summary carries both intervals, and none by combination for one combination
    let s = transfer::summarize(&a, 2000, 7);
    assert_eq!(s["overall"]["pairs"], 80);
    assert_eq!(s["overall"]["combinations"], 8);
    assert!((s["overall"]["expected_direction_rate"].as_f64().unwrap() - 0.5).abs() < 1e-12);
    assert!(s["overall"]["expected_direction_ci95_combinations"][0].as_f64().is_some());
    assert_eq!(s["combinations"]["combo0"]["expected_direction_ci95_combinations"][0], Value::Null);
    // three combinations: no interval by combination (a ninth of the resamples repeat one combination)
    let three: Vec<Row> = a.iter().filter(|r| ["combo0", "combo1", "combo4"].contains(&r.family.as_str())).cloned().collect();
    let t = transfer::summarize(&three, 2000, 7);
    assert_eq!(t["overall"]["combinations"], 3);
    assert_eq!(t["overall"]["expected_direction_ci95_combinations"][0], Value::Null);
    assert!(t["overall"]["expected_direction_ci95"][0].as_f64().is_some());
    let c3 = transfer::compare(&three, &b.iter().filter(|r| ["combo0", "combo1", "combo4"].contains(&r.family.as_str())).cloned().collect::<Vec<_>>(), 500, 7);
    assert_eq!(c3["overall"]["expected_direction"]["verdict_combinations"], "NOT SHOWN");
    assert_eq!(s["combinations"]["combo0"]["pairs"], 10);
    assert_eq!(s["kinds"]["help"]["pairs"], 40);
}

#[test]
fn a_results_file_reads_back_as_rows() {
    let dir = tmp("transfer_rows");
    let p = dir.join("transfer-x.jsonl");
    let lines = [
        json!({"id": "a", "family": "damage.every>damaged:opponent>banish.every.selector@now", "kind": "help", "set": "reported", "held_out": true,
               "shift": 0.2, "decision": 0.5, "expected_direction": true, "decision_expected": true,
               "prior": {"x_side": 0.06, "other_side": 0.02, "shift": 0.01, "x_ab": 0.04, "value_ab": 0.3},
               "teacher": {"prefers_x": true, "x_side_gap": 0.4, "value_ab": 0.5}, "blind_spot": true,
               "combo": {"prop": "damaged", "side": "opponent", "reader": "quant=every;verb=banish;via=selector", "set": "reported"}}),
        json!({"id": "b", "family": "families-copy", "recipe": "quest", "shift": -0.1, "decision": 0.0, "expected_direction": false,
               "decision_expected": false, "blind_spot": null}),
    ];
    std::fs::write(&p, lines.iter().map(|l| l.to_string() + "\n").collect::<String>()).unwrap();
    let rows = transfer::read_rows(&p).unwrap();
    assert_eq!(rows.len(), 2);
    assert_eq!(rows[0].reader.as_deref(), Some("banish.every.selector"), "the reader from the combination's key");
    assert_eq!((rows[0].prior_x, rows[0].blind_spot, rows[0].held_out), (Some(0.06), Some(true), true));
    assert_eq!((rows[1].kind.as_str(), rows[1].blind_spot, rows[1].reader.as_deref()), ("quest", None, None));
    assert_eq!(transfer::reader_of_key("damage.every>damaged:opponent>banish.every.selector@next").as_deref(), Some("banish.every.selector"));
    assert_eq!(transfer::reader_of_key("copy"), None);
    let _ = std::fs::remove_dir_all(&dir);
}

// ------------------------------------------------------------------ regressions
#[test]
fn regressions_are_flagged_beyond_their_noise() {
    // four combinations of 6 pairs; at m3 combination 0 loses the expected direction on every pair and gains blind
    // spots; combination 1 loses it on one pair only (within its noise)
    let base = |c: usize, i: usize| row(c, i, true, true, Some(false), 0.4);
    let m1: Vec<Row> = (0..4).flat_map(|c| (0..6).map(move |i| base(c, i))).collect();
    let m2 = m1.clone();
    let m3: Vec<Row> = (0..4)
        .flat_map(|c| {
            (0..6).map(move |i| match c {
                0 => row(c, i, false, true, Some(true), 0.4),
                1 if i == 0 => row(c, i, false, true, Some(false), 0.4),
                _ => base(c, i),
            })
        })
        .collect();
    let v = transfer::regressions(&[("m1".into(), m1), ("m2".into(), m2), ("m3".into(), m3)]);
    let flags = v["flags"].as_array().unwrap();
    let has = |g: &str, m: &str| flags.iter().any(|f| f["group"] == g && f["metric"] == m && f["milestone"] == "m3");
    assert!(has("combo0", "expected_direction"), "{flags:?}");
    assert!(has("combo0", "blind_spot"), "blind spots rising is a regression: {flags:?}");
    assert!(!has("combo1", "expected_direction"), "one pair of six is within the noise");
    assert!(!has("combo0", "decision") && !has("combo2", "expected_direction"));
    // overall the noise is by combination: one combination of four falling is not beyond twice its standard error
    assert!(!has("overall", "expected_direction"), "{flags:?}");
    let f = flags.iter().find(|f| f["group"] == "combo0" && f["metric"] == "expected_direction").unwrap();
    assert_eq!((f["best"].as_f64(), f["value"].as_f64(), f["best_at"].as_str()), (Some(1.0), Some(0.0), Some("m1")));
    assert_eq!(f["noise_by"], "pair");
    // every combination falling: flagged overall too
    let all_down: Vec<Row> = (0..4).flat_map(|c| (0..6).map(move |i| row(c, i, i == 5, true, Some(false), 0.4))).collect();
    let up: Vec<Row> = (0..4).flat_map(|c| (0..6).map(move |i| base(c, i))).collect();
    let v2 = transfer::regressions(&[("a".into(), up), ("b".into(), all_down)]);
    assert!(v2["flags"].as_array().unwrap().iter().any(|f| f["group"] == "overall" && f["metric"] == "expected_direction" && f["noise_by"] == "combination"));
    // a value rising is never flagged, nor anything at the first milestone
    let v3 = transfer::regressions(&[("a".into(), v2_rows_down()), ("b".into(), (0..4).flat_map(|c| (0..6).map(move |i| base(c, i))).collect())]);
    assert!(v3["flags"].as_array().unwrap().iter().all(|f| f["metric"] != "expected_direction"));
}

fn v2_rows_down() -> Vec<Row> {
    (0..4).flat_map(|c| (0..6).map(move |i| row(c, i, false, true, Some(false), 0.4))).collect()
}

// ------------------------------------------------------------------ the kept list
#[test]
fn the_kept_list_round_trips_and_refuses_a_changed_pair() {
    let cat = Catalog::new(db(), &CardTokens::builtin());
    let (scs, _) = scenarios::generate(&cat, &[Family::Copy], 2, 20_261_124);
    let mut sc = scs[0].clone();
    sc.a.test_lore(sc.me, 7);
    sc.b.test_lore(sc.me, 7);
    let p = KeptPair::of(&sc, json!({"keep": true}));
    assert_eq!(p.lore[0].0, 7);
    let k = Kept { source: json!({"kind": "families"}), balance: json!("none"), reference: Value::Null, generated: 2, pairs: vec![p.clone()], dropped: vec![] };
    assert_eq!(Kept::from_json(&k.to_json()).unwrap(), k);
    // a fresh copy restored to the kept lore matches; one whose position changed does not
    let mut fresh = scs[0].clone();
    p.restore(&mut fresh).unwrap();
    assert_eq!(transfer::fingerprint(&fresh), p.fingerprint);
    let mut other = scs[1].clone();
    other.id = scs[0].id.clone();
    assert!(p.restore(&mut other).is_err() || transfer::fingerprint(&scs[1]) == transfer::fingerprint(&scs[0]));
    assert!(Kept::from_json(&json!({"format": "something else"})).is_err());
}

// ------------------------------------------------------------------ experience counts on synthetic records
const MECHS: &str = r#"{"format": "lorcana-mechanisms/1", "cards": [
  {"label": "Prince Phillip - Vanquisher of Foes", "abilities": [{"index": 0, "use": "cast", "reads": [
     {"prop": "damaged", "side": "opponent", "type": "Character", "quant": "every", "verb": "banish", "via": "selector"}]}], "keywords": []},
  {"label": "Luisa Madrigal - Confident Climber", "abilities": [{"index": 0, "use": "activate", "reads": [
     {"prop": "damaged", "side": "self", "type": "Character", "quant": "self", "verb": "move_damage", "via": "condition", "cmp": "ge", "value": 3}]}], "keywords": []},
  {"label": "Dante - Loyal Alebrije", "abilities": [{"index": 0, "use": "static", "reads": [
     {"prop": "discard", "side": "own", "type": "card", "quant": "count", "verb": "apply", "via": "condition", "cmp": "ge", "value": 3}]}], "keywords": []},
  {"label": "Dash Parr & Violet Parr - Super Siblings", "abilities": [{"index": 0, "use": "quest", "reads": [
     {"prop": "under", "side": "self", "type": "Character", "quant": "count", "verb": "draw", "via": "amount"}]}], "keywords": []},
  {"label": "Gigi - Best in Snow", "abilities": [{"index": 0, "use": "static", "reads": [
     {"prop": "damaged", "side": "self", "type": "Character", "quant": "self", "verb": "apply", "via": "condition", "negated": true}]}], "keywords": []},
  {"label": "Bambi - Ethereal Fawn", "abilities": [{"index": 0, "use": "trigger:exerted", "reads": [
     {"prop": "exerted", "side": "self", "type": "Character", "quant": "event", "verb": "to_hand", "via": "condition", "event": "exerted"}]}], "keywords": []},
  {"label": "Dolores Madrigal - Easy Listener", "abilities": [{"index": 0, "use": "cast", "reads": [
     {"prop": "exerted", "side": "opponent", "type": "Character", "quant": "exists", "verb": "draw", "via": "condition", "cmp": "ge", "value": 1}]}], "keywords": []},
  {"label": "The Black Cauldron", "abilities": [{"index": 0, "use": "activate", "reads": [
     {"prop": "discard", "side": "own", "type": "Character", "quant": "chosen", "verb": "put_under", "via": "selector"}]},
     {"index": 1, "use": "activate", "reads": [
     {"prop": "under", "side": "own", "type": "Character", "quant": "every", "verb": "play", "via": "selector"}]}], "keywords": []}
]}"#;

fn ix(tokens: &CardTokens, label: &str) -> CardIx {
    tokens.labels.iter().position(|l| l == label).unwrap_or_else(|| panic!("{label}")) as CardIx
}

fn entity(card: CardIx, mine: bool, damage: u8, ready: bool, under: u8) -> Entity {
    let mut d = [0f32; ENTITY_DYN];
    d[D_TYPE_CHARACTER] = 1.0;
    d[D_READY] = if ready { 1.0 } else { 0.0 };
    d[D_DAMAGE] = record::half(f32::from(damage) / 10.0);
    d[D_UNDER] = record::half(f32::from(under) / 5.0);
    Entity { card, mine, at: NO_ENTITY, under: Vec::new(), dyn_: d }
}

fn mv(kind: u8, card: CardIx, actor: u16, target: u16) -> MoveObs {
    MoveObs { kind, cards: [card, NO_CARD, NO_CARD, NO_CARD, NO_CARD], actor, target, nums: vec![0.0; 8] }
}

fn rec(entities: Vec<Entity>, discard: Vec<CardIx>, moves: Vec<MoveObs>, visits: Vec<u16>, played: u16, origin: Origin) -> ObsRecord {
    let mut zones: [Vec<CardIx>; 5] = Default::default();
    zones[Z_DISCARD_ME] = discard;
    let legal = moves.len() as u16;
    ObsRecord { game: 1, ply: 3, mover: 0, legal, root_value: 0.0, z: 0.0, played, origin,
                obs: Obs { scalars: vec![0.0; N_SCALARS], entities, zones, known: vec![], pending: vec![], resolving: None, picked: vec![] , effects: None }, moves, visits }
}

#[test]
fn experience_counts_on_synthetic_records() {
    let tokens = CardTokens::builtin();
    let cat = Catalog::new(db(), &tokens);
    let t = MechTable::parse(MECHS, &tokens, &cat).unwrap();
    // counted: Phillip's, Luisa's, Dante's, Dash's, Dolores's and the Cauldron's two reads; not counted: Gigi's (negated)
    // and Bambi's (an event)
    assert_eq!(t.keys.len(), 7, "{:?}", t.keys.keys().collect::<Vec<_>>());
    assert!(t.not_counted.keys().any(|k| k.starts_with("flagged")) && t.not_counted.keys().any(|k| k.starts_with("an event read")));
    let (phillip, luisa, dante, dash, dolores, filler) = (ix(&tokens, "Prince Phillip - Vanquisher of Foes"), ix(&tokens, "Luisa Madrigal - Confident Climber"),
        ix(&tokens, "Dante - Loyal Alebrije"), ix(&tokens, "Dash Parr & Violet Parr - Super Siblings"), ix(&tokens, "Dolores Madrigal - Easy Listener"),
        ix(&tokens, "Mickey Mouse - True Friend"));
    let p_key = "damaged:opponent>banish.every.selector";
    let mut c = Counts::default();
    // 1. an opposing damaged character, Phillip castable and cast: an opportunity and an attempt, visits 30 of 100
    c.add(&t, &rec(vec![entity(filler, false, 2, true, 0)], vec![], vec![mv(16, NO_CARD, NO_ENTITY, NO_ENTITY), mv(3, phillip, NO_ENTITY, NO_ENTITY)],
                   vec![70, 30], 1, Origin::SelfPlay), &tokens.labels);
    // 2. the same, but ending the turn: an opportunity, no attempt, visits 10 of 100
    c.add(&t, &rec(vec![entity(filler, false, 1, true, 0)], vec![], vec![mv(16, NO_CARD, NO_ENTITY, NO_ENTITY), mv(3, phillip, NO_ENTITY, NO_ENTITY)],
                   vec![90, 10], 0, Origin::SelfPlay), &tokens.labels);
    // 3. no damaged opposing character (one of mine is damaged): absent, attempted
    c.add(&t, &rec(vec![entity(filler, false, 0, true, 0), entity(filler, true, 3, true, 0)], vec![],
                   vec![mv(3, phillip, NO_ENTITY, NO_ENTITY), mv(16, NO_CARD, NO_ENTITY, NO_ENTITY)], vec![60, 40], 0, Origin::SelfPlay), &tokens.labels);
    // 4. practice: an opportunity, no attempt counted (practice plays no move)
    c.add(&t, &rec(vec![entity(filler, false, 2, true, 0)], vec![], vec![mv(3, phillip, NO_ENTITY, NO_ENTITY), mv(16, NO_CARD, NO_ENTITY, NO_ENTITY)],
                   vec![50, 50], NO_MOVE, Origin::Practice), &tokens.labels);
    let per = &c.keys[p_key];
    let (sp, pr) = (&per[Origin::SelfPlay as usize], &per[Origin::Practice as usize]);
    assert_eq!((sp.opportunities, sp.attempts, sp.absent, sp.absent_attempts), (2, 1, 1, 1));
    assert!((sp.share_sum - 0.4).abs() < 1e-9, "visit shares 0.3 + 0.1");
    assert_eq!((sp.visits_on, sp.visits_all), (40, 200));
    assert_eq!((pr.opportunities, pr.attempts), (1, 0));
    // Luisa: activated with 2 damage (below her threshold of 3) then with 3
    let luisa_key = "damaged:self>move_damage.self.condition";
    for (dmg, played) in [(2u8, 0u16), (3, 0)] {
        c.add(&t, &rec(vec![entity(luisa, true, dmg, true, 0)], vec![], vec![mv(13, luisa, 0, NO_ENTITY), mv(16, NO_CARD, NO_ENTITY, NO_ENTITY)],
                       vec![5, 5], played, Origin::SelfPlay), &tokens.labels);
    }
    let lu = &c.keys[luisa_key][0];
    assert_eq!((lu.opportunities, lu.attempts, lu.absent, lu.absent_attempts), (1, 1, 1, 1), "the threshold is on the card's own damage");
    // Dante: cast with 2 cards in the discard (below 3), then with 3
    let dante_key = "discard:own>apply.count.condition";
    for n in [2usize, 3] {
        c.add(&t, &rec(vec![], vec![filler; n], vec![mv(3, dante, NO_ENTITY, NO_ENTITY)], vec![8], 0, Origin::Assisted), &tokens.labels);
    }
    let da = &c.keys[dante_key][Origin::Assisted as usize];
    assert_eq!((da.opportunities, da.absent), (1, 1));
    // Dash: questing with cards under it (its actor), and without
    let dash_key = "under:self>draw.count.amount";
    for under in [0u8, 2] {
        c.add(&t, &rec(vec![entity(dash, true, 0, true, under)], vec![], vec![mv(10, dash, 0, NO_ENTITY)], vec![12], 0, Origin::SelfPlay), &tokens.labels);
    }
    let du = &c.keys[dash_key][0];
    assert_eq!((du.opportunities, du.absent, du.attempts), (1, 1, 1));
    // Dolores: an exerted opposing character exists, and then none
    let dol_key = "exerted:opponent>draw.exists.condition";
    for ready in [false, true] {
        c.add(&t, &rec(vec![entity(filler, false, 0, ready, 0)], vec![], vec![mv(3, dolores, NO_ENTITY, NO_ENTITY)], vec![4], 0, Origin::SelfPlay),
              &tokens.labels);
    }
    let dol = &c.keys[dol_key][0];
    assert_eq!((dol.opportunities, dol.absent), (1, 1));
    // The Black Cauldron's two activated abilities are the engine's lab abilities 160 and 161 (the usable ones in the
    // card's order): with both offered each move is its own ability's; with one offered it is counted for both
    let cauldron = ix(&tokens, "The Black Cauldron");
    let act = |lab: u8| MoveObs { nums: { let mut v = vec![0.0f32; 8]; v[4] = record::half(f32::from(lab) / 4.0); v }, ..mv(13, cauldron, 0, NO_ENTITY) };
    let (dk, uk) = ("discard:own>put_under.chosen.selector", "under:own>play.every.selector");
    let mut cc = Counts::default();
    // both offered, the discard holds a character, nothing is under anything: the first is an opportunity, the second absent
    cc.add(&t, &rec(vec![entity(cauldron, true, 0, true, 0)], vec![filler], vec![act(160), act(161)], vec![6, 4], 0, Origin::SelfPlay), &tokens.labels);
    assert_eq!((cc.keys[dk][0].opportunities, cc.keys[dk][0].attempts, cc.keys[dk][0].visits_on), (1, 1, 6));
    assert_eq!((cc.keys[uk][0].opportunities, cc.keys[uk][0].absent, cc.ambiguous_activations), (0, 1, 0));
    // one offered: ambiguous, counted for both abilities
    let mut c1 = Counts::default();
    c1.add(&t, &rec(vec![entity(cauldron, true, 0, true, 0)], vec![filler], vec![act(160)], vec![5], 0, Origin::SelfPlay), &tokens.labels);
    assert_eq!((c1.keys[dk][0].opportunities, c1.keys[uk][0].absent, c1.ambiguous_activations), (1, 1, 2));
    // a move of another kind (inking Phillip) uses no ability
    let before = c.keys[p_key][0].clone();
    c.add(&t, &rec(vec![entity(filler, false, 2, true, 0)], vec![], vec![mv(1, phillip, NO_ENTITY, NO_ENTITY)], vec![3], 0, Origin::SelfPlay), &tokens.labels);
    assert_eq!(c.keys[p_key][0], before, "inking a card does not use its ability");
    // the report: per key and per property, by origin; success not yet measured; excluded cards marked
    let excluded = std::collections::BTreeSet::from(["Prince Phillip - Vanquisher of Foes".to_string()]);
    let j = c.to_json(&t, &excluded);
    assert_eq!(j["mechanisms"][p_key]["by_origin"]["selfplay"]["opportunities"], 2);
    assert_eq!(j["mechanisms"][p_key]["by_origin"]["practice"]["attempts"], Value::Null);
    assert_eq!(j["mechanisms"][p_key]["all"]["opportunities"], 3);
    assert_eq!(j["mechanisms"][p_key]["cards_excluded_by_split"], json!(["Prince Phillip - Vanquisher of Foes"]));
    assert_eq!(j["mechanisms"][p_key]["top_cards"][0]["card"], "Prince Phillip - Vanquisher of Foes");
    assert_eq!(j["mechanisms"][p_key]["all"]["attempts_successful"], Value::Null);
    assert!(j["success"].as_str().unwrap().starts_with("not yet measured"));
    assert!(j["properties"]["damaged"]["all"]["opportunities"].as_u64().unwrap() >= 4);
    // merging two halves gives the same counts
    let mut a = Counts::default();
    let mut b = Counts::default();
    let r1 = rec(vec![entity(filler, false, 2, true, 0)], vec![], vec![mv(3, phillip, NO_ENTITY, NO_ENTITY)], vec![9], 0, Origin::SelfPlay);
    a.add(&t, &r1, &tokens.labels);
    b.add(&t, &r1, &tokens.labels);
    let mut whole = Counts::default();
    whole.add(&t, &r1, &tokens.labels);
    whole.add(&t, &r1, &tokens.labels);
    a.merge(b);
    assert_eq!(a.to_json(&t, &excluded), whole.to_json(&t, &excluded));
}

// ------------------------------------------------------------------ the bins
/// A random version 4 AzNet for `enc`, written to `dir` (as tests/teacher.rs), and its path.
fn random_az_net(dir: &Path, enc: &Encoder, seed: u64) -> PathBuf {
    let (d, md, (h1, h2, p)) = (enc.dim(), move_dim(enc.card_dim(), MOVES_V4), (32usize, 16usize, 8usize));
    let mut r = Rng::new(seed);
    let mut v = |n: usize, scale: f32| -> Vec<f32> { (0..n).map(|_| ((r.next_u64() >> 11) as f32 / (1u64 << 53) as f32 - 0.5) * scale).collect() };
    let arrays: Vec<(&str, Vec<f32>)> = vec![("mean", vec![0.0; d]), ("std", vec![1.0; d]), ("w1", v(h1 * d, 0.2)), ("b1", v(h1, 0.4)),
        ("w2", v(h2 * h1, 0.4)), ("b2", v(h2, 0.4)), ("wv", v(h2, 0.5)), ("bv", v(1, 0.1)), ("ua", v(p * md, 2.0)), ("uh", v(p * h2, 0.5)),
        ("bp", v(p, 0.3)), ("w2p", v(p, 3.0)), ("b2p", v(1, 0.1))];
    let mut blob: Vec<u8> = Vec::new();
    let mut index = serde_json::Map::new();
    let mut off = 0usize;
    for (n, vals) in &arrays {
        index.insert(n.to_string(), json!([off, vals.len()]));
        off += vals.len();
        for x in vals {
            blob.extend_from_slice(&x.to_le_bytes());
        }
    }
    let header = json!({"format": NET_FORMAT, "dim": d, "h1": h1, "h2": h2, "p": p, "card_dim": enc.card_dim(), "move_dim": md,
                        "schema_id": enc.schema_id(), "arrays": index, "bin": "az.bin", "moves": MOVES_V4});
    std::fs::write(dir.join("az.bin"), blob).unwrap();
    let path = dir.join("az.json");
    std::fs::write(&path, header.to_string()).unwrap();
    path
}

/// The stub split with held-out sets: every combination in `validation`, but one in `final`.
fn held_out_split(dir: &Path) -> PathBuf {
    let mut v: Value = serde_json::from_str(STUB_SPLIT).unwrap();
    let keys: Vec<String> = v["combinations"].as_array().unwrap().iter().map(|c| c["key"].as_str().unwrap().to_string()).collect();
    for c in v["combinations"].as_array_mut().unwrap() {
        c.as_object_mut().unwrap().remove("set");
    }
    v["sets"] = json!({"validation": keys[..keys.len() - 1], "final": [keys[keys.len() - 1]]});
    let p = dir.join("split.json");
    std::fs::write(&p, v.to_string()).unwrap();
    p
}

fn suite(args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_scenario_suite")).args(args).output().unwrap()
}

#[test]
fn scenario_suite_transfer_writes_the_kept_list_and_reuses_it() {
    let dir = tmp("transfer_suite");
    let enc = Encoder::load(ENCODER);
    let net = random_az_net(&dir, &enc, 11);
    let split = held_out_split(&dir);
    let (net, split) = (net.display().to_string(), split.display().to_string());
    let small = ["--sims", "0,8", "--seeds", "2", "--ref-sims", "8", "--ref-seeds", "1", "--threads", "2", "--transfer", "--transfer-sims", "8",
                 "--teacher-sims", "200", "--teacher-seeds", "2", "--teacher-min-visits", "4"];
    let out1 = dir.join("run1");
    let mut a: Vec<&str> = vec!["--net", &net, "--encoder", ENCODER, "--combos", STUB_MECHANISMS, "--split", &split, "--set", "validation",
                                "--per-kind", "1", "--no-reference"];
    let o1 = out1.display().to_string();
    a.extend(["--out", &o1]);
    a.extend(small);
    ok(suite(&a));
    let kept: Value = serde_json::from_str(&std::fs::read_to_string(out1.join("kept.json")).unwrap()).unwrap();
    assert_eq!(kept["format"], "lorcana-transfer-kept/1");
    assert_eq!(kept["source"]["set"], "validation");
    let n = kept["pairs"].as_array().unwrap().len();
    assert!(n >= 2, "{n} kept pairs");
    let rows = transfer::read_rows(&out1.join("transfer-champion.jsonl")).unwrap();
    assert_eq!(rows.len(), n);
    assert!(rows.iter().all(|r| r.set == "validation" && r.prior_x.is_some() && r.reader.is_some()));
    let tj: Value = serde_json::from_str(&std::fs::read_to_string(out1.join("transfer.json")).unwrap()).unwrap();
    assert_eq!(tj["networks"]["champion"]["overall"]["pairs"], n);
    assert!(std::fs::read_to_string(out1.join("transfer.md")).unwrap().contains("| champion |"));
    // --kept: the same pairs, the same results
    let out2 = dir.join("run2");
    let (o2, k1) = (out2.display().to_string(), out1.join("kept.json").display().to_string());
    let mut b: Vec<&str> = vec!["--net", &net, "--encoder", ENCODER, "--kept", &k1, "--out", &o2];
    b.extend(small);
    ok(suite(&b));
    let strip = |p: PathBuf| -> Vec<Value> {
        std::fs::read_to_string(p).unwrap().lines().map(|l| {
            let mut v: Value = serde_json::from_str(l).unwrap();
            v.as_object_mut().unwrap().remove("reference");
            v
        }).collect()
    };
    assert_eq!(strip(out1.join("transfer-champion.jsonl")), strip(out2.join("transfer-champion.jsonl")));
    let kept2: Value = serde_json::from_str(&std::fs::read_to_string(out2.join("kept.json")).unwrap()).unwrap();
    let ids = |k: &Value| k["pairs"].as_array().unwrap().iter().map(|p| (p["id"].clone(), p["fingerprint"].clone())).collect::<Vec<_>>();
    assert_eq!(ids(&kept), ids(&kept2));
    // --kept refuses source options
    assert!(!suite(&["--net", &net, "--encoder", ENCODER, "--kept", &k1, "--out", &dir.join("run3").display().to_string(), "--set", "validation"])
        .status.success());
    // the final set needs --open-final
    let o4 = dir.join("run4").display().to_string();
    let f = suite(&["--net", &net, "--encoder", ENCODER, "--combos", STUB_MECHANISMS, "--split", &split, "--set", "final", "--out", &o4, "--no-reference"]);
    assert!(!f.status.success() && String::from_utf8_lossy(&f.stderr).contains("--open-final"));
    // the comparison and the regression flags run on the files
    let cmp = dir.join("cmp.json");
    ok(Command::new(env!("CARGO_BIN_EXE_transfer_compare"))
        .args(["--a", &out1.join("transfer-champion.jsonl").display().to_string(), "--b", &out2.join("transfer-champion.jsonl").display().to_string(),
               "--out", &cmp.display().to_string()])
        .output()
        .unwrap());
    let c: Value = serde_json::from_str(&std::fs::read_to_string(&cmp).unwrap()).unwrap();
    assert_eq!(c["overall"]["expected_direction"]["difference"].as_f64(), Some(0.0), "the same results");
    ok(Command::new(env!("CARGO_BIN_EXE_transfer_regress"))
        .args([&out1.join("transfer-champion.jsonl").display().to_string(), &out2.join("transfer-champion.jsonl").display().to_string()])
        .output()
        .unwrap());
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn cardnet_counts_reads_a_folder_of_records() {
    let dir = tmp("transfer_counts");
    let tokens = CardTokens::builtin();
    let phillip = ix(&tokens, "Prince Phillip - Vanquisher of Foes");
    let filler = ix(&tokens, "Mickey Mouse - True Friend");
    let recs = dir.join("recs");
    std::fs::create_dir_all(&recs).unwrap();
    let mut w = std::io::BufWriter::new(std::fs::File::create(recs.join("obs-00.cnr")).unwrap());
    for k in 0..5 {
        let r = rec(vec![entity(filler, false, u8::from(k % 2 == 0), true, 0)], vec![], vec![mv(3, phillip, NO_ENTITY, NO_ENTITY), mv(16, NO_CARD, NO_ENTITY, NO_ENTITY)],
                    vec![30, 70], (k % 2) as u16, Origin::SelfPlay);
        record::write(&mut w, &r).unwrap();
    }
    drop(w);
    let mechs = dir.join("mechanisms.json");
    std::fs::write(&mechs, MECHS).unwrap();
    let out = dir.join("out");
    ok(Command::new(env!("CARGO_BIN_EXE_cardnet_counts"))
        .args(["--mechanisms", &mechs.display().to_string(), "--out", &out.display().to_string(), "--threads", "2", &recs.display().to_string()])
        .output()
        .unwrap());
    let j: Value = serde_json::from_str(&std::fs::read_to_string(out.join("counts-recs.json")).unwrap()).unwrap();
    assert_eq!(j["format"], "lorcana-cardnet-counts/1");
    assert_eq!(j["records"], 5);
    let m = &j["mechanisms"]["damaged:opponent>banish.every.selector"]["all"];
    // damaged foes at records 0, 2, 4, where the move played is index 0, casting Phillip; records 1 and 3: absent
    assert_eq!((m["opportunities"].as_u64(), m["absent"]["decisions"].as_u64()), (Some(3), Some(2)));
    assert_eq!(m["attempts"].as_u64(), Some(3));
    assert!((m["visit_share_mean"].as_f64().unwrap() - 0.3).abs() < 1e-9);
    // never inside planner/runs
    let bad = dir.join("planner").join("runs").join("x");
    assert!(!Command::new(env!("CARGO_BIN_EXE_cardnet_counts"))
        .args(["--mechanisms", &mechs.display().to_string(), "--out", &bad.display().to_string(), &recs.display().to_string()])
        .output()
        .unwrap()
        .status
        .success());
    let _ = std::fs::remove_dir_all(&dir);
}
