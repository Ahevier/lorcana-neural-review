//! Position features for the learned board score: a port of planner/encode.py (Encoder.position).
//!
//! `Encoder::position(g, me, out)` writes the float32 numbers planner/encode.py
//! `Encoder.position(s, me)` gives for the same position, in the same order (732 in v4's layout,
//! 732 + 2 card blocks in the deck-aware one):
//!
//! * 58 scalars (`SCALAR_NAMES`): lore, quest power, race, ink, zone sizes, the hand's costs and
//!   types, turn, who acts, board counts and totals, and the free-kill / trade threats;
//! * 8 character slots per side, 17 numbers each (`SLOT_NAMES`), sorted as Python sorts them:
//!   more ◊ first, then more ¤ + willpower left, then the older permanent (Python's board `uid`,
//!   which is `Perm::seq` here);
//! * three sums of card vectors: `me`'s hand, `me`'s board, the opponent's board;
//! * deck-aware layout only (Nov 20, 2026; planner/encode.py `DECK_PARTS`): the mean card vector of
//!   `me`'s remaining library and of the opponent's discard, whichever the header's names hold.
//!   A mean is computed as Python's `_mean`: the float32 vectors summed exactly in f64 (their
//!   exponents span far less than 53 bits, so any order gives the same sum), divided by the count,
//!   rounded once to f32; zeros for an empty zone.
//! * Rust only, each when the header's names end with its names: the board evidence block
//!   (`evidence_names`), then the card evidence block (`evidence2_names`: each character slot's card
//!   vector, and the opponent's hand cards `me` knows).
//!
//! Python computes the scalars and slots as float64 and numpy rounds them to float32 when it
//! assigns them; here they are computed as f64 with the same operations, in the same order, and
//! cast with `as f32` (round to nearest even, as numpy). The card sums are float32 additions in
//! Python's zone order (hand order; board order = entry order). The card vectors, the vocabulary
//! and the names come from Python itself (`planner/rust_encoder_export.py` writes
//! `data/encoder-v4.json` and `.bin`), so they are Python's numbers to the bit.
//!
//! Stats and keywords are the engine's (`Game::encode_character`, crates/engine/src/game/
//! planner_encode.rs), which must agree with engine.py `stat` and `keywords`; `encode_check`
//! (with planner/rust_encode_parity.py) compares the whole vector with Python's on recorded games.
//! Where this engine keeps a hand in another order than Python, the hand's sum can differ in the
//! last bit (float32 addition order); see `encode_check`.
//!
//! `position` itself allocates nothing: every list lives in fixed arrays on the stack. The engine's
//! rule reads it makes can (`lab_count` builds a `vec!` of seats for a count quantity);
//! tests/encode_alloc.rs keeps the two apart.
//!
//! The header must carry the feature schema's id (`schema_id`, crate::schema): `load` recomputes it
//! from the header's own `dim` and `names` and refuses a file without one or with another, so the
//! names this encoder reports are exactly the ones its id stands for. V4::load then requires the
//! network file's id to be the same.

use std::collections::HashMap;
use std::path::Path;
use std::sync::Arc;

use lorcana_engine::{CType, CardDb, Game, ENCODE_STATUS_BITS, KW_ALERT, KW_BODYGUARD, KW_EVASIVE, KW_RECKLESS, KW_RUSH, KW_SUPPORT, KW_WARD,
                     MAX_SLOTS, MAX_ZONE};
use serde::Deserialize;
use serde_json::Value;

use crate::schema::{self, Schema};

/// Characters described one by one, per side (planner/encode.py `SLOTS`).
pub const SLOTS: usize = 8;

/// planner/encode.py `SCALAR_NAMES`, in order. `Encoder::load` checks the exported names against it.
pub const SCALAR_NAMES: [&str; 58] = [
    "lore_me", "lore_opp", "lore_diff", "quest_me", "quest_opp", "race_me", "race_opp",
    "ink_me", "ink_opp", "ready_ink_me", "ready_ink_opp", "hand_me", "hand_opp", "deck_me", "deck_opp",
    "discard_me", "discard_opp", "hand_cost_le_ink", "hand_cost_ink_plus_1", "hand_cost_beyond",
    "hand_inkable", "hand_max_cost", "hand_mean_cost", "hand_characters", "hand_actions", "hand_items",
    "hand_locations", "hand_songs", "inked_this_turn", "turn", "turn_ended", "went_first",
    "chars_me", "ready_me", "exerted_me", "drying_me", "chars_opp", "ready_opp", "exerted_opp", "drying_opp",
    "strength_me", "will_left_me", "strength_opp", "will_left_opp",
    "their_free_kills", "their_free_kill_lore", "their_trades", "their_trade_lore",
    "my_free_kills", "my_free_kill_lore", "my_trades", "my_trade_lore",
    "items_me", "items_opp", "locations_me", "locations_opp", "location_lore_me", "location_lore_opp",
];

/// planner/encode.py `Encoder.slot_names`, in order.
pub const SLOT_NAMES: [&str; 17] = [
    "strength", "will_left", "willpower", "lore", "damage", "ready", "dry", "at_location",
    "resist", "challenger", "singer", "kw:Evasive", "kw:Ward", "kw:Bodyguard", "kw:Rush", "kw:Support", "kw:Reckless",
];

/// planner/encode.py `SLOT_KW`, as engine keyword bits, in order.
const SLOT_KW: [u16; 6] = [KW_EVASIVE, KW_WARD, KW_BODYGUARD, KW_RUSH, KW_SUPPORT, KW_RECKLESS];

const N_SCALARS: usize = SCALAR_NAMES.len();
const SLOT_FEATS: usize = SLOT_NAMES.len();
/// Where the card sums start: after the scalars and both sides' slots.
const SUMS: usize = N_SCALARS + 2 * SLOTS * SLOT_FEATS;
/// The card blocks of the names, in order: v4's three sums, then any of the deck-aware means.
const BASE_PARTS: [&str; 3] = ["hand_me", "board_me", "board_opp"];
const DECK_PARTS: [&str; 2] = ["library_me", "discard_opp"];

const FORMAT: &str = "lorcana-encoder/1";

/// The board evidence block (Nov 22, 2026; Rust only, not in planner/encode.py): what a player sees on the table that
/// the v4/deck-aware layout leaves out (planner/runs/az-diagnose-20261122/EVIDENCE_AUDIT.md). A header whose names end
/// with exactly `evidence_names(card_dim)` gets it after the card blocks; every name starts with `ev:`.
/// * per character slot of each side, in the slots' own order: the `ENCODE_STATUS_BITS` restriction and status bits
///   (`Game::encode_status`) and the cards under it / 5 (`Game::encode_under`);
/// * `EV_SCALAR_NAMES`: ink drops (rule 1.13.1.2), the threats by the rules (`Game::exposures_if_exerted` on each
///   side's exerted characters: how many some opposing character could banish, and how many of those for free), items
///   ready and exerted, the locations' willpower left, characters at a location, abilities waiting in the bag;
/// * the mean card vector of `me`'s discard (as the deck-aware block has the opponent's).
pub const EV_STATUS_NAMES: [&str; 13] = ["cant_quest", "cant_quest_next", "cant_challenge", "cant_be_challenged", "cant_ready",
                                         "cant_move", "end_banish", "barrier", "no_challenge_damage", "temp_shift", "boosted",
                                         "once_used", "may_challenge_ready"];
