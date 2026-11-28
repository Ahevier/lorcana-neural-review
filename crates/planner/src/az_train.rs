//! Training for the AlphaZero-style network (az.rs `AzNet`), ported from planner/az_train.py and the training half of
//! planner/az_net.py (Nov 22, 2026), so that the network's move features exist in one language only: every feature
//! vector the trainer sees is az.rs `move_features` of the recorded `MoveCode` (records read by az.rs
//! `read_move_record`), the same code the search uses. bin az_train is the command line.
//!
//! What it reproduces from Python, and how closely:
//! * the records (`Data`): az_selfplay's dec/pos/mov files of move-record versions 1-5, older versions read with
//!   the fields they lack empty, `--clip-positions`, the decisions left out for having no visits; exactly;
//! * the validation split (`Data::split`: about 1 deal in 20, by pair id) and the standardisation
//!   (`Data::standardization`, float64 sums in Python's order): exactly;
//! * the batches: `ids = tr[rng.integers(0, len(tr), batch)]` with numpy's `default_rng(seed)` stream
//!   (crate::pycompat `Pcg64`): the same decisions, step for step, as Python with the same seed;
//! * the network and its loss (`loss_and_grads`): value loss (v - target)^2, target (1 - q_weight) z + q_weight q,
//!   policy cross-entropy against each decision's visit shares, weight decay on the weight matrices, Adam (b1 0.9,
//!   b2 0.999, eps 1e-8) in float32 with numpy's casting of the Python scalars; equal to Python's within float32
//!   rounding, NOT bit for bit: the sums run in another order than numpy's BLAS (sparse rows here, blocked dense
//!   products there), so trained weights drift apart by rounding as steps accumulate;
//! * the file (`save_net`): the `lorcana-az-net/1` header (Python's json.dumps(indent=1) text, keys in Python's
//!   order) and its float32 `.bin`, with the same `training` record plus a `trainer` entry naming this program.
//!
//! The network (az_net.py), with z = (x - mean) / std (a std of 0 read as 1) and h = relu(W2 relu(W1 z + b1) + b2):
//! the value tanh(wv . h + bv) and one logit per legal move w2p . relu(Ua a(m) + Uh h + bp) + b2p, a(m) the move's
//! features. Positions are sparse (about 180 of 1000 values) and so are move features (about 35 of 750): every
//! product here reads only the nonzero inputs. z is not sparse (the mean is subtracted), so layer 1 starts each
//! position from `Prep::base` = b1 + W1 z0 (z0 = the standardised value of a zero input) and adds the nonzero inputs'
//! (x / std) columns, the arithmetic az.rs `AzNet::load` folds into its first layer. Its weight gradient,
//! sum_b da1[b] z[b, i], is G_i + z0_i (sum_b da1[b] - S_i) with G_i and S_i summed over the positions where input i
//! is nonzero (`Work::s`): an input with the same value in every position of a batch (z = 0) gets a gradient of
//! exactly 0, as in Python, instead of rounding left over from two large sums.
//!
//! Weights are kept by input (w1t [dim][h1], w2t [h1][h2], uat [md][p], uht [h2][p]: the transposes of the file's
//! arrays) so each nonzero input adds one contiguous row; `Net::file_arrays` gives the file's layout back.
use std::path::{Path, PathBuf};
use std::time::Instant;

use crate::az::{move_dim, move_features, move_record_len, read_move_record, MoveCode, KINDS, MOVES_V1, MOVES_V2, MOVES_V5, NET_FORMAT};
use crate::encode::Encoder;
use crate::net::sha256_hex;
use crate::pycompat::{f16_to_f32, J, Pcg64};

/// Standard deviations below this are raised to it by `Data::standardization` (planner/az_net.py `STD_FLOOR`).
pub const STD_FLOOR: f64 = 0.1;
/// The arrays of a network file, in the file's order (planner/az_net.py `ORDER`).
pub const ORDER: [&str; 13] = ["mean", "std", "w1", "b1", "w2", "b2", "wv", "bv", "ua", "uh", "bp", "w2p", "b2p"];
/// The arrays training changes, in `Net::trainable` order (planner/az_train.py `TRAINABLE`).
pub const TRAINABLE: [&str; 11] = ["w1", "b1", "w2", "b2", "wv", "bv", "ua", "uh", "bp", "w2p", "b2p"];
/// Which of `TRAINABLE` get weight decay: the weight matrices (planner/az_train.py `DECAYED`).
pub const DECAYED: [bool; 11] = [true, false, true, false, true, false, true, true, false, true, false];
/// One decision in `VALIDATION_EVERY`, by pair id, is held out of training (planner/az_train.py `split`).
pub const VALIDATION_EVERY: u64 = 20;
/// The validation decisions are scored this many at a time (planner/az_train.py `evaluate`).
pub const EVAL_BATCH: usize = 1024;
/// Training logs its running averages every this many steps, and at the last.
pub const LOG_EVERY: usize = 200;

// ------------------------------------------------------------------ numbers
/// The float type the network is computed in: f32 for training (as Python), f64 for the finite-difference check.
pub trait Real:
    Copy
    + Send
    + Sync
    + PartialOrd
    + std::fmt::Debug
    + 'static
    + std::ops::Add<Output = Self>
    + std::ops::Sub<Output = Self>
    + std::ops::Mul<Output = Self>
    + std::ops::Div<Output = Self>
    + std::ops::AddAssign
{
    const ZERO: Self;
    const ONE: Self;
    fn of_f32(v: f32) -> Self;
    fn of_f64(v: f64) -> Self;
    fn f64(self) -> f64;
    fn tanh(self) -> Self;
    fn exp(self) -> Self;
    /// max(self, 0).
    #[inline]
    fn relu(self) -> Self {
        if self > Self::ZERO {
            self
        } else {
            Self::ZERO
        }
    }
}

impl Real for f32 {
    const ZERO: f32 = 0.0;
    const ONE: f32 = 1.0;
    #[inline]
    fn of_f32(v: f32) -> f32 {
        v
    }
    #[inline]
    fn of_f64(v: f64) -> f32 {
        v as f32
    }
    #[inline]
    fn f64(self) -> f64 {
        f64::from(self)
    }
    #[inline]
    fn tanh(self) -> f32 {
        f32::tanh(self)
    }
    #[inline]
    fn exp(self) -> f32 {
        f32::exp(self)
    }
}

impl Real for f64 {
    const ZERO: f64 = 0.0;
    const ONE: f64 = 1.0;
    #[inline]
    fn of_f32(v: f32) -> f64 {
        f64::from(v)
    }
    #[inline]
    fn of_f64(v: f64) -> f64 {
        v
    }
    #[inline]
    fn f64(self) -> f64 {
        self
    }
    #[inline]
    fn tanh(self) -> f64 {
        f64::tanh(self)
    }
    #[inline]
    fn exp(self) -> f64 {
        f64::exp(self)
    }
}

/// dst += a * x, term by term.
#[inline]
fn axpy<T: Real>(dst: &mut [T], a: T, x: &[T]) {
    for (d, &v) in dst.iter_mut().zip(x) {
        *d += a * v;
    }
}

/// [rows][cols] row-major -> [cols][rows].
fn transpose<T: Copy>(a: &[T], rows: usize, cols: usize) -> Vec<T> {
    assert_eq!(a.len(), rows * cols);
    let mut out = Vec::with_capacity(a.len());
    for c in 0..cols {
        for r in 0..rows {
            out.push(a[r * cols + c]);
        }
    }
    out
}

// ------------------------------------------------------------------ the network's arrays
/// The network's parameters (and, with the same shapes, their gradients), weights stored by input.
#[derive(Clone, Debug, PartialEq)]
pub struct Net<T> {
    pub dim: usize,
    pub h1: usize,
    pub h2: usize,
    pub p: usize,
    pub md: usize,
    /// The standardisation (not trained): [dim] each.
    pub mean: Vec<T>,
    pub std: Vec<T>,
    /// Layer 1 by input: [dim][h1] (the file's w1 is [h1][dim]).
    pub w1t: Vec<T>,
    pub b1: Vec<T>,
    /// Layer 2 by input: [h1][h2] (the file's w2 is [h2][h1]).
    pub w2t: Vec<T>,
    pub b2: Vec<T>,
    pub wv: Vec<T>,
    pub bv: Vec<T>,
    /// The move features' projection by input: [md][p] (the file's ua is [p][md]).
    pub uat: Vec<T>,
    /// The trunk's projection by input: [h2][p] (the file's uh is [p][h2]).
    pub uht: Vec<T>,
    pub bp: Vec<T>,
    pub w2p: Vec<T>,
    pub b2p: Vec<T>,
}

