//! Shared helpers for the knowledge tests (unit knowledge_v1, docs/KNOWLEDGE.md).
#![allow(dead_code)]

use lorcana_engine::*;

/// Every Core card the database knows (data/core_pool.txt).
pub fn core_ids(db: &CardDb) -> Vec<u16> {
    let text = include_str!("../../../../data/core_pool.txt");
    let mut ids: Vec<u16> = text.lines().map(str::trim).filter(|l| !l.is_empty()).filter_map(|l| db.get(l)).collect();
    ids.sort_unstable();
    ids.dedup();
    assert!(ids.len() > 1000, "expected the whole Core pool, found {}", ids.len());
    ids
}

/// A 60-card deck drawn from `pool`, at most four copies of a card.
pub fn random_deck(pool: &[u16], rng: &mut Rng) -> Vec<u16> {
    let mut deck: Vec<u16> = Vec::with_capacity(60);
    while deck.len() < 60 {
        let c = pool[rng.gen_index(pool.len())];
        let copies = 1 + rng.gen_index(4);
        for _ in 0..copies {
            if deck.len() < 60 && deck.iter().filter(|x| **x == c).count() < 4 {
                deck.push(c);
            }
        }
    }
    deck
}

pub fn card(db: &CardDb, name: &str) -> u16 {
    db.cards.iter().position(|c| c.full_name == name).unwrap_or_else(|| panic!("no card {name}")) as u16
}

/// A random legal move.
pub fn random_move(g: &Game, rng: &mut Rng) -> Option<Move> {
    let legal = g.legal();
    if legal.len == 0 {
        return None;
    }
    Some(legal.as_slice()[rng.gen_index(legal.len)])
}

/// What a player can see of the position, without the hidden cards: public zones, sizes of the
/// hidden ones, the faceup deck tops and who is to move. Two positions with the same view look the
/// same to a player who saw neither choice.
pub fn public_view(g: &Game) -> String {
    let mut s = g.summary();
    for p in 0..2 {
        let pl = &mut s["players"][p];
        for zone in ["deck", "hand", "inkwell"] {
            let n = pl[zone].as_array().map_or(0, |a| a.len());
            pl[zone] = serde_json::json!(n);
        }
    }
    format!("{s} tops {:?} {:?} to_move {} settled {}", g.know_visible_top(0), g.know_visible_top(1), g.to_move(), g.is_settled())
}

/// Cards that put cards facedown under permanents, move stacks into hidden zones, or make a deck's top
/// card faceup, with a few plain characters (decks drawn from this pool exercise knowledge_observed's
/// check 1 and the facedown facts of knowledge_random often).
pub const FACEDOWN_POOL: &[&str] = &[
    "Pete - Ghost of Christmas Future",
    "Simba - King in the Making",
    "Alice - Well-Read Whisper",
    "Bambi - Ethereal Fawn",
    "Fairy Godmother - Magical Benefactor",
    "Jasmine - Soothing Princess",
    "Kanga - Peaceful Gatherer",
    "Megara - Secret Keeper",
    "Scar - Eerily Prepared",
    "Ursula - Whisper of Vanessa",
    "Wreck-It Ralph - Raging Wrecker",
    "Kristoff - Mining the Ruins",
    "Blessed Bagpipes",
    "Duckworth - Ghost Butler",
    "Emily Quackfaster - Level-Headed Librarian",
    "Lonely Grave",
    "Mickey Mouse - Bob Cratchit",
    "Morty Fieldmouse - Tiny Tim",
    "Recovered Page",
    "Scrooge McDuck - Reformed Ebenezer",
    "Minnie Mouse - Mrs. Cratchit",
    "Graveyard of Christmas Future - Lonely Resting Place",
    "Roo - Little Helper",
    "Roz - Always Watching",
    "Kevin - Flightless Bird",
    "The Family Scattered",
    "Mother Knows Best",
    "Put That Thing Back",
    "Let It Go",
    "Scram!",
    "Sudden Scare",
    "Above the Crowd",
    "Come Out and Fight!",
    "Visiting Christmas Past",
    "Omnidroid - Ultimate Iteration",
    "Do You Want to Build A Snowman?",
    "Power Surge",
    "Genie - Supportive Friend",
    "Thomas - Wide-Eyed Recruit",
    "Olaf - Friendly Snowman",
    "Big Nose - Lovesick Poet",
    "Pepita - Sweet Kitty",
    // Unit cardnet_complete: a pile left in the Play zone out of play (Temporary Shift, 8.10.8.5).
    "Meilin Lee - Superficially Obedient",
    "Meilin Lee - Popular Red Panda",
];

pub fn facedown_pool(db: &CardDb) -> Vec<u16> {
    FACEDOWN_POOL.iter().map(|n| card(db, n)).collect()
}