pub const EV_SLOT_FEATS: usize = EV_STATUS_NAMES.len() + 1;
pub const EV_SCALAR_NAMES: [&str; 15] = ["drops_me", "drops_opp", "their_kills", "their_free_kills", "my_kills", "my_free_kills",
                                         "items_ready_me", "items_exerted_me", "items_ready_opp", "items_exerted_opp",
                                         "loc_left_me", "loc_left_opp", "at_loc_me", "at_loc_opp", "bag"];

/// The evidence block's names, in order (see `EV_STATUS_NAMES`).
pub fn evidence_names(card_dim: usize) -> Vec<String> {
    assert_eq!(EV_STATUS_NAMES.len(), ENCODE_STATUS_BITS as usize, "the status names must match the engine's bits");
    let mut v = Vec::with_capacity(evidence_dim(card_dim));
    for side in ["me", "opp"] {
        for k in 0..SLOTS {
            for st in EV_STATUS_NAMES {
                v.push(format!("ev:{side}{k}:{st}"));
            }
            v.push(format!("ev:{side}{k}:under"));
        }
    }
    for n in EV_SCALAR_NAMES {
        v.push(format!("ev:{n}"));
    }
    for j in 0..card_dim {
        v.push(format!("ev:discard_me:{j}"));
    }
    v
}

/// The evidence block's width.
pub fn evidence_dim(card_dim: usize) -> usize {
    2 * SLOTS * EV_SLOT_FEATS + EV_SCALAR_NAMES.len() + card_dim
}

/// The card evidence block (Nov 23, 2026; Rust only, not in planner/encode.py): which cards the table holds where, as
/// far as `me` may know it (EVIDENCE_AUDIT.md gaps 5 and 6). A header whose names end with exactly
/// `evidence2_names(card_dim)` gets it last, after the card blocks and the board evidence block if that is there;
/// every name starts with `ev2:`.
/// * per character slot of each side, in the slots' own order (as the slots and the board evidence block), the vector
///   of the card in it from the encoder's card table (zeros for an empty slot or a card the table lacks): which ready
///   character carries which text. A permanent is public (rule 7.4.2).
/// * the opponent's hand cards `me` knows (`Game::encode_known_hand`: its facts on that hand and its floats that can
///   be nowhere else; perfect memory, AGENTS.md "Perfect memory, approved November 21, 2026"): their card vectors
///   summed (exactly, in f64, then rounded once to f32, so the order of the hand tells nothing), how many / 10, and how
///   many other cards `me` remembers that may be in that hand / 10. Read from the game's knowledge record, so it holds
///   only what `me` saw: in a search, the copy must carry `me`'s knowledge (`Game::redeal_known_tracked`; the AZ
///   pilot does this when its encoder has the block), and a copy without it gives zeros.
pub const EV2_HAND_NAMES: [&str; 2] = ["opp_hand_known_n", "opp_hand_maybe_n"];

/// The card evidence block's names, in order (see `EV2_HAND_NAMES`).
pub fn evidence2_names(card_dim: usize) -> Vec<String> {
    let mut v = Vec::with_capacity(evidence2_dim(card_dim));
    for side in ["me", "opp"] {
        for k in 0..SLOTS {
            for j in 0..card_dim {
                v.push(format!("ev2:{side}{k}:card:{j}"));
            }
        }
    }
    for j in 0..card_dim {
        v.push(format!("ev2:opp_hand_known:{j}"));
    }
    for n in EV2_HAND_NAMES {
        v.push(format!("ev2:{n}"));
    }
    v
}

/// The card evidence block's width: 2,280 at card_dim 134.
pub fn evidence2_dim(card_dim: usize) -> usize {
    (2 * SLOTS + 1) * card_dim + EV2_HAND_NAMES.len()
}
const NO_ROW: u32 = u32::MAX;

/// Card types, as our catalog names them (`type`).
const T_CHARACTER: u8 = 0;
const T_ACTION: u8 = 1;
const T_ITEM: u8 = 2;
const T_LOCATION: u8 = 3;

/// What planner/encode.py reads from a card's catalog entry, by this engine's card index.
#[derive(Clone, Copy, Debug)]
struct CardMeta {
    cost: u8,
    ctype: u8,
    inkable: bool,
    song: bool,
    /// The card's row in `vectors`, or `NO_ROW` for a card our catalog doesn't have (Python's
    /// `self.cards.get(..., zero_card)`: it adds nothing).
    row: u32,
}

/// One character as planner/encode.py `_chars` describes it.
#[derive(Clone, Copy, Debug, Default)]
struct Char {
    strength: i32,
    willpower: i32,
    left: i32,
    lore: i32,
    kw: u16,
    challenger: i32,
    resist: i32,
    singer: i32,
    ready: bool,
    dry: bool,
    damage: i32,
    at: bool,
    seq: u16,
    /// The engine slot (the evidence block reads its status and the cards under it).
    slot: u8,
    /// The card in it (the card evidence block reads its vector).
    card: u16,
}

impl Char {
    fn has(&self, bit: u16) -> bool {
        self.kw & bit != 0
    }
}

/// One character as `Encoder::cardnet_scalars` hands it to CardNet's observation: its slot, the values
/// `Game::encode_character` gave `position` (¤ at least 0, ⛉, ◊ at least 0, the keyword bits, Challenger, Resist,
/// Singer), and its exposure (`Game::exposures_if_exerted`: opposing characters whose challenge would banish it if it
/// were exerted, and how many of those would survive).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub(crate) struct CardnetChar {
    pub slot: u8,
    pub strength: i16,
    pub willpower: i16,
    pub lore: i16,
    pub kw: u16,
    pub challenger: i16,
    pub resist: i16,
    pub singer: i16,
    pub threatened: u8,
    pub free: u8,
}

/// What `position` reads of the board first: each side's permanents in board order (`Game::encode_board`) and their
/// characters (`Encoder::chars`), in fixed arrays (no allocation).
struct Boards {
    board_me: [u8; MAX_SLOTS],
    n_bm: usize,
    board_opp: [u8; MAX_SLOTS],
    n_bo: usize,
    cm: [Char; MAX_SLOTS],
    ncm: usize,
    co: [Char; MAX_SLOTS],
    nco: usize,
}

