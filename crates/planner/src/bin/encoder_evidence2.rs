//! Prints the card evidence block's names (`lorcana_planner::encode::evidence2_names`) for a card dimension, as one JSON
//! list, for a script that writes an encoder header with the block: append them after the header's names (after the
//! board evidence block's, `encoder_evidence`, if the header has it), then recompute `dim` and `schema_id`.
//!
//! ```text
//! encoder_evidence2 CARD_DIM
//! ```
fn main() {
    let card_dim: usize = std::env::args()
        .nth(1)
        .and_then(|a| a.parse().ok())
        .unwrap_or_else(|| {
            eprintln!("usage: encoder_evidence2 CARD_DIM");
            std::process::exit(2)
        });
    println!("{}", serde_json::to_string(&lorcana_planner::encode::evidence2_names(card_dim)).unwrap());
}