impl<T: Real> Net<T> {
    /// Every array 0, std 1.
    pub fn zeros(dim: usize, h1: usize, h2: usize, p: usize, md: usize) -> Net<T> {
        Net { dim, h1, h2, p, md, mean: vec![T::ZERO; dim], std: vec![T::ONE; dim], w1t: vec![T::ZERO; dim * h1], b1: vec![T::ZERO; h1],
              w2t: vec![T::ZERO; h1 * h2], b2: vec![T::ZERO; h2], wv: vec![T::ZERO; h2], bv: vec![T::ZERO; 1],
              uat: vec![T::ZERO; md * p], uht: vec![T::ZERO; h2 * p], bp: vec![T::ZERO; p], w2p: vec![T::ZERO; p], b2p: vec![T::ZERO; 1] }
    }

    /// The `TRAINABLE` arrays, in that order.
    pub fn trainable(&self) -> [&Vec<T>; 11] {
        [&self.w1t, &self.b1, &self.w2t, &self.b2, &self.wv, &self.bv, &self.uat, &self.uht, &self.bp, &self.w2p, &self.b2p]
    }

    pub fn trainable_mut(&mut self) -> [&mut Vec<T>; 11] {
        [&mut self.w1t, &mut self.b1, &mut self.w2t, &mut self.b2, &mut self.wv, &mut self.bv, &mut self.uat, &mut self.uht,
         &mut self.bp, &mut self.w2p, &mut self.b2p]
    }

    /// The same network in another float type.
    pub fn cast<U: Real>(&self) -> Net<U> {
        let c = |v: &Vec<T>| v.iter().map(|x| U::of_f64(x.f64())).collect::<Vec<U>>();
        Net { dim: self.dim, h1: self.h1, h2: self.h2, p: self.p, md: self.md, mean: c(&self.mean), std: c(&self.std), w1t: c(&self.w1t),
              b1: c(&self.b1), w2t: c(&self.w2t), b2: c(&self.b2), wv: c(&self.wv), bv: c(&self.bv), uat: c(&self.uat), uht: c(&self.uht),
              bp: c(&self.bp), w2p: c(&self.w2p), b2p: c(&self.b2p) }
    }

    /// Array `name` of `ORDER` in the file's layout (planner/az_net.py's shapes, row-major).
    pub fn file_array(&self, name: &str) -> Vec<T> {
        match name {
            "mean" => self.mean.clone(),
            "std" => self.std.clone(),
            "w1" => transpose(&self.w1t, self.dim, self.h1),
            "b1" => self.b1.clone(),
            "w2" => transpose(&self.w2t, self.h1, self.h2),
            "b2" => self.b2.clone(),
            "wv" => self.wv.clone(),
            "bv" => self.bv.clone(),
            "ua" => transpose(&self.uat, self.md, self.p),
            "uh" => transpose(&self.uht, self.h2, self.p),
            "bp" => self.bp.clone(),
            "w2p" => self.w2p.clone(),
            "b2p" => self.b2p.clone(),
            other => panic!("no array {other}"),
        }
    }

    /// The number of values of array `name` (planner/az_net.py `load`'s shapes).
    pub fn file_len(&self, name: &str) -> usize {
        match name {
            "mean" | "std" => self.dim,
            "w1" => self.h1 * self.dim,
            "b1" => self.h1,
            "w2" => self.h2 * self.h1,
            "b2" | "wv" => self.h2,
            "bv" | "b2p" => 1,
            "ua" => self.p * self.md,
            "uh" => self.p * self.h2,
            "bp" | "w2p" => self.p,
            other => panic!("no array {other}"),
        }
    }

    /// Sets array `name` from the file's layout.
    pub fn set_file_array(&mut self, name: &str, a: Vec<T>) {
        assert_eq!(a.len(), self.file_len(name), "array {name}");
        match name {
            "mean" => self.mean = a,
            "std" => self.std = a,
            "w1" => self.w1t = transpose(&a, self.h1, self.dim),
            "b1" => self.b1 = a,
            "w2" => self.w2t = transpose(&a, self.h2, self.h1),
            "b2" => self.b2 = a,
            "wv" => self.wv = a,
            "bv" => self.bv = a,
            "ua" => self.uat = transpose(&a, self.p, self.md),
            "uh" => self.uht = transpose(&a, self.p, self.h2),
            "bp" => self.bp = a,
            "w2p" => self.w2p = a,
            "b2p" => self.b2p = a,
            other => panic!("no array {other}"),
        }
    }
}

/// The move-feature version a network header names (`"moves"`, absent = 1; planner/az_net.py `version_of`).
pub fn version_of(header: &serde_json::Value) -> Result<u8, String> {
    let v = match header.get("moves") {
        None => i64::from(MOVES_V1),
        Some(m) => m.as_i64().ok_or_else(|| format!("move features version {m}: 1 to 5"))?,
    };
    if !(i64::from(MOVES_V1)..=i64::from(MOVES_V5)).contains(&v) {
        return Err(format!("move features version {v}: 1 to 5"));
    }
    Ok(v as u8)
}

/// The move-feature version a `ua` of width `md` is for (planner/az_net.py `moves_of`).
pub fn moves_of(md: usize, card_dim: usize) -> Result<u8, String> {
    (MOVES_V1..=MOVES_V5)
        .find(|&v| move_dim(card_dim, v) == md)
        .ok_or_else(|| format!("move_dim {md} fits no move-feature version for card_dim {card_dim}"))
}

/// A network file read for training: its parameters and its header.
pub struct NetFile {
    pub net: Net<f32>,
    pub header: serde_json::Value,
    pub moves: u8,
    pub card_dim: usize,
    pub schema_id: String,
}

fn header_usize(h: &serde_json::Value, key: &str, path: &Path) -> Result<usize, String> {
    h.get(key).and_then(|v| v.as_u64()).map(|v| v as usize).ok_or_else(|| format!("{}: no {key} in the header", path.display()))
}

/// Reads a `lorcana-az-net/1` network (planner/az_net.py `load`): the header's format, its move_dim against its move
/// features, the `.bin`'s sha256 when the header has one, and every array's length.
pub fn load_net(path: &Path) -> Result<NetFile, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let header: serde_json::Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
    let format = header.get("format").and_then(|f| f.as_str()).unwrap_or("");
    if format != NET_FORMAT {
        return Err(format!("{}: format {format:?}, expected {NET_FORMAT:?}", path.display()));
    }
    let moves = version_of(&header).map_err(|e| format!("{}: {e}", path.display()))?;
    let card_dim = header_usize(&header, "card_dim", path)?;
    let md = header_usize(&header, "move_dim", path)?;
    if md != move_dim(card_dim, moves) {
        return Err(format!("{}: move_dim {md} does not fit move features {moves}", path.display()));
    }
    let (dim, h1, h2, p) = (header_usize(&header, "dim", path)?, header_usize(&header, "h1", path)?, header_usize(&header, "h2", path)?,
                            header_usize(&header, "p", path)?);
    let bin = match header.get("bin").and_then(|b| b.as_str()) {
        Some(b) => path.with_file_name(b),
        None => path.with_extension("bin"),
    };
    let blob = std::fs::read(&bin).map_err(|e| format!("{}: {e}", bin.display()))?;
    if let Some(want) = header.get("bin_sha256").and_then(|s| s.as_str()) {
        if sha256_hex(&blob) != want {
            return Err(format!("{}: the .bin does not match its sha256", path.display()));
        }
    }
    let flat: Vec<f32> = blob.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
    let mut net = Net::<f32>::zeros(dim, h1, h2, p, md);
    for name in ORDER {
        let a = header.get("arrays").and_then(|a| a.get(name)).and_then(|a| a.as_array())
            .ok_or_else(|| format!("{}: no array {name}", path.display()))?;
        let (off, n) = match (a.first().and_then(|v| v.as_u64()), a.get(1).and_then(|v| v.as_u64())) {
            (Some(o), Some(n)) => (o as usize, n as usize),
            _ => return Err(format!("{}: array {name}: not [offset, length]", path.display())),
        };
        if n != net.file_len(name) || off + n > flat.len() {
            return Err(format!("{}: array {name}: {n} values at {off}, expected {} within {}", path.display(), net.file_len(name), flat.len()));
        }
        net.set_file_array(name, flat[off..off + n].to_vec());
    }
    let schema_id = header.get("schema_id").and_then(|s| s.as_str()).unwrap_or("").to_string();
    Ok(NetFile { net, header, moves, card_dim, schema_id })
}