impl Boards {
    fn board_me(&self) -> &[u8] {
        &self.board_me[..self.n_bm]
    }

    fn board_opp(&self) -> &[u8] {
        &self.board_opp[..self.n_bo]
    }

    fn cm(&self) -> &[Char] {
        &self.cm[..self.ncm]
    }

    fn co(&self) -> &[Char] {
        &self.co[..self.nco]
    }
}

#[derive(Deserialize)]
struct Header {
    format: String,
    catalog_sha256: String,
    dim: usize,
    #[serde(default)]
    schema_id: Option<String>,
    #[serde(default)]
    vocab: Value,
    card_dim: usize,
    slots: usize,
    scalar_names: Vec<String>,
    slot_names: Vec<String>,
    names: Vec<String>,
    bin: BinInfo,
    cards: Vec<HeaderCard>,
}

#[derive(Deserialize)]
struct BinInfo {
    dtype: String,
    byteorder: String,
    rows: usize,
    cols: usize,
    fnv1a64: String,
}

#[derive(Deserialize)]
struct HeaderCard {
    id: String,
    label: String,
    #[serde(rename = "type")]
    ctype: String,
    cost: u8,
    inkable: bool,
    song: bool,
    keywords: HashMap<String, i64>,
}

/// planner/encode.py's `Encoder`, built from the tables Python exported.
pub struct Encoder {
    dim: usize,
    card_dim: usize,
    /// Deck-aware blocks after the three sums (planner/encode.py `DECK_PARTS`), from the header's names.
    library_me: bool,
    discard_opp: bool,
    /// The board evidence block (`evidence_names`), at `ev_at`.
    evidence: bool,
    ev_at: usize,
    /// The card evidence block (`evidence2_names`), at `ev2_at` (last).
    evidence2: bool,
    ev2_at: usize,
    names: Vec<String>,
    /// Every card's vector, `card_dim` float32 values per row, in the exported order.
    vectors: Vec<f32>,
    /// By this engine's card index.
    meta: Vec<CardMeta>,
    /// The Python card id and label of each row, and its printed keywords (for tests).
    ids: Vec<String>,
    labels: Vec<String>,
    keywords: Vec<HashMap<String, i64>>,
    /// Rows no card of this engine's database maps to (0 for the pinned catalog).
    unmapped_rows: usize,
    catalog_sha256: String,
    /// The feature schema's id (crate::schema), checked against `names` at load time.
    schema_id: String,
    /// planner/encode.py `Vocab.as_dict` the names were built from (the header's `vocab`).
    vocab: Value,
    db: Arc<CardDb>,
}

/// The card blocks a header's names hold, in order: each block is `card_dim` names sharing one `part:` prefix;
/// v4's three sums must come first, then any of the deck-aware means in their order (planner/encode.py
/// `check_parts`).
fn card_parts(names: &[String], card_dim: usize) -> Result<Vec<&'static str>, String> {
    if card_dim == 0 || names.len() < SUMS || (names.len() - SUMS) % card_dim != 0 {
        return Err(format!("{} names do not split into {SUMS} scalars and slots plus card blocks of {card_dim}", names.len()));
    }
    let mut parts: Vec<&'static str> = Vec::new();
    for block in names[SUMS..].chunks(card_dim) {
        let prefix = block[0].split(':').next().unwrap_or("");
        let part: &'static str = *BASE_PARTS.iter().chain(DECK_PARTS.iter()).find(|p| **p == prefix)
            .ok_or_else(|| format!("unknown card block {prefix:?}"))?;
        if block.iter().any(|n| !n.starts_with(&format!("{part}:"))) {
            return Err(format!("card block {part:?} mixes other names"));
        }
        parts.push(part);
    }
    let extra = parts.get(BASE_PARTS.len()..).unwrap_or(&[]);
    let in_order: Vec<&str> = DECK_PARTS.iter().copied().filter(|p| extra.contains(p)).collect();
    if parts.len() < BASE_PARTS.len() || parts[..BASE_PARTS.len()] != BASE_PARTS || extra != in_order.as_slice() {
        return Err(format!("card blocks {parts:?}: {BASE_PARTS:?} first, then any of {DECK_PARTS:?} in that order"));
    }
    Ok(parts)
}

impl Encoder {
    /// Load `encoder-v4.json` and the `.bin` it names (next to it), for the engine's default card
    /// database (`lorcana_engine::db()`). Panics with the reason if the files are missing,
    /// damaged, don't describe planner/encode.py's layout, or carry no (or a wrong) schema id.
    pub fn load(path: impl AsRef<Path>) -> Encoder {
        Self::load_with_db(path, lorcana_engine::db())
    }

    /// `load` for another card database (games built on it are encoded by card name).
    pub fn load_with_db(path: impl AsRef<Path>, db: Arc<CardDb>) -> Encoder {
        let path = path.as_ref();
        Self::try_load_with_db(path, db).unwrap_or_else(|e| panic!("{e}"))
    }

    /// `load`, returning the reason instead of panicking.
    pub fn try_load(path: impl AsRef<Path>) -> Result<Encoder, String> {
        Self::try_load_with_db(path, lorcana_engine::db())
    }

    pub fn try_load_with_db(path: impl AsRef<Path>, db: Arc<CardDb>) -> Result<Encoder, String> {
        let path = path.as_ref();
        let text = std::fs::read_to_string(path).map_err(|e| format!("reading {}: {e}", path.display()))?;
        let bin_name = serde_json::from_str::<serde_json::Value>(&text)
            .ok()
            .and_then(|v| v["bin"]["file"].as_str().map(String::from))
            .ok_or_else(|| format!("{}: no bin.file in the header", path.display()))?;
        let bin_path = path.with_file_name(bin_name);
        let blob = std::fs::read(&bin_path).map_err(|e| format!("reading {}: {e}", bin_path.display()))?;
        Self::from_parts(&text, &blob, db).map_err(|e| format!("{}: {e}", path.display()))
    }

    /// The tables in this crate's `data/` folder, compiled into the binary (v4's encoder).
    pub fn v4() -> Encoder {
        Self::from_parts(
            include_str!("../data/encoder-v4.json"),
            include_bytes!("../data/encoder-v4.bin"),
            lorcana_engine::db(),
        )
        .unwrap_or_else(|e| panic!("data/encoder-v4: {e}"))
    }

