//! Prints the board evidence block's names (`lorcana_planner::encode::evidence_names`) for a card dimension, as one
//! JSON list, for the script that writes an encoder header with the block (planner/runs/az-board-20261122).
//!
//! ```text
//! encoder_evidence CARD_DIM
//! ```
fn main() {
    let card_dim: usize = std::env::args()
        .nth(1)
        .and_then(|a| a.parse().ok())
        .unwrap_or_else(|| {
            eprintln!("usage: encoder_evidence CARD_DIM");
            std::process::exit(2)
        });
    println!("{}", serde_json::to_string(&lorcana_planner::encode::evidence_names(card_dim)).unwrap());
}
