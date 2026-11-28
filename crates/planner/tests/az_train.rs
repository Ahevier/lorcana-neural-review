//! The Rust trainer (crate::az_train, bin az_train) against planner/az_train.py and planner/az_net.py: the fixture in
//! tests/data/az_train holds Python's answers on small synthetic records of every record version (written by the
//! lab's planner/az_train_rs_fixture.py, card table data/encoder-v4.json; its README says how to regenerate it).
use std::path::{Path, PathBuf};

use lorcana_planner::az::{AzNet, MoveCode, Scratch};
use lorcana_planner::az_train::{self, load_net, save_net, Adam, Batch, Data, Net, Stepper, TrainOpts, TRAINABLE, VALIDATION_EVERY};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::sha256_hex;
use lorcana_planner::pycompat::{f16_to_f32, J};
use serde_json::Value;

fn fixture() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("tests/data/az_train")
}

fn expected() -> Value {
    serde_json::from_str(&std::fs::read_to_string(fixture().join("expected.json")).expect("expected.json")).expect("json")
}

fn records() -> Vec<PathBuf> {
    ["v1", "v2", "v3", "v4"].iter().map(|v| fixture().join("records").join(v)).collect()
}

fn data() -> Data {
    Data::load(&records(), 732, false).expect("the fixture's records")
}

fn ids(v: &Value) -> Vec<usize> {
    v.as_array().expect("a list").iter().map(|x| x.as_u64().expect("an id") as usize).collect()
}

fn tmpdir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("az_train_test_{name}_{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).expect("a temporary folder");
    d
}

#[test]
fn records_and_the_validation_split_match_python() {
    let e = expected();
    let d = data();
    assert_eq!(d.len() as u64, e["decisions"].as_u64().unwrap());
    assert_eq!(d.usable.iter().filter(|&&u| u).count() as u64, e["usable"].as_u64().unwrap());
    assert_eq!(d.codes.len() as u64, e["moves"].as_u64().unwrap());
    assert_eq!(d.versions.iter().map(|v| v.1).collect::<Vec<_>>(), [1, 2, 3, 4]);
    let (tr, va) = d.split(VALIDATION_EVERY);
    assert_eq!(tr, ids(&e["train"]));
    assert_eq!(va, ids(&e["validation"]));
    // version 1 records read with version 2's card fields empty (-1), as Python's as_mov2 makes them
    let first = d.codes[0];
    assert_eq!((first.pick, first.about, first.aux, first.ctx), (-1, -1, -1, 0));
}

#[test]
fn the_standardization_matches_python_bit_for_bit() {
    let e = &expected()["standardization"];
    let (mean, std) = data().standardization();
    let bytes = |a: &[f32]| a.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<u8>>();
    assert_eq!(sha256_hex(&bytes(&mean)), e["mean_sha256"].as_str().unwrap());
    assert_eq!(sha256_hex(&bytes(&std)), e["std_sha256"].as_str().unwrap());
}

#[test]
fn clip_positions_matches_python() {
    let e = &expected()["clip"];
    let wide = vec![fixture().join("records/wide")];
    assert!(Data::load(&wide, 732, false).unwrap_err().contains("beyond dim 732"));
    let d = Data::load(&wide, 732, true).unwrap();
    assert_eq!(d.nnz.iter().map(|&n| u64::from(n)).collect::<Vec<_>>(),
               e["nnz"].as_array().unwrap().iter().map(|v| v.as_u64().unwrap()).collect::<Vec<_>>());
    let pi: Vec<u8> = d.pos_i.iter().flat_map(|v| v.to_le_bytes()).collect();
    let pv: Vec<u8> = d.pos_v.iter().flat_map(|v| v.to_le_bytes()).collect();
    assert_eq!(sha256_hex(&pi), e["pos_i_sha256"].as_str().unwrap());
    assert_eq!(sha256_hex(&pv), e["pos_v_sha256"].as_str().unwrap());
}