    /// Builds the encoder from the header text and the `.bin` bytes (tests use this to try damaged
    /// headers).
    pub fn from_parts(text: &str, blob: &[u8], db: Arc<CardDb>) -> Result<Encoder, String> {
        let h: Header = serde_json::from_str(text).map_err(|e| format!("header: {e}"))?;
        if h.format != FORMAT {
            return Err(format!("format {:?}, expected {FORMAT:?}", h.format));
        }
        if h.slots != SLOTS || h.scalar_names != SCALAR_NAMES || h.slot_names != SLOT_NAMES {
            return Err("the scalars or slots differ from the layout this port computes (planner/encode.py changed?)".into());
        }
        // The layout: card blocks, then the board evidence block if its names are there, then the card evidence block
        // if its names are there (each recognised by its exact names at the end).
        let ev2_names = evidence2_names(h.card_dim);
        let evidence2 = h.names.len() >= ev2_names.len() && h.names[h.names.len() - ev2_names.len()..] == ev2_names[..];
        let rest = if evidence2 { &h.names[..h.names.len() - ev2_names.len()] } else { &h.names[..] };
        let ev_names = evidence_names(h.card_dim);
        let evidence = rest.len() >= ev_names.len() && rest[rest.len() - ev_names.len()..] == ev_names[..];
        let base_names = if evidence { &rest[..rest.len() - ev_names.len()] } else { rest };
        let parts = card_parts(base_names, h.card_dim)?;
        let ev_at = SUMS + parts.len() * h.card_dim;
        let ev2_at = ev_at + if evidence { ev_names.len() } else { 0 };
        let dim = ev2_at + if evidence2 { ev2_names.len() } else { 0 };
        if h.dim != dim || h.names.len() != dim {
            return Err(format!("dim {} with {} names; this layout needs {dim}", h.dim, h.names.len()));
        }
        let schema_id = match &h.schema_id {
            None => {
                return Err("the header carries no feature schema id (schema_id); re-export it with \
                            planner/rust_encoder_export.py from a model that carries its schema"
                    .into())
            }
            Some(id) => id.clone(),
        };
        let computed = schema::schema_id(h.dim, &h.names);
        if schema_id != computed {
            return Err(format!("the header's schema_id {schema_id} is not the schema of its names ({computed})"));
        }
        let b = &h.bin;
        if b.dtype != "float32" || b.byteorder != "little" || b.cols != h.card_dim || b.rows != h.cards.len() {
            return Err(format!("bin {}x{} {} {} for {} cards of {}", b.rows, b.cols, b.dtype, b.byteorder, h.cards.len(), h.card_dim));
        }
        if blob.len() != b.rows * b.cols * 4 {
            return Err(format!("bin has {} bytes, expected {}", blob.len(), b.rows * b.cols * 4));
        }
        let sum = fnv1a64(blob);
        if sum != b.fnv1a64 {
            return Err(format!("bin checksum {sum}, header says {}", b.fnv1a64));
        }
        let vectors: Vec<f32> = blob.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
        let mut by_label: HashMap<&str, usize> = HashMap::new();
        let mut by_lower: HashMap<String, usize> = HashMap::new();
        for (row, c) in h.cards.iter().enumerate() {
            by_label.insert(c.label.as_str(), row);
            by_lower.insert(c.label.to_lowercase(), row);
        }
        let mut used = vec![false; h.cards.len()];
        let mut meta = Vec::with_capacity(db.cards.len());
        for card in &db.cards {
            // A card the lab catalog runs carries our catalog's label as its name; others (test
            // databases) are matched without regard to case, as `CardDb::get` matches names.
            let row = if card.lab_ix != u16::MAX {
                by_label.get(card.full_name.as_str()).copied()
            } else {
                None
            }
            .or_else(|| by_lower.get(&card.full_name.to_lowercase()).copied());
            meta.push(match row {
                Some(r) => {
                    used[r] = true;
                    let c = &h.cards[r];
                    CardMeta { cost: c.cost, ctype: type_code(&c.ctype)?, inkable: c.inkable, song: c.song, row: r as u32 }
                }
                None => CardMeta {
                    cost: card.cost,
                    ctype: match card.ctype {
                        CType::Character => T_CHARACTER,
                        CType::Action => T_ACTION,
                        CType::Item => T_ITEM,
                        CType::Location => T_LOCATION,
                    },
                    inkable: card.inkable,
                    song: card.is_song,
                    row: NO_ROW,
                },
            });
        }
        Ok(Encoder {
            dim,
            card_dim: h.card_dim,
            library_me: parts.contains(&"library_me"),
            discard_opp: parts.contains(&"discard_opp"),
            evidence,
            ev_at,
            evidence2,
            ev2_at,
            names: h.names,
            vectors,
            meta,
            unmapped_rows: used.iter().filter(|u| !**u).count(),
            ids: h.cards.iter().map(|c| c.id.clone()).collect(),
            labels: h.cards.iter().map(|c| c.label.clone()).collect(),
            keywords: h.cards.into_iter().map(|c| c.keywords).collect(),
            catalog_sha256: h.catalog_sha256,
            schema_id,
            vocab: h.vocab,
            db,
        })
    }

    /// The feature schema's id (crate::schema), the one the network must also carry.
    pub fn schema_id(&self) -> &str {
        &self.schema_id
    }

    /// The feature schema of this encoder's output: its names, their id and the vocabulary they
    /// come from, as planner/feature_schema.py reads it (bin selfplay writes it beside its records).
    pub fn schema(&self) -> Schema {
        let s = Schema::new(self.names.clone(), self.vocab.clone(), schema::FEATURES_ENCODER);
        debug_assert_eq!(s.id, self.schema_id);
        s
    }

    /// 732 for v4.
    pub fn dim(&self) -> usize {
        self.dim
    }

    pub fn card_dim(&self) -> usize {
        self.card_dim
    }

    /// The feature names, in order (planner/encode.py `Encoder.names`).
    pub fn names(&self) -> &[String] {
        &self.names
    }

    /// The catalog the tables were exported from (`catalog_sha256`).
    pub fn catalog_sha256(&self) -> &str {
        &self.catalog_sha256
    }

    /// The card database the encoder maps card indices for.
    pub fn db(&self) -> &Arc<CardDb> {
        &self.db
    }

    /// How many of our catalog's cards no card of the database maps to, and how many database
    /// cards have no catalog row (they add nothing to a sum, as in Python).
    pub fn coverage(&self) -> (usize, usize) {
        (self.unmapped_rows, self.meta.iter().filter(|m| m.row == NO_ROW).count())
    }

    /// Our catalog's id, label, printed keywords and vector for the engine card `card`, if it has one.
    /// The row of a card of this engine's database in the exported card table (None for a card the table lacks).
    pub fn card_row(&self, card: u16) -> Option<usize> {
        let r = self.meta.get(card as usize)?.row;
        (r != NO_ROW).then_some(r as usize)
    }

    /// Row `row`'s catalog card id (for example "card:3074").
    pub fn row_id(&self, row: usize) -> &str {
        &self.ids[row]
    }

    /// The number of rows in the card table.
    pub fn card_rows(&self) -> usize {
        self.ids.len()
    }

