//! The Rust position kept alive between decisions: how it is compared with the referee's visible
//! state, how the board's referee uids are kept matched to its slots, and how our own hand, which
//! we see, replaces the cards a rebuilt or followed position drew at random.

use std::collections::HashMap;

use lorcana_engine::{Game, MAX_SLOTS};
use serde_json::Value;

/// The position, and the referee uid of every permanent in it.
#[derive(Clone)]
pub struct Live {
    pub game: Game,
    pub uid_to_slot: HashMap<u32, u8>,
}

impl Live {
    pub fn uid_of(&self, slot: u8) -> Option<u32> {
        self.uid_to_slot.iter().find(|(_, s)| **s == slot).map(|(uid, _)| *uid)
    }
}

fn name(g: &Game, card: u16) -> &str {
    g.db.cards.get(card as usize).map(|c| c.full_name.as_str()).unwrap_or("")
}

/// Our hand in order, as card names.
pub fn hand_names(g: &Game, seat: u8) -> Vec<String> {
    (0..g.hand_len(seat)).map(|i| name(g, g.hand_card(seat, i)).to_string()).collect()
}

/// A discard pile, as card names in order.
pub fn discard_names(g: &Game, seat: u8) -> Vec<String> {
    (0..).map_while(|i| g.zone_card(seat, 1, i)).map(|c| name(g, c).to_string()).collect()
}

fn sorted(mut v: Vec<String>) -> Vec<String> {
    v.sort();
    v
}

fn strings(v: &Value) -> Vec<String> {
    v.as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(str::to_string)).collect()).unwrap_or_default()
}

/// The line `Game::summary` writes for a permanent, built from the referee's view of it.
fn referee_line(b: &Value, by_uid: &HashMap<u64, &Value>) -> String {
    let num = |k: &str| b.get(k).and_then(|v| v.as_i64()).unwrap_or(0);
    let dry = if b.get("type").and_then(|v| v.as_str()) != Some("Character") {
        "-"
    } else if b.get("dry").and_then(|v| v.as_bool()).unwrap_or(true) {
        "dry"
    } else {
        "new"
    };
    let at = b
        .get("location")
        .and_then(|v| v.as_u64())
        .and_then(|uid| by_uid.get(&uid))
        .and_then(|l| l.get("card").and_then(|v| v.as_str()))
        .unwrap_or("-");
    format!(
        "{}|{}|{}|dmg{}|at:{}|under{}|s{}w{}l{}",
        b.get("card").and_then(|v| v.as_str()).unwrap_or(""),
        if b.get("ready").and_then(|v| v.as_bool()).unwrap_or(true) { "R" } else { "X" },
        dry,
        num("damage"),
        at,
        b.get("under").and_then(|v| v.as_array()).map(|u| u.len()).unwrap_or(0),
        num("strength").max(0),
        num("willpower").max(0),
        num("lore").max(0)
    )
}