/// Every gradient array within float32 rounding of Python's: the largest difference below 1e-4 of the array's largest
/// value (b2p by its absolute difference: its gradient, sum(p - pi) / B, is 0 but for rounding).
fn assert_close_grads(rust: &Net<f32>, python: &Net<f32>, what: &str) {
    for name in TRAINABLE {
        let (a, b) = (rust.file_array(name), python.file_array(name));
        let scale = b.iter().fold(0f32, |m, v| m.max(v.abs()));
        let diff = a.iter().zip(&b).fold(0f32, |m, (x, y)| m.max((x - y).abs()));
        if name == "b2p" {
            assert!(diff < 1e-6, "{what} {name}: {diff}");
        } else {
            assert!(diff <= 1e-4 * scale, "{what} {name}: max diff {diff} against max {scale}");
        }
    }
}

#[test]
fn loss_and_gradients_match_python() {
    let e = expected();
    let enc = Encoder::v4();
    let d = data();
    let batch = ids(&e["batch_ids"]);
    for (net_file, grads_file, key) in [("net.json", "grads.json", "net"), ("net-v2.json", "grads-v2.json", "net-v2")] {
        let nf = load_net(&fixture().join(net_file)).unwrap();
        let want = load_net(&fixture().join(grads_file)).unwrap().net;
        let ws = &e["stats"][key];
        for threads in [1, 3] {
            let mut st = Stepper::new(&nf.net, threads);
            let s = st.step(&nf.net, &d, &batch, &enc, nf.moves, 0.5, 0.7, true);
            for (name, v) in az_train::Stats::NAMES.iter().zip(s.values()) {
                let w = ws[*name].as_f64().unwrap();
                assert!((v - w).abs() < 1e-5, "{key} threads {threads} {name}: {v} against {w}");
            }
            assert_close_grads(st.grads(), &want, &format!("{key} threads {threads}"));
        }
        // the same in f64 (the finite-difference check's arithmetic) agrees as closely
        let mut bt = Batch::<f64>::default();
        let mut feat = Vec::new();
        d.fill_batch(&batch, &enc, nf.moves, 0.5, &mut bt, &mut feat);
        let (s, g) = az_train::loss_and_grads(&nf.net.cast::<f64>(), &bt, 0.7);
        assert!((s.policy_loss - ws["policy_loss"].as_f64().unwrap()).abs() < 1e-5);
        assert_close_grads(&g.cast::<f32>(), &want, &format!("{key} f64"));
    }
}

#[test]
fn an_input_that_never_varies_gets_exactly_python_s_zero_gradient() {
    // Input 5 is 2.5 in every position and the network's mean for it is 2.5: Python's gradient for its weights is
    // exactly 0, and so is Rust's.
    let e = expected();
    let nf = load_net(&fixture().join("net.json")).unwrap();
    let want = load_net(&fixture().join("grads.json")).unwrap().net;
    let h1 = nf.net.h1;
    assert!(want.w1t[5 * h1..6 * h1].iter().all(|&v| v == 0.0));
    let mut st = Stepper::new(&nf.net, 2);
    st.step(&nf.net, &data(), &ids(&e["batch_ids"]), &Encoder::v4(), nf.moves, 0.5, 0.7, true);
    assert!(st.grads().w1t[5 * h1..6 * h1].iter().all(|&v| v == 0.0), "{:?}", &st.grads().w1t[5 * h1..6 * h1]);
}

#[test]
fn adam_and_weight_decay_match_python_bit_for_bit() {
    // adam.json: Python's train() for 2 steps with every batch's gradients replaced by grads.json's.
    let mut net = load_net(&fixture().join("net.json")).unwrap().net;
    let g = load_net(&fixture().join("grads.json")).unwrap().net;
    let want = load_net(&fixture().join("adam.json")).unwrap().net;
    let mut adam = Adam::new(&net);
    for _ in 0..2 {
        let mut gs = g.clone();
        adam.update(&mut net, &mut gs, 1e-2, 1e-3);
    }
    for name in az_train::ORDER {
        let (a, b) = (net.file_array(name), want.file_array(name));
        let differ = a.iter().zip(&b).filter(|(x, y)| x.to_bits() != y.to_bits()).count();
        assert_eq!(differ, 0, "{name}: {differ} of {} values differ", a.len());
    }
}

