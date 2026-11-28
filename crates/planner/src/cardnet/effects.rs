//! Versioned public runtime effects. Strings are structured executable facts, never hashed IDs.
use serde::{Deserialize, Serialize};
use super::{CardIx, NO_CARD, NO_ENTITY};

pub const CONTRACT: &str = "public-effects/1";
pub const WIDTH: usize = 32;
pub const ROLES: [&str; 8] = ["source", "target", "subject", "while", "origin", "selected", "location", "cost"];
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Binding { pub role: String, pub card: CardIx, pub entity: u16 }
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Effect {
    pub family: String,
    /// None means no controller, Some(true) the viewer, Some(false) opponent.
    pub mine: Option<bool>,
    pub bindings: Vec<Binding>,
    pub tokens: Vec<String>,
    pub values: Vec<(String, f32)>,
}
/// Frozen catalog-derived meaning vocabulary, including numeric field names.
pub fn vocabulary() -> &'static Vec<String> {
    static V: std::sync::OnceLock<Vec<String>> = std::sync::OnceLock::new();
    V.get_or_init(|| {
        let mut v=lorcana_engine::cardnet_effect_vocabulary(&lorcana_engine::db());
        v.extend(["controller:mine", "controller:opponent", "controller:none"].map(str::to_owned));
        v.sort(); v.dedup(); v
    })
}
pub fn vocabulary_sha256() -> String { crate::net::sha256_hex(vocabulary().join("\n").as_bytes()) }
pub fn role(role: &str) -> Result<usize,String> { ROLES.iter().position(|&r|r==role).ok_or_else(||format!("unknown public effect role {role}")) }
/// Every keyed number remains tied to its own effect. No truncation, hashing or unknown-token fallback.
pub fn features(e: &Effect) -> Result<Vec<(usize,f32)>,String> {
    let v=vocabulary();
    let mut out=Vec::new();
    let mut add=|key: String,x:f32| -> Result<(),String> {
        if !x.is_finite() { return Err(format!("non-finite public effect field {key}")); }
        let ix=v.binary_search(&key).map_err(|_|format!("public effect token missing from frozen vocabulary: {key}"))?;
        out.push((ix,x)); Ok(())
    };
    add(format!("family={}",e.family),1.0)?;
    add(match e.mine {Some(true)=>"controller:mine",Some(false)=>"controller:opponent",None=>"controller:none"}.into(),1.0)?;
    let family=format!("family={}",e.family);
    for t in &e.tokens { if *t!=family { add(t.clone(),1.0)?; } }
    for (k,x) in &e.values { add(format!("numeric:{k}"),*x*0.1)?; }
    for b in &e.bindings { role(&b.role)?; }
    Ok(out)
}
pub fn validate(effects:&[Effect],entity_rows:&[super::Entity],cards:usize) -> Result<(),String> {
    let entities=entity_rows.len();
    for e in effects {
        features(e)?;
        for b in &e.bindings {
            if b.card!=NO_CARD && b.card as usize>=cards { return Err("public effect card beyond catalog".into()); }
            if b.entity!=NO_ENTITY {
                if b.entity as usize>=entities { return Err("public effect entity beyond observation".into()); }
                if b.card!=NO_CARD && entity_rows[b.entity as usize].card!=b.card { return Err("public effect binding card disagrees with entity".into()); }
            }
        }
    }
    Ok(())
}
