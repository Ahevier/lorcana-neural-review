//! The backward curriculum's kinds and labels (docs/CARDNET.md 9.11; planner/COUPLED_LOOP.md 5):
//!
//! * disrupt, keep, ink and dig build legal pairs for real train combinations (tests/data/combos/curriculum-*.json, copied
//!   from the real mechanisms.json and split.json), with X and Y legal on both sides, each pair differing in its kind's
//!   fact, deterministic per seed, tagged with their combination; unsupported cases are counted with their reasons;
//! * the playout label's reliability and target rules (`teacher::playout_verdict`);
//! * the trainer counts practice draws per practice file and per kind, and older practice folders still load.

use std::path::{Path, PathBuf};

use lorcana_engine::{db, Game, Move, Outcome, Rng};
use lorcana_planner::cardnet::model::{CardNet, CardNetConfig};
use lorcana_planner::cardnet::obs::N_SCALARS;
use lorcana_planner::cardnet::record::{self, ObsRecord, Origin};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::CardNetPilot;
use lorcana_planner::cardnet_train::{self, practice_file_kind, Fit, Practice, Records, TrainSettings, UNSPLIT_KIND};
use lorcana_planner::encode::Encoder;
use lorcana_planner::az::PilotNet;
use lorcana_planner::scenarios::combos::{self, CardNames, ComboConfig, Kind, Mechanisms, Split, DIG_COPIES};
use lorcana_planner::scenarios::{self as sc_mod, legal, Catalog, Family, RefSight, Scenario};
use lorcana_planner::teacher::{self, playout_verdict, Label, PlayoutConfig, VerifyConfig};
use serde_json::Value;

const MECHANISMS: &str = include_str!("data/combos/curriculum-mechanisms.json");
const SPLIT: &str = include_str!("data/combos/curriculum-split.json");
const ENCODER: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/data/encoder-v4.json");
const SEED: u64 = 20_261_124;

/// Runs `f` on a thread with a 32 MB stack: building these positions in a debug build goes deeper than a test thread's
/// 2 MB (about 4 MB; the bins' 8 MB main thread and optimized builds are fine).
fn with_stack<T: Send>(f: impl FnOnce() -> T + Send) -> T {
    std::thread::scope(|s| {
        std::thread::Builder::new().stack_size(32 << 20).spawn_scoped(s, f).expect("a thread").join().unwrap_or_else(|e| std::panic::resume_unwind(e))
    })
}

fn catalog() -> Catalog {
    Catalog::new(db(), &CardTokens::builtin())
}

fn fixture() -> (Mechanisms, Split) {
    let n = CardNames::new(&CardTokens::builtin());
    (Mechanisms::parse(MECHANISMS, &n).expect("the fixture's mechanisms"), Split::parse(SPLIT, &n).expect("the fixture's split"))
}

fn generate(cat: &Catalog, per_kind: usize, seed: u64) -> (Vec<Scenario>, combos::ComboReport) {
    let (m, s) = fixture();
    combos::generate(cat, &m, &s, &ComboConfig { kinds: Kind::CURRICULUM.to_vec(), per_kind, seed, set: None, max_combinations: 0 })
}

/// The players' fields of `summary` that differ between the positions, as (player, field).
fn differing(a: &Game, b: &Game) -> Vec<(usize, String)> {
    let (sa, sb) = (a.summary(), b.summary());
    let mut v = Vec::new();
    for p in 0..2usize {
        for (k, x) in sa["players"][p].as_object().expect("a player") {
            if &sb["players"][p][k] != x {
                v.push((p, k.clone()));
            }
        }
    }
    v
}

/// The sorted multiset of a seat's cards outside play: hand, deck, inkwell, facedown cards (`test_hidden_cards`) and
/// discard.
fn decklist(g: &Game, p: u8) -> Vec<u16> {
    let mut v: Vec<u16> = g.test_hidden_cards(p).into_iter().flatten().collect();
    v.extend(g.encode_discard(p));
    v.sort_unstable();
    v
}