    /// Row `row`'s card vector (`card_dim` values).
    pub fn row_vector(&self, row: usize) -> &[f32] {
        &self.vectors[row * self.card_dim..(row + 1) * self.card_dim]
    }

    pub fn card_entry(&self, card: u16) -> Option<(&str, &str, &HashMap<String, i64>, &[f32])> {
        let r = self.meta.get(card as usize)?.row;
        (r != NO_ROW).then(|| {
            let r = r as usize;
            (self.ids[r].as_str(), self.labels[r].as_str(), &self.keywords[r], &self.vectors[r * self.card_dim..(r + 1) * self.card_dim])
        })
    }

    /// planner/encode.py `Encoder.position(s, me)`: the position from seat `me`'s side, written to
    /// `out` (length `dim()`). Uses only what `me` may know: both boards, lore, ink, zone sizes,
    /// its own hand, and the opponent's hand size; with the card evidence block, also the
    /// opponent's hand cards `me`'s knowledge record says it saw (`evidence2_names`).
    pub fn position(&self, g: &Game, me: u8, out: &mut [f32]) {
        assert_eq!(out.len(), self.dim, "position: out has {} values, the encoder writes {}", out.len(), self.dim);
        debug_assert_eq!(g.db.cards.len(), self.meta.len(), "position: the game uses another card database");
        let opp = 1 - me;
        let b = self.boards(g, me);
        let (board_me, board_opp) = (b.board_me(), b.board_opp());
        let (cm, co) = (b.cm(), b.co());
        self.scalars(g, me, &b, &mut out[..N_SCALARS]);
        let hand = g.encode_hand(me);
        let (me_slots, rest) = out[N_SCALARS..].split_at_mut(SLOTS * SLOT_FEATS);
        slots(cm, me_slots);
        slots(co, &mut rest[..SLOTS * SLOT_FEATS]);

        let d = self.card_dim;
        let sums = &mut out[SUMS..SUMS + 3 * d];
        sums.fill(0.0);
        let (s_hand, s_rest) = sums.split_at_mut(d);
        let (s_board_me, s_board_opp) = s_rest.split_at_mut(d);
        for &c in hand {
            self.add_card(s_hand, c);
        }
        for &s in board_me {
            self.add_card(s_board_me, g.encode_perm(s).0);
        }
        for &s in board_opp {
            self.add_card(s_board_opp, g.encode_perm(s).0);
        }
        let mut at = SUMS + 3 * d;
        if self.library_me {
            self.mean_cards(g.encode_deck(me), &mut out[at..at + d]);
            at += d;
        }
        if self.discard_opp {
            self.mean_cards(g.encode_discard(opp), &mut out[at..at + d]);
        }
        if self.evidence {
            let end = self.ev_at + evidence_dim(d);
            self.evidence_block(g, me, cm, co, board_me, board_opp, &mut out[self.ev_at..end]);
        }
        if self.evidence2 {
            self.evidence2_block(g, me, cm, co, &mut out[self.ev2_at..]);
        }
    }

    /// For CardNet's observation (crate::cardnet::obs), the numbers of `position` that aren't card vectors, computed by
    /// the code `position` runs, whatever this encoder's layout:
    /// * into `out` (`SCALAR_NAMES.len() + EV_SCALAR_NAMES.len()` values), the 58 scalars (`SCALAR_NAMES`), then the
    ///   board evidence block's 15 scalars (`EV_SCALAR_NAMES`);
    /// * into `chars` (cleared first), every character in play, `me`'s first, each side in board order, with the
    ///   readings `position` made of it (`Game::encode_character`) and its exposure: the opposing characters whose
    ///   challenge would banish it if it were exerted now, and how many of those would survive that challenge, from
    ///   `Game::exposures_if_exerted` on one copy of the game (as `Game::cardnet_exposures` computes it, the same
    ///   numbers). Each character's exposure is read on its own (the copy is put back after each), so the evidence
    ///   block's threat counts, which read the exerted characters', are the entries of the exerted characters here.
    pub(crate) fn cardnet_scalars(&self, g: &Game, me: u8, out: &mut [f32], chars: &mut Vec<CardnetChar>) {
        assert_eq!(out.len(), N_SCALARS + EV_SCALAR_NAMES.len());
        debug_assert_eq!(g.db.cards.len(), self.meta.len(), "cardnet_scalars: the game uses another card database");
        let b = self.boards(g, me);
        let (cm, co) = (b.cm(), b.co());
        self.scalars(g, me, &b, &mut out[..N_SCALARS]);
        let mut slots = [0u8; MAX_SLOTS];
        let n = cm.len() + co.len();
        for (s, c) in slots.iter_mut().zip(cm.iter().chain(co)) {
            *s = c.slot;
        }
        // `Game::cardnet_exposures` is `exposures_if_exerted` made cheaper, with the same results (tests/cardnet_obs.rs).
        let mut res = Vec::with_capacity(n);
        g.cardnet_exposures(&slots[..n], &mut res);
        chars.clear();
        chars.extend(cm.iter().chain(co).zip(&res).map(|(c, &(k, f))| CardnetChar {
            slot: c.slot,
            strength: c.strength as i16,
            willpower: c.willpower as i16,
            lore: c.lore as i16,
            kw: c.kw,
            challenger: c.challenger as i16,
            resist: c.resist as i16,
            singer: c.singer as i16,
            threatened: k,
            free: f,
        }));
        let (res_me, res_opp) = res.split_at(cm.len());
        let mut mine = [(0u8, 0u8); MAX_SLOTS];
        let mut theirs = [(0u8, 0u8); MAX_SLOTS];
        let (mut nm, mut nt) = (0usize, 0usize);
        for (c, &r) in cm.iter().zip(res_me) {
            if !c.ready {
                mine[nm] = r;
                nm += 1;
            }
        }
        for (c, &r) in co.iter().zip(res_opp) {
            if !c.ready {
                theirs[nt] = r;
                nt += 1;
            }
        }
        let scal = self.evidence_scalars(g, me, cm, co, b.board_me(), b.board_opp(), &mine[..nm], &theirs[..nt]);
        for (o, v) in out[N_SCALARS..].iter_mut().zip(scal.iter()) {
            *o = *v as f32;
        }
    }

    /// What `position` reads of the board first (planner/encode.py's boards and `_chars`).
    fn boards(&self, g: &Game, me: u8) -> Boards {
        let opp = 1 - me;
        let mut b = Boards {
            board_me: [0u8; MAX_SLOTS],
            n_bm: 0,
            board_opp: [0u8; MAX_SLOTS],
            n_bo: 0,
            cm: [Char::default(); MAX_SLOTS],
            ncm: 0,
            co: [Char::default(); MAX_SLOTS],
            nco: 0,
        };
        b.n_bm = g.encode_board(me, &mut b.board_me);
        b.n_bo = g.encode_board(opp, &mut b.board_opp);
        b.ncm = self.chars(g, &b.board_me[..b.n_bm], &mut b.cm);
        b.nco = self.chars(g, &b.board_opp[..b.n_bo], &mut b.co);
        b
    }