/// Writes `path` (the header) and its `.bin` (planner/az_net.py `save`) and returns the header. A version 2+ network's
/// header says which version it reads (`"moves"`); a version 1 header has no `"moves"`. `extra` follows the fixed
/// keys (a key already there keeps its place and takes the new value, as a Python dict update does).
pub fn save_net(net: &Net<f32>, path: &Path, schema_id: &str, card_dim: usize, made_by: Option<&str>, extra: Vec<(String, J)>)
                -> Result<J, String> {
    let moves = moves_of(net.md, card_dim)?;
    let mut h: Vec<(String, J)> = vec![("format".into(), J::str(NET_FORMAT))];
    for (k, v) in [("dim", net.dim), ("h1", net.h1), ("h2", net.h2), ("p", net.p), ("move_dim", net.md)] {
        h.push((k.into(), J::Int(v as i64)));
    }
    if moves >= MOVES_V2 {
        h.push(("moves".into(), J::Int(i64::from(moves))));
    }
    let mut arrays = Vec::new();
    let mut blob: Vec<u8> = Vec::new();
    let mut off = 0usize;
    for name in ORDER {
        let a = net.file_array(name);
        arrays.push((name.to_string(), J::Arr(vec![J::Int(off as i64), J::Int(a.len() as i64)])));
        for v in &a {
            blob.extend_from_slice(&v.to_le_bytes());
        }
        off += a.len();
    }
    let bin_path = path.with_extension("bin");
    let bin_name = bin_path.file_name().and_then(|n| n.to_str()).ok_or_else(|| format!("{}: no file name", path.display()))?.to_string();
    h.push(("card_dim".into(), J::Int(card_dim as i64)));
    h.push(("schema_id".into(), J::str(schema_id)));
    h.push(("arrays".into(), J::Obj(arrays)));
    h.push(("bin".into(), J::Str(bin_name)));
    h.push(("bin_sha256".into(), J::Str(sha256_hex(&blob))));
    h.push(("made_by".into(), made_by.map_or(J::Null, J::str)));
    for (k, v) in extra.into_iter().filter(|(k, _)| k != "moves") {
        match h.iter_mut().find(|(key, _)| *key == k) {
            Some(slot) => slot.1 = v,
            None => h.push((k, v)),
        }
    }
    let header = J::Obj(h);
    std::fs::write(&bin_path, &blob).map_err(|e| format!("{}: {e}", bin_path.display()))?;
    std::fs::write(path, crate::pycompat::dumps(&header) + "\n").map_err(|e| format!("{}: {e}", path.display()))?;
    Ok(header)
}

/// A fresh network (planner/az_net.py `init`): He-scaled hidden layers (normal * sqrt(2 / fan-in), drawn in the order
/// w1, w2, ua, uh) and zero output layers, so its priors are exactly uniform and its values exactly 0; mean 0, std 1.
/// The normals are `Pcg64::standard_normal`'s, not numpy's: the weights differ from Python's for the same seed.
pub fn init_net(dim: usize, card_dim: usize, h1: usize, h2: usize, p: usize, seed: u64, moves: u8) -> Net<f32> {
    let md = move_dim(card_dim, moves);
    let mut r = Pcg64::from_seed(seed);
    let mut he = |rows: usize, cols: usize| -> Vec<f32> {
        let s = (2.0 / cols as f64).sqrt();
        (0..rows * cols).map(|_| (r.standard_normal() * s) as f32).collect()
    };
    let (w1, w2, ua, uh) = (he(h1, dim), he(h2, h1), he(p, md), he(p, h2));
    let mut net = Net::<f32>::zeros(dim, h1, h2, p, md);
    net.set_file_array("w1", w1);
    net.set_file_array("w2", w2);
    net.set_file_array("ua", ua);
    net.set_file_array("uh", uh);
    net
}

// ------------------------------------------------------------------ the records
/// The move-record version of an az_selfplay folder: its run.json `"moves"` (absent, or no run.json: 1).
pub fn records_version(folder: &Path) -> Result<u8, String> {
    let run = folder.join("run.json");
    if !run.exists() {
        return Ok(MOVES_V1);
    }
    let r: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(&run).map_err(|e| format!("{}: {e}", run.display()))?)
        .map_err(|e| format!("{}: {e}", run.display()))?;
    let v = match r.get("moves") {
        None => i64::from(MOVES_V1),
        Some(m) => m.as_i64().ok_or_else(|| format!("{}: move records version {m}: 1 to 5", folder.display()))?,
    };
    if !(i64::from(MOVES_V1)..=i64::from(MOVES_V5)).contains(&v) {
        return Err(format!("{}: move records version {v}: 1 to 5", folder.display()));
    }
    Ok(v as u8)
}

/// Every searched decision of one or more az_selfplay folders (planner/az_train.py `Data`). Positions are kept as
/// stored (index u16, value f16 bits) and moves as codes of every field (older records with the fields they lack
/// empty, `read_move_record`).
#[derive(Clone, Debug, Default)]
pub struct Data {
    /// The folders as given.
    pub dirs: Vec<String>,
    /// Each folder's record version, keyed as Python keys `records` (`pycompat::py_path_str`), first appearance first.
    pub versions: Vec<(String, u8)>,
    pub dim: usize,
    pub game: Vec<u64>,
    pub z: Vec<i8>,
    pub root_value: Vec<f32>,
    pub nmoves: Vec<u16>,
    pub nnz: Vec<u32>,
    pub pos_start: Vec<usize>,
    pub mov_start: Vec<usize>,
    pub pos_i: Vec<u16>,
    pub pos_v: Vec<u16>,
    pub codes: Vec<MoveCode>,
    pub visits: Vec<u16>,
    /// The decision has a recorded move and a visit.
    pub usable: Vec<bool>,
}

fn read_exact_records(path: &Path, size: usize) -> Result<Vec<u8>, String> {
    let b = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    if b.len() % size != 0 {
        return Err(format!("{}: {} bytes, not whole {size}-byte records", path.display(), b.len()));
    }
    Ok(b)
}

impl Data {
    /// Reads the folders' shards (`dec-NN.bin`, `pos-NN.bin`, `mov-NN.bin`, NN in name order). `clip`
    /// (`--clip-positions`): position values at index `dim` or beyond are dropped (records made with a wider encoder).
    pub fn load(dirs: &[PathBuf], dim: usize, clip: bool) -> Result<Data, String> {
        let mut d = Data { dirs: dirs.iter().map(|p| p.to_string_lossy().into_owned()).collect(), dim, ..Data::default() };
        let mut shards = 0usize;
        for folder in dirs {
            let version = records_version(folder)?;
            let key = crate::pycompat::py_path_str(&folder.to_string_lossy());
            match d.versions.iter_mut().find(|(k, _)| *k == key) {
                Some(slot) => slot.1 = version,
                None => d.versions.push((key, version)),
            }
            let mut slots: Vec<String> = std::fs::read_dir(folder)
                .map_err(|e| format!("{}: {e}", folder.display()))?
                .filter_map(|e| e.ok())
                .filter_map(|e| e.file_name().to_str().map(String::from))
                .filter(|n| n.starts_with("dec-") && n.ends_with(".bin") && n.len() >= 8)
                .map(|n| n[4..n.len() - 4].to_string())
                .collect();
            slots.sort();
            let rec = move_record_len(version);
            for s in slots {
                let dec = read_exact_records(&folder.join(format!("dec-{s}.bin")), 32)?;
                let pos = read_exact_records(&folder.join(format!("pos-{s}.bin")), 4)?;
                let mov = read_exact_records(&folder.join(format!("mov-{s}.bin")), rec)?;
                let (mut sum_nnz, mut sum_moves) = (0usize, 0usize);
                for r in dec.chunks_exact(32) {
                    d.game.push(u64::from_le_bytes(r[0..8].try_into().expect("8 bytes")));
                    d.z.push(r[13] as i8);
                    let nm = u16::from_le_bytes([r[14], r[15]]);
                    let nz = u16::from_le_bytes([r[16], r[17]]);
                    d.nmoves.push(nm);
                    d.nnz.push(u32::from(nz));
                    d.root_value.push(f32::from_le_bytes(r[20..24].try_into().expect("4 bytes")));
                    sum_nnz += usize::from(nz);
                    sum_moves += usize::from(nm);
                }
                if sum_nnz != pos.len() / 4 || sum_moves != mov.len() / rec {
                    return Err(format!("{}: shard {s} records do not add up", folder.display()));
                }
                for r in pos.chunks_exact(4) {
                    d.pos_i.push(u16::from_le_bytes([r[0], r[1]]));
                    d.pos_v.push(u16::from_le_bytes([r[2], r[3]]));
                }
                for r in mov.chunks_exact(rec) {
                    let (c, v) = read_move_record(r, version);
                    d.codes.push(c);
                    d.visits.push(v);
                }
                shards += 1;
            }
        }
        if shards == 0 {
            return Err(format!("no records in {:?}", d.dirs));
        }
        d.mov_start = exclusive_cumsum(d.nmoves.iter().map(|&n| usize::from(n)));
        d.pos_start = exclusive_cumsum(d.nnz.iter().map(|&n| n as usize));
        d.usable = (0..d.len())
            .map(|k| {
                let s = d.mov_start[k];
                d.nmoves[k] > 0 && d.visits[s..s + usize::from(d.nmoves[k])].iter().any(|&v| v > 0)
            })
            .collect();
        if clip {
            let (mut i_out, mut v_out) = (Vec::with_capacity(d.pos_i.len()), Vec::with_capacity(d.pos_v.len()));
            for k in 0..d.len() {
                let s = d.pos_start[k];
                let mut kept = 0u32;
                for j in s..s + d.nnz[k] as usize {
                    if usize::from(d.pos_i[j]) < dim {
                        i_out.push(d.pos_i[j]);
                        v_out.push(d.pos_v[j]);
                        kept += 1;
                    }
                }
                d.nnz[k] = kept;
            }
            d.pos_i = i_out;
            d.pos_v = v_out;
            d.pos_start = exclusive_cumsum(d.nnz.iter().map(|&n| n as usize));
        }
        if let Some(&m) = d.pos_i.iter().max() {
            if usize::from(m) >= dim {
                return Err(format!("position index {m} beyond dim {dim}"));
            }
        }
        // bin az_selfplay writes each position's nonzero values once, by index: the sparse products rely on it.
        for k in 0..d.len() {
            let s = d.pos_start[k];
            let row = &d.pos_i[s..s + d.nnz[k] as usize];
            if row.windows(2).any(|w| w[0] >= w[1]) {
                return Err(format!("decision {k} (game {}): position indices not strictly increasing", d.game[k]));
            }
        }
        Ok(d)
    }

