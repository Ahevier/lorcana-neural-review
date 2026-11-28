//! The Python and numpy behaviour the Rust trainer (crate::az_train, bin az_train) reproduces, so that it draws what
//! planner/az_train.py draws and writes what it writes:
//!
//! * `Pcg64`: numpy's `np.random.default_rng(seed)` stream (`SeedSequence(seed)` -> `PCG64`), with
//!   `integers(high, out)` = `Generator.integers(0, high, len(out))` (Lemire's bounded method, on 32-bit draws when
//!   the range fits 32 bits, as numpy does). Given the same seed, the trainer samples the same batches as Python.
//!   `standard_normal` is NOT numpy's (numpy uses a ziggurat with its own tables); only `bin az_train init` uses it.
//! * `f16_to_f32`: numpy's float16 -> float32 conversion (exact).
//! * `J` and `dumps`: the text of Python's `json.dumps(value, indent=1)`: keys in insertion order, floats as Python's
//!   `repr`, non-ASCII escaped.

/// numpy's PCG64 (PCG XSL-RR 128/64) with its 32-bit draw buffer.
#[derive(Clone, Debug)]
pub struct Pcg64 {
    state: u128,
    inc: u128,
    /// numpy's `has_uint32` / `uinteger`: the high half of the last 64-bit draw, served by the next 32-bit draw.
    has_u32: bool,
    buf: u32,
}

/// PCG's default 128-bit multiplier (numpy pcg64.h `PCG_DEFAULT_MULTIPLIER_HIGH`, `_LOW`).
const PCG_MULT: u128 = (2_549_297_995_355_413_924u128 << 64) | 4_865_540_595_714_422_341u128;

/// numpy `_int_to_uint32_array`: a non-negative integer as 32-bit words, least significant first ([0] for 0).
fn entropy_words(seed: u64) -> Vec<u32> {
    if seed == 0 {
        return vec![0];
    }
    let mut out = Vec::new();
    let mut n = seed;
    while n > 0 {
        out.push(n as u32);
        n >>= 32;
    }
    out
}

/// numpy `SeedSequence(entropy).generate_state(n_words, np.uint32)` (pool size 4, no spawn key).
pub fn seed_sequence_u32(entropy: &[u32], n_words: usize) -> Vec<u32> {
    const INIT_A: u32 = 0x43b0_d7e5;
    const MULT_A: u32 = 0x931e_8875;
    const INIT_B: u32 = 0x8b51_f9dd;
    const MULT_B: u32 = 0x58f3_8ded;
    const MIX_MULT_L: u32 = 0xca01_f9dd;
    const MIX_MULT_R: u32 = 0x4973_f715;
    const XSHIFT: u32 = 16;
    let hashmix = |value: u32, hc: &mut u32| -> u32 {
        let mut v = value ^ *hc;
        *hc = hc.wrapping_mul(MULT_A);
        v = v.wrapping_mul(*hc);
        v ^ (v >> XSHIFT)
    };
    let mix = |x: u32, y: u32| -> u32 {
        let r = MIX_MULT_L.wrapping_mul(x).wrapping_sub(MIX_MULT_R.wrapping_mul(y));
        r ^ (r >> XSHIFT)
    };
    let mut hc = INIT_A;
    let mut pool = [0u32; 4];
    for (i, p) in pool.iter_mut().enumerate() {
        *p = hashmix(entropy.get(i).copied().unwrap_or(0), &mut hc);
    }
    for i_src in 0..4 {
        for i_dst in 0..4 {
            if i_src != i_dst {
                let h = hashmix(pool[i_src], &mut hc);
                pool[i_dst] = mix(pool[i_dst], h);
            }
        }
    }
    for &e in entropy.iter().skip(4) {
        for p in pool.iter_mut() {
            let h = hashmix(e, &mut hc);
            *p = mix(*p, h);
        }
    }
    let mut hb = INIT_B;
    (0..n_words)
        .map(|i| {
            let mut d = pool[i % 4] ^ hb;
            hb = hb.wrapping_mul(MULT_B);
            d = d.wrapping_mul(hb);
            d ^ (d >> XSHIFT)
        })
        .collect()
}

/// numpy `SeedSequence(seed).generate_state(n, np.uint64)`: twice as many 32-bit words, paired little-endian.
pub fn seed_sequence_u64(seed: u64, n: usize) -> Vec<u64> {
    let w = seed_sequence_u32(&entropy_words(seed), 2 * n);
    (0..n).map(|k| u64::from(w[2 * k]) | (u64::from(w[2 * k + 1]) << 32)).collect()
}