    /// `position`'s 58 scalars (`SCALAR_NAMES`), into `out` (58 values).
    fn scalars(&self, g: &Game, me: u8, b: &Boards, out: &mut [f32]) {
        let opp = 1 - me;
        let (board_me, board_opp) = (b.board_me(), b.board_opp());
        let (cm, co) = (b.cm(), b.co());
        let (items_me, locs_me, loc_lore_me) = self.others(g, board_me);
        let (items_opp, locs_opp, loc_lore_opp) = self.others(g, board_opp);

        let qm: i64 = cm.iter().map(|r| r.lore as i64).sum();
        let qo: i64 = co.iter().map(|r| r.lore as i64).sum();
        let (lore_m, ink_m, ready_m, hand_m, deck_m, discard_m, inked_m) = g.encode_player(me);
        let (lore_o, ink_o, ready_o, hand_o, deck_o, discard_o, _) = g.encode_player(opp);
        let (lore_m, lore_o) = (lore_m as i64, lore_o as i64);
        let ink = ink_m as i64;
        let hand = g.encode_hand(me);

        // The hand's catalog facts (Python: `hand = [E.cards[str(c)] for c in pm.hand]`).
        let (mut le_ink, mut ink_plus_1, mut beyond, mut inkable, mut max_cost, mut cost_sum) = (0i64, 0i64, 0i64, 0i64, 0i64, 0i64);
        let mut types = [0i64; 4];
        let mut songs = 0i64;
        for &c in hand {
            let m = self.meta(c);
            let cost = m.cost as i64;
            le_ink += (cost <= ink) as i64;
            ink_plus_1 += (cost == ink + 1) as i64;
            beyond += (cost > ink + 1) as i64;
            inkable += m.inkable as i64;
            max_cost = max_cost.max(cost);
            cost_sum += cost;
            types[m.ctype as usize] += 1;
            songs += m.song as i64;
        }
        let mean_cost = if hand.is_empty() { 0.0 } else { cost_sum as f64 / hand.len() as f64 };

        // Whoever acts next can attack with everything that will be ready on their turn.
        let turn_ended = g.active() != me;
        let can_attack = |r: &Char| r.ready && (r.dry || r.has(KW_RUSH));
        let mut buf_a = [Char::default(); MAX_SLOTS];
        let mut buf_b = [Char::default(); MAX_SLOTS];
        let (their_attackers, mine): (&[Char], &[Char]) = if turn_ended {
            (filter_into(co, can_attack, &mut buf_a), cm)
        } else {
            (co, filter_into(cm, can_attack, &mut buf_b))
        };
        let (t_free, t_free_l, t_trade, t_trade_l) = threats(their_attackers, cm);
        let (m_free, m_free_l, m_trade, m_trade_l) = threats(mine, co);

        let race = |lore: i64, q: i64| {
            let d = if 0.5 > q as f64 { 0.5 } else { q as f64 };
            let y = (20 - lore) as f64 / d;
            (if y < 20.0 { y } else { 20.0 }) / 20.0
        };
        let count = |rows: &[Char], f: fn(&Char) -> bool| rows.iter().filter(|r| f(r)).count() as f64;
        let total = |rows: &[Char], f: fn(&Char) -> i32| rows.iter().map(|r| f(r) as i64).sum::<i64>() as f64;
        let scal: [f64; N_SCALARS] = [
            lore_m as f64 / 20.0,
            lore_o as f64 / 20.0,
            (lore_m - lore_o) as f64 / 20.0,
            qm as f64 / 10.0,
            qo as f64 / 10.0,
            race(lore_m, qm),
            race(lore_o, qo),
            ink as f64 / 10.0,
            ink_o as f64 / 10.0,
            ready_m as f64 / 10.0,
            ready_o as f64 / 10.0,
            hand_m as f64 / 10.0,
            hand_o as f64 / 10.0,
            deck_m as f64 / 60.0,
            deck_o as f64 / 60.0,
            discard_m as f64 / 30.0,
            discard_o as f64 / 30.0,
            le_ink as f64 / 10.0,
            ink_plus_1 as f64 / 10.0,
            beyond as f64 / 10.0,
            inkable as f64 / 10.0,
            max_cost as f64 / 10.0,
            mean_cost / 10.0,
            types[T_CHARACTER as usize] as f64 / 10.0,
            types[T_ACTION as usize] as f64 / 10.0,
            types[T_ITEM as usize] as f64 / 10.0,
            types[T_LOCATION as usize] as f64 / 10.0,
            songs as f64 / 10.0,
            inked_m as u8 as f64,
            g.encode_turn() as f64 / 40.0,
            turn_ended as u8 as f64,
            (g.starting_player() == me) as u8 as f64,
            cm.len() as f64 / 10.0,
            count(cm, |r| r.ready) / 10.0,
            count(cm, |r| !r.ready) / 10.0,
            count(cm, |r| !r.dry) / 10.0,
            co.len() as f64 / 10.0,
            count(co, |r| r.ready) / 10.0,
            count(co, |r| !r.ready) / 10.0,
            count(co, |r| !r.dry) / 10.0,
            total(cm, |r| r.strength) / 30.0,
            total(cm, |r| r.left) / 30.0,
            total(co, |r| r.strength) / 30.0,
            total(co, |r| r.left) / 30.0,
            t_free as f64 / 5.0,
            t_free_l as f64 / 10.0,
            t_trade as f64 / 5.0,
            t_trade_l as f64 / 10.0,
            m_free as f64 / 5.0,
            m_free_l as f64 / 10.0,
            m_trade as f64 / 5.0,
            m_trade_l as f64 / 10.0,
            items_me as f64 / 5.0,
            items_opp as f64 / 5.0,
            locs_me as f64 / 5.0,
            locs_opp as f64 / 5.0,
            loc_lore_me as f64 / 5.0,
            loc_lore_opp as f64 / 5.0,
        ];
        for (o, v) in out[..N_SCALARS].iter_mut().zip(scal.iter()) {
            *o = *v as f32;
        }
    }

    /// Whether this encoder writes the board evidence block (`evidence_names`).
    pub fn has_evidence(&self) -> bool {
        self.evidence
    }

    /// Whether this encoder writes the card evidence block (`evidence2_names`). Its known-hand part reads the game's
    /// knowledge record, so a search must give it copies that carry the mover's knowledge
    /// (`Game::redeal_known_tracked`).
    pub fn has_evidence2(&self) -> bool {
        self.evidence2
    }

