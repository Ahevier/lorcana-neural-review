//! The board-score network: inference for planner/valuenet.py's Net, with standardisation folded into the first layer as planner/pilot3.py does.
//!
//! The weights come from `planner/rust_weights_export.py`, which folds the standardisation into
//! layer 0 exactly as planner/pilot3.py `_model` does (in float64, checked bit for bit against
//! `_model` itself) and writes two files:
//!
//! * `<name>.bin`: every layer's W (row-major, `[inputs][outputs]`) and then its b, as raw
//!   little-endian f64, layer after layer;
//! * `<name>.json`: shapes, offsets and activations, the sha256 of the `.bin` and of the source
//!   `model.npz`, and the feature schema id of the model's inputs (`schema_id`, crate::schema).
//!   A header without a schema id is refused: the network's inputs would be of unknown order.
//!
//! [`Net::logit`] is ValuePlannerPilot._value's arithmetic: cast the f32 features to f64, then
//! `h = h·W + b` per layer with ReLU between layers and none after the last, and return `h[0]`,
//! all in f64. Each layer sums its products first, input by input, and adds the bias last, as
//! numpy's `h @ W + b` does. numpy's BLAS (Accelerate here) sums the products in an order of
//! its own, so the two differ in the last few bits: on 9,667 real positions at most 3.6e-15
//! apart, 27% bit-identical, 91% within 3 ulps (planner/rust_net_parity.py;
//! data/v4-net.parity.json). Inputs that are exactly zero are skipped: with finite weights
//! that changes no bit of the result, and about six in seven inputs of a real position are
//! zero. About 2 µs per call on a real position.

use std::fmt;
use std::path::{Path, PathBuf};

/// The widest layer [`Net::logit`] keeps on the stack (v4: 128). Wider networks are refused
/// at load time rather than allocated for at every call; raise this to load one (each call
/// zeroes two such buffers, which is why it is not larger).
pub const MAX_WIDTH: usize = 256;

/// The file format written by planner/rust_weights_export.py.
pub const FORMAT: &str = "lorcana-planner-net/1";

#[derive(Clone)]
struct Layer {
    inputs: usize,
    outputs: usize,
    relu: bool,
    /// Row-major `[inputs][outputs]`: row `i` holds input `i`'s weight to every output.
    w: Box<[f64]>,
    b: Box<[f64]>,
}

/// A fully connected ReLU network that returns one logit.
#[derive(Clone)]
pub struct Net {
    sizes: Vec<usize>,
    layers: Vec<Layer>,
    bin_sha256: String,
    source_path: String,
    source_sha256: String,
    /// The feature schema of the inputs (crate::schema); empty for `from_layers` until
    /// [`Net::with_schema_id`].
    schema_id: String,
}

impl fmt::Debug for Net {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("Net")
            .field("sizes", &self.sizes)
            .field("bin_sha256", &self.bin_sha256)
            .field("source_path", &self.source_path)
            .field("source_sha256", &self.source_sha256)
            .field("schema_id", &self.schema_id)
            .finish()
    }
}

/// `<x>.json` and `<x>.bin` for a path naming either file or their common prefix.
pub fn net_files(path: &Path) -> (PathBuf, PathBuf) {
    let stem = match path.extension().and_then(|e| e.to_str()) {
        Some("json") | Some("bin") => path.with_extension(""),
        _ => path.to_path_buf(),
    };
    let with = |ext: &str| {
        let mut s = stem.clone().into_os_string();
        s.push(ext);
        PathBuf::from(s)
    };
    (with(".json"), with(".bin"))
}

impl Net {
    /// Loads `<x>.json` and `<x>.bin` (`path` may name either, or their prefix). Panics with
    /// the reason if the files are missing, inconsistent, or the `.bin` fails its sha256.
    pub fn load(path: impl AsRef<Path>) -> Net {
        let path = path.as_ref();
        Self::try_load(path).unwrap_or_else(|e| panic!("loading network {}: {e}", path.display()))
    }

    pub fn try_load(path: impl AsRef<Path>) -> Result<Net, String> {
        let (json_path, bin_path) = net_files(path.as_ref());
        let text = std::fs::read_to_string(&json_path).map_err(|e| format!("{}: {e}", json_path.display()))?;
        let bytes = std::fs::read(&bin_path).map_err(|e| format!("{}: {e}", bin_path.display()))?;
        Self::from_parts(&text, &bytes)
    }