impl Pcg64 {
    /// `np.random.default_rng(seed).bit_generator`.
    pub fn from_seed(seed: u64) -> Pcg64 {
        let s = seed_sequence_u64(seed, 4);
        // numpy `pcg64_set_seed(state, seed = s[0..2], inc = s[2..4])`, each pair (high, low).
        let initstate = (u128::from(s[0]) << 64) | u128::from(s[1]);
        let initseq = (u128::from(s[2]) << 64) | u128::from(s[3]);
        let mut r = Pcg64 { state: 0, inc: (initseq << 1) | 1, has_u32: false, buf: 0 };
        r.step();
        r.state = r.state.wrapping_add(initstate);
        r.step();
        r
    }

    fn step(&mut self) {
        self.state = self.state.wrapping_mul(PCG_MULT).wrapping_add(self.inc);
    }

    /// numpy `next_uint64` (`random_raw`).
    pub fn next_u64(&mut self) -> u64 {
        self.step();
        let s = self.state;
        ((s >> 64) as u64 ^ s as u64).rotate_right((s >> 122) as u32)
    }

    /// numpy `next_uint32`: the low half of a 64-bit draw, then its high half.
    pub fn next_u32(&mut self) -> u32 {
        if self.has_u32 {
            self.has_u32 = false;
            return self.buf;
        }
        let n = self.next_u64();
        self.has_u32 = true;
        self.buf = (n >> 32) as u32;
        n as u32
    }

    /// numpy `next_double`: a uniform in [0, 1) with 53 random bits.
    pub fn next_f64(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 * (1.0 / 9_007_199_254_740_992.0)
    }

    /// `Generator.integers(0, high, len(out))` (int64, high excluded), draw for draw as numpy (`random_bounded_uint64_fill`
    /// without masking): nothing drawn when high is 1; 32-bit Lemire when high - 1 fits 32 bits; else 64-bit Lemire.
    pub fn integers(&mut self, high: u64, out: &mut [u64]) {
        assert!(high >= 1, "integers: high must be at least 1");
        let rng = high - 1;
        if rng == 0 {
            out.fill(0);
        } else if rng <= 0xFFFF_FFFF {
            if rng == 0xFFFF_FFFF {
                for o in out.iter_mut() {
                    *o = u64::from(self.next_u32());
                }
                return;
            }
            let rng32 = rng as u32;
            let excl = rng32 + 1;
            for o in out.iter_mut() {
                let mut m = u64::from(self.next_u32()) * u64::from(excl);
                let mut left = m as u32;
                if left < excl {
                    let threshold = (u32::MAX - rng32) % excl;
                    while left < threshold {
                        m = u64::from(self.next_u32()) * u64::from(excl);
                        left = m as u32;
                    }
                }
                *o = m >> 32;
            }
        } else if rng == u64::MAX {
            for o in out.iter_mut() {
                *o = self.next_u64();
            }
        } else {
            let excl = rng + 1;
            for o in out.iter_mut() {
                let mut m = u128::from(self.next_u64()) * u128::from(excl);
                let mut left = m as u64;
                if left < excl {
                    let threshold = (u64::MAX - rng) % excl;
                    while left < threshold {
                        m = u128::from(self.next_u64()) * u128::from(excl);
                        left = m as u64;
                    }
                }
                *o = (m >> 64) as u64;
            }
        }
    }

    /// A standard normal by the Box-Muller transform on two `next_f64` draws. Deterministic for a seed, but NOT
    /// numpy's `standard_normal` (a ziggurat): a network `bin az_train init` draws differs from Python's of the same seed.
    pub fn standard_normal(&mut self) -> f64 {
        let u1 = 1.0 - self.next_f64(); // (0, 1]: no log(0)
        let u2 = self.next_f64();
        (-2.0 * u1.ln()).sqrt() * (std::f64::consts::TAU * u2).cos()
    }
}

/// numpy's float16 -> float32 (exact: every half-precision value is a single-precision value).
pub fn f16_to_f32(h: u16) -> f32 {
    let sign = (u32::from(h) & 0x8000) << 16;
    let exp = u32::from((h >> 10) & 0x1f);
    let man = u32::from(h & 0x3ff);
    if exp == 0 {
        // zero or subnormal: man * 2^-24, exact in f32
        let v = man as f32 * (1.0 / 16_777_216.0);
        return if sign != 0 { -v } else { v };
    }
    let bits = if exp == 0x1f { sign | 0x7f80_0000 | (man << 13) } else { sign | ((exp + 127 - 15) << 23) | (man << 13) };
    f32::from_bits(bits)
}