    /// The card evidence block (`evidence2_names`) into `out`, which is exactly as wide.
    fn evidence2_block(&self, g: &Game, me: u8, cm: &[Char], co: &[Char], out: &mut [f32]) {
        let d = self.card_dim;
        assert_eq!(out.len(), evidence2_dim(d));
        out.fill(0.0);
        let mut k = 0;
        for rows in [cm, co] {
            let (order, n) = slot_order(rows);
            for (i, &r) in order[..n.min(SLOTS)].iter().enumerate() {
                let row = self.meta(rows[r as usize].card).row;
                if row != NO_ROW {
                    out[k + i * d..k + (i + 1) * d].copy_from_slice(self.row_vector(row as usize));
                }
            }
            k += SLOTS * d;
        }
        let mut known = [0u16; MAX_ZONE];
        let (n, maybe) = g.encode_known_hand(me, &mut known);
        self.sum_cards(&known[..n], &mut out[k..k + d]);
        k += d;
        out[k] = (n as f64 / 10.0) as f32;
        out[k + 1] = (maybe as f64 / 10.0) as f32;
    }

    /// The cards' vectors summed: per value, their float32 values summed in f64 (exact, so independent of order) and
    /// rounded once to f32. Zeros for no cards. No allocation.
    fn sum_cards(&self, cards: &[u16], out: &mut [f32]) {
        for (j, o) in out.iter_mut().enumerate() {
            let mut sum = 0f64;
            for &c in cards {
                let r = self.meta(c).row;
                if r != NO_ROW {
                    sum += self.vectors[r as usize * self.card_dim + j] as f64;
                }
            }
            *o = sum as f32;
        }
    }

    /// The board evidence block (`evidence_names`) into `out`, which is exactly as wide.
    #[allow(clippy::too_many_arguments)]
    fn evidence_block(&self, g: &Game, me: u8, cm: &[Char], co: &[Char], board_me: &[u8], board_opp: &[u8], out: &mut [f32]) {
        assert_eq!(out.len(), evidence_dim(self.card_dim));
        out.fill(0.0);
        let nst = EV_STATUS_NAMES.len();
        let mut k = 0;
        for rows in [cm, co] {
            let (order, n) = slot_order(rows);
            for (i, &r) in order[..n.min(SLOTS)].iter().enumerate() {
                let slot = rows[r as usize].slot;
                let st = g.encode_status(slot);
                let o = &mut out[k + i * EV_SLOT_FEATS..k + (i + 1) * EV_SLOT_FEATS];
                for (b, x) in o[..nst].iter_mut().enumerate() {
                    *x = ((st >> b) & 1) as f32;
                }
                o[nst] = (g.encode_under(slot).0 as f64 / 5.0) as f32;
            }
            k += SLOTS * EV_SLOT_FEATS;
        }
        // The threats by the rules: each side's exerted characters, on one copy of the game.
        let mut slots = Vec::with_capacity(cm.len() + co.len());
        slots.extend(cm.iter().filter(|c| !c.ready).map(|c| c.slot));
        let n_me = slots.len();
        slots.extend(co.iter().filter(|c| !c.ready).map(|c| c.slot));
        let mut res = Vec::with_capacity(slots.len());
        g.exposures_if_exerted(&slots, &mut res);
        let (mine, theirs) = res.split_at(n_me);
        let scal = self.evidence_scalars(g, me, cm, co, board_me, board_opp, mine, theirs);
        for (o, v) in out[k..k + scal.len()].iter_mut().zip(scal.iter()) {
            *o = *v as f32;
        }
        k += scal.len();
        let d = self.card_dim;
        self.mean_cards(g.encode_discard(me), &mut out[k..k + d]);
    }

    /// The board evidence block's scalars (`EV_SCALAR_NAMES`); the threats are read from the exposures of each side's
    /// exerted characters (`Game::exposures_if_exerted`): `mine` for `me`'s, `theirs` for the opponent's.
    #[allow(clippy::too_many_arguments)]
    fn evidence_scalars(&self, g: &Game, me: u8, cm: &[Char], co: &[Char], board_me: &[u8], board_opp: &[u8], mine: &[(u8, u8)],
                        theirs: &[(u8, u8)]) -> [f64; 15] {
        let opp = 1 - me;
        let kills = |rs: &[(u8, u8)]| rs.iter().filter(|r| r.0 > 0).count() as f64;
        let free = |rs: &[(u8, u8)]| rs.iter().filter(|r| r.1 > 0).count() as f64;
        let (ir_m, ie_m, ll_m) = self.board_state(g, board_me);
        let (ir_o, ie_o, ll_o) = self.board_state(g, board_opp);
        let at_m = cm.iter().filter(|c| c.at).count() as f64;
        let at_o = co.iter().filter(|c| c.at).count() as f64;
        [
            g.ink_drops(me) as f64 / 3.0,
            g.ink_drops(opp) as f64 / 3.0,
            kills(mine) / 5.0,
            free(mine) / 5.0,
            kills(theirs) / 5.0,
            free(theirs) / 5.0,
            ir_m / 5.0,
            ie_m / 5.0,
            ir_o / 5.0,
            ie_o / 5.0,
            ll_m / 10.0,
            ll_o / 10.0,
            at_m / 5.0,
            at_o / 5.0,
            g.encode_bag_len() as f64 / 5.0,
        ]
    }

    /// Items ready, items exerted, and the locations' willpower left among `board` (the evidence block).
    fn board_state(&self, g: &Game, board: &[u8]) -> (f64, f64, f64) {
        let (mut ready, mut exerted, mut left) = (0f64, 0f64, 0f64);
        for &s in board {
            let (card, is_ready, _dry, damage, _at, _seq) = g.encode_perm(s);
            match self.meta(card).ctype {
                T_ITEM => {
                    if is_ready {
                        ready += 1.0;
                    } else {
                        exerted += 1.0;
                    }
                }
                T_LOCATION => left += (g.encode_character(s).1 as f64 - damage as f64).max(0.0),
                _ => {}
            }
        }
        (ready, exerted, left)
    }

    /// planner/encode.py `_mean`: per value, the cards' float32 values summed in f64 (exact, so independent of
    /// order), divided by the count, rounded once to f32. Zeros for no cards. No allocation.
    fn mean_cards(&self, cards: &[u16], out: &mut [f32]) {
        if cards.is_empty() {
            out.fill(0.0);
            return;
        }
        let n = cards.len() as f64;
        for (j, o) in out.iter_mut().enumerate() {
            let mut sum = 0f64;
            for &c in cards {
                let r = self.meta(c).row;
                if r != NO_ROW {
                    sum += self.vectors[r as usize * self.card_dim + j] as f64;
                }
            }
            *o = (sum / n) as f32;
        }
    }