fn record_stats(rec: &J, key: &str) -> Vec<f64> {
    match rec.get(key) {
        Some(J::Obj(o)) => o.iter().filter(|(k, _)| k != "decisions").map(|(_, v)| match v {
            J::Float(f) => *f,
            J::Int(i) => *i as f64,
            _ => f64::NAN,
        }).collect(),
        _ => vec![],
    }
}

fn py_stats(h: &Value, key: &str) -> Vec<f64> {
    az_train::Stats::NAMES.iter().map(|k| h["training"][key][*k].as_f64().unwrap()).collect()
}

#[test]
fn three_training_steps_follow_python() {
    // trained.json: Python's train(steps=3, batch=8, lr=1e-2, wd=1e-3, value_weight=0.7, q_weight=0.5, seed=5). The same
    // seed draws the same batches; the arithmetic differs only by rounding, so the weights and the records agree
    // closely but not bit for bit (measured: every weight but b2p within 7e-6). Adam moves a weight by up to about lr a
    // step whatever its gradient's size, and some gradients are 0 but for rounding: b2p's, sum(p - pi) / B, always; on
    // batches this small also bp's, uh's and the columns of ua that a decision's moves share, when a policy unit is
    // active for every move of each decision (the decision's terms are w2p * sum(p - pi) = 0). Such weights take
    // noise-driven steps of lr in both programs. So: every weight within 6 lr (three steps each way), 99% within 1e-5.
    let mut net = load_net(&fixture().join("net.json")).unwrap().net;
    let want = load_net(&fixture().join("trained.json")).unwrap();
    let opts = TrainOpts { steps: 3, batch: 8, lr: 1e-2, wd: 1e-3, value_weight: 0.7, q_weight: 0.5, seed: 5, threads: 1 };
    let rec = az_train::train(&mut net, &data(), &Encoder::v4(), &opts, &mut |_| {}).unwrap();
    let h = &want.header;
    for key in ["validation_start", "validation_end", "running"] {
        let (a, b) = (record_stats(&rec, key), py_stats(h, key));
        for (x, y) in a.iter().zip(&b) {
            assert!((x - y).abs() < 1e-4 * y.abs().max(1.0), "{key}: {a:?} against {b:?}");
        }
    }
    assert_eq!(rec.get("train_decisions"), Some(&J::Int(h["training"]["train_decisions"].as_i64().unwrap())));
    let (mut total, mut close) = (0usize, 0usize);
    for name in TRAINABLE {
        let (a, b) = (net.file_array(name), want.net.file_array(name));
        for (x, y) in a.iter().zip(&b) {
            let d = (x - y).abs();
            assert!(d <= 6.0 * 1e-2 + 1e-6, "{name}: {x} against {y}");
            total += 1;
            close += usize::from(d < 1e-5);
        }
    }
    assert!(close as f64 >= 0.99 * total as f64, "{close} of {total} weights within 1e-5 of Python's");
}

