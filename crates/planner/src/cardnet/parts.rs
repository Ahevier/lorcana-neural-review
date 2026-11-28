//! The card parts table (docs/CARDNET.md 9.1, 9.7 interface 1): crates/planner/data/card-parts.json, written offline by
//! the lab's `planner/card_parts.py export` from the same compiled programs as the card token table (`tokens`), cards in
//! its order. Every program leaf of an ability is one leaf of shared parts: the operations along its path, outermost
//! first (at most `MAX_SEG`, each [verb, quantifier, position at its level, branch]), its role, attribute and value, its
//! number (or none), and the position-free whole-string token (an index into the card token table's vocabulary, the
//! residual's key). The parts reader (crate::cardnet::model, `Reader::Parts`) composes each leaf from these.
//!
//! In memory the leaves and their segments are kept once each (`leaves`, `segs`): an ability is a list of leaf indexes,
//! repeats kept, as the token table's abilities are lists of token indexes.
use std::collections::HashMap;
use std::sync::{Arc, OnceLock};

use serde::Deserialize;

use crate::net::sha256_hex;

/// A leaf's operations: at most this many (the token table's deepest nesting).
pub const MAX_SEG: usize = 4;
/// The part vocabularies, in order (`CardParts::vocab`).
pub const PART_KINDS: [&str; 7] = ["verb", "quant", "pos", "branch", "role", "attr", "value"];
pub const VERB: usize = 0;
pub const QUANT: usize = 1;
pub const POS: usize = 2;
pub const BRANCH: usize = 3;
pub const ROLE: usize = 4;
pub const ATTR: usize = 5;
pub const VALUE: usize = 6;
/// No segment in a leaf's slot.
pub const NO_SEG: u32 = u32::MAX;
/// The table built into this binary, as text; its sha256 identifies it in run records (`parts_sha256`).
pub const PARTS_JSON: &str = include_str!("../../data/card-parts.json");

/// The sha256 of the built-in parts table's file (docs/CARDNET.md 9.1 pins it).
pub fn parts_sha256() -> String {
    sha256_hex(PARTS_JSON.as_bytes())
}

#[derive(Deserialize)]
struct RawLeaf {
    seg: Vec<[u32; 4]>,
    role: u32,
    attr: u32,
    value: u32,
    num: Option<f64>,
    token: u32,
}

#[derive(Deserialize)]
struct RawCard {
    id: String,
    abilities: Vec<Vec<RawLeaf>>,
}

#[derive(Deserialize)]
struct RawVocab {
    verb: Vec<String>,
    quant: Vec<String>,
    pos: Vec<String>,
    branch: Vec<String>,
    role: Vec<String>,
    attr: Vec<String>,
    value: Vec<String>,
}

#[derive(Deserialize)]
struct Raw {
    format: String,
    graph_sha256: String,
    tokens_sha256: String,
    max_segments: usize,
    vocab: RawVocab,
    cards: Vec<RawCard>,
}

/// One distinct leaf.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Leaf {
    /// Its segments (indexes into `CardParts::segs`), outermost first; `NO_SEG` past `n_seg`.
    pub seg: [u32; MAX_SEG],
    pub n_seg: u8,
    pub role: u32,
    pub attr: u32,
    pub value: u32,
    /// Its number, if its value is one (`has_num`).
    pub num: f32,
    pub has_num: bool,
    /// Its position-free whole-string token in the card token table's vocabulary.
    pub token: u32,
}

/// The parts of every card's abilities.
pub struct CardParts {
    /// The sha256 of the table's file.
    pub sha256: String,
    pub graph_sha256: String,
    /// The sha256 of the card token table file whose vocabulary `Leaf::token` indexes.
    pub tokens_sha256: String,
    /// The vocabularies, `PART_KINDS` order.
    pub vocab: [Vec<String>; 7],
    /// The card ids, in the card token table's order.
    pub ids: Vec<String>,
    /// The distinct segments: [verb, quant, pos, branch].
    pub segs: Vec<[u32; 4]>,
    /// The distinct leaves.
    pub leaves: Vec<Leaf>,
    /// Per card, per ability: its leaves (indexes into `leaves`), repeats kept, in the table's order.
    pub abilities: Vec<Vec<Vec<u32>>>,
}

impl std::fmt::Debug for CardParts {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "CardParts {{ {} cards, {} leaves, {} segments }}", self.ids.len(), self.leaves.len(), self.segs.len())
    }
}

impl CardParts {
    /// The table built into this binary, parsed once per process.
    pub fn builtin() -> Arc<CardParts> {
        static T: OnceLock<Arc<CardParts>> = OnceLock::new();
        T.get_or_init(|| Arc::new(CardParts::parse(PARTS_JSON).expect("the built-in card parts table"))).clone()
    }