    /// Builds the network from the `.json` text and the `.bin` bytes.
    pub fn from_parts(json: &str, bin: &[u8]) -> Result<Net, String> {
        let meta: serde_json::Value = serde_json::from_str(json).map_err(|e| format!("header: {e}"))?;
        let format = meta["format"].as_str().unwrap_or("");
        if format != FORMAT {
            return Err(format!("format {format:?}, expected {FORMAT:?}"));
        }
        if meta["dtype"].as_str() != Some("f64-le") {
            return Err(format!("dtype {:?}, expected \"f64-le\"", meta["dtype"]));
        }
        let schema_id = match meta["schema_id"].as_str() {
            Some(id) if crate::schema::is_id(id) => id.to_string(),
            Some(id) => return Err(format!("schema_id {id:?} is not a sha256")),
            None => {
                return Err("the header carries no feature schema id (schema_id): the order of the network's \
                            inputs is unknown; export it with planner/rust_weights_export.py from a model that \
                            carries its schema"
                    .into())
            }
        };
        let want_sha = meta["bin_sha256"].as_str().ok_or("header has no bin_sha256")?;
        let got_sha = sha256_hex(bin);
        if got_sha != want_sha {
            return Err(format!("bin sha256 {got_sha}, header says {want_sha}"));
        }
        let count = meta["count"].as_u64().ok_or("header has no count")? as usize;
        if bin.len() != count * 8 {
            return Err(format!("bin has {} bytes, header says {} float64s", bin.len(), count));
        }
        let values: Vec<f64> = bin.chunks_exact(8).map(|c| f64::from_le_bytes(c.try_into().unwrap())).collect();
        let specs = meta["layers"].as_array().ok_or("header has no layers")?;
        let mut layers = Vec::with_capacity(specs.len());
        let mut offset = 0usize;
        for (i, spec) in specs.iter().enumerate() {
            let field = |k: &str| spec[k].as_u64().map(|v| v as usize).ok_or(format!("layer {i}: no {k}"));
            let (inputs, outputs, w_off, b_off) = (field("inputs")?, field("outputs")?, field("w_offset")?, field("b_offset")?);
            let relu = match spec["activation"].as_str() {
                Some("relu") => true,
                Some("linear") => false,
                other => return Err(format!("layer {i}: activation {other:?}")),
            };
            if relu != (i + 1 < specs.len()) {
                return Err(format!("layer {i}: ReLU must follow every layer but the last"));
            }
            if w_off != offset || b_off != w_off + inputs * outputs || b_off + outputs > values.len() {
                return Err(format!("layer {i}: offsets {w_off}/{b_off} are not contiguous from {offset}"));
            }
            offset = b_off + outputs;
            layers.push((values[w_off..b_off].to_vec(), values[b_off..offset].to_vec(), inputs, outputs));
        }
        if offset != values.len() {
            return Err(format!("layers cover {offset} of {} float64s", values.len()));
        }
        let mut net = Self::from_layers(layers)?;
        net.schema_id = schema_id;
        net.bin_sha256 = got_sha;
        net.source_path = meta["source"]["path"].as_str().unwrap_or("").to_string();
        net.source_sha256 = meta["source"]["sha256"].as_str().unwrap_or("").to_string();
        if let Some(sizes) = meta["sizes"].as_array() {
            let sizes: Vec<usize> = sizes.iter().filter_map(|v| v.as_u64().map(|v| v as usize)).collect();
            if sizes != net.sizes {
                return Err(format!("header sizes {sizes:?}, layers give {:?}", net.sizes));
            }
        }
        Ok(net)
    }