/// A JSON value whose objects keep their keys in insertion order (Python dicts), for `dumps`.
#[derive(Clone, Debug, PartialEq)]
pub enum J {
    Null,
    Bool(bool),
    Int(i64),
    Float(f64),
    Str(String),
    Arr(Vec<J>),
    Obj(Vec<(String, J)>),
}

impl J {
    /// An object from (key, value) pairs, in order.
    pub fn obj<K: Into<String>>(pairs: Vec<(K, J)>) -> J {
        J::Obj(pairs.into_iter().map(|(k, v)| (k.into(), v)).collect())
    }

    pub fn str(s: impl Into<String>) -> J {
        J::Str(s.into())
    }

    /// The value under `key` of an object.
    pub fn get(&self, key: &str) -> Option<&J> {
        match self {
            J::Obj(v) => v.iter().find(|(k, _)| k == key).map(|(_, x)| x),
            _ => None,
        }
    }

    /// From a serde_json value (its object keys in serde_json's order).
    pub fn from_value(v: &serde_json::Value) -> J {
        match v {
            serde_json::Value::Null => J::Null,
            serde_json::Value::Bool(b) => J::Bool(*b),
            serde_json::Value::Number(n) => {
                if let Some(i) = n.as_i64() {
                    J::Int(i)
                } else {
                    J::Float(n.as_f64().unwrap_or(f64::NAN))
                }
            }
            serde_json::Value::String(s) => J::Str(s.clone()),
            serde_json::Value::Array(a) => J::Arr(a.iter().map(J::from_value).collect()),
            serde_json::Value::Object(o) => J::Obj(o.iter().map(|(k, x)| (k.clone(), J::from_value(x))).collect()),
        }
    }
}

/// Python's `repr(float)`: the shortest digits that read back as `x`, in fixed notation for decimal exponents -4 to
/// 15 (always with a fractional part) and scientific notation otherwise ("1e-05", "1.5e+16").
pub fn py_float_repr(x: f64) -> String {
    if x.is_nan() {
        return "NaN".into();
    }
    if x.is_infinite() {
        return if x > 0.0 { "Infinity".into() } else { "-Infinity".into() };
    }
    if x == 0.0 {
        return if x.is_sign_negative() { "-0.0".into() } else { "0.0".into() };
    }
    let s = format!("{:e}", x.abs());
    let (mant, exp) = s.split_once('e').expect("LowerExp has an exponent");
    let exp: i32 = exp.parse().expect("an integer exponent");
    let digits: String = mant.chars().filter(|c| *c != '.').collect();
    let decpt = exp + 1;
    let body = if !(-4 < decpt && decpt <= 16) {
        let mut m = digits[..1].to_string();
        if digits.len() > 1 {
            m.push('.');
            m.push_str(&digits[1..]);
        }
        format!("{m}e{}{:02}", if exp < 0 { '-' } else { '+' }, exp.abs())
    } else if decpt <= 0 {
        format!("0.{}{digits}", "0".repeat((-decpt) as usize))
    } else if decpt as usize >= digits.len() {
        format!("{digits}{}.0", "0".repeat(decpt as usize - digits.len()))
    } else {
        format!("{}.{}", &digits[..decpt as usize], &digits[decpt as usize..])
    };
    if x < 0.0 {
        format!("-{body}")
    } else {
        body
    }
}

/// A string as Python's json module writes it (ensure_ascii: non-ASCII as \uXXXX, surrogate pairs above U+FFFF).
fn py_json_str(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 || (c as u32) > 0x7e => {
                let mut buf = [0u16; 2];
                for u in c.encode_utf16(&mut buf) {
                    out.push_str(&format!("\\u{u:04x}"));
                }
            }
            c => out.push(c),
        }
    }
    out.push('"');
}

fn dump_into(v: &J, level: usize, out: &mut String) {
    let pad = |n: usize, out: &mut String| out.extend(std::iter::repeat(' ').take(n));
    match v {
        J::Null => out.push_str("null"),
        J::Bool(b) => out.push_str(if *b { "true" } else { "false" }),
        J::Int(i) => out.push_str(&i.to_string()),
        J::Float(f) => out.push_str(&py_float_repr(*f)),
        J::Str(s) => py_json_str(s, out),
        J::Arr(a) => {
            if a.is_empty() {
                out.push_str("[]");
                return;
            }
            out.push('[');
            for (k, x) in a.iter().enumerate() {
                out.push_str(if k == 0 { "\n" } else { ",\n" });
                pad(level + 1, out);
                dump_into(x, level + 1, out);
            }
            out.push('\n');
            pad(level, out);
            out.push(']');
        }
        J::Obj(o) => {
            if o.is_empty() {
                out.push_str("{}");
                return;
            }
            out.push('{');
            for (k, (key, x)) in o.iter().enumerate() {
                out.push_str(if k == 0 { "\n" } else { ",\n" });
                pad(level + 1, out);
                py_json_str(key, out);
                out.push_str(": ");
                dump_into(x, level + 1, out);
            }
            out.push('\n');
            pad(level, out);
            out.push('}');
        }
    }
}