    /// The number of decisions.
    pub fn len(&self) -> usize {
        self.game.len()
    }

    pub fn is_empty(&self) -> bool {
        self.game.is_empty()
    }

    pub fn oldest_version(&self) -> u8 {
        self.versions.iter().map(|v| v.1).min().unwrap_or(MOVES_V1)
    }

    /// Checks every code the network of move features `version` reads against the card table (`rows` rows) and the
    /// kinds: Python would stop at the first batch holding a bad one, this stops before training.
    pub fn check_codes(&self, rows: usize, version: u8) -> Result<(), String> {
        let read = if version >= MOVES_V2 { 5 } else { 2 };
        for (k, c) in self.codes.iter().enumerate() {
            let cards = [c.src, c.dst, c.pick, c.about, c.aux];
            if usize::from(c.kind) >= KINDS || cards[..read].iter().any(|&r| r >= 0 && r as usize >= rows) {
                return Err(format!("recorded move {k}: kind {} or a card row beyond the table's {rows} rows: {c:?}", c.kind));
            }
        }
        Ok(())
    }

    /// (train ids, validation ids): about one deal in `every`, chosen by pair id (game / 2: both starts of a deal share
    /// its decks and cards, so they are held out together), is validation; decisions not `usable` are in neither.
    pub fn split(&self, every: u64) -> (Vec<usize>, Vec<usize>) {
        let (mut tr, mut va) = (Vec::new(), Vec::new());
        for k in 0..self.len() {
            if !self.usable[k] {
                continue;
            }
            let pair = self.game[k] / 2;
            if (pair.wrapping_mul(2_654_435_761) & 0xFFFF_FFFF) % every == 0 {
                va.push(k);
            } else {
                tr.push(k);
            }
        }
        (tr, va)
    }

    /// The standardisation of the positions (every decision counts): (mean, max(std, STD_FLOOR)), summed in float64 in
    /// Python's order (blocks of 2^24 values, each summed from zero), so it equals Python's bit for bit.
    pub fn standardization(&self) -> (Vec<f32>, Vec<f32>) {
        let n = self.len().max(1) as f64;
        let (mut s, mut q) = (vec![0f64; self.dim], vec![0f64; self.dim]);
        let (mut bs, mut bq) = (vec![0f64; self.dim], vec![0f64; self.dim]);
        for (ci, cv) in self.pos_i.chunks(1 << 24).zip(self.pos_v.chunks(1 << 24)) {
            bs.fill(0.0);
            bq.fill(0.0);
            for (&i, &v) in ci.iter().zip(cv) {
                let v = f64::from(f16_to_f32(v));
                bs[usize::from(i)] += v;
                bq[usize::from(i)] += v * v;
            }
            for i in 0..self.dim {
                s[i] += bs[i];
                q[i] += bq[i];
            }
        }
        let mean: Vec<f32> = s.iter().map(|&x| (x / n) as f32).collect();
        let std: Vec<f32> = s
            .iter()
            .zip(&q)
            .map(|(&x, &y)| {
                let (m, m2) = (x / n, y / n);
                (m2 - m * m).max(0.0).sqrt().max(STD_FLOOR) as f32
            })
            .collect();
        (mean, std)
    }

    /// The decisions `ids` as a batch (planner/az_train.py `Data.batch` and az_net `features`): each position's nonzero
    /// values, each recorded move's nonzero features (az.rs `move_features` for move features `version`), the visit
    /// shares and the value targets, (1 - q_weight) z + q_weight q in float32 as Python mixes them (z alone for 0).
    pub fn fill_batch<T: Real>(&self, ids: &[usize], enc: &Encoder, version: u8, q_weight: f64, out: &mut Batch<T>, feat: &mut Vec<f32>) {
        out.clear();
        feat.resize(move_dim(enc.card_dim(), version), 0.0);
        let (qz, qq) = ((1.0 - q_weight) as f32, q_weight as f32);
        for &k in ids {
            let s = self.pos_start[k];
            for j in s..s + self.nnz[k] as usize {
                out.x_idx.push(u32::from(self.pos_i[j]));
                out.x_val.push(T::of_f32(f16_to_f32(self.pos_v[j])));
            }
            out.x_start.push(out.x_idx.len());
            let ms = self.mov_start[k];
            let moves = ms..ms + usize::from(self.nmoves[k]);
            let total: f32 = self.visits[moves.clone()].iter().map(|&v| f32::from(v)).sum();
            for m in moves {
                move_features(&self.codes[m], enc, version, feat);
                for (c, &v) in feat.iter().enumerate() {
                    if v != 0.0 {
                        out.a_idx.push(c as u32);
                        out.a_val.push(T::of_f32(v));
                    }
                }
                out.a_start.push(out.a_idx.len());
                out.pi.push(T::of_f32(f32::from(self.visits[m]) / total));
            }
            out.m_start.push(out.pi.len());
            let z = f32::from(self.z[k]);
            out.z.push(T::of_f32(if q_weight != 0.0 { qz * z + qq * self.root_value[k] } else { z }));
        }
    }
}

fn exclusive_cumsum(n: impl Iterator<Item = usize>) -> Vec<usize> {
    let mut acc = 0usize;
    n.map(|x| {
        let s = acc;
        acc += x;
        s
    })
    .collect()
}

/// Decisions ready for the network: positions and move features as sparse rows (CSR), visit shares, value targets.
#[derive(Clone, Debug)]
pub struct Batch<T> {
    /// Decision b's position values are `x_idx[x_start[b]..x_start[b + 1]]` (indices increasing) and `x_val`.
    pub x_start: Vec<usize>,
    pub x_idx: Vec<u32>,
    pub x_val: Vec<T>,
    /// Decision b's moves are `m_start[b]..m_start[b + 1]`.
    pub m_start: Vec<usize>,
    /// Move m's nonzero features are `a_idx[a_start[m]..a_start[m + 1]]` and `a_val`.
    pub a_start: Vec<usize>,
    pub a_idx: Vec<u32>,
    pub a_val: Vec<T>,
    /// Each move's visit share.
    pub pi: Vec<T>,
    /// Each decision's value target.
    pub z: Vec<T>,
}

impl<T: Real> Default for Batch<T> {
    fn default() -> Self {
        Batch { x_start: vec![0], x_idx: Vec::new(), x_val: Vec::new(), m_start: vec![0], a_start: vec![0], a_idx: Vec::new(),
                a_val: Vec::new(), pi: Vec::new(), z: Vec::new() }
    }
}

impl<T: Real> Batch<T> {
    pub fn len(&self) -> usize {
        self.z.len()
    }

    pub fn is_empty(&self) -> bool {
        self.z.is_empty()
    }

    pub fn clear(&mut self) {
        for v in [&mut self.x_start, &mut self.m_start, &mut self.a_start] {
            v.clear();
            v.push(0);
        }
        self.x_idx.clear();
        self.x_val.clear();
        self.a_idx.clear();
        self.a_val.clear();
        self.pi.clear();
        self.z.clear();
    }