#[test]
fn the_kinds_parse_and_choose_their_label_source() {
    assert_eq!(Kind::ALL.map(|k| k.name()), ["help", "prepare", "waste", "lethal"], "the default kinds are unchanged");
    assert_eq!(Kind::CURRICULUM.map(|k| k.name()), ["disrupt", "keep", "ink", "dig"]);
    for k in Kind::EVERY {
        assert_eq!(Kind::parse(k.name()), Some(k));
        assert_eq!(k.default_label(), if Kind::ALL.contains(&k) { "search" } else { "playout" });
    }
    assert_eq!(Kind::parse("Disrupt"), Some(Kind::Disrupt));
    assert_eq!(Kind::parse("counterplay"), None);
}

#[test]
fn each_curriculum_kind_builds_legal_pairs_on_real_train_combinations() {
    with_stack(builds_legal_pairs)
}

fn builds_legal_pairs() {
    let cat = catalog();
    let (scs, report) = generate(&cat, 3, SEED);
    for k in Kind::CURRICULUM {
        let built = scs.iter().filter(|s| s.recipe == k.name()).count();
        assert!(built >= 1, "kind {} built none: {:?}", k.name(), report.lines());
        assert_eq!(report.by_kind[k.name()].built, built);
    }
    // every attempt counted: 3 combinations x 4 kinds x 3 attempts
    assert_eq!(report.total.attempted, 36);
    for t in report.by_kind.values().chain(report.by_combination.values()).chain([&report.total]) {
        assert_eq!(t.attempted, t.built + t.unsupported + t.failed + t.excluded, "{t:?}");
    }
    assert_eq!(report.unsupported.values().sum::<usize>(), report.total.unsupported);
    assert_eq!(report.failed.values().sum::<usize>(), report.total.failed);
    let (m, s) = fixture();
    for sc in &scs {
        let t = sc.combo.as_ref().expect("a combination tag");
        let tag = sc.id.as_str();
        assert_eq!((sc.family_name(), sc.recipe.as_str(), t.set.as_str()), (t.key.clone(), t.kind.as_str(), "train"), "{tag}");
        assert!(sc.cards.iter().any(|(role, c)| role == "combination" && c == &t.key), "{tag}");
        assert!(!sc.x.is_empty() && !sc.y.is_empty() && !sc.x.iter().any(|m| sc.y.contains(m)), "{tag}");
        assert_eq!(sc.sight, if t.kind == "dig" { RefSight::Known } else { RefSight::Oracle }, "{tag}");
        for k in 0..2 {
            let g = sc.side(k);
            let at = format!("{tag} side {k}");
            assert_eq!((g.outcome(), g.to_move()), (Outcome::Ongoing, sc.me), "{at}");
            assert!(g.is_settled(), "{at}: not at a free main-phase decision");
            g.audit().unwrap_or_else(|e| panic!("{at}: engine audit: {e}"));
            assert_eq!(g.clone().know_audit(), 0, "{at}");
            let ok = legal(g);
            for mv in sc.x.iter().chain(&sc.y) {
                assert!(ok.contains(mv), "{at}: {} is not legal", g.describe(*mv));
            }
            assert_eq!(legal(&g.redeal_known(sc.me, &mut Rng::new(5 + k as u64))), ok, "{at}: the re-dealt copy offers other moves");
        }
        // each kind's fact
        let (a, b) = (&sc.a, &sc.b);
        let diff = differing(a, b);
        let me = sc.me;
        let ink = |v: &[Move]| v.iter().all(|m| matches!(m, Move::Ink(_)));
        match t.kind.as_str() {
            "disrupt" => {
                // the opponent's board alone differs (the disruptor in B), and the setup piece is the mover's exerted permanent
                assert_eq!(diff, vec![(1, "board".to_string())], "{tag}");
                assert!(sc.cards.iter().any(|(r, _)| r == "disruptor"), "{tag}");
                let exerted = |g: &Game| (0..40u8).filter(|&sl| g.slot_owner(sl) == Some(me) && !g.encode_perm(sl).1).count();
                assert_eq!(exerted(a), exerted(b), "{tag}");
                assert!(t.reader_use.ends_with("next turn"), "{tag}: the payoff comes after the opponent's turn");
            }
            "keep" => {
                assert_eq!(diff, vec![(0, "hand".to_string())], "{tag}");
                assert!(ink(&sc.x) && ink(&sc.y), "{tag}: X and Y put a card into the inkwell");
                let (ha, hb) = (a.encode_hand(me), b.encode_hand(me));
                assert_eq!(ha.iter().zip(hb).filter(|(x, y)| x != y).count(), 1, "{tag}: one hand card differs");
                let reader = cat.by_name(&t.reader_card).unwrap().id;
                assert!(ha.contains(&reader) && !hb.contains(&reader), "{tag}");
            }
            "ink" => {
                assert!(ink(&sc.x) && ink(&sc.y), "{tag}");
                assert_eq!(a.encode_hand(me), b.encode_hand(me), "{tag}: the same pieces in hand");
                assert!(!diff.is_empty() && !diff.iter().any(|(p, f)| *p == 0 && f == "hand"), "{tag}: {diff:?}");
                let (w, r) = (cat.by_name(&t.writer_card).unwrap().id, cat.by_name(&t.reader_card).unwrap().id);
                assert!(sc.x.contains(&Move::Ink(sc_mod::hand_index(a, me, w).unwrap())), "{tag}: X inks the writer");
                assert!(sc.y.contains(&Move::Ink(sc_mod::hand_index(a, me, r).unwrap())), "{tag}: Y inks the reader");
            }
            "dig" => {
                // the reader in hand in B alone; DIG_COPIES copies in the decklist on both sides
                let r = cat.by_name(&t.reader_card).unwrap().id;
                assert!(!a.encode_hand(me).contains(&r) && b.encode_hand(me).contains(&r), "{tag}");
                assert_eq!(decklist(a, me), decklist(b, me), "{tag}: the same decklist");
                let unseen = |g: &Game| g.test_hidden_cards(me)[1..3].iter().flatten().filter(|&&c| c == r).count();
                assert_eq!((unseen(a), unseen(b)), (DIG_COPIES, DIG_COPIES - 1), "{tag}");
                assert!(sc.cards.iter().any(|(role, _)| role == "dig"), "{tag}");
                assert_eq!(a.encode_player(me).4, b.encode_player(me).4, "{tag}: decks of one size");
            }
            other => panic!("{tag}: kind {other}"),
        }
        assert_eq!(a.know_view(me), b.know_view(me), "{tag}: the mover's knowledge differs");
        // deterministic: rebuilt from its own (combination, cards, kind, seed)
        let c = s.combinations.iter().find(|c| c.key == t.key).unwrap();
        let (w, r) = c.card_pairs().into_iter().find(|(w, r)| w.card == t.writer_card && r.card == t.reader_card).unwrap();
        let again = combos::build_combo(&cat, &m, &s, c, &w, &r, Kind::parse(&t.kind).unwrap(), t.seed).expect("the same scenario");
        assert_eq!(again.to_json(), sc.to_json(), "{tag}");
        assert_eq!((again.a.fingerprint(), again.b.fingerprint()), (sc.a.fingerprint(), sc.b.fingerprint()), "{tag}");
    }
    // the same seed, the same report and scenarios; the curriculum's kinds through practice() too
    let (again, r2) = generate(&cat, 3, SEED);
    assert_eq!(report.to_json(), r2.to_json());
    assert_eq!(scs.iter().map(|s| s.to_json().to_string()).collect::<Vec<_>>(), again.iter().map(|s| s.to_json().to_string()).collect::<Vec<_>>());
    let (prac, _) = combos::practice(&cat, &m, &s, &ComboConfig { kinds: Kind::CURRICULUM.to_vec(), per_kind: 3, seed: SEED, ..ComboConfig::default() }).unwrap();
    assert_eq!(prac.len(), scs.len());
}

