//! The feature schema is mandatory on the Rust side: every rejection path (crate::schema).
//!
//! * the encoder file must carry `schema_id`, and it must be the schema of its own names;
//! * the network file must carry `schema_id`;
//! * V4 (encoder + network) refuses a network without an id, a different id, and another width;
//! * v4's files, as committed, carry v4's schema id: the same one Python computes from
//!   planner/runs/night-20261117/v4/model.schema.json (planner/test_feature_schema.py pins it too).

use std::path::Path;

use lorcana_engine::db;
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::Net;
use lorcana_planner::schema::{self, Schema};
use lorcana_planner::scorer::V4;
use serde_json::{json, Value};

const V4_SCHEMA: &str = "c0f664345fa4dbb4c6bc46ec1573f33df029275b3587a0fe7d813bf2d2fade7a";

fn data(name: &str) -> std::path::PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR")).join("data").join(name)
}

fn encoder_parts() -> (Value, Vec<u8>) {
    let text = std::fs::read_to_string(data("encoder-v4.json")).unwrap();
    (serde_json::from_str(&text).unwrap(), std::fs::read(data("encoder-v4.bin")).unwrap())
}

fn net_parts() -> (Value, Vec<u8>) {
    let text = std::fs::read_to_string(data("v4-net.json")).unwrap();
    (serde_json::from_str(&text).unwrap(), std::fs::read(data("v4-net.bin")).unwrap())
}

fn encoder_from(h: &Value, blob: &[u8]) -> Result<Encoder, String> {
    Encoder::from_parts(&h.to_string(), blob, db())
}

#[test]
fn v4_files_carry_v4s_schema() {
    let enc = Encoder::v4();
    assert_eq!(enc.schema_id(), V4_SCHEMA);
    assert_eq!(schema::schema_id(enc.dim(), enc.names()), V4_SCHEMA);
    let s = enc.schema();
    assert_eq!(s.id, V4_SCHEMA);
    assert_eq!(Schema::from_json(&s.to_json()).unwrap(), s, "the schema file bin selfplay writes reads back");
    assert!(s.vocab.is_object(), "the schema carries the vocabulary planner/encode.py builds from");
    let net = Net::load(data("v4-net"));
    assert_eq!(net.schema_id(), V4_SCHEMA);
    let v4 = V4::try_load(data("encoder-v4.json"), data("v4-net")).unwrap();
    assert_eq!(v4.schema_id(), V4_SCHEMA);
}

#[test]
fn encoder_without_or_with_a_wrong_schema_id_is_refused() {
    let (h, blob) = encoder_parts();
    assert!(encoder_from(&h, &blob).is_ok());

    let mut missing = h.clone();
    missing.as_object_mut().unwrap().remove("schema_id");
    let e = encoder_from(&missing, &blob).err().expect("refused");
    assert!(e.contains("no feature schema id"), "{e}");

    let mut other = h.clone();
    other["schema_id"] = json!("0".repeat(64));
    let e = encoder_from(&other, &blob).err().expect("refused");
    assert!(e.contains("is not the schema of its names"), "{e}");

    // Names changed under an unchanged id: the id no longer stands for them.
    let mut renamed = h.clone();
    let names = renamed["names"].as_array_mut().unwrap();
    names.swap(100, 101);
    let e = encoder_from(&renamed, &blob).err().expect("refused");
    assert!(e.contains("is not the schema of its names"), "{e}");
}

#[test]
fn network_without_a_schema_id_is_refused() {
    let (h, bin) = net_parts();
    assert!(Net::from_parts(&h.to_string(), &bin).is_ok());
    let mut missing = h.clone();
    missing.as_object_mut().unwrap().remove("schema_id");
    let e = Net::from_parts(&missing.to_string(), &bin).unwrap_err();
    assert!(e.contains("no feature schema id"), "{e}");
    let mut bad = h.clone();
    bad["schema_id"] = json!("v4");
    assert!(Net::from_parts(&bad.to_string(), &bin).unwrap_err().contains("not a sha256"));
}

fn tiny(inputs: usize) -> Net {
    let w = vec![0.01; inputs * 2];
    Net::from_layers(vec![(w, vec![0.0; 2], inputs, 2), (vec![1.0, -1.0], vec![0.0], 2, 1)]).unwrap()
}

#[test]
fn v4_refuses_a_network_of_another_or_no_schema() {
    let dim = Encoder::v4().dim();
    let e = V4::try_new(Encoder::v4(), tiny(dim)).err().expect("no id: refused");
    assert!(e.contains("names no feature schema"), "{e}");

    let other = schema::schema_id(2, &["a".to_string(), "b".to_string()]);
    let e = V4::try_new(Encoder::v4(), tiny(dim).with_schema_id(&other)).err().expect("other id: refused");
    assert!(e.contains("is not the network's"), "{e}");

    let e = V4::try_new(Encoder::v4(), tiny(dim + 1).with_schema_id(V4_SCHEMA)).err().expect("other width: refused");
    assert!(e.contains("features, the network takes"), "{e}");

    assert!(V4::try_new(Encoder::v4(), tiny(dim).with_schema_id(V4_SCHEMA)).is_ok());
}

#[test]
fn load_reports_the_files_on_a_mismatch() {
    // A network file whose header names another schema (written to a scratch folder).
    let dir = Path::new(env!("CARGO_TARGET_TMPDIR")).join("schema-mismatch");
    std::fs::create_dir_all(&dir).unwrap();
    let (mut h, bin) = net_parts();
    h["schema_id"] = json!(schema::schema_id(1, &["x".to_string()]));
    std::fs::write(dir.join("other-net.json"), h.to_string()).unwrap();
    std::fs::write(dir.join("other-net.bin"), &bin).unwrap();
    let e = V4::try_load(data("encoder-v4.json"), dir.join("other-net")).err().expect("refused");
    assert!(e.contains("is not the network's") && e.contains("other-net"), "{e}");
}