    /// Adds one decision: its position's nonzero values (indices increasing), each move's nonzero features, the
    /// visit shares and the value target.
    pub fn push(&mut self, x: &[(u32, T)], moves: &[Vec<(u32, T)>], pi: &[T], z: T) {
        assert_eq!(moves.len(), pi.len());
        for &(i, v) in x {
            self.x_idx.push(i);
            self.x_val.push(v);
        }
        self.x_start.push(self.x_idx.len());
        for (m, &share) in moves.iter().zip(pi) {
            for &(c, v) in m {
                self.a_idx.push(c);
                self.a_val.push(v);
            }
            self.a_start.push(self.a_idx.len());
            self.pi.push(share);
        }
        self.m_start.push(self.pi.len());
        self.z.push(z);
    }
}

// ------------------------------------------------------------------ the loss and its gradients
/// The batch statistics planner/az_net.py `loss_and_grads` reports, in its order.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct Stats {
    pub value_loss: f64,
    pub policy_loss: f64,
    pub policy_entropy: f64,
    pub target_entropy: f64,
    pub top1_agree: f64,
}

impl Stats {
    pub const NAMES: [&'static str; 5] = ["value_loss", "policy_loss", "policy_entropy", "target_entropy", "top1_agree"];

    pub fn values(&self) -> [f64; 5] {
        [self.value_loss, self.policy_loss, self.policy_entropy, self.target_entropy, self.top1_agree]
    }

    pub fn from_values(v: [f64; 5]) -> Stats {
        Stats { value_loss: v[0], policy_loss: v[1], policy_entropy: v[2], target_entropy: v[3], top1_agree: v[4] }
    }
}

/// What a step computes once from the parameters, for every decision.
pub struct Prep<T> {
    /// Layer 1's activations of a position with no nonzero value: b1 + W1 z0 (summed in f64).
    pub base: Vec<T>,
    /// z0: the standardised value of a zero input, (0 - mean) / std.
    pub zb: Vec<T>,
    /// The std as az_net `effective_std` reads it (0 read as 1).
    pub stde: Vec<T>,
    /// Layer 2 and the trunk's projection by output (the file's layout), for the backward pass: [h2][h1], [p][h2].
    pub w2: Vec<T>,
    pub uh: Vec<T>,
}

pub fn prepare<T: Real>(net: &Net<T>) -> Prep<T> {
    let stde: Vec<T> = net.std.iter().map(|&s| if s > T::ZERO { s } else { T::ONE }).collect();
    let zb: Vec<T> = net.mean.iter().zip(&stde).map(|(&m, &s)| (T::ZERO - m) / s).collect();
    let mut acc = vec![0f64; net.h1];
    for (i, &z) in zb.iter().enumerate() {
        let z = z.f64();
        if z != 0.0 {
            for (a, w) in acc.iter_mut().zip(&net.w1t[i * net.h1..(i + 1) * net.h1]) {
                *a += z * w.f64();
            }
        }
    }
    let base = acc.iter().zip(&net.b1).map(|(&a, &b)| T::of_f64(b.f64() + a)).collect();
    Prep { base, zb, stde, w2: transpose(&net.w2t, net.h1, net.h2), uh: transpose(&net.uht, net.h2, net.p) }
}

/// Work space for a run of decisions: per-decision buffers, and the gradient sums (`g`, and `s`: per input, the sum
/// of layer 1's activation gradients over the positions where the input is nonzero).
pub struct Work<T> {
    h1: Vec<T>,
    a2: Vec<T>,
    h2: Vec<T>,
    u: Vec<T>,
    pre: Vec<T>,
    logit: Vec<T>,
    prob: Vec<T>,
    dpre: Vec<T>,
    du: Vec<T>,
    da2: Vec<T>,
    da1: Vec<T>,
    nz1: Vec<usize>,
    nz2: Vec<usize>,
    pub g: Net<T>,
    pub s: Vec<T>,
    pub batch: Batch<T>,
    feat: Vec<f32>,
}

impl<T: Real> Work<T> {
    pub fn new(net: &Net<T>) -> Work<T> {
        let mut g = Net::<T>::zeros(net.dim, net.h1, net.h2, net.p, net.md);
        g.mean.clear();
        g.std.clear();
        Work { h1: Vec::new(), a2: Vec::new(), h2: Vec::new(), u: Vec::new(), pre: Vec::new(), logit: Vec::new(), prob: Vec::new(),
               dpre: vec![T::ZERO; net.p], du: vec![T::ZERO; net.p], da2: vec![T::ZERO; net.h2], da1: vec![T::ZERO; net.h1],
               nz1: Vec::new(), nz2: Vec::new(), g, s: vec![T::ZERO; net.dim * net.h1], batch: Batch::default(), feat: Vec::new() }
    }