#[test]
fn curriculum_kinds_report_what_they_cant_build() {
    with_stack(reports_unsupported)
}

fn reports_unsupported() {
    let cat = catalog();
    let n = CardNames::new(&CardTokens::builtin());
    let (_, mut s) = fixture();
    // a property no kind can set up (banished: Marching Off to Battle counts banished characters): every curriculum kind
    // counts it as unsupported, with its reason
    let unsupported_mech = r#"{"format": "lorcana-mechanisms/1", "cards": [
      {"card": "Marching Off to Battle", "abilities": [{"ability": 0, "use": "cast", "writes": [],
         "reads": [{"prop": "banished", "side": "any", "type": "Character", "quant": "count", "verb": "draw", "via": "condition"}]}]}]}"#;
    let all = Mechanisms::parse(&{
        let mut v: Value = serde_json::from_str(MECHANISMS).unwrap();
        v["cards"].as_array_mut().unwrap().extend(serde_json::from_str::<Value>(unsupported_mech).unwrap()["cards"].as_array().unwrap().clone());
        v.to_string()
    }, &n).unwrap();
    let mut c = s.combinations[0].clone();
    c.key = "x>banished:any>draw.count.condition@now".into();
    c.prop = "banished".into();
    c.reader_cards = vec![combos::CardPick::new("Marching Off to Battle")];
    c.pairs.clear();
    s.combinations.push(c);
    let (_, rep) = combos::generate(&cat, &all, &s, &ComboConfig { kinds: Kind::CURRICULUM.to_vec(), per_kind: 1, seed: SEED, set: None, max_combinations: 0 });
    let k = "x>banished:any>draw.count.condition@now";
    assert_eq!(rep.by_combination[k].unsupported, 4, "{:?}", rep.lines());
    assert!(rep.unsupported.keys().any(|r| r.contains("property banished")), "{:?}", rep.unsupported);
}