    /// A network from `(W row-major [inputs][outputs], b, inputs, outputs)` per layer, with ReLU
    /// after every layer but the last (tests and tools; the planner loads exported files).
    pub fn from_layers(layers: Vec<(Vec<f64>, Vec<f64>, usize, usize)>) -> Result<Net, String> {
        if layers.is_empty() {
            return Err("a network needs at least one layer".into());
        }
        let n = layers.len();
        let mut sizes = vec![layers[0].2];
        let mut out = Vec::with_capacity(n);
        for (i, (w, b, inputs, outputs)) in layers.into_iter().enumerate() {
            if inputs != *sizes.last().unwrap() {
                return Err(format!("layer {i} takes {inputs} inputs, the previous layer gives {}", sizes.last().unwrap()));
            }
            if outputs == 0 || outputs > MAX_WIDTH {
                return Err(format!("layer {i} has {outputs} outputs; 1..={MAX_WIDTH} are supported"));
            }
            if inputs * outputs > u32::MAX as usize {
                return Err(format!("layer {i} has {} weights; at most {} are supported", inputs * outputs, u32::MAX));
            }
            if w.len() != inputs * outputs || b.len() != outputs {
                return Err(format!("layer {i}: W has {} values and b {}, expected {} and {outputs}", w.len(), b.len(), inputs * outputs));
            }
            if !w.iter().chain(b.iter()).all(|v| v.is_finite()) {
                return Err(format!("layer {i} has a non-finite weight"));
            }
            sizes.push(outputs);
            out.push(Layer { inputs, outputs, relu: i + 1 < n, w: w.into_boxed_slice(), b: b.into_boxed_slice() });
        }
        Ok(Net {
            sizes,
            layers: out,
            bin_sha256: String::new(),
            source_path: String::new(),
            source_sha256: String::new(),
            schema_id: String::new(),
        })
    }

    /// The same network, said to read the inputs of feature schema `id` (tests and tools that
    /// build a network with [`Net::from_layers`]).
    pub fn with_schema_id(mut self, id: &str) -> Net {
        self.schema_id = id.to_string();
        self
    }

    /// The feature schema id of the inputs (crate::schema), as the file's header states it.
    pub fn schema_id(&self) -> &str {
        &self.schema_id
    }

    /// Number of input features (v4: 732).
    pub fn inputs(&self) -> usize {
        self.sizes[0]
    }

    /// Layer widths, inputs first (v4: `[732, 128, 64, 1]`).
    pub fn sizes(&self) -> &[usize] {
        &self.sizes
    }

    /// sha256 of the `.bin` that was loaded, computed from its bytes (empty for `from_layers`).
    pub fn bin_sha256(&self) -> &str {
        &self.bin_sha256
    }

    /// The trained model the weights were exported from, as the header names it
    /// (`planner/runs/night-20261117/v4/model.npz` for v4), and that file's sha256.
    pub fn source_path(&self) -> &str {
        &self.source_path
    }

    pub fn source_sha256(&self) -> &str {
        &self.source_sha256
    }

    /// The network's output for one position: the logit (log-odds that the side the features
    /// describe wins). ValuePlannerPilot._value's arithmetic, in f64; allocation-free.
    pub fn logit(&self, x: &[f32]) -> f64 {
        assert_eq!(x.len(), self.sizes[0], "the network takes {} features", self.sizes[0]);
        let mut ping = [0.0f64; MAX_WIDTH];
        let mut pong = [0.0f64; MAX_WIDTH];
        let mut gather = Gather { row: [0; CHUNK], val: [0.0; CHUNK] };
        let first = &self.layers[0];
        let acc = &mut ping[..first.outputs];
        accumulate(acc, x, &first.w, f64::from, &mut gather);
        finish(acc, &first.b, first.relu);
        let (mut cur, mut next) = (&mut ping, &mut pong);
        let mut width = first.outputs;
        for layer in &self.layers[1..] {
            debug_assert_eq!(layer.inputs, width);
            let acc = &mut next[..layer.outputs];
            acc.fill(0.0);
            accumulate(acc, &cur[..width], &layer.w, |v| v, &mut gather);
            finish(acc, &layer.b, layer.relu);
            width = layer.outputs;
            std::mem::swap(&mut cur, &mut next);
        }
        cur[0]
    }

    /// The reference arithmetic, without skipping zero inputs and with plain indexing (tests).
    pub fn logit_reference(&self, x: &[f32]) -> f64 {
        let mut h: Vec<f64> = x.iter().map(|&v| f64::from(v)).collect();
        for layer in &self.layers {
            let mut out = vec![0.0f64; layer.outputs];
            for (j, o) in out.iter_mut().enumerate() {
                let mut s = 0.0f64;
                for (i, &hi) in h.iter().enumerate() {
                    s += hi * layer.w[i * layer.outputs + j];
                }
                *o = s + layer.b[j];
                if layer.relu && *o < 0.0 {
                    *o = 0.0;
                }
            }
            h = out;
        }
        h[0]
    }
}

