//! The card token table (docs/CARDNET.md 1): crates/planner/data/card-tokens.json, written offline by the lab's
//! `planner/card_tokens.py export` from the catalog's compiled card programs (the same programs as
//! data/executable.min.json). A card is a header token bag and one token bag per ability. The built-in table carries the
//! parts table (`parts`, docs/CARDNET.md 9.1) for a network that reads abilities as shared parts.
use std::collections::HashMap;
use std::sync::Arc;

use serde::Deserialize;

use super::parts::CardParts;
use super::KEYWORDS;

#[derive(Deserialize)]
struct RawCard {
    id: String,
    label: String,
    header: Vec<u32>,
    abilities: Vec<Vec<u32>>,
}

#[derive(Deserialize)]
struct Raw {
    format: String,
    graph_sha256: String,
    vocabulary: Vec<String>,
    cards: Vec<RawCard>,
}

pub struct CardTokens {
    pub graph_sha256: String,
    /// Token strings; a token is its index here.
    pub vocabulary: Vec<String>,
    pub ids: Vec<String>,
    pub labels: Vec<String>,
    /// Per card: header token indexes.
    pub header: Vec<Vec<u32>>,
    /// Per card: one token index list per ability.
    pub abilities: Vec<Vec<Vec<u32>>>,
    by_id: HashMap<String, u16>,
    /// By `cardnet::KEYWORDS` index: the header token `kw=<keyword>`, if the vocabulary has it.
    kw_tokens: [Option<u32>; KEYWORDS.len()],
    /// The same cards' abilities as shared parts (`with_parts`), for a network with the parts reader.
    pub parts: Option<Arc<CardParts>>,
}

impl CardTokens {
    /// The table built into this binary, with the built-in parts table (`CardParts::builtin`).
    pub fn builtin() -> CardTokens {
        Self::parse(include_str!("../../data/card-tokens.json"))
            .and_then(|t| t.with_parts(CardParts::builtin()))
            .expect("the built-in card token and parts tables")
    }

    /// This table with `parts`, which must list the same cards with as many abilities each, and key its residuals by
    /// this vocabulary's tokens.
    pub fn with_parts(mut self, parts: Arc<CardParts>) -> Result<CardTokens, String> {
        if parts.ids != self.ids {
            return Err("card parts table: not the card token table's cards in its order".into());
        }
        for (i, a) in parts.abilities.iter().enumerate() {
            if a.len() != self.abilities[i].len() {
                return Err(format!("card parts table: {} has {} abilities, the card token table {}", self.labels[i], a.len(),
                                   self.abilities[i].len()));
            }
        }
        if parts.leaves.iter().any(|l| l.token as usize >= self.vocabulary.len()) {
            return Err("card parts table: a leaf's token is outside the card token table's vocabulary".into());
        }
        self.parts = Some(parts);
        Ok(self)
    }

    pub fn parse(text: &str) -> Result<CardTokens, String> {
        let raw: Raw = serde_json::from_str(text).map_err(|e| format!("card token table: {e}"))?;
        if raw.format != "lorcana-card-tokens/1" {
            return Err(format!("card token table: format {} is not lorcana-card-tokens/1", raw.format));
        }
        if raw.cards.len() >= u16::MAX as usize {
            return Err("card token table: too many cards".into());
        }
        let n = raw.vocabulary.len() as u32;
        let mut t = CardTokens {
            graph_sha256: raw.graph_sha256,
            vocabulary: raw.vocabulary,
            ids: Vec::new(),
            labels: Vec::new(),
            header: Vec::new(),
            abilities: Vec::new(),
            by_id: HashMap::new(),
            kw_tokens: [None; KEYWORDS.len()],
            parts: None,
        };
        for (k, name) in KEYWORDS.iter().enumerate() {
            let want = format!("kw={name}");
            t.kw_tokens[k] = t.vocabulary.iter().position(|v| *v == want).map(|i| i as u32);
        }
        for (i, c) in raw.cards.into_iter().enumerate() {
            if c.header.iter().chain(c.abilities.iter().flatten()).any(|&x| x >= n) {
                return Err(format!("card token table: {} names a token outside the vocabulary", c.label));
            }
            t.by_id.insert(c.id.clone(), i as u16);
            t.ids.push(c.id);
            t.labels.push(c.label);
            t.header.push(c.header);
            t.abilities.push(c.abilities);
        }
        Ok(t)
    }

    pub fn len(&self) -> usize {
        self.ids.len()
    }

    pub fn is_empty(&self) -> bool {
        self.ids.is_empty()
    }

    /// The table row of the catalog card `id` (for example "card:3074").
    pub fn index_of_id(&self, id: &str) -> Option<u16> {
        self.by_id.get(id).copied()
    }

    /// The header token of keyword `k` (`cardnet::KEYWORDS` index): `kw=<keyword>`, if the vocabulary has it.
    pub fn keyword_token(&self, k: u8) -> Option<u32> {
        self.kw_tokens.get(usize::from(k)).copied().flatten()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn builtin_table_reads_the_whole_catalog() {
        let t = CardTokens::builtin();
        assert_eq!(t.len(), 1227);
        assert_eq!(t.vocabulary.len(), 5231);
        let i = t.labels.iter().position(|l| l == "Prince Phillip - Vanquisher of Foes").unwrap();
        let toks: Vec<&str> = t.abilities[i][0].iter().map(|&x| t.vocabulary[x as usize].as_str()).collect();
        assert!(toks.contains(&"op:batch_banish.selector.state=damaged"), "{toks:?}");
        assert_eq!(t.index_of_id(&t.ids[i]), Some(i as u16));
        // order and repeats survive (Codex's review): Bobby Zimuruski draws, then discards
        let b = t.labels.iter().position(|l| l == "Bobby Zimuruski - Spray Cheese Kid").unwrap();
        let toks: Vec<&str> = t.abilities[b][0].iter().map(|&x| t.vocabulary[x as usize].as_str()).collect();
        assert!(toks.contains(&"order:draw>discard"), "{toks:?}");
        // every keyword a pending ability may be has its header token
        for (k, name) in crate::cardnet::KEYWORDS.iter().enumerate() {
            let tok = t.keyword_token(k as u8).unwrap_or_else(|| panic!("no kw={name} token"));
            assert_eq!(t.vocabulary[tok as usize], format!("kw={name}"));
        }
        assert_eq!(t.keyword_token(crate::cardnet::NO_KEYWORD), None);
    }
}