    pub fn parse(text: &str) -> Result<CardParts, String> {
        let raw: Raw = serde_json::from_str(text).map_err(|e| format!("card parts table: {e}"))?;
        if raw.format != "lorcana-card-parts/1" {
            return Err(format!("card parts table: format {} is not lorcana-card-parts/1", raw.format));
        }
        if raw.max_segments > MAX_SEG {
            return Err(format!("card parts table: leaves {} operations deep, at most {MAX_SEG}", raw.max_segments));
        }
        let v = raw.vocab;
        let vocab = [v.verb, v.quant, v.pos, v.branch, v.role, v.attr, v.value];
        let n: [u32; 7] = std::array::from_fn(|k| vocab[k].len() as u32);
        let mut t = CardParts { sha256: sha256_hex(text.as_bytes()), graph_sha256: raw.graph_sha256, tokens_sha256: raw.tokens_sha256, vocab, ids: Vec::new(), segs: Vec::new(),
                                leaves: Vec::new(), abilities: Vec::new() };
        let (mut seg_ix, mut leaf_ix): (HashMap<[u32; 4], u32>, HashMap<([u32; MAX_SEG], u32, u32, u32, u32, bool, u32), u32>) =
            (HashMap::new(), HashMap::new());
        for c in raw.cards {
            let mut abilities = Vec::with_capacity(c.abilities.len());
            for a in c.abilities {
                let mut ab = Vec::with_capacity(a.len());
                for l in a {
                    if l.seg.len() > MAX_SEG {
                        return Err(format!("card parts table: {}: a leaf {} operations deep", c.id, l.seg.len()));
                    }
                    let mut seg = [NO_SEG; MAX_SEG];
                    for (k, s) in l.seg.iter().enumerate() {
                        if (0..4).any(|p| s[p] >= n[p]) {
                            return Err(format!("card parts table: {}: segment {s:?} beyond the vocabularies", c.id));
                        }
                        let next = t.segs.len() as u32;
                        seg[k] = *seg_ix.entry(*s).or_insert_with(|| {
                            t.segs.push(*s);
                            next
                        });
                    }
                    if l.role >= n[ROLE] || l.attr >= n[ATTR] || l.value >= n[VALUE] {
                        return Err(format!("card parts table: {}: a role, attribute or value beyond its vocabulary", c.id));
                    }
                    let (num, has_num) = match l.num {
                        Some(x) => (x as f32, true),
                        None => (0.0, false),
                    };
                    let leaf = Leaf { seg, n_seg: l.seg.len() as u8, role: l.role, attr: l.attr, value: l.value, num, has_num, token: l.token };
                    let key = (seg, leaf.role, leaf.attr, leaf.value, num.to_bits(), has_num, leaf.token);
                    let next = t.leaves.len() as u32;
                    ab.push(*leaf_ix.entry(key).or_insert_with(|| {
                        t.leaves.push(leaf);
                        next
                    }));
                }
                abilities.push(ab);
            }
            t.ids.push(c.id);
            t.abilities.push(abilities);
        }
        Ok(t)
    }

    pub fn len(&self) -> usize {
        self.ids.len()
    }

    pub fn is_empty(&self) -> bool {
        self.ids.is_empty()
    }

    /// The vocabulary sizes, `PART_KINDS` order.
    pub fn sizes(&self) -> [usize; 7] {
        std::array::from_fn(|k| self.vocab[k].len())
    }

    /// The parts of leaf `l` as text, for a person: `[verb/quant@pos~branch, ...] role.attr=value`.
    pub fn describe(&self, l: u32) -> String {
        let leaf = &self.leaves[l as usize];
        let segs: Vec<String> = leaf.seg[..usize::from(leaf.n_seg)]
            .iter()
            .map(|&s| {
                let s = self.segs[s as usize];
                format!("{}/{}@{}~{}", self.vocab[VERB][s[0] as usize], self.vocab[QUANT][s[1] as usize], self.vocab[POS][s[2] as usize],
                        self.vocab[BRANCH][s[3] as usize])
            })
            .collect();
        format!("[{}] {}.{}={}", segs.join(", "), self.vocab[ROLE][leaf.role as usize], self.vocab[ATTR][leaf.attr as usize],
                self.vocab[VALUE][leaf.value as usize])
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builtin_table_reads_the_whole_catalog() {
        let p = CardParts::builtin();
        let t = crate::cardnet::tokens::CardTokens::builtin();
        assert_eq!(p.len(), 1227);
        assert_eq!(p.ids, t.ids);
        assert_eq!(p.tokens_sha256, crate::net::sha256_hex(crate::cardnet_pilot::TOKENS_JSON.as_bytes()), "made from the built-in token table");
        assert_eq!(p.graph_sha256, t.graph_sha256);
        let leaves: usize = p.abilities.iter().flatten().map(|a| a.len()).sum();
        assert_eq!(leaves, 11_125);
        for (i, a) in p.abilities.iter().enumerate() {
            assert_eq!(a.len(), t.abilities[i].len(), "{}: abilities", t.labels[i]);
        }
        // Prince Phillip - Vanquisher of Foes: banish every matching opposing damaged character
        let i = t.labels.iter().position(|l| l == "Prince Phillip - Vanquisher of Foes").unwrap();
        let text: Vec<String> = p.abilities[i][0].iter().map(|&l| p.describe(l)).collect();
        assert!(text.contains(&"[banish/all_matching@0~none] selector.state=damaged".to_string()), "{text:?}");
        let tok = p.abilities[i][0].iter().map(|&l| p.leaves[l as usize].token).find(|&k| t.vocabulary[k as usize] == "op:batch_banish.selector.state=damaged");
        assert!(tok.is_some(), "the residual's key is the position-free token");
        assert!(p.leaves.iter().all(|l| (l.token as usize) < t.vocabulary.len() && usize::from(l.n_seg) <= MAX_SEG));
    }
}