/// Python's `json.dumps(v, indent=1)`.
pub fn dumps(v: &J) -> String {
    let mut out = String::new();
    dump_into(v, 0, &mut out);
    out
}

/// Python's `json.dumps(v)`: one line, ", " between items and ": " after keys.
pub fn dumps_line(v: &J) -> String {
    match v {
        J::Arr(a) => format!("[{}]", a.iter().map(dumps_line).collect::<Vec<_>>().join(", ")),
        J::Obj(o) => {
            let items: Vec<String> = o
                .iter()
                .map(|(k, x)| {
                    let mut key = String::new();
                    py_json_str(k, &mut key);
                    format!("{key}: {}", dumps_line(x))
                })
                .collect();
            format!("{{{}}}", items.join(", "))
        }
        other => dumps(other),
    }
}

/// Python's `str(pathlib.PurePosixPath(p))`: repeated slashes and "." parts dropped, no trailing slash ("." for
/// nothing left). planner/az_train.py keys its `records` by these.
pub fn py_path_str(p: &str) -> String {
    let absolute = p.starts_with('/');
    let double = p.starts_with("//") && !p.starts_with("///");
    let parts: Vec<&str> = p.split('/').filter(|s| !s.is_empty() && *s != ".").collect();
    let body = parts.join("/");
    match (absolute, double) {
        (true, true) => format!("//{body}"),
        (true, false) => format!("/{body}"),
        _ if body.is_empty() => ".".into(),
        _ => body,
    }
}