/// Inputs scanned for nonzeros at a time.
const CHUNK: usize = 128;
/// Outputs summed together in registers.
const TILE: usize = 16;

/// A chunk's nonzero inputs: where each one's weight row starts, and its value.
struct Gather {
    row: [u32; CHUNK],
    val: [f64; CHUNK],
}

/// `acc[j] += h[i] * w[i * n + j]` for every nonzero input `i`, the terms of each output
/// added in increasing `i`: the same sums, bit for bit, as adding every input's row in order
/// (a zero input adds only zeros). Products and sums are rounded separately (Rust never fuses
/// them into a multiply-add).
///
/// Each chunk's nonzero inputs are gathered without branching, then each tile of TILE
/// outputs runs through them with its sums in registers. On real positions (~110 of 732
/// inputs nonzero) that measured 40% faster than adding row after row into `acc`.
#[inline(always)]
fn accumulate<T: Copy>(acc: &mut [f64], h: &[T], w: &[f64], to_f64: impl Fn(T) -> f64, g: &mut Gather) {
    let n = acc.len();
    debug_assert_eq!(w.len(), h.len() * n);
    debug_assert!(w.len() <= u32::MAX as usize);
    for (c, chunk) in h.chunks(CHUNK).enumerate() {
        let mut k = 0;
        for (i, &v) in chunk.iter().enumerate() {
            // Written always, kept only when nonzero.
            let v = to_f64(v);
            g.row[k] = ((c * CHUNK + i) * n) as u32;
            g.val[k] = v;
            k += (v != 0.0) as usize;
        }
        let (rows, vals) = (&g.row[..k], &g.val[..k]);
        let mut t = 0;
        while t + TILE <= n {
            let mut sum = [0.0f64; TILE];
            sum.copy_from_slice(&acc[t..t + TILE]);
            for (&row, &v) in rows.iter().zip(vals) {
                let at = row as usize + t;
                let wr: &[f64; TILE] = w[at..at + TILE].try_into().unwrap();
                for q in 0..TILE {
                    sum[q] += v * wr[q];
                }
            }
            acc[t..t + TILE].copy_from_slice(&sum);
            t += TILE;
        }
        if t < n {
            for (&row, &v) in rows.iter().zip(vals) {
                let row = row as usize;
                for (s, &wq) in acc[t..].iter_mut().zip(&w[row + t..row + n]) {
                    *s += v * wq;
                }
            }
        }
    }
}

/// Adds the bias after the products, as `h @ W + b` does, then ReLU if asked. `x < 0 -> 0`
/// keeps NaN and -0.0 the way numpy's `np.maximum(h, 0)` does.
#[inline(always)]
fn finish(acc: &mut [f64], b: &[f64], relu: bool) {
    for (s, &bias) in acc.iter_mut().zip(b) {
        *s += bias;
        if relu && *s < 0.0 {
            *s = 0.0;
        }
    }
}

// ------------------------------------------------------------------------------- sha256
// FIPS 180-4 SHA-256, for the run records (the network and encoder files' identity). The
// vendored crates have no hash function.

const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01,
    0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
    0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
    0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08,
    0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
    0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

fn compress(h: &mut [u32; 8], block: &[u8]) {
    let mut w = [0u32; 64];
    for (i, c) in block.chunks_exact(4).enumerate() {
        w[i] = u32::from_be_bytes([c[0], c[1], c[2], c[3]]);
    }
    for i in 16..64 {
        let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
        let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
    }
    let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = *h;
    for i in 0..64 {
        let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
        let ch = (e & f) ^ (!e & g);
        let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
        let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
        let maj = (a & b) ^ (a & c) ^ (b & c);
        let t2 = s0.wrapping_add(maj);
        hh = g;
        g = f;
        f = e;
        e = d.wrapping_add(t1);
        d = c;
        c = b;
        b = a;
        a = t1.wrapping_add(t2);
    }
    for (x, v) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
        *x = x.wrapping_add(v);
    }
}