// ------------------------------------------------------------------ playout labels
fn cfg(min_gap: f32) -> PlayoutConfig {
    PlayoutConfig { pilot: VerifyConfig { playouts: 8, ..VerifyConfig::default() }, min_gap, saturation: 0.9, tau: 0.1 }
}

#[test]
fn a_playout_label_needs_its_gap_beyond_two_standard_errors_and_min_gap() {
    // X: mean 0.5, Y: mean -0.5, paired differences [2, 0, 2, 0, 2, 0, 2, 0]: gap 1, se 0.378: reliable
    let x = vec![1.0, 1.0, 1.0, -1.0, 1.0, 0.0, 1.0, 0.0];
    let y = vec![-1.0, 1.0, -1.0, -1.0, -1.0, 0.0, -1.0, 0.0];
    let v = playout_verdict(&[x.clone(), y.clone()], &[0, 1], &cfg(0.05));
    assert_eq!(v.d, vec![2.0, 0.0, 2.0, 0.0, 2.0, 0.0, 2.0, 0.0]);
    assert!((v.gap - 1.0).abs() < 1e-6 && (v.se - 0.37796).abs() < 1e-4, "{} {}", v.gap, v.se);
    assert_eq!((v.base, v.label), (Label::Reliable, Label::Reliable));
    assert_eq!(v.best, [Some(0), Some(1)]);
    assert!((v.value - 0.5).abs() < 1e-6, "the value target is the preferred move's mean result");
    assert_eq!(v.shares, vec![1.0, 0.0], "all the policy target on the preferred set");
    // the same, preferring Y
    let w = playout_verdict(&[y.clone(), x.clone()], &[0, 1], &cfg(0.05));
    assert_eq!(w.label, Label::Reliable);
    assert!(w.gap < 0.0 && (w.value - 0.5).abs() < 1e-6);
    assert_eq!(w.shares, vec![0.0, 1.0]);
    // a gap within twice its standard error: unsure, value-only (a softmax over every candidate, never trained)
    let noisy = playout_verdict(&[vec![1.0, -1.0, 1.0, -1.0, 1.0, -1.0, 0.0, 0.0], vec![-1.0, 1.0, -1.0, 1.0, 0.0, -1.0, 0.0, 0.0]], &[0, 1], &cfg(0.05));
    assert_eq!(noisy.label, Label::Unsure);
    assert!((noisy.shares.iter().sum::<f64>() - 1.0).abs() < 1e-9 && noisy.shares.iter().all(|&s| s > 0.0));
    assert!(noisy.stable_from.is_none());
    // reliable but below min_gap: small_gap
    assert_eq!(playout_verdict(&[x.clone(), y.clone()], &[0, 1], &cfg(1.5)).label, Label::SmallGap);
    // the preferred move nearly always wins: saturated (the search labels' rule on the value target)
    let sat = playout_verdict(&[vec![1.0; 8], vec![-1.0; 8]], &[0, 1], &cfg(0.05));
    assert_eq!((sat.base, sat.label, sat.se), (Label::Reliable, Label::Saturated, 0.0));
    // nothing to compare: one-sided; one playout can't measure its error (unsure), unless the preferred move's one result
    // saturates the value
    assert_eq!(playout_verdict(&[x.clone()], &[0], &cfg(0.05)).label, Label::OneSided);
    let one = PlayoutConfig { pilot: VerifyConfig { playouts: 1, ..VerifyConfig::default() }, ..cfg(0.05) };
    assert_eq!(playout_verdict(&[vec![0.0], vec![-1.0]], &[0, 1], &one).label, Label::Unsure);
    assert_eq!(playout_verdict(&[vec![1.0], vec![-1.0]], &[0, 1], &one).label, Label::Saturated);
}