    fn zero_grads(&mut self) {
        for a in self.g.trainable_mut() {
            a.fill(T::ZERO);
        }
        self.s.fill(T::ZERO);
    }
}

/// The loss sums of a run of decisions (divided by the batch's size at the end).
#[derive(Clone, Copy, Debug, Default)]
struct Sums {
    v: [f64; 5],
}

/// The forward pass (and with `grads` the backward pass, added into `w.g` and `w.s`) of every decision of `bt`, for a
/// batch of `nb` decisions in all (the loss is a mean over the whole batch). `out` collects each decision's value
/// and each move's logit.
#[allow(clippy::too_many_arguments)]
fn run<T: Real>(net: &Net<T>, prep: &Prep<T>, bt: &Batch<T>, nb: usize, value_weight: f64, w: &mut Work<T>, grads: bool,
                mut out: Option<&mut (Vec<T>, Vec<T>)>) -> Sums {
    let (h1n, h2n, p) = (net.h1, net.h2, net.p);
    let nb_t = T::of_f64(nb as f64);
    let cv = T::of_f64(2.0 * value_weight / nb as f64);
    let mut sums = Sums::default();
    for b in 0..bt.len() {
        let xs = bt.x_start[b]..bt.x_start[b + 1];
        // layer 1: the zero position's activations plus each nonzero input's column, scaled by x / std
        layer1_forward(&mut w.h1, &prep.base, &bt.x_idx[xs.clone()], &bt.x_val[xs.clone()], &prep.stde, &net.w1t, h1n);
        w.nz1.clear();
        for j in 0..h1n {
            w.h1[j] = w.h1[j].relu();
            if w.h1[j] > T::ZERO {
                w.nz1.push(j);
            }
        }
        // layer 2, over layer 1's nonzero outputs
        w.a2.clear();
        w.a2.extend_from_slice(&net.b2);
        for &j in &w.nz1 {
            axpy(&mut w.a2, w.h1[j], &net.w2t[j * h2n..(j + 1) * h2n]);
        }
        w.h2.clear();
        w.nz2.clear();
        for k in 0..h2n {
            let h = w.a2[k].relu();
            w.h2.push(h);
            if h > T::ZERO {
                w.nz2.push(k);
            }
        }
        // the value
        let mut vp = net.bv[0];
        for &k in &w.nz2 {
            vp += net.wv[k] * w.h2[k];
        }
        let v = vp.tanh();
        // the policy: the trunk's part, then each move's
        w.u.clear();
        w.u.extend_from_slice(&net.bp);
        for &k in &w.nz2 {
            axpy(&mut w.u, w.h2[k], &net.uht[k * p..(k + 1) * p]);
        }
        let moves = bt.m_start[b]..bt.m_start[b + 1];
        let nm = moves.len();
        assert!(nm > 0, "decision {b} of the batch has no moves (decisions without moves are never batched for training)");
        w.pre.resize(nm * p, T::ZERO);
        w.logit.clear();
        for (t, m) in moves.clone().enumerate() {
            let pre = &mut w.pre[t * p..(t + 1) * p];
            pre.copy_from_slice(&w.u);
            for k in bt.a_start[m]..bt.a_start[m + 1] {
                let c = bt.a_idx[k] as usize;
                axpy(pre, bt.a_val[k], &net.uat[c * p..(c + 1) * p]);
            }
            let mut l = net.b2p[0];
            for (a, &q) in pre.iter().zip(&net.w2p) {
                l += a.relu() * q;
            }
            w.logit.push(l);
        }
        // softmax over the decision's moves
        let mx = w.logit.iter().copied().fold(w.logit[0], |a, b| if b > a { b } else { a });
        w.prob.clear();
        let mut tot = T::ZERO;
        for &l in &w.logit {
            let e = (l - mx).exp();
            w.prob.push(e);
            tot += e;
        }
        for q in w.prob.iter_mut() {
            *q = *q / tot;
        }
        // the statistics
        let z = bt.z[b];
        let dz = (v - z).f64();
        sums.v[0] += dz * dz;
        let (mut best_pi, mut at) = (bt.pi[moves.start], 0usize);
        let mut maxp = w.prob[0];
        for t in 0..nm {
            let (pp, pi) = (w.prob[t].f64(), bt.pi[moves.start + t].f64());
            sums.v[1] -= pi * pp.max(1e-12).ln();
            sums.v[2] -= pp * pp.max(1e-12).ln();
            sums.v[3] -= pi * pi.max(1e-12).ln();
            if bt.pi[moves.start + t] > best_pi {
                best_pi = bt.pi[moves.start + t];
                at = t;
            }
            if w.prob[t] > maxp {
                maxp = w.prob[t];
            }
        }
        if w.prob[at] == maxp {
            sums.v[4] += 1.0;
        }
        if let Some(o) = out.as_mut() {
            o.0.push(v);
            o.1.extend_from_slice(&w.logit);
        }
        if !grads {
            continue;
        }
        // ---- backward: the policy
        w.du.fill(T::ZERO);
        for (t, m) in moves.enumerate() {
            let dl = (w.prob[t] - bt.pi[m]) / nb_t;
            w.g.b2p[0] += dl;
            let pre = &w.pre[t * p..(t + 1) * p];
            for (((gq, dq), &a), &wq) in w.g.w2p.iter_mut().zip(w.dpre.iter_mut()).zip(pre).zip(&net.w2p) {
                *gq += a.relu() * dl;
                *dq = if a > T::ZERO { dl * wq } else { T::ZERO };
            }
            for k in bt.a_start[m]..bt.a_start[m + 1] {
                let c = bt.a_idx[k] as usize;
                axpy(&mut w.g.uat[c * p..(c + 1) * p], bt.a_val[k], &w.dpre);
            }
            for (a, &d) in w.du.iter_mut().zip(&w.dpre) {
                *a += d;
            }
        }
        for (a, &d) in w.g.bp.iter_mut().zip(&w.du) {
            *a += d;
        }
        for &k in &w.nz2 {
            axpy(&mut w.g.uht[k * p..(k + 1) * p], w.h2[k], &w.du);
        }
        // the value
        let dv = cv * (v - z) * (T::ONE - v * v);
        w.g.bv[0] += dv;
        for &k in &w.nz2 {
            w.g.wv[k] += w.h2[k] * dv;
        }
        // layer 2: da2 = (Uh^T du + dv wv) where a2 > 0
        w.da2.fill(T::ZERO);
        for q in 0..p {
            axpy(&mut w.da2, w.du[q], &prep.uh[q * h2n..(q + 1) * h2n]);
        }
        for ((d, &h), &wv) in w.da2.iter_mut().zip(&w.h2).zip(&net.wv) {
            *d = if h > T::ZERO { *d + dv * wv } else { T::ZERO };
        }
        for (a, &d) in w.g.b2.iter_mut().zip(&w.da2) {
            *a += d;
        }
        for &j in &w.nz1 {
            axpy(&mut w.g.w2t[j * h2n..(j + 1) * h2n], w.h1[j], &w.da2);
        }
        // layer 1: da1 = W2^T da2 where a1 > 0
        w.da1.fill(T::ZERO);
        for &k in &w.nz2 {
            axpy(&mut w.da1, w.da2[k], &prep.w2[k * h1n..(k + 1) * h1n]);
        }
        for (d, &h) in w.da1.iter_mut().zip(&w.h1) {
            if h <= T::ZERO {
                *d = T::ZERO;
            }
        }
        for (a, &d) in w.g.b1.iter_mut().zip(&w.da1) {
            *a += d;
        }
        layer1_backward(&mut w.s, &mut w.g.w1t, &w.da1, &bt.x_idx[xs.clone()], &bt.x_val[xs], &net.mean, &prep.stde, h1n);
    }
    sums
}

/// Layer 1 of one position: `h1` = `base` + sum over its nonzero inputs (i, x) of (x / std_i) * W1[:, i].
#[inline(never)]
fn layer1_forward<T: Real>(h1: &mut Vec<T>, base: &[T], idx: &[u32], val: &[T], stde: &[T], w1t: &[T], h1n: usize) {
    h1.clear();
    h1.extend_from_slice(base);
    for (&i, &x) in idx.iter().zip(val) {
        let i = i as usize;
        axpy(h1, x / stde[i], &w1t[i * h1n..(i + 1) * h1n]);
    }
}

/// Layer 1's weight gradient sums of one position: for each nonzero input (i, x), S_i += da1 and G_i += z_i * da1,
/// z_i = (x - mean_i) / std_i (`finish_w1` completes them).
#[allow(clippy::too_many_arguments)]
#[inline(never)]
fn layer1_backward<T: Real>(s: &mut [T], g: &mut [T], da1: &[T], idx: &[u32], val: &[T], mean: &[T], stde: &[T], h1n: usize) {
    for (&i, &x) in idx.iter().zip(val) {
        let i = i as usize;
        let zi = (x - mean[i]) / stde[i];
        let (srow, grow) = (&mut s[i * h1n..(i + 1) * h1n], &mut g[i * h1n..(i + 1) * h1n]);
        for ((sv, gv), &d) in srow.iter_mut().zip(grow.iter_mut()).zip(da1) {
            *sv += d;
            *gv += zi * d;
        }
    }
}

/// Layer 1's weight gradients completed: G_i + z0_i (g_b1 - S_i) (the module's note).
fn finish_w1<T: Real>(net: &Net<T>, prep: &Prep<T>, g: &mut Net<T>, s: &[T]) {
    let h1n = net.h1;
    for i in 0..net.dim {
        let z = prep.zb[i];
        let (grow, srow) = (&mut g.w1t[i * h1n..(i + 1) * h1n], &s[i * h1n..(i + 1) * h1n]);
        for ((gv, &sv), &b) in grow.iter_mut().zip(srow).zip(&g.b1) {
            *gv += z * (b - sv);
        }
    }
}

/// The loss statistics and gradients of one prepared batch (planner/az_net.py `loss_and_grads`), on this thread:
/// the gradients of value_weight * value loss + policy loss.
pub fn loss_and_grads<T: Real>(net: &Net<T>, bt: &Batch<T>, value_weight: f64) -> (Stats, Net<T>) {
    let prep = prepare(net);
    let mut w = Work::new(net);
    let sums = run(net, &prep, bt, bt.len(), value_weight, &mut w, true, None);
    finish_w1(net, &prep, &mut w.g, &w.s);
    (stats_of(&sums, bt.len()), w.g)
}

/// The network's outputs for a prepared batch: each decision's value and each move's logit.
pub fn forward<T: Real>(net: &Net<T>, bt: &Batch<T>) -> (Vec<T>, Vec<T>) {
    let prep = prepare(net);
    let mut w = Work::new(net);
    let mut out = (Vec::new(), Vec::new());
    run(net, &prep, bt, bt.len(), 1.0, &mut w, false, Some(&mut out));
    out
}

fn stats_of(s: &Sums, nb: usize) -> Stats {
    let n = nb.max(1) as f64;
    Stats::from_values(s.v.map(|x| x / n))
}

/// Runs batches of decisions of `data` on up to `threads` threads (contiguous parts of `ids`, summed in part order:
/// the gradients depend on the number of threads only through the order of their sums).
pub struct Stepper<T> {
    pub threads: usize,
    works: Vec<Work<T>>,
}

impl<T: Real> Stepper<T> {
    pub fn new(net: &Net<T>, threads: usize) -> Stepper<T> {
        let threads = threads.max(1);
        Stepper { threads, works: (0..threads).map(|_| Work::new(net)).collect() }
    }

    /// The loss statistics of decisions `ids` and, with `grads`, the gradients (`Stepper::grads`).
    #[allow(clippy::too_many_arguments)]
    pub fn step(&mut self, net: &Net<T>, data: &Data, ids: &[usize], enc: &Encoder, version: u8, q_weight: f64, value_weight: f64,
                grads: bool) -> Stats {
        let prep = prepare(net);
        let nb = ids.len();
        let parts = self.threads.min(nb.max(1));
        let per = nb.div_ceil(parts);
        let chunks: Vec<&[usize]> = ids.chunks(per.max(1)).collect();
        let works = &mut self.works[..chunks.len().max(1)];
        let work = |chunk: &[usize], w: &mut Work<T>| -> Sums {
            if grads {
                w.zero_grads();
            }
            let mut batch = std::mem::take(&mut w.batch);
            let mut feat = std::mem::take(&mut w.feat);
            data.fill_batch(chunk, enc, version, q_weight, &mut batch, &mut feat);
            let s = run(net, &prep, &batch, nb, value_weight, w, grads, None);
            w.batch = batch;
            w.feat = feat;
            s
        };
        let sums: Vec<Sums> = if chunks.len() <= 1 {
            vec![work(chunks.first().copied().unwrap_or(&[]), &mut works[0])]
        } else {
            std::thread::scope(|sc| {
                let handles: Vec<_> = chunks.iter().zip(works.iter_mut()).map(|(c, w)| sc.spawn(move || work(c, w))).collect();
                handles.into_iter().map(|h| h.join().expect("a training thread panicked")).collect()
            })
        };
        let mut total = Sums::default();
        for s in &sums {
            for k in 0..5 {
                total.v[k] += s.v[k];
            }
        }
        if grads {
            let (first, rest) = works.split_at_mut(1);
            let w0 = &mut first[0];
            for w in rest.iter() {
                for (a, b) in w0.g.trainable_mut().into_iter().zip(w.g.trainable()) {
                    for (x, &y) in a.iter_mut().zip(b.iter()) {
                        *x += y;
                    }
                }
                for (x, &y) in w0.s.iter_mut().zip(&w.s) {
                    *x += y;
                }
            }
            finish_w1(net, &prep, &mut w0.g, &w0.s);
        }
        stats_of(&total, nb)
    }