#[test]
fn the_header_is_pythons_byte_for_byte() {
    // format.json: az_net.save of net-v2.json's arrays with these header values (made_by None, an extra "moves" that
    // save drops, escapes, floats in both of repr's notations).
    let net = load_net(&fixture().join("net-v2.json")).unwrap().net;
    let training = J::obj(vec![
        ("steps", J::Int(3)),
        ("lr", J::Float(0.0001)),
        ("wd", J::Float(1e-05)),
        ("q_weight", J::Float(0.5)),
        ("records", J::obj(vec![("gen-001/selfplay", J::Int(2))])),
        ("validation_start", J::Null),
        ("validation_end", J::obj(vec![("value_loss", J::Float(0.5302556479335229)), ("decisions", J::Int(115072))])),
        ("running", J::Obj(vec![])),
        ("seconds", J::Float(137.31853413581848)),
        ("big", J::Float(1e16)),
        ("neg", J::Float(-2.5)),
        ("text", J::str("caf\u{e9} \"x\"\n")),
        ("list", J::Arr(vec![])),
        ("flag", J::Bool(true)),
    ]);
    let extra: Vec<(String, J)> = vec![
        ("generation", J::Int(3)),
        ("init", J::str("nets/net-002.json")),
        ("init_sha256", J::str("ab".repeat(32))),
        ("trained_on", J::Arr(vec![J::str("gen-001/selfplay"), J::str("gen-002/selfplay")])),
        ("standardized", J::Bool(false)),
        ("moves", J::Int(9)),
        ("training", training),
    ]
    .into_iter()
    .map(|(k, v)| (k.to_string(), v))
    .collect();
    let dir = tmpdir("format");
    save_net(&net, &dir.join("format.json"), "schema-x", 134, None, extra).unwrap();
    for f in ["format.json", "format.bin"] {
        assert_eq!(std::fs::read(dir.join(f)).unwrap(), std::fs::read(fixture().join(f)).unwrap(), "{f}");
    }
    let _ = std::fs::remove_dir_all(dir);
}

/// A recorded code as az.rs `move_codes` could make it: `to_def`, `to_atk` only with a challenge preview (`fight`), and
/// `exposed`, `exposed_free` only with a permanent (a quester or singer). AzNet::eval relies on both (it skips version
/// 3's numbers when `fight` is 0 and version 4's when no permanent is present), while `move_features` reads every
/// field; the fixture's random codes break the pairings.
fn as_played(c: &MoveCode) -> MoveCode {
    let mut c = *c;
    if c.fight == 0 {
        (c.to_def, c.to_atk) = (0, 0);
    }
    if (c.actor.flags | c.target.flags) & lorcana_planner::az::PERM_PRESENT == 0 {
        (c.exposed, c.exposed_free) = (0, 0);
    }
    c
}

#[test]
fn the_trainer_computes_the_network_the_search_computes() {
    // The trainer's forward pass against az.rs AzNet::eval (the search's network: the standardisation folded into
    // layer 1, the move features projected per card row) on the fixture's decisions, for both networks.
    let enc = Encoder::v4();
    let d = data();
    let all: Vec<usize> = (0..d.len()).filter(|&k| d.nmoves[k] > 0).collect();
    let codes_of = |k: usize| -> Vec<MoveCode> { d.codes[d.mov_start[k]..d.mov_start[k] + usize::from(d.nmoves[k])].iter().map(as_played).collect() };
    for name in ["net.json", "net-v2.json"] {
        let path = fixture().join(name);
        let nf = load_net(&path).unwrap();
        let az = AzNet::load(&path, &enc).unwrap();
        let mut bt = Batch::<f32>::default();
        let mut feat = vec![0f32; lorcana_planner::az::move_dim(enc.card_dim(), nf.moves)];
        for &k in &all {
            let p0 = d.pos_start[k];
            let x: Vec<(u32, f32)> = (p0..p0 + d.nnz[k] as usize).map(|j| (u32::from(d.pos_i[j]), f16_to_f32(d.pos_v[j]))).collect();
            let moves: Vec<Vec<(u32, f32)>> = codes_of(k)
                .iter()
                .map(|c| {
                    lorcana_planner::az::move_features(c, &enc, nf.moves, &mut feat);
                    feat.iter().enumerate().filter(|(_, v)| **v != 0.0).map(|(i, v)| (i as u32, *v)).collect()
                })
                .collect();
            let pi = vec![1.0 / moves.len() as f32; moves.len()];
            bt.push(&x, &moves, &pi, 0.0);
        }
        let (values, logits) = az_train::forward(&nf.net, &bt);
        let (mut s, mut lg) = (Scratch::default(), Vec::new());
        let mut at = 0;
        for (b, &k) in all.iter().enumerate() {
            let mut x = vec![0f32; enc.dim()];
            let p0 = d.pos_start[k];
            for j in p0..p0 + d.nnz[k] as usize {
                x[usize::from(d.pos_i[j])] = f16_to_f32(d.pos_v[j]);
            }
            let codes = codes_of(k);
            let v = az.eval(&x, &codes, &mut s, &mut lg);
            assert!((v - values[b]).abs() < 1e-5, "{name} decision {k}: value {v} against {}", values[b]);
            for (t, l) in lg.iter().enumerate() {
                assert!((l - logits[at + t]).abs() < 1e-4 * l.abs().max(1.0), "{name} decision {k} move {t}: {l} against {}", logits[at + t]);
            }
            at += lg.len();
        }
        assert_eq!(at, logits.len());
    }
}