#[test]
fn a_playout_target_shares_the_preferred_set_by_softmax_and_stable_from_counts_playouts() {
    // two X candidates (means 0.5 and 0.25) and one Y (mean -0.75): X preferred; the target shares X by exp(mean / 0.1)
    let x1 = vec![1.0, 0.0, 1.0, 0.0, 1.0, 0.0, 1.0, 0.0];
    let x2 = vec![1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0];
    let y = vec![-1.0, -1.0, -1.0, 0.0, -1.0, -1.0, -1.0, 0.0];
    let v = playout_verdict(&[x1.clone(), x2, y], &[0, 0, 1], &cfg(0.05));
    assert_eq!(v.label, Label::Reliable);
    assert_eq!(v.best, [Some(0), Some(2)]);
    let want = 1.0 / (1.0 + (-2.5f64).exp());
    assert!((v.shares[0] - want).abs() < 1e-6 && (v.shares[1] - (1.0 - want)).abs() < 1e-6 && v.shares[2] == 0.0, "{:?}", v.shares);
    // stable_from: the least n from which every prefix label is reliable with the final sign
    let n = v.stable_from.expect("a reliable label");
    for m in n..=8 {
        let (g, _, l) = teacher::reliability(&v.d[..m]);
        assert!(l == Label::Reliable && g > 0.0, "prefix {m}: {g} {l:?}");
    }
    if n > 2 {
        let (g, _, l) = teacher::reliability(&v.d[..n - 1]);
        assert!(!(l == Label::Reliable && g > 0.0 && g >= 0.05), "n - 1 = {} would do", n - 1);
    }
    // ties: the first best candidate of a set
    let t = playout_verdict(&[vec![1.0, 1.0], vec![1.0, 1.0], vec![-1.0, -1.0]], &[0, 0, 1], &cfg(0.05));
    assert_eq!(t.best, [Some(0), Some(2)]);
}

/// A fresh CardNet of the design's sizes (version 4's move numbers) for the built-in card token table.
fn fresh_cardnet(seed: u64) -> CardNet {
    let tokens = CardTokens::builtin();
    CardNet::init(CardNetConfig::new(N_SCALARS, tokens.vocabulary.len(), false, seed), &tokens).unwrap()
}

