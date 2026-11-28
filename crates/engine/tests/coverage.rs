use std::collections::HashMap;

use lorcana_engine::{coverage, db};

#[test]
fn report_card_coverage_and_legal_decks() {
    let db = db();
    let report = coverage(&db);
    println!(
        "implemented {} / {} unique cards",
        report.implemented, report.unique_cards
    );
    for (set, ok, total) in &report.by_set_implemented {
        println!("  set {set}: {ok}/{total}");
    }
    let mut reasons: HashMap<String, usize> = HashMap::new();
    for card in &db.cards {
        if card.implemented {
            continue;
        }
        let key = card
            .fail
            .split("::")
            .nth(1)
            .unwrap_or(card.fail.as_str())
            .trim()
            .to_string();
        *reasons.entry(key).or_insert(0) += 1;
    }
    let mut rows: Vec<_> = reasons.into_iter().collect();
    rows.sort_by(|a, b| b.1.cmp(&a.1));
    println!("top unimplemented reasons:");
    for (reason, n) in rows.iter().take(25) {
        println!("  {n:4} {reason}");
    }
    for name in [
        "Smash",
        "Be Prepared",
        "A Whole New World",
        "Grab Your Sword",
        "Maui - Hero to All",
        "Elsa - Spirit of Winter",
        "Maleficent - Monstrous Dragon",
        "Simba - Protective Cub",
        "Stitch - Carefree Surfer",
        "Belle - Strange but Special",
        "Fishbone Quill",
        "Let It Go",
        "Friends on the Other Side",
        "Dragon Fire",
        "Just in Time",
    ] {
        let card = db.cards.iter().find(|c| c.full_name == name);
        match card {
            Some(card) => println!(
                "  {name}: implemented={} {}",
                card.implemented,
                if card.implemented { "" } else { card.fail.as_str() }
            ),
            None => println!("  {name}: MISSING"),
        }
    }
    assert!(
        report.implemented >= 1100,
        "expected a broad implemented pool, got {}",
        report.implemented
    );
}
