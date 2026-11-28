//! net.rs against ValuePlannerPilot._value (planner/pilot3.py), on vectors and logits made by
//! planner/rust_net_parity.py.
//!
//! * `committed_fixture_matches_python` (always runs): the small fixture
//!   crates/planner/data/v4-net.parity.bin, real positions (stored corpus rows and positions
//!   v4's search scored in fresh Python games) plus random vectors.
//! * `external_parity` (ignored): the full set in `$PLANNER_NET_PARITY_DIR`; writes
//!   `rust.f64` there for `python3 -B -m planner.rust_net_parity report`.
//! * `logit_speed` (ignored): time per `Net::logit` call; run with `--profile planner`.
//!
//! numpy's matrix-vector product (Accelerate here) sums in an order of its own; net.rs sums
//! input by input, each product and sum rounded. So the logits may
//! differ in the last few bits; the tolerances below are far above that and far below
//! anything that could matter to the search.

use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_planner::net::Net;

const KINDS: [&str; 6] = ["corpus", "search", "uniform", "normal", "perturbed", "extreme"];

fn data(name: &str) -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("data").join(name)
}

fn ordered(x: f64) -> i128 {
    let i = x.to_bits() as i64;
    (if i < 0 { i64::MIN - i } else { i }) as i128
}

/// Steps between two doubles along the representable values (0: same value).
fn ulps(a: f64, b: f64) -> u64 {
    (ordered(a) - ordered(b)).unsigned_abs() as u64
}

/// Real positions keep every intermediate small; dense random vectors (732 inputs of size ~1)
/// build sums a hundred times larger, and their rounding grows with them.
fn tolerance(kind: usize, python: f64) -> f64 {
    let scale = python.abs().max(1.0);
    if matches!(KINDS[kind], "uniform" | "normal") {
        1e-10 * scale
    } else {
        1e-12 * scale
    }
}

#[derive(Default)]
struct Stats {
    n: usize,
    identical: usize,
    max_abs: f64,
    max_rel: f64,
    max_ulps: u64,
    hist: BTreeMap<u64, usize>,
}

impl Stats {
    fn add(&mut self, rust: f64, python: f64) {
        let d = (rust - python).abs();
        let u = ulps(rust, python);
        self.n += 1;
        self.identical += (u == 0) as usize;
        self.max_abs = self.max_abs.max(d);
        self.max_rel = self.max_rel.max(d / python.abs().max(f64::MIN_POSITIVE));
        self.max_ulps = self.max_ulps.max(u);
        *self.hist.entry(u.min(8)).or_default() += 1;
    }

    fn line(&self, name: &str) -> String {
        let hist: Vec<String> = self.hist.iter().map(|(k, v)| format!("{}{}:{v}", k, if *k == 8 { "+" } else { "" })).collect();
        format!(
            "{name:<10} n {:>6}  identical {:>6}  max |diff| {:.3e}  max rel {:.3e}  max ulps {:>3}  ulps {{{}}}",
            self.n, self.identical, self.max_abs, self.max_rel, self.max_ulps, hist.join(", ")
        )
    }
}

fn report(rows: &[(usize, f64, f64)]) -> BTreeMap<&'static str, Stats> {
    let mut by: BTreeMap<&'static str, Stats> = BTreeMap::new();
    for &(kind, rust, python) in rows {
        by.entry(KINDS[kind]).or_default().add(rust, python);
        by.entry("all").or_default().add(rust, python);
    }
    for (name, s) in &by {
        println!("{}", s.line(name));
    }
    by
}

fn u32_at(b: &[u8], at: &mut usize) -> u32 {
    let v = u32::from_le_bytes(b[*at..*at + 4].try_into().unwrap());
    *at += 4;
    v
}