/// SHA-256 of `data`.
pub fn sha256(data: &[u8]) -> [u8; 32] {
    let mut h: [u32; 8] = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19];
    let mut blocks = data.chunks_exact(64);
    for block in &mut blocks {
        compress(&mut h, block);
    }
    let rest = blocks.remainder();
    let mut tail = [0u8; 128];
    tail[..rest.len()].copy_from_slice(rest);
    tail[rest.len()] = 0x80;
    let end = if rest.len() < 56 { 64 } else { 128 };
    tail[end - 8..end].copy_from_slice(&((data.len() as u64).wrapping_mul(8)).to_be_bytes());
    for block in tail[..end].chunks_exact(64) {
        compress(&mut h, block);
    }
    let mut out = [0u8; 32];
    for (o, v) in out.chunks_exact_mut(4).zip(h) {
        o.copy_from_slice(&v.to_be_bytes());
    }
    out
}

/// SHA-256 of `data` as 64 lowercase hex digits (what `shasum -a 256` and hashlib print).
pub fn sha256_hex(data: &[u8]) -> String {
    sha256(data).iter().map(|b| format!("{b:02x}")).collect()
}

/// SHA-256 of a file's bytes, hex.
pub fn sha256_file(path: impl AsRef<Path>) -> std::io::Result<String> {
    Ok(sha256_hex(&std::fs::read(path)?))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sha256_known_answers() {
        assert_eq!(sha256_hex(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sha256_hex(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        // 56 bytes: the length no longer fits in the first padded block.
        assert_eq!(
            sha256_hex(b"abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"),
            "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1"
        );
        assert_eq!(
            sha256_hex(&vec![b'a'; 1_000_000]),
            "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
        );
    }

    fn tiny() -> Net {
        // 3 -> 2 (ReLU) -> 1
        Net::from_layers(vec![
            (vec![1.0, -1.0, 0.5, 2.0, -0.25, 0.0], vec![0.1, -3.0], 3, 2),
            (vec![2.0, -4.0], vec![0.5], 2, 1),
        ])
        .unwrap()
    }

    #[test]
    fn tiny_network_by_hand() {
        let net = tiny();
        // h1 = [1*1 + 2*0.5 + 3*-0.25 + 0.1, 1*-1 + 2*2 + 3*0 - 3] = [1.35, 0] -> ReLU [1.35, 0]
        // out = 1.35*2 + 0*-4 + 0.5 = 3.2
        let x = [1.0f32, 2.0, 3.0];
        let want = ((1.0f64 * 1.0 + 2.0 * 0.5 + 3.0 * -0.25) + 0.1) * 2.0 + 0.5;
        assert_eq!(net.logit(&x), want);
        assert_eq!(net.logit(&x), net.logit_reference(&x));
        // The second unit goes negative and is cut by the ReLU.
        let x = [0.0f32, 0.0, 0.0];
        assert_eq!(net.logit(&x), 0.1 * 2.0 + 0.5);
    }

    #[test]
    fn skipping_zero_inputs_changes_no_bit() {
        let net = tiny();
        for x in [[0.0f32, 1.5, 0.0], [-0.0, 0.0, 7.0], [2.5, 0.0, -1.0]] {
            assert_eq!(net.logit(&x).to_bits(), net.logit_reference(&x).to_bits());
        }
    }

    #[test]
    fn refuses_bad_shapes() {
        assert!(Net::from_layers(vec![(vec![1.0; 6], vec![0.0; 2], 3, 2), (vec![1.0; 3], vec![0.0], 3, 1)]).is_err());
        assert!(Net::from_layers(vec![(vec![1.0; 5], vec![0.0; 2], 3, 2)]).is_err());
        assert!(Net::from_layers(vec![(vec![f64::NAN; 2], vec![0.0; 2], 1, 2)]).is_err());
        assert!(Net::from_layers(vec![(vec![0.0; MAX_WIDTH + 1], vec![0.0; MAX_WIDTH + 1], 1, MAX_WIDTH + 1)]).is_err());
    }

    #[test]
    fn file_names() {
        let (j, b) = net_files(Path::new("data/v4-net"));
        assert_eq!((j.to_str().unwrap(), b.to_str().unwrap()), ("data/v4-net.json", "data/v4-net.bin"));
        let (j, b) = net_files(Path::new("data/v4-net.json"));
        assert_eq!((j.to_str().unwrap(), b.to_str().unwrap()), ("data/v4-net.json", "data/v4-net.bin"));
        let (j, _) = net_files(Path::new("data/v4-net.bin"));
        assert_eq!(j.to_str().unwrap(), "data/v4-net.json");
    }
}