    /// The gradients the last `step` with `grads` computed.
    pub fn grads(&self) -> &Net<T> {
        &self.works[0].g
    }

    pub fn grads_mut(&mut self) -> &mut Net<T> {
        &mut self.works[0].g
    }
}

// ------------------------------------------------------------------ Adam
/// Adam with L2 weight decay added to the gradients of the weight matrices (planner/az_train.py `train`), in float32
/// with numpy's casts: each Python float constant (b1, 1 - b1, the bias corrections, lr, eps, wd) is rounded to
/// float32 before it meets a float32 array, and every expression is evaluated in Python's order. Given the same
/// gradients, the same parameters come out bit for bit.
pub struct Adam {
    pub step: u32,
    m: Vec<Vec<f32>>,
    v: Vec<Vec<f32>>,
}

impl Adam {
    pub fn new(net: &Net<f32>) -> Adam {
        Adam { step: 0, m: net.trainable().iter().map(|a| vec![0.0; a.len()]).collect(), v: net.trainable().iter().map(|a| vec![0.0; a.len()]).collect() }
    }

    /// One update with gradients `g` (changed: the weight decay is added to them, as Python does).
    pub fn update(&mut self, net: &mut Net<f32>, g: &mut Net<f32>, lr: f64, wd: f64) {
        const B1: f64 = 0.9;
        const B2: f64 = 0.999;
        const EPS: f64 = 1e-8;
        self.step += 1;
        let wdf = wd as f32;
        let c1 = (1.0 - B1.powf(f64::from(self.step))) as f32;
        let c2 = (1.0 - B2.powf(f64::from(self.step))) as f32;
        let (b1, omb1, b2, omb2) = (B1 as f32, (1.0 - B1) as f32, B2 as f32, (1.0 - B2) as f32);
        let (lrf, eps) = (lr as f32, EPS as f32);
        for (k, (p, gk)) in net.trainable_mut().into_iter().zip(g.trainable_mut()).enumerate() {
            if DECAYED[k] {
                for (gv, &pv) in gk.iter_mut().zip(p.iter()) {
                    *gv += wdf * pv;
                }
            }
            let (m, v) = (&mut self.m[k], &mut self.v[k]);
            for (((pi, mi), vi), &gi) in p.iter_mut().zip(m.iter_mut()).zip(v.iter_mut()).zip(gk.iter()) {
                *mi = b1 * *mi + omb1 * gi;
                *vi = b2 * *vi + omb2 * gi * gi;
                *pi = *pi - lrf * (*mi / c1) / ((*vi / c2).sqrt() + eps);
            }
        }
    }
}

// ------------------------------------------------------------------ evaluation and training
/// The loss statistics over `ids` (planner/az_train.py `evaluate`): EVAL_BATCH decisions at a time, the value against
/// the games' results (z, never mixed with q), each part's means weighted by its size. None for no ids.
pub fn evaluate(net: &Net<f32>, data: &Data, ids: &[usize], enc: &Encoder, version: u8, stepper: &mut Stepper<f32>) -> Option<Stats> {
    if ids.is_empty() {
        return None;
    }
    let mut tot = [0f64; 5];
    for chunk in ids.chunks(EVAL_BATCH) {
        let s = stepper.step(net, data, chunk, enc, version, 0.0, 1.0, false);
        for (t, v) in tot.iter_mut().zip(s.values()) {
            *t += v * chunk.len() as f64;
        }
    }
    Some(Stats::from_values(tot.map(|t| t / ids.len() as f64)))
}

/// `evaluate`'s result as planner/az_train.py records it (the statistics, then `decisions`), or null.
pub fn stats_json(s: Option<Stats>, decisions: usize) -> J {
    match s {
        None => J::Null,
        Some(s) => {
            let mut o: Vec<(String, J)> = Stats::NAMES.iter().zip(s.values()).map(|(k, v)| (k.to_string(), J::Float(v))).collect();
            o.push(("decisions".into(), J::Int(decisions as i64)));
            J::Obj(o)
        }
    }
}

/// planner/az_train.py `train`'s settings.
#[derive(Clone, Debug)]
pub struct TrainOpts {
    pub steps: usize,
    pub batch: usize,
    pub lr: f64,
    pub wd: f64,
    pub value_weight: f64,
    pub q_weight: f64,
    pub seed: u64,
    pub threads: usize,
}

/// Trains `net` in place (planner/az_train.py `train`) and returns the `training` record: the validation statistics
/// before and after, the running averages of the training batches' statistics, the seconds taken (both evaluations
/// included), and `trainer` (this program, its build and its thread count). `log` gets Python's progress lines.
pub fn train(net: &mut Net<f32>, data: &Data, enc: &Encoder, o: &TrainOpts, log: &mut dyn FnMut(&str)) -> Result<J, String> {
    let moves = moves_of(net.md, enc.card_dim())?;
    let mut rng = Pcg64::from_seed(o.seed);
    let (tr, va) = data.split(VALIDATION_EVERY);
    if tr.is_empty() {
        return Err("no training decisions (every usable decision is held out for validation)".into());
    }
    let mut adam = Adam::new(net);
    let mut stepper = Stepper::new(net, o.threads);
    let t0 = Instant::now();
    let start = evaluate(net, data, &va, enc, moves, &mut stepper);
    let mut run: Option<[f64; 5]> = None;
    let mut draws = vec![0u64; o.batch];
    let mut ids = vec![0usize; o.batch];
    for step in 1..=o.steps {
        rng.integers(tr.len() as u64, &mut draws);
        for (id, &d) in ids.iter_mut().zip(&draws) {
            *id = tr[d as usize];
        }
        let s = stepper.step(net, data, &ids, enc, moves, o.q_weight, o.value_weight, true);
        adam.update(net, stepper.grads_mut(), o.lr, o.wd);
        let vals = s.values();
        let mut r = run.unwrap_or(vals);
        for k in 0..5 {
            r[k] = 0.98 * r[k] + 0.02 * vals[k];
        }
        run = Some(r);
        if step % LOG_EVERY == 0 || step == o.steps {
            log(&format!("  step {step}/{}: value {:.4} policy {:.4} (target entropy {:.3}) top-1 {:.3}  [{:.0} decisions/s]", o.steps,
                         r[0], r[1], r[3], r[4], (step * o.batch) as f64 / t0.elapsed().as_secs_f64().max(1e-9)));
        }
    }
    let end = evaluate(net, data, &va, enc, moves, &mut stepper);
    let running = match run {
        None => J::Obj(vec![]),
        Some(r) => J::Obj(Stats::NAMES.iter().zip(r).map(|(k, v)| (k.to_string(), J::Float(v))).collect()),
    };
    let seconds = t0.elapsed().as_secs_f64();
    Ok(J::obj(vec![
        ("steps", J::Int(o.steps as i64)),
        ("batch", J::Int(o.batch as i64)),
        ("lr", J::Float(o.lr)),
        ("wd", J::Float(o.wd)),
        ("value_weight", J::Float(o.value_weight)),
        ("q_weight", J::Float(o.q_weight)),
        ("seed", J::Int(o.seed as i64)),
        ("moves", J::Int(i64::from(moves))),
        ("records", J::Obj(data.versions.iter().map(|(k, v)| (k.clone(), J::Int(i64::from(*v)))).collect())),
        ("train_decisions", J::Int(tr.len() as i64)),
        ("validation_start", stats_json(start, va.len())),
        ("validation_end", stats_json(end, va.len())),
        ("running", running),
        ("seconds", J::Float(seconds)),
        ("trainer", trainer_json(o.threads)),
    ]))
}

/// The `trainer` entry of a training record: this program, its build (crate::record `engine_identity`) and threads.
pub fn trainer_json(threads: usize) -> J {
    J::obj(vec![("program", J::str("bin az_train (Rust, crates/planner/src/az_train.rs)")), ("threads", J::Int(threads as i64)),
                ("build", J::from_value(&crate::record::engine_identity()))])
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A random network and batch (the shape of planner/test_az.py `tiny_batch`): 4 decisions of 2, 3, 1 and 4 moves,
    /// sparse positions with some inputs present in every position, sparse move features.
    fn tiny(seed: u64) -> (Net<f64>, Batch<f64>) {
        let mut r = Pcg64::from_seed(seed);
        let (dim, h1, h2, p, md) = (9, 6, 5, 4, 11);
        let mut net = Net::<f64>::zeros(dim, h1, h2, p, md);
        let mut nrm = |n: usize, s: f64| -> Vec<f64> { (0..n).map(|_| r.standard_normal() * s).collect() };
        net.w1t = nrm(dim * h1, 0.6);
        net.b1 = nrm(h1, 0.3);
        net.w2t = nrm(h1 * h2, 0.6);
        net.b2 = nrm(h2, 0.3);
        net.wv = nrm(h2, 1.0);
        net.bv = nrm(1, 0.3);
        net.uat = nrm(md * p, 0.6);
        net.uht = nrm(h2 * p, 0.6);
        net.bp = nrm(p, 0.3);
        net.w2p = nrm(p, 1.0);
        net.b2p = nrm(1, 0.3);
        net.mean = nrm(dim, 1.0);
        net.std = (0..dim).map(|i| 0.5 + 0.1 * i as f64).collect();
        net.std[3] = 0.0; // read as 1
        let mut bt = Batch::<f64>::default();
        for (b, &count) in [2usize, 3, 1, 4].iter().enumerate() {
            // inputs 0 and 5 in every position (5 always 2.5), others now and then
            let mut x: Vec<(u32, f64)> = vec![(0, 0.5 + b as f64), (5, 2.5)];
            for i in [1u32, 3, 7, 8] {
                if (b + i as usize) % 2 == 0 {
                    x.push((i, 0.3 * i as f64 - b as f64));
                }
            }
            x.sort_by_key(|e| e.0);
            let moves: Vec<Vec<(u32, f64)>> = (0..count)
                .map(|m| {
                    let mut f = vec![((b + m) % 3) as u32];
                    f.push(3 + ((b * 3 + m) % 8) as u32);
                    f.sort_unstable();
                    f.dedup();
                    f.into_iter().map(|c| (c, 0.5 + 0.25 * c as f64)).collect()
                })
                .collect();
            let visits: Vec<f64> = (0..count).map(|m| (1 + (m * 7 + b) % 5) as f64).collect();
            let tot: f64 = visits.iter().sum();
            let pi: Vec<f64> = visits.iter().map(|v| v / tot).collect();
            bt.push(&x, &moves, &pi, [1.0, -1.0, 0.0, 0.4][b]);
        }
        (net, bt)
    }

    fn total_loss(net: &Net<f64>, bt: &Batch<f64>, vw: f64) -> f64 {
        let (s, _) = loss_and_grads(net, bt, vw);
        vw * s.value_loss + s.policy_loss
    }

    #[test]
    fn gradients_match_finite_differences() {
        let (mut net, bt) = tiny(3);
        let vw = 0.7;
        let (_, g) = loss_and_grads(&net, &bt, vw);
        let eps = 1e-6;
        let mut checked = 0;
        for k in 0..11 {
            let n = net.trainable()[k].len();
            for i in 0..n {
                let old = net.trainable()[k][i];
                net.trainable_mut()[k][i] = old + eps;
                let up = total_loss(&net, &bt, vw);
                net.trainable_mut()[k][i] = old - eps;
                let down = total_loss(&net, &bt, vw);
                net.trainable_mut()[k][i] = old;
                let num = (up - down) / (2.0 * eps);
                let got = g.trainable()[k][i];
                assert!((num - got).abs() <= 1e-7 + 1e-5 * num.abs(), "{}[{i}]: numeric {num}, backward {got}", TRAINABLE[k]);
                checked += 1;
            }
        }
        assert_eq!(checked, 9 * 6 + 6 + 6 * 5 + 5 + 5 + 1 + 11 * 4 + 5 * 4 + 4 + 4 + 1);
    }

    #[test]
    fn an_input_constant_at_its_mean_gets_no_gradient() {
        // Input 5 is 2.5 in every position. With mean 2.5 its standardised value is 0 everywhere: its weights' gradient
        // is exactly 0, as Python's dense product gives, in f32 too.
        let (mut net, bt) = tiny(4);
        net.mean[5] = 2.5;
        let (net32, bt32) = (net.cast::<f32>(), cast_batch(&bt));
        let (_, g) = loss_and_grads(&net32, &bt32, 1.0);
        let row = &g.w1t[5 * net.h1..6 * net.h1];
        assert!(row.iter().all(|&v| v == 0.0), "{row:?}");
        // and the others are not
        assert!(g.w1t[0..net.h1].iter().any(|&v| v != 0.0));
    }

    fn cast_batch(b: &Batch<f64>) -> Batch<f32> {
        Batch { x_start: b.x_start.clone(), x_idx: b.x_idx.clone(), x_val: b.x_val.iter().map(|&v| v as f32).collect(),
                m_start: b.m_start.clone(), a_start: b.a_start.clone(), a_idx: b.a_idx.clone(),
                a_val: b.a_val.iter().map(|&v| v as f32).collect(), pi: b.pi.iter().map(|&v| v as f32).collect(),
                z: b.z.iter().map(|&v| v as f32).collect() }
    }

    #[test]
    fn f32_agrees_with_f64() {
        let (net, bt) = tiny(5);
        let (s64, g64) = loss_and_grads(&net, &bt, 1.3);
        let (s32, g32) = loss_and_grads(&net.cast::<f32>(), &cast_batch(&bt), 1.3);
        for (a, b) in s64.values().iter().zip(s32.values()) {
            assert!((a - b).abs() < 1e-5, "{a} {b}");
        }
        for k in 0..11 {
            for (a, &b) in g64.trainable()[k].iter().zip(g32.trainable()[k].iter()) {
                assert!((a - f64::from(b)).abs() < 1e-5 + 1e-4 * a.abs(), "{}: {a} {b}", TRAINABLE[k]);
            }
        }
    }

    #[test]
    fn forward_gives_each_value_and_logit() {
        let (net, bt) = tiny(6);
        let (values, logits) = forward(&net, &bt);
        assert_eq!(values.len(), 4);
        assert_eq!(logits.len(), 10);
        // the value of decision 0 by hand, from the dense standardised position
        let z: Vec<f64> = (0..net.dim)
            .map(|i| {
                let x = (bt.x_start[0]..bt.x_start[1]).find(|&k| bt.x_idx[k] as usize == i).map_or(0.0, |k| bt.x_val[k]);
                let s = if net.std[i] > 0.0 { net.std[i] } else { 1.0 };
                (x - net.mean[i]) / s
            })
            .collect();
        let h1: Vec<f64> = (0..net.h1).map(|j| (net.b1[j] + (0..net.dim).map(|i| net.w1t[i * net.h1 + j] * z[i]).sum::<f64>()).max(0.0)).collect();
        let h2: Vec<f64> = (0..net.h2).map(|k| (net.b2[k] + (0..net.h1).map(|j| net.w2t[j * net.h2 + k] * h1[j]).sum::<f64>()).max(0.0)).collect();
        let v = (net.bv[0] + (0..net.h2).map(|k| net.wv[k] * h2[k]).sum::<f64>()).tanh();
        assert!((v - values[0]).abs() < 1e-12, "{v} {}", values[0]);
    }

    #[test]
    fn adam_follows_pythons_float32_arithmetic() {
        // planner/az_train.py, step 1 with g = 0.5, w = 2, lr 1e-3, wd 1e-4 on a decayed array: g' = 0.5 + 1e-4 * 2;
        // m = 0.1 g', v = 0.001 g'^2, w - lr (m / 0.1) / (sqrt(v / 0.001) + 1e-8) = w - lr * g' / (g' + 1e-8) (float32).
        let mut net = Net::<f32>::zeros(1, 1, 1, 1, 1);
        net.w1t[0] = 2.0;
        net.b1[0] = 2.0;
        let mut g = net.clone();
        g.w1t[0] = 0.5;
        g.b1[0] = 0.5;
        let mut adam = Adam::new(&net);
        adam.update(&mut net, &mut g, 1e-3, 1e-4);
        assert_eq!(g.w1t[0], 0.5 + 1e-4f32 * 2.0);
        assert_eq!(g.b1[0], 0.5);
        assert!((net.w1t[0] - (2.0 - 1e-3)).abs() < 1e-7);
        assert!((net.b1[0] - (2.0 - 1e-3)).abs() < 1e-7);
    }
}