/// (kind, features, Python logit) from planner/rust_net_parity.py's fixture format.
fn read_fixture(path: &Path) -> Vec<(usize, Vec<f32>, f64)> {
    let b = std::fs::read(path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
    assert_eq!(&b[..8], b"V4NETPAR", "not a parity fixture");
    let mut at = 8;
    assert_eq!(u32_at(&b, &mut at), 1, "fixture version");
    let dim = u32_at(&b, &mut at) as usize;
    let count = u32_at(&b, &mut at) as usize;
    let mut out = Vec::with_capacity(count);
    for _ in 0..count {
        let kind = u32_at(&b, &mut at) as usize;
        let nnz = u32_at(&b, &mut at) as usize;
        let idx: Vec<usize> = b[at..at + 2 * nnz].chunks_exact(2).map(|c| u16::from_le_bytes([c[0], c[1]]) as usize).collect();
        at += 2 * nnz;
        let mut x = vec![0.0f32; dim];
        for (k, c) in idx.iter().zip(b[at..at + 4 * nnz].chunks_exact(4)) {
            x[*k] = f32::from_le_bytes(c.try_into().unwrap());
        }
        at += 4 * nnz;
        let logit = f64::from_le_bytes(b[at..at + 8].try_into().unwrap());
        at += 8;
        out.push((kind, x, logit));
    }
    assert_eq!(at, b.len(), "trailing bytes in the fixture");
    out
}

#[test]
fn v4_weights_are_v4() {
    let net = Net::load(data("v4-net.json"));
    assert_eq!(net.sizes(), &[732, 128, 64, 1]);
    // planner/runs/night-20261117/v4/model.npz, the champion of the November 16-17 run.
    assert_eq!(net.source_path(), "planner/runs/night-20261117/v4/model.npz");
    assert_eq!(net.source_sha256(), "1660356043ffb70adcf688b49394c7b44c541663e63ae9ae57defe1bdad869d5");
    // Net::load already checked the .bin against the header's sha256; same file by either name.
    assert_eq!(Net::load(data("v4-net.bin")).bin_sha256(), net.bin_sha256());
    assert_eq!(Net::load(data("v4-net")).bin_sha256(), net.bin_sha256());
}

#[test]
fn committed_fixture_matches_python() {
    let net = Net::load(data("v4-net"));
    let fixture = read_fixture(&data("v4-net.parity.bin"));
    assert!(fixture.len() >= 100, "fixture has {} vectors", fixture.len());
    let mut rows = Vec::new();
    for (kind, x, python) in &fixture {
        let rust = net.logit(x);
        // Skipping zero inputs and the stack buffers change no bit against the plain loop.
        assert_eq!(rust.to_bits(), net.logit_reference(x).to_bits());
        assert!((rust - python).abs() <= tolerance(*kind, *python), "{}: rust {rust} python {python}", KINDS[*kind]);
        rows.push((*kind, rust, *python));
    }
    let by = report(&rows);
    assert!(by["corpus"].n > 0 && by["search"].n > 0);
}

fn read_f64(path: &Path) -> Vec<f64> {
    std::fs::read(path)
        .unwrap_or_else(|e| panic!("{}: {e}", path.display()))
        .chunks_exact(8)
        .map(|c| f64::from_le_bytes(c.try_into().unwrap()))
        .collect()
}

#[test]
#[ignore = "needs PLANNER_NET_PARITY_DIR from planner/rust_net_parity.py make"]
fn external_parity() {
    let dir = PathBuf::from(std::env::var("PLANNER_NET_PARITY_DIR").expect("set PLANNER_NET_PARITY_DIR"));
    let meta: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(dir.join("meta.json")).unwrap()).unwrap();
    let dim = meta["dim"].as_u64().unwrap() as usize;
    let net = Net::load(data("v4-net"));
    assert_eq!(net.inputs(), dim);
    let x: Vec<f32> = std::fs::read(dir.join("vectors.f32"))
        .unwrap()
        .chunks_exact(4)
        .map(|c| f32::from_le_bytes(c.try_into().unwrap()))
        .collect();
    let python = read_f64(&dir.join("python.f64"));
    let kinds: Vec<usize> = std::fs::read(dir.join("kinds.i32"))
        .unwrap()
        .chunks_exact(4)
        .map(|c| i32::from_le_bytes(c.try_into().unwrap()) as usize)
        .collect();
    assert_eq!(x.len(), dim * python.len());
    assert_eq!(kinds.len(), python.len());
    let t = Instant::now();
    let rust: Vec<f64> = x.chunks_exact(dim).map(|v| net.logit(v)).collect();
    let took = t.elapsed();
    let bytes: Vec<u8> = rust.iter().flat_map(|v| v.to_le_bytes()).collect();
    std::fs::write(dir.join("rust.f64"), bytes).unwrap();
    println!("{} vectors in {:?} ({:.0} ns each, one pass, cold)", rust.len(), took, took.as_nanos() as f64 / rust.len() as f64);
    let rows: Vec<(usize, f64, f64)> = (0..rust.len()).map(|i| (kinds[i], rust[i], python[i])).collect();
    report(&rows);
    for &(kind, r, p) in &rows {
        assert!((r - p).abs() <= tolerance(kind, p), "{}: rust {r} python {p}", KINDS[kind]);
    }
}

#[test]
#[ignore = "timing; run with --profile planner -- --ignored --nocapture"]
fn logit_speed() {
    // Per pass over the vectors: the fastest pass is the code's cost on an idle core, the
    // median what a busy machine gives (a niced process may also land on efficiency cores).
    let net = Net::load(data("v4-net"));
    let fixture = read_fixture(&data("v4-net.parity.bin"));
    for (kinds, passes) in [(&["corpus", "search"][..], 400), (&["uniform", "normal"][..], 400)] {
        let xs: Vec<&Vec<f32>> = fixture.iter().filter(|(k, _, _)| kinds.contains(&KINDS[*k])).map(|(_, x, _)| x).collect();
        let nnz: usize = xs.iter().map(|x| x.iter().filter(|v| **v != 0.0).count()).sum();
        let mut sink = 0.0;
        let mut per_call = Vec::with_capacity(passes);
        for _ in 0..passes {
            let t = Instant::now();
            for x in &xs {
                sink += net.logit(std::hint::black_box(x));
            }
            per_call.push(t.elapsed().as_nanos() as f64 / xs.len() as f64);
        }
        std::hint::black_box(sink);
        per_call.sort_by(f64::total_cmp);
        println!(
            "{:<15} {:>4} vectors, {:>5.1} nonzero inputs on average: fastest pass {:>6.0} ns per logit, median {:>6.0} ns ({} passes)",
            kinds.join("+"),
            xs.len(),
            nnz as f64 / xs.len() as f64,
            per_call[0],
            per_call[passes / 2],
            passes
        );
    }
}