#[test]
fn playout_labels_play_every_candidate_and_write_practice_records() {
    let enc = Encoder::load(ENCODER);
    let tokens = CardTokens::builtin();
    let net = fresh_cardnet(21);
    let cp = CardNetPilot::new(&net, &enc, &tokens, Value::Null).unwrap();
    let cat = catalog();
    let (scs, _) = sc_mod::generate(&cat, &[Family::State, Family::Copy], 2, SEED);
    let pc = PlayoutConfig { pilot: VerifyConfig { playouts: 3, sims: 2, max_plies: 40, ..VerifyConfig::default() }, ..PlayoutConfig::default() };
    for sc in scs.iter().take(2) {
        for side in 0..2 {
            let (t, info) = teacher::teach_side_by_playouts(sc, side, PilotNet::Card(&cp), cp.encoder(), &pc, 1);
            assert_eq!(info.playouts, 3);
            assert!(!t.candidates.is_empty());
            for c in &t.candidates {
                assert_eq!((c.q.len(), c.visits), (3, 3), "{}", sc.id);
                assert!(c.q.iter().all(|&r| r == 1.0 || r == -1.0 || r == 0.0));
            }
            // the verdict of the same results is the label
            let results: Vec<Vec<f32>> = t.candidates.iter().map(|c| c.q.clone()).collect();
            let sets: Vec<usize> = t.candidates.iter().map(|c| c.set).collect();
            let v = playout_verdict(&results, &sets, &pc);
            assert_eq!((t.label, t.gap, t.value), (v.label, v.gap, v.value));
            // the target: only candidates, and only the preferred set when reliable
            let total: u32 = t.target.iter().sum();
            assert!(total > 0 && total <= teacher::PLAYOUT_TARGET_VISITS + t.candidates.len() as u32);
            for (i, &n) in t.target.iter().enumerate() {
                if n > 0 {
                    let c = t.candidates.iter().find(|c| c.index == i).expect("a target on a candidate only");
                    if let Some(p) = t.preference() {
                        assert_eq!(c.set, p);
                    }
                }
            }
            // reproducible, and the same on more threads
            let (t2, _) = teacher::teach_side_by_playouts(sc, side, PilotNet::Card(&cp), cp.encoder(), &pc, 2);
            assert_eq!(t2.candidates.iter().map(|c| c.q.clone()).collect::<Vec<_>>(), results);
            // a practice record of it
            let r = teacher::practice_record(&t, sc.side(side), &cp.observer, cp.preview, teacher::record_game(sc, side));
            assert_eq!(r.origin, t.label.origin());
            assert_eq!((r.z, r.root_value), (t.value, t.value));
            assert_eq!(r.visits[0] as u32, *t.target.iter().max().unwrap());
        }
    }
}