/// Whether `live` shows what the referee's `state` shows: turn, active seat, lore, ink, ready ink,
/// ink drops, cards inked, hand and deck sizes, discard piles, our hand in order, and every card
/// in play with its readiness, drying, damage, location, cards under and current stats. Returns
/// the uid map, with the permanents that entered play since matched by owner and card name, or
/// the first difference.
pub fn agree(live: &Live, state: &Value, you: u8) -> Result<HashMap<u32, u8>, String> {
    let g = &live.game;
    let summary = g.summary();
    let turn = state.get("turn").and_then(|v| v.as_i64()).unwrap_or(-1);
    if summary["turn"].as_i64() != Some(turn) {
        return Err(format!("turn {} here, {turn} at the referee", summary["turn"]));
    }
    let active = state.get("active").and_then(|v| v.as_u64()).unwrap_or(9);
    if g.active() as u64 != active {
        return Err(format!("seat {} active here, {active} at the referee", g.active()));
    }
    let players = state.get("players").and_then(|v| v.as_array()).ok_or("no players in state")?;
    if players.len() < 2 {
        return Err("state needs two players".into());
    }
    let mut by_uid: HashMap<u64, &Value> = HashMap::new();
    for p in players.iter().take(2) {
        for b in p.get("board").and_then(|v| v.as_array()).into_iter().flatten() {
            if let Some(uid) = b.get("uid").and_then(|v| v.as_u64()) {
                by_uid.insert(uid, b);
            }
        }
    }
    // Which slot holds which referee permanent: the known ones, then new ones by owner and card.
    let mut map = HashMap::new();
    let mut used = [false; MAX_SLOTS];
    let mut unknown: Vec<(u32, u8, String)> = Vec::new();
    for (seat, p) in players.iter().take(2).enumerate() {
        for b in p.get("board").and_then(|v| v.as_array()).into_iter().flatten() {
            let uid = b.get("uid").and_then(|v| v.as_u64()).unwrap_or(0) as u32;
            let card = b.get("card").and_then(|v| v.as_str()).unwrap_or("").to_string();
            match live.uid_to_slot.get(&uid) {
                Some(&slot) => {
                    let here = g.card_in(slot).map(|c| name(g, c).to_string());
                    if here.as_deref() != Some(card.as_str()) || g.owner_of(slot) != seat as u8 || used[slot as usize] {
                        return Err(format!("{card} (uid {uid}) is not where it was"));
                    }
                    used[slot as usize] = true;
                    map.insert(uid, slot);
                }
                None => unknown.push((uid, seat as u8, card)),
            }
        }
    }
    unknown.sort();
    for (uid, owner, card) in unknown {
        let slot = (0..MAX_SLOTS as u8).find(|&s| {
            !used[s as usize] && g.owner_of(s) == owner && g.card_in(s).map(|c| name(g, c) == card).unwrap_or(false)
        });
        let Some(slot) = slot else {
            return Err(format!("{card} (uid {uid}) is in play only at the referee"));
        };
        used[slot as usize] = true;
        map.insert(uid, slot);
    }
    for s in 0..MAX_SLOTS as u8 {
        if let Some(card) = g.card_in(s) {
            if !used[s as usize] {
                return Err(format!("{} is in play only here", name(g, card)));
            }
        }
    }
    let slot_uid: HashMap<u8, u32> = map.iter().map(|(u, s)| (*s, *u)).collect();
    for (uid, slot) in &map {
        let b = by_uid[&(*uid as u64)];
        let ready = b.get("ready").and_then(|v| v.as_bool()).unwrap_or(true);
        let damage = b.get("damage").and_then(|v| v.as_u64()).unwrap_or(0);
        let at = b.get("location").and_then(|v| v.as_u64()).map(|u| u as u32);
        let here_at = match g.test_at(*slot) {
            s if (s as usize) < MAX_SLOTS && g.card_in(s).is_some() => slot_uid.get(&s).copied(),
            _ => None,
        };
        if ready == g.test_exerted(*slot) || damage != g.test_damage_of(*slot) as u64 || at != here_at {
            return Err(format!("{} (uid {uid}) differs", b.get("card").and_then(|v| v.as_str()).unwrap_or("")));
        }
    }
    for (seat, p) in players.iter().take(2).enumerate() {
        let ours = &summary["players"][seat];
        let mut theirs: Vec<String> = p
            .get("board")
            .and_then(|v| v.as_array())
            .into_iter()
            .flatten()
            .map(|b| referee_line(b, &by_uid))
            .collect();
        theirs.sort();
        let here = strings(&ours["board"]);
        if here != theirs {
            let first = here.iter().zip(&theirs).find(|(a, b)| a != b).map(|(a, b)| format!("{a} / {b}"));
            return Err(format!("seat {seat} board: {}", first.unwrap_or_else(|| "a card more or less".into())));
        }
        let field = |k: &str| p.get(k).and_then(|v| v.as_i64()).unwrap_or(-1);
        let pairs = [
            ("lore", ours["lore"].as_i64(), field("lore")),
            ("ink", ours["ink"].as_i64(), field("ink")),
            ("ready_ink", ours["ready_ink"].as_i64(), field("ready_ink")),
            ("ink_drops", ours["drops"].as_i64(), field("ink_drops")),
            ("inked_this_turn", ours["inked"].as_i64(), field("inked_this_turn")),
            ("hand_size", Some(g.hand_len(seat as u8) as i64), field("hand_size")),
            ("deck_size", Some(g.deck_len(seat as u8) as i64), field("deck_size")),
        ];
        for (key, here, there) in pairs {
            if here != Some(there) {
                return Err(format!("seat {seat} {key}: {} here, {there} at the referee", here.unwrap_or(-1)));
            }
        }
        let (here, there) = (discard_names(g, seat as u8), strings(p.get("discard").unwrap_or(&Value::Null)));
        if sorted(here.clone()) != sorted(there.clone()) {
            let only = |a: &[String], b: &[String]| {
                let mut rest = b.to_vec();
                a.iter().filter(|x| rest.iter().position(|y| y == *x).map(|i| rest.swap_remove(i)).is_none()).cloned().collect::<Vec<_>>()
            };
            return Err(format!("seat {seat} discard: here only {:?}, referee only {:?}", only(&here, &there), only(&there, &here)));
        }
        if seat as u8 == you {
            let real = strings(p.get("hand").unwrap_or(&Value::Null));
            let here = hand_names(g, you);
            if here != real {
                return Err(if sorted(here) == sorted(real) { HAND_ORDER.into() } else { HAND_DIFFERS.into() });
            }
        }
    }
    Ok(map)
}

/// The differences `sync_hand` can repair.
pub const HAND_DIFFERS: &str = "our hand differs";
pub const HAND_ORDER: &str = "our hand is in another order";

/// Put our hand as the referee shows it into the position: each card we really hold that the
/// position doesn't is taken out of our deck there, and each card the position drew instead goes
/// into the deck at its place, so the deck keeps its size and the remainder its cards. Fails when
/// a real card is not in the position's deck (the random deal put it in the inkwell or under a
/// card), or the hand sizes differ.
pub fn sync_hand(g: &mut Game, you: u8, real: &[String]) -> Result<usize, String> {
    let ids: Vec<u16> = real.iter().map(|n| g.db.get(n).ok_or_else(|| format!("unknown card {n}"))).collect::<Result<_, _>>()?;
    let here: Vec<u16> = (0..g.hand_len(you)).map(|i| g.hand_card(you, i)).collect();
    if here.len() != ids.len() {
        return Err("hand sizes differ".into());
    }
    let mut extra = here.clone();
    let mut missing = Vec::new();
    for id in &ids {
        match extra.iter().position(|c| c == id) {
            Some(i) => {
                extra.swap_remove(i);
            }
            None => missing.push(*id),
        }
    }
    let mut deck = g.search_deck(you);
    for (card, fake) in missing.iter().zip(&extra) {
        let Some(i) = deck.iter().position(|c| c == card) else {
            return Err(format!("{} is not in our deck here", name(g, *card)));
        };
        deck[i] = *fake;
    }
    g.set_zone_cards(you, &deck, &ids, None);
    Ok(missing.len())
}