/// An integer with thousands separators (Python's `f"{n:,}"`).
pub fn commas(n: u64) -> String {
    let s = n.to_string();
    let mut out = String::new();
    for (k, ch) in s.chars().enumerate() {
        if k > 0 && (s.len() - k) % 3 == 0 {
            out.push(',');
        }
        out.push(ch);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn seed_sequences_match_numpy() {
        // numpy: np.random.SeedSequence(s).generate_state(4, np.uint64)
        let cases: [(u64, [u64; 4]); 6] = [
            (0, [0xdb2cd7e7b0f478be, 0xabf4641a2c71ba49, 0x20c6ed6d9d7b8d41, 0x2c4099de223c39d4]),
            (1, [0x672d8ee56d6791ff, 0x8ae19ca14eb1072c, 0x4915796d1322fc4a, 0xd0cc2bdcaba049bd]),
            (7, [0xead0f7017c326e58, 0x0879c4f0f97e037a, 0x623a8c4b6745675f, 0xb3443fad60386cac]),
            (123456789, [0x52f2396d4e66315e, 0x9bd9bd4308fb907e, 0x1883d99c7552ea9a, 0x6a530759b1c92e6c]),
            (4294967295, [0x2a05c5e276c1fe08, 0x2032e40fc20e8198, 0xed4ac06d787f4396, 0x56896cb4f3db80fd]),
            (4294967296, [0x50ff846cec53f444, 0x7a4918dbe8278562, 0x3bff9f6c362e2b19, 0xbdb177539a0654e3]),
        ];
        for (seed, want) in cases {
            assert_eq!(seed_sequence_u64(seed, 4), want, "seed {seed}");
        }
    }

    #[test]
    fn raw_draws_match_numpy() {
        // numpy: np.random.default_rng(s).bit_generator.random_raw(n)
        let mut r = Pcg64::from_seed(0);
        let want0 = [0xa30febcfd9c2825fu64, 0x4510bdf882d9d721, 0x0a7d3da94ecde8b8, 0x043b27b61342f01d];
        for w in want0 {
            assert_eq!(r.next_u64(), w);
        }
        let mut r = Pcg64::from_seed(7);
        for w in [0xa00641a9f1e54a8bu64, 0xe5afcdbcaf266a95, 0xc693565f940af962] {
            assert_eq!(r.next_u64(), w);
        }
    }

    fn ints(r: &mut Pcg64, high: u64, n: usize) -> Vec<u64> {
        let mut out = vec![0u64; n];
        r.integers(high, &mut out);
        out
    }

    #[test]
    fn integers_match_numpy() {
        // numpy: g = np.random.default_rng(s); g.integers(0, high, n) (calls in sequence share the generator)
        assert_eq!(ints(&mut Pcg64::from_seed(0), 1000, 12), [850, 636, 511, 269, 307, 40, 75, 16, 175, 813, 649, 912]);
        assert_eq!(ints(&mut Pcg64::from_seed(7), 2194371, 10),
                   [2073472, 1371691, 1501344, 1968819, 1268988, 1702142, 1829339, 494188, 121856, 658676]);
        assert_eq!(ints(&mut Pcg64::from_seed(3), 3, 16), [2, 0, 0, 0, 0, 2, 2, 1, 0, 0, 0, 1, 1, 1, 0, 0]);
        // a range of one draws nothing
        let mut g = Pcg64::from_seed(5);
        assert_eq!(ints(&mut g, 1, 3), [0, 0, 0]);
        assert_eq!(ints(&mut g, 100, 5), [67, 80, 2, 80, 46]);
        // the full 32-bit range and the edge below it; then a small range
        let mut g = Pcg64::from_seed(11);
        assert_eq!(ints(&mut g, 4294967295, 4), [574671949, 552204815, 3423435366, 2144382089]);
        assert_eq!(ints(&mut g, 4294967296, 3), [2534171772, 2583415774, 3058756563]);
        assert_eq!(ints(&mut g, 10, 3), [0, 4, 1]);
        // an odd number of 32-bit draws leaves half a 64-bit draw for the next call
        let mut g = Pcg64::from_seed(9);
        assert_eq!(ints(&mut g, 517, 3), [217, 449, 496]);
        assert_eq!(ints(&mut g, 517, 2), [148, 59]);
    }

    #[test]
    fn half_precision_decodes_exactly() {
        for h in 0..=u16::MAX {
            let v = f16_to_f32(h);
            if v.is_nan() {
                continue;
            }
            assert_eq!(crate::az::f16_bits(v), h, "{h:#06x} -> {v}");
        }
        assert_eq!(f16_to_f32(0x3c00), 1.0);
        assert_eq!(f16_to_f32(0x0001), 5.960_464_5e-8);
        assert_eq!(f16_to_f32(0xc000), -2.0);
    }

    #[test]
    fn floats_print_as_python_repr() {
        // Python: repr(x)
        let cases: [(f64, &str); 16] = [(1.0, "1.0"), (0.1, "0.1"), (1e-5, "1e-05"), (0.0001, "0.0001"), (1e16, "1e+16"),
            (1e15, "1000000000000000.0"), (123.456, "123.456"), (-2.5, "-2.5"), (0.5302556479335229, "0.5302556479335229"),
            (1.5e-7, "1.5e-07"), (137.31853413581848, "137.31853413581848"), (2.0f64.powi(70), "1.1805916207174113e+21"),
            (0.0, "0.0"), (-0.0, "-0.0"), (12345678.0, "12345678.0"), (0.001, "0.001")];
        for (x, want) in cases {
            assert_eq!(py_float_repr(x), want);
        }
    }

    #[test]
    fn json_is_pythons_indent_1() {
        // Python: json.dumps({"a": [1, 2.5], "b": {}, "c": [], "d": None, "e": "xé\"", "f": {"g": True}}, indent=1)
        let v = J::obj(vec![("a", J::Arr(vec![J::Int(1), J::Float(2.5)])), ("b", J::Obj(vec![])), ("c", J::Arr(vec![])),
                            ("d", J::Null), ("e", J::str("x\u{e9}\"")), ("f", J::obj(vec![("g", J::Bool(true))]))]);
        assert_eq!(dumps(&v), "{\n \"a\": [\n  1,\n  2.5\n ],\n \"b\": {},\n \"c\": [],\n \"d\": null,\n \"e\": \"x\\u00e9\\\"\",\n \"f\": {\n  \"g\": true\n }\n}");
    }

    #[test]
    fn paths_and_numbers_print_as_python() {
        assert_eq!(py_path_str("a//b/./c/"), "a/b/c");
        assert_eq!(py_path_str("/x/y/"), "/x/y");
        assert_eq!(py_path_str("./"), ".");
        assert_eq!(commas(0), "0");
        assert_eq!(commas(999), "999");
        assert_eq!(commas(1000), "1,000");
        assert_eq!(commas(2194371), "2,194,371");
    }
}
