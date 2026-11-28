//! Feature schemas: exactly which inputs a board-score network reads, in which order.
//!
//! The Rust side of planner/feature_schema.py. A schema is the full ordered list of feature
//! names and its length (dim), with an id:
//!
//! ```text
//! schema_id = sha256( {"dim":<dim>,"format":"lorcana-feature-schema/1","names":[...]} )
//! ```
//!
//! over the canonical JSON Python writes with `json.dumps(..., sort_keys=True,
//! separators=(',', ':'), ensure_ascii=True)`: keys in that order, no whitespace, and every
//! character outside printable ASCII written as `\uXXXX` (UTF-16 code units, lowercase hex),
//! with `\"`, `\\`, `\b`, `\f`, `\n`, `\r`, `\t` for those. [`canonical`] writes the same bytes;
//! the tests below and planner/test_feature_schema.py pin the same known answers.
//!
//! Where ids are checked on this side:
//! * the encoder file's header carries `schema_id`; `Encoder::load` recomputes it from the
//!   header's own `dim` and `names` and refuses a missing or different one (crate::encode);
//! * the network file's header carries `schema_id` (planner/rust_weights_export.py); `Net::load`
//!   refuses a header without one (crate::net);
//! * `V4::new` / `V4::load` refuse an encoder and a network whose ids differ (crate::scorer);
//! * every self-play record names its features' schema (`features.schema_id`, crate::record),
//!   and bin selfplay writes the full schema beside the records (`schema.json`, [`Schema::to_json`]),
//!   which planner/rust_selfplay_data.py requires before it turns records into training rows.

use std::path::Path;

use serde_json::{json, Value};

use crate::net::sha256_hex;

/// The schema format tag, part of every id.
pub const FORMAT: &str = "lorcana-feature-schema/1";

/// What the encoder's features are, as planner/feature_schema.py names them.
pub const FEATURES_ENCODER: &str = "planner/encode.py Encoder.position (Rust: crates/planner/src/encode.rs Encoder::position)";

/// One JSON string as Python's `json.dumps(s, ensure_ascii=True)` writes it.
fn push_json_str(out: &mut String, s: &str) {
    out.push('"');
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            ' '..='~' => out.push(c),
            _ => {
                let mut units = [0u16; 2];
                for u in c.encode_utf16(&mut units) {
                    out.push_str(&format!("\\u{u:04x}"));
                }
            }
        }
    }
    out.push('"');
}

/// The canonical JSON a schema id hashes.
pub fn canonical(dim: usize, names: &[String]) -> String {
    let mut s = String::with_capacity(64 + names.iter().map(|n| n.len() + 3).sum::<usize>());
    s.push_str("{\"dim\":");
    s.push_str(&dim.to_string());
    s.push_str(",\"format\":");
    push_json_str(&mut s, FORMAT);
    s.push_str(",\"names\":[");
    for (i, n) in names.iter().enumerate() {
        if i > 0 {
            s.push(',');
        }
        push_json_str(&mut s, n);
    }
    s.push_str("]}");
    s
}

/// sha256 (hex) of [`canonical`].
pub fn schema_id(dim: usize, names: &[String]) -> String {
    sha256_hex(canonical(dim, names).as_bytes())
}