#[test]
fn the_command_line_trains_and_initialises() {
    let bin = env!("CARGO_BIN_EXE_az_train");
    let encoder = Path::new(env!("CARGO_MANIFEST_DIR")).join("data/encoder-v4.json");
    let dir = tmpdir("cli");
    let run = |args: &[&str]| std::process::Command::new(bin).args(args).output().expect("az_train runs");
    let s = |p: &Path| p.to_str().unwrap().to_string();
    // init: a network az.rs loads, with zero output layers (uniform priors, value 0)
    let out = run(&["init", "--encoder", &s(&encoder), "--out", &s(&dir.join("init.json")), "--h1", "6", "--h2", "5", "--p", "4", "--seed", "1",
                    "--moves", "4"]);
    assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
    let enc = Encoder::v4();
    let az = AzNet::load(&dir.join("init.json"), &enc).unwrap();
    assert_eq!(az.moves(), 4);
    let nf = load_net(&dir.join("init.json")).unwrap();
    assert!(nf.net.wv.iter().chain(&nf.net.w2p).all(|&v| v == 0.0));
    assert_eq!(nf.header["generation"], 0);
    // train: refuses older records without --allow-v1-records, then trains exactly as the library does
    let mut args: Vec<String> = vec!["train".into(), "--data".into()];
    args.extend(records().iter().map(|p| s(p)));
    args.extend(["--init", &s(&fixture().join("net.json")), "--encoder", &s(&encoder), "--out", &s(&dir.join("t.json")), "--steps", "3",
                 "--batch", "8", "--lr", "1e-2", "--wd", "1e-3", "--value-weight", "0.7", "--q-weight", "0.5", "--seed", "5", "--generation", "4"]
                .iter().map(|x| x.to_string()));
    let refs: Vec<&str> = args.iter().map(String::as_str).collect();
    let out = run(&refs);
    assert_eq!(out.status.code(), Some(1));
    assert!(String::from_utf8_lossy(&out.stderr).contains("--allow-v1-records"));
    let mut with = refs.clone();
    with.push("--allow-v1-records");
    let out = run(&with);
    assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
    let stdout = String::from_utf8_lossy(&out.stdout);
    assert!(stdout.lines().last().unwrap().contains("validation value"), "{stdout}");
    let cli = load_net(&dir.join("t.json")).unwrap();
    let mut lib = load_net(&fixture().join("net.json")).unwrap().net;
    let opts = TrainOpts { steps: 3, batch: 8, lr: 1e-2, wd: 1e-3, value_weight: 0.7, q_weight: 0.5, seed: 5, threads: 1 };
    az_train::train(&mut lib, &data(), &enc, &opts, &mut |_| {}).unwrap();
    assert_eq!(cli.net, lib);
    let t = &cli.header["training"];
    for key in ["steps", "validation_start", "validation_end", "seconds", "running", "records", "trainer"] {
        assert!(!t[key].is_null(), "{key}");
    }
    assert_eq!(t["steps"], 3);
    assert_eq!(cli.header["generation"], 4);
    assert_eq!(cli.header["trained_on"].as_array().unwrap().len(), 4);
    let _ = std::fs::remove_dir_all(dir);
}