// ------------------------------------------------------------------ the trainer's draws per practice file
fn tmp(name: &str) -> PathBuf {
    let d = Path::new(env!("CARGO_TARGET_TMPDIR")).join(name);
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

fn write_records(path: &Path, rs: &[ObsRecord]) {
    let mut f = std::io::BufWriter::new(std::fs::File::create(path).unwrap());
    for r in rs {
        record::write(&mut f, r).unwrap();
    }
}

/// Practice records taught by the fresh `cp` at a few scenario sides, half of them reliable and half value-only.
fn practice_records(cp: &CardNetPilot, n: usize, base: u64) -> Vec<ObsRecord> {
    let cat = catalog();
    let (scs, _) = sc_mod::generate(&cat, &[Family::State, Family::Counted, Family::Copy], n, SEED);
    let tc = teacher::TeacherConfig { sims: 24, seeds: 2, min_visits: 4, ..teacher::TeacherConfig::default() };
    let mut out = Vec::new();
    for (k, sc) in scs.iter().enumerate() {
        for side in 0..2 {
            let t = teacher::teach_side(sc, side, PilotNet::Card(cp), cp.encoder(), &tc);
            let mut r = teacher::practice_record(&t, sc.side(side), &cp.observer, cp.preview, (base + k as u64) * 2 + side as u64);
            r.origin = if k % 2 == 0 { Origin::Practice } else { Origin::PracticeValueOnly };
            out.push(r);
        }
    }
    out
}

#[test]
fn practice_file_names_give_their_kind() {
    assert_eq!(practice_file_kind(Path::new("d/practice-keep-damaged.cnr")), Some(("keep".into(), "damaged".into())));
    assert_eq!(practice_file_kind(Path::new("practice-help-discard_left.cnr")), Some(("help".into(), "discard_left".into())));
    // older names: no kind
    assert_eq!(practice_file_kind(Path::new("practice-damaged.cnr")), None);
    assert_eq!(practice_file_kind(Path::new("practice-known_hand.cnr")), None);
    assert_eq!(practice_file_kind(Path::new("practice-nothing-damaged.cnr")), None);
    assert_eq!(practice_file_kind(Path::new("obs-00.cnr")), None);
}

#[test]
fn the_trainer_counts_practice_draws_per_file_and_per_kind() {
    let dir = tmp("curriculum_draws");
    let enc = Encoder::load(ENCODER);
    let tokens = CardTokens::builtin();
    let teacher_net = fresh_cardnet(31);
    let cp = CardNetPilot::new(&teacher_net, &enc, &tokens, Value::Null).unwrap();
    let recs = practice_records(&cp, 3, 1000);
    assert!(recs.len() >= 8);
    let half = recs.len() / 2;
    // two kinds in the new names, and an older folder's file (no kind) beside them
    let (pdir, old, ddir) = (dir.join("practice"), dir.join("old"), dir.join("selfplay"));
    for d in [&pdir, &old, &ddir] {
        std::fs::create_dir_all(d).unwrap();
    }
    write_records(&pdir.join("practice-help-damaged.cnr"), &recs[..half]);
    write_records(&pdir.join("practice-keep-discard.cnr"), &recs[half..]);
    let old_recs: Vec<ObsRecord> = recs.iter().map(|r| ObsRecord { game: r.game + 100_000, ..r.clone() }).collect();
    write_records(&old.join("practice-damaged.cnr"), &old_recs);
    let selfplay: Vec<ObsRecord> = (0..4u64)
        .flat_map(|c| recs.iter().enumerate().map(move |(k, r)| ObsRecord { origin: Origin::SelfPlay, game: c * 1000 + k as u64, z: 1.0, ..r.clone() }))
        .collect();
    write_records(&ddir.join("obs-00.cnr"), &selfplay);
    let net0 = fresh_cardnet(32);
    let fit = Fit { cfg: &net0.cfg, tokens: &tokens };
    let data = Records::load(&[ddir.clone()], Some(&fit), 2).unwrap();
    let practice = Records::load(&[pdir.clone(), old.clone()], Some(&fit), 2).unwrap();
    assert_eq!(practice.files.len(), 3);
    assert_eq!((practice.file_of(0), practice.file_of(practice.len() - 1)), (0, 2));
    let s = TrainSettings { allow_legacy_effects:true, passes: 1.0, batch: 16, threads: 2, seed: 7, held_out_every: 3, ..TrainSettings::default() };
    let mut net = net0.clone();
    let rec = cardnet_train::train_mixed(&mut net, &tokens, &data, Some(&Practice { data: &practice, share: 0.25 }), &s, &mut |_| {}).unwrap();
    let p = &rec["practice"];
    let files = p["by_file"].as_array().unwrap();
    assert_eq!(files.len(), 3);
    assert_eq!(files.iter().map(|f| f["kind"].as_str().unwrap()).collect::<Vec<_>>(), vec!["help", "keep", UNSPLIT_KIND]);
    assert_eq!(files.iter().map(|f| f["name"].as_str().unwrap()).collect::<Vec<_>>(),
               vec!["practice-help-damaged.cnr", "practice-keep-discard.cnr", "practice-damaged.cnr"]);
    let sum = |rows: &[&Value], k: &str| rows.iter().map(|r| r[k].as_u64().unwrap()).sum::<u64>();
    let rows: Vec<&Value> = files.iter().collect();
    // the draws per file add up to the draws, and value-only draws too
    assert_eq!(sum(&rows, "drawn"), p["drawn"].as_u64().unwrap());
    assert_eq!(sum(&rows, "drawn_value_only"), p["drawn_value_only"].as_u64().unwrap());
    assert!(p["drawn"].as_u64().unwrap() > 0);
    assert_eq!(sum(&rows, "train"), p["train"].as_u64().unwrap());
    assert_eq!(sum(&rows, "held_out"), p["held_out"].as_u64().unwrap());
    assert_eq!(sum(&rows, "records"), practice.len() as u64);
    for f in files {
        assert!(f["drawn_value_only"].as_u64() <= f["drawn"].as_u64());
        assert_eq!(f["train"].as_u64().unwrap(), f["train_reliable"].as_u64().unwrap() + f["train_value_only"].as_u64().unwrap());
        assert!(f["held_out_start"].is_object() && f["held_out_end"].is_object());
    }
    // one object per kind: its files, the same counts, the held-out top-1 agreement on reliable positions
    let kinds = p["by_kind"].as_object().unwrap();
    assert_eq!(kinds.keys().cloned().collect::<Vec<_>>(), vec!["help".to_string(), "keep".into(), UNSPLIT_KIND.into()]);
    for (k, v) in kinds {
        let mine: Vec<&Value> = files.iter().filter(|f| f["kind"] == k.as_str()).collect();
        for key in ["records", "train", "held_out", "drawn", "drawn_value_only", "train_reliable", "held_out_reliable"] {
            assert_eq!(v[key].as_u64().unwrap(), sum(&mine, key), "{k} {key}");
        }
        assert_eq!(v["files"].as_array().unwrap().len(), mine.len());
        let n = v["held_out_reliable"].as_u64().unwrap();
        assert_eq!(v["reliable_held_out_end"].as_u64(), Some(n));
        if n > 0 {
            let t = v["top1_reliable_end"].as_f64().unwrap();
            assert!((0.0..=1.0).contains(&t));
            assert_eq!(v["held_out_end"]["policy_and_value"]["top1_agree"].as_f64(), Some(t));
        } else {
            assert!(v["top1_reliable_end"].is_null());
        }
    }
    // counting changes no draw: the same network as before
    let mut again = net0.clone();
    let rec2 = cardnet_train::train_mixed(&mut again, &tokens, &data, Some(&Practice { data: &practice, share: 0.25 }), &s, &mut |_| {}).unwrap();
    assert_eq!(net.params, again.params);
    assert_eq!(rec2["practice"]["by_kind"], p["by_kind"]);
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn an_older_practice_folder_still_loads_and_trains() {
    let dir = tmp("curriculum_old_folder");
    let enc = Encoder::load(ENCODER);
    let tokens = CardTokens::builtin();
    let teacher_net = fresh_cardnet(41);
    let cp = CardNetPilot::new(&teacher_net, &enc, &tokens, Value::Null).unwrap();
    let recs = practice_records(&cp, 2, 2000);
    // a 9.10 folder: files per property, and a families' file
    let (pdir, ddir) = (dir.join("practice"), dir.join("selfplay"));
    std::fs::create_dir_all(&pdir).unwrap();
    std::fs::create_dir_all(&ddir).unwrap();
    let half = recs.len() / 2;
    write_records(&pdir.join("practice-discard.cnr"), &recs[..half]);
    write_records(&pdir.join("practice-copy.cnr"), &recs[half..]);
    let selfplay: Vec<ObsRecord> =
        (0..4u64).flat_map(|c| recs.iter().enumerate().map(move |(k, r)| ObsRecord { origin: Origin::SelfPlay, game: c * 1000 + k as u64, ..r.clone() })).collect();
    write_records(&ddir.join("obs-00.cnr"), &selfplay);
    let net0 = fresh_cardnet(42);
    let fit = Fit { cfg: &net0.cfg, tokens: &tokens };
    let data = Records::load(&[ddir], Some(&fit), 2).unwrap();
    let practice = Records::load(&[pdir], Some(&fit), 2).unwrap();
    assert_eq!(practice.len(), recs.len());
    let s = TrainSettings { allow_legacy_effects:true, passes: 1.0, batch: 16, threads: 2, seed: 9, held_out_every: 3, ..TrainSettings::default() };
    let mut net = net0.clone();
    let rec = cardnet_train::train_mixed(&mut net, &tokens, &data, Some(&Practice { data: &practice, share: 0.25 }), &s, &mut |_| {}).unwrap();
    let p = &rec["practice"];
    assert!(p["drawn"].as_u64().unwrap() > 0);
    let kinds = p["by_kind"].as_object().unwrap();
    assert_eq!(kinds.keys().cloned().collect::<Vec<_>>(), vec![UNSPLIT_KIND.to_string()], "older files carry no kind");
    assert_eq!(kinds[UNSPLIT_KIND]["drawn"], p["drawn"]);
    let props: Vec<&str> = p["by_file"].as_array().unwrap().iter().map(|f| f["property"].as_str().unwrap()).collect();
    assert_eq!(props, vec!["practice-copy", "practice-discard"], "an older file is named by its stem");
    let _ = std::fs::remove_dir_all(&dir);
}