/// True for 64 lowercase hex digits (the form every id is written in).
pub fn is_id(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// A schema as planner/feature_schema.py writes it (`schema.json`, `<model>.schema.json`).
#[derive(Clone, Debug, PartialEq)]
pub struct Schema {
    pub id: String,
    pub names: Vec<String>,
    /// planner/encode.py `Vocab.as_dict` the names were built from; null for other features.
    pub vocab: Value,
    /// What computes the features.
    pub features: String,
}

impl Schema {
    /// The schema of these names (the id is computed).
    pub fn new(names: Vec<String>, vocab: Value, features: &str) -> Schema {
        Schema { id: schema_id(names.len(), &names), names, vocab, features: features.to_string() }
    }

    pub fn dim(&self) -> usize {
        self.names.len()
    }

    /// Reads a schema file's JSON, checking its format, its dim, that names are unique and that
    /// its `schema_id` is its own. (Python also checks that the vocab gives exactly these names;
    /// that needs planner/encode.py, so it is checked there.)
    pub fn from_json(v: &Value) -> Result<Schema, String> {
        if v["format"].as_str() != Some(FORMAT) {
            return Err(format!("format {:?}, expected {FORMAT:?}", v["format"]));
        }
        let names: Vec<String> = v["names"]
            .as_array()
            .ok_or("names must be a list")?
            .iter()
            .map(|n| n.as_str().map(String::from).ok_or("names must be strings"))
            .collect::<Result<_, _>>()?;
        if v["dim"].as_u64() != Some(names.len() as u64) {
            return Err(format!("dim {} but {} names", v["dim"], names.len()));
        }
        let mut sorted: Vec<&String> = names.iter().collect();
        sorted.sort();
        if sorted.windows(2).any(|w| w[0] == w[1]) {
            return Err("feature names repeat".into());
        }
        let stated = v["schema_id"].as_str().ok_or("no schema_id")?;
        let got = schema_id(names.len(), &names);
        if stated != got {
            return Err(format!("schema_id {stated} does not match its names (computed {got})"));
        }
        Ok(Schema { id: got, names, vocab: v["vocab"].clone(), features: v["features"].as_str().unwrap_or("").to_string() })
    }

    pub fn load(path: impl AsRef<Path>) -> Result<Schema, String> {
        let path = path.as_ref();
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: missing feature schema ({e})", path.display()))?;
        let v: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        Schema::from_json(&v).map_err(|e| format!("{}: {e}", path.display()))
    }

    /// The file planner/feature_schema.py reads (`Schema.from_dict`).
    pub fn to_json(&self) -> Value {
        json!({"format": FORMAT, "schema_id": self.id, "dim": self.dim(), "features": self.features,
               "names": self.names, "vocab": self.vocab})
    }

    /// Writes [`Schema::to_json`] to `path`, refusing to replace a file that holds another schema.
    pub fn write(&self, path: impl AsRef<Path>) -> Result<(), String> {
        let path = path.as_ref();
        if path.exists() {
            let old = Schema::load(path)?;
            if old.id != self.id {
                return Err(format!("{} already holds schema {}, not {}", path.display(), old.id, self.id));
            }
        }
        let text = serde_json::to_string_pretty(&self.to_json()).map_err(|e| e.to_string())? + "\n";
        std::fs::write(path, text).map_err(|e| format!("{}: {e}", path.display()))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn names(v: &[&str]) -> Vec<String> {
        v.iter().map(|s| s.to_string()).collect()
    }

    // The same answers planner/test_feature_schema.py pins (computed by Python's json + hashlib).
    #[test]
    fn known_answers_match_python() {
        assert_eq!(schema_id(0, &[]), "6852c2fe9f4c323304ba02b6b1a0823103b3e8c69351656d6433c62d3ce57bf9");
        assert_eq!(schema_id(2, &names(&["a", "b"])), "f3eedaed48ef23c2db0052d82c97f6de0c80509a5893b8742ec816fafdb82b62");
        let odd = names(&["a", "\u{e9}", "\"q\"", "tab\t", "\u{1f600}", "\u{7f}", "back\\slash", "nl\n", "\u{1}"]);
        assert_eq!(
            canonical(odd.len(), &odd),
            r#"{"dim":9,"format":"lorcana-feature-schema/1","names":["a","\u00e9","\"q\"","tab\t","\ud83d\ude00","\u007f","back\\slash","nl\n","\u0001"]}"#
        );
        assert_eq!(schema_id(odd.len(), &odd), "d8559ce02454750b7aa3b9b93129ba31003825dda74cee41acc2851cfa11370a");
    }

    #[test]
    fn a_schema_file_must_be_its_own() {
        let s = Schema::new(names(&["x", "y", "z"]), Value::Null, "test");
        assert!(is_id(&s.id));
        assert_eq!(Schema::from_json(&s.to_json()).unwrap(), s);
        let mut bad = s.to_json();
        bad["names"][0] = json!("w");
        assert!(Schema::from_json(&bad).unwrap_err().contains("does not match its names"));
        let mut bad = s.to_json();
        bad["dim"] = json!(4);
        assert!(Schema::from_json(&bad).unwrap_err().contains("dim"));
        let mut bad = s.to_json();
        bad["format"] = json!("lorcana-feature-schema/0");
        assert!(Schema::from_json(&bad).is_err());
        let mut bad = s.to_json();
        bad.as_object_mut().unwrap().remove("schema_id");
        assert!(Schema::from_json(&bad).unwrap_err().contains("no schema_id"));
        let twice = Schema::new(names(&["x", "x"]), Value::Null, "test");
        assert!(Schema::from_json(&twice.to_json()).unwrap_err().contains("repeat"));
    }
}