    fn meta(&self, card: u16) -> CardMeta {
        self.meta[card as usize]
    }

    /// Python `acc += self.cards.get(str(cid), self.zero_card)`: float32 additions, one card at a time.
    fn add_card(&self, acc: &mut [f32], card: u16) {
        let r = self.meta(card).row;
        if r == NO_ROW {
            return;
        }
        let r = r as usize * self.card_dim;
        for (a, v) in acc.iter_mut().zip(&self.vectors[r..r + self.card_dim]) {
            *a += *v;
        }
    }

    /// planner/encode.py `_chars`: the characters among `board` (already in board order).
    fn chars(&self, g: &Game, board: &[u8], out: &mut [Char; MAX_SLOTS]) -> usize {
        let mut n = 0;
        for &s in board {
            let (card, ready, dry, damage, at, seq) = g.encode_perm(s);
            if self.meta(card).ctype != T_CHARACTER {
                continue;
            }
            let (strength, willpower, lore, kw, challenger, resist, singer) = g.encode_character(s);
            let (strength, willpower) = (strength as i32, willpower as i32);
            out[n] = Char {
                strength,
                willpower,
                left: (willpower - damage as i32).max(0),
                lore: lore as i32,
                kw,
                challenger: challenger as i32,
                resist: resist as i32,
                singer: singer as i32,
                ready,
                dry,
                damage: damage as i32,
                at,
                seq,
                slot: s,
                card,
            };
            n += 1;
        }
        n
    }

    /// Items, locations and the locations' ◊ among `board` (Python `others(p, 'Item')`, `locs_*`).
    fn others(&self, g: &Game, board: &[u8]) -> (i64, i64, i64) {
        let (mut items, mut locs, mut lore) = (0i64, 0i64, 0i64);
        for &s in board {
            match self.meta(g.encode_perm(s).0).ctype {
                T_ITEM => items += 1,
                T_LOCATION => {
                    locs += 1;
                    lore += g.encode_lore(s) as i64;
                }
                _ => {}
            }
        }
        (items, locs, lore)
    }
}

fn type_code(t: &str) -> Result<u8, String> {
    match t {
        "Character" => Ok(T_CHARACTER),
        "Action" => Ok(T_ACTION),
        "Item" => Ok(T_ITEM),
        "Location" => Ok(T_LOCATION),
        other => Err(format!("unknown card type {other:?}")),
    }
}

/// The rows of `rows` that pass `keep`, in order, copied into `buf`.
fn filter_into<'a>(rows: &[Char], keep: impl Fn(&Char) -> bool, buf: &'a mut [Char; MAX_SLOTS]) -> &'a [Char] {
    let mut n = 0;
    for r in rows {
        if keep(r) {
            buf[n] = *r;
            n += 1;
        }
    }
    &buf[..n]
}

/// planner/encode.py `_threats`: exerted defenders some attacker can banish, as (free kills,
/// their ◊, trades, their ◊). A kill is free when the attacker survives the challenge.
fn threats(attackers: &[Char], defenders: &[Char]) -> (i64, i64, i64, i64) {
    const NONE: u8 = 0;
    const TRADE: u8 = 1;
    const FREE: u8 = 2;
    let (mut free, mut free_lore, mut trade, mut trade_lore) = (0i64, 0i64, 0i64, 0i64);
    for d in defenders {
        if d.ready {
            continue;
        }
        let mut best = NONE;
        for a in attackers {
            if d.has(KW_EVASIVE) && !(a.has(KW_EVASIVE) || a.has(KW_ALERT)) {
                continue;
            }
            let dmg = (a.strength + a.challenger - d.resist).max(0);
            if dmg < d.left || d.left <= 0 {
                continue;
            }
            let back = (d.strength - a.resist).max(0);
            let survives = back < a.left;
            best = if survives { FREE } else if best == NONE { TRADE } else { best };
            if best == FREE {
                break;
            }
        }
        if best == FREE {
            free += 1;
            free_lore += d.lore as i64;
        } else if best == TRADE {
            trade += 1;
            trade_lore += d.lore as i64;
        }
    }
    (free, free_lore, trade, trade_lore)
}

/// planner/encode.py `_slots`: the first `SLOTS` characters by (more ◊, more ¤ + willpower left,
/// older permanent), 17 numbers each, zeros after them.
/// The slots' order (`slots`'s insertion sort on Python's key), for the evidence block: (order, how many).
fn slot_order(rows: &[Char]) -> ([u8; MAX_SLOTS], usize) {
    let mut order = [0u8; MAX_SLOTS];
    let n = rows.len();
    let key = |r: &Char| (-r.lore, -(r.strength + r.left), r.seq);
    for i in 0..n {
        let mut j = i;
        while j > 0 && key(&rows[order[j - 1] as usize]) > key(&rows[i]) {
            order[j] = order[j - 1];
            j -= 1;
        }
        order[j] = i as u8;
    }
    (order, n)
}

fn slots(rows: &[Char], out: &mut [f32]) {
    let mut order = [0u8; MAX_SLOTS];
    let n = rows.len();
    // Insertion sort on Python's key; `seq` is unique, so the order is total.
    let key = |r: &Char| (-r.lore, -(r.strength + r.left), r.seq);
    for i in 0..n {
        let mut j = i;
        while j > 0 && key(&rows[order[j - 1] as usize]) > key(&rows[i]) {
            order[j] = order[j - 1];
            j -= 1;
        }
        order[j] = i as u8;
    }
    out.fill(0.0);
    for (k, &i) in order[..n.min(SLOTS)].iter().enumerate() {
        let r = &rows[i as usize];
        let o = &mut out[k * SLOT_FEATS..(k + 1) * SLOT_FEATS];
        let vals: [f64; 11] = [
            r.strength as f64 / 10.0,
            r.left as f64 / 10.0,
            r.willpower as f64 / 10.0,
            r.lore as f64 / 5.0,
            r.damage as f64 / 10.0,
            r.ready as u8 as f64,
            r.dry as u8 as f64,
            r.at as u8 as f64,
            r.resist as f64 / 5.0,
            r.challenger as f64 / 5.0,
            r.singer as f64 / 10.0,
        ];
        for (x, v) in o.iter_mut().zip(vals.iter()) {
            *x = *v as f32;
        }
        for (x, bit) in o[11..].iter_mut().zip(SLOT_KW.iter()) {
            *x = r.has(*bit) as u8 as f32;
        }
    }
}

/// FNV-1a, 64 bits, as planner/rust_encoder_export.py writes it.
fn fnv1a64(data: &[u8]) -> String {
    let mut h: u64 = 0xcbf29ce484222325;
    for b in data {
        h ^= *b as u64;
        h = h.wrapping_mul(0x100000001b3);
    }
    format!("{h:016x}")
}
