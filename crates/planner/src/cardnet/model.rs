//! The network (docs/CARDNET.md 3, 4): parameters, forward, backward, Adam, save/load, inference tables.
//!
//! The network reads an observation from the mover's side (`Obs`, `MoveObs`; sizes in `CardNetConfig`):
//! * card reader, for card i of the token table (`CardTokens`): e_h = the sum of E_h[t] over its header tokens (every
//!   occurrence); per ability a, e_a = relu(W_a (the sum of E_a[t] over a's tokens) + b_a); c_i = relu(W_c [e_h; sum_a
//!   e_a; n_abilities_i] + b_c). `NO_CARD` reads as the zero vector. The same reader serves every place a card appears,
//!   and a pending ability also reads its own e_a.
//! * entities: h_e = relu(W_e [dyn; c(card); the sum of c(under); the location part] + b_e), the location part being
//!   [dyn; c(card)] of the entity `at` names (that particular location copy), or zeros; pooled per side into [my sum;
//!   my max; their sum; their max] (a max over no entities is 0);
//! * zones: z_k = ZONE_SCALE * (the sum of c(card) over zone k's cards, a card once per copy);
//! * known hidden cards: h_k = relu(W_known [c(card); mine; deck, hand, inkwell, under and Play-zone bits; position
//!   known; position / 10; h_e(the entity a facedown card is under) or 0] + b_known), summed separately over the
//!   observer's cards and the opponent's;
//! * pending abilities: h_q = relu(W_pend [e_a of its ability, else the header token embedding E_h[kw=<keyword>] of a
//!   keyword's ability (Support), else 0; c(card); mine; h_e(source) or 0; c(subject); h_e(subject entity) or 0] +
//!   b_pend), summed over the bag; the ability the decision resolves has its own slot (zeros if none);
//! * picks: h_p = relu(W_pick [one-hot order (the first `PICK_ORDERS` - 1, then later); one-hot role (the decision
//!   bucket it answered); c(card); h_e(entity) or 0] + b_pick), summed: each pick's order and role stay bound to its
//!   card and copy, so "move damage from A to B" and "from B to A" read differently;
//! * trunk: x = [scalars; entity pools; zones; known pools; bag; resolving; picks] (`XParts`), h1 = relu(W1 x + b1),
//!   h2 = relu(W2 h1 + b2), value v = tanh(w_v . h2 + b_v);
//! * policy, per legal move m: a(m) = [one-hot kind; c(card_0) .. c(card_4); nums; h_e(actor) or 0; h_e(target) or
//!   0], logit = w_p . relu(U_m a(m) + U_h h2 + b_p): az.rs AzNet's late fusion, reading the particular copies the move
//!   acts with and on, without AzNet's output bias (a softmax ignores a shift, so that bias's gradient is rounding
//!   noise; docs/AZ-TRAIN-RUST-2026-11-23.md).
//! An entity's encoding h_e is computed once per observation and read by the pools, the known facedown cards, the
//! pending abilities, the picks and the moves; its gradient is the sum over all of them.
//!
//! Training (`CardNet::loss_and_grads`, `Adam`, `train`; a decision is anything implementing `Decision`: `Example`,
//! or a self-play record as it is read): the losses of planner/az_net.py `loss_and_grads`, as crate::az_train computes
//! them: value loss (v - target)^2 with target (1 - q_weight) z + q_weight q (mixed in float32, z alone for q_weight 0),
//! policy cross-entropy against each decision's visit shares, and the gradient of value_weight * value loss + policy
//! loss, written by hand for every parameter and checked against finite differences (tests/cardnet_model.rs). A batch
//! reads each distinct card once: its embedding, its abilities' e_a, and its products with the layers that read it (the
//! entity layer's card, under and location parts, the known-card layer, the pending layer's card and subject parts,
//! the pick layer's card part, U_m's move card slots) are computed once per batch; their gradients are summed over
//! every use, then flow back through the reader (a pending ability's gradient joins its e_a's) into the token
//! embeddings (only the rows of the tokens on the batch's cards, and of the keywords its pending abilities name, get a
//! gradient). Max pooling sends its gradient to the entity holding the max (the
//! first one on a tie; identical entities give identical parameter gradients either way). `Adam` is az_train's
//! arithmetic (float32 with numpy's casts) with L2 weight decay on the weight matrices (`DECAYED`): not on the biases
//! (as az_train) and not on the token embeddings, which a decay would pull towards zero by about lr a step in every
//! batch that lacks their cards.
//!
//! Inference (`CardNetEval`): every card's embedding, and every product that depends only on a card, are tables (the
//! entity layer's card, under and location-card parts, the known layer's card part, the pending layer's ability,
//! keyword, card and subject parts, the pick layer's card part, layer 1's part for each zone and card, U_m's part for
//! each move card slot and card), so an evaluation adds table rows and computes only what depends on the position. Each layer is one table
//! of rows laid out a block of 64 outputs at a time (`Blocks`), summed with fused multiply-adds in registers (NEON on
//! aarch64, plain Rust elsewhere); U_m's actor and target parts are applied once per entity a move uses. It equals the
//! training forward within float32 rounding, not bit for bit (tests/cardnet_model.rs: within 1e-5).
//!
//! The file (`CardNet::save`, `CardNet::load`): a JSON header (`FORMAT`, the reader, the configuration, `ZONE_SCALE`, the
//! card token table's `graph_sha256` and the vocabulary the network was made with, each array's [offset, length] and
//! shape, the `.bin`'s name and sha256) and the `.bin`: little-endian float32 arrays in the reader's array order
//! (`ARRAYS` or `PARTS_ARRAYS`), weight matrices [out][in] as in az.rs's files (y = W x), embeddings [row][width]. In
//! memory, weight matrices are kept by input ([in][out], as crate::az_train keeps them), so a layer adds one contiguous
//! row per nonzero input. A `lorcana-cardnet/2` file loads as a network with the token reader.
//!
//! Two card readers (`Reader`, the file's "reader"; everything from e_a on is the same for both, pending abilities
//! included):
//! * `tokens` (docs/CARDNET.md 1): e_a = relu(W_a (the sum of E_a[t] over the ability's whole-string tokens) + b_a).
//! * `parts` (docs/CARDNET.md 9.1): the ability's leaves from the parts table (crate::cardnet::parts, attached to the card
//!   token table as `CardTokens::parts`), each composed from parts shared across all cards:
//!   s_k = relu(W_s [E_verb; E_quant; E_pos; E_branch] + b_s) for each of its operations, outermost first;
//!   e_leaf = relu(W_l [s_0; s_1; s_2; s_3; E_role; E_attr; E_value; NUM_SCALE num] + b_l) + E_full[token], empty slots
//!   and a missing number zero; e_a = relu(W_a (the sum of e_leaf over the ability's leaves, repeats counted) + b_a).
//!   E_full, the whole-string residual keyed by the leaf's position-free token, starts at zero; training may decay it
//!   (`Adam::update_with`, decoupled from its gradient) and drop a card's whole residual for a batch (`ResidualDrop`);
//!   `PartsReader::residual` switches it off for an evaluation (the shared meaning alone). The batch computes each
//!   needed segment and distinct leaf once (`LeafEnc`); its gradients flow back through W_l and W_s into the part
//!   embeddings of the batch's cards' leaves.
use std::cell::RefCell;
use std::ops::Range;
use std::path::Path;

use super::parts::{CardParts, MAX_SEG, PART_KINDS};
use super::record::ObsRecord;
use super::tokens::CardTokens;
use super::{CardIx, KnownCard, MoveObs, Obs, ENTITY_DYN, KEYWORDS, KZ_DECK, KZ_HAND, KZ_INK, KZ_PLAY_REST, KZ_UNDER, MOVE_CARDS,
            NO_ABILITY, NO_CARD, NO_ENTITY, NO_KEYWORD, NO_POSITION, N_ZONES, PICK_ORDERS, PICK_ROLES};
use crate::az_train::{Real, Stats};
use crate::net::sha256_hex;
use crate::pycompat::{dumps, J, Pcg64};

/// The network file's format (3: the card reader, `Reader`, in the header; 2: contract v3, the pick layer, the known
/// layer's facedown bits and entity part, a pending keyword's token).
pub const FORMAT: &str = "lorcana-cardnet/3";
/// The previous format, read as a network with the token reader (its arrays are `ARRAYS`).
pub const FORMAT_V2: &str = "lorcana-cardnet/2";
/// A zone's card sum is scaled by this before the trunk reads it.
pub const ZONE_SCALE: f64 = 0.1;
/// The token and part embeddings' initial standard deviation (`CardNet::init`).
pub const EMBED_STD: f64 = 0.1;
/// A leaf's number is scaled by this before W_l reads it (the catalog's numbers run from -5 to 10).
pub const NUM_SCALE: f64 = 0.1;
/// The parts reader's default widths: each part embedding, and a segment's encoding.
pub const D_PART: usize = 16;
pub const D_SEG: usize = 16;
/// A known card's numbers besides its card and its entity: mine, the deck, hand, inkwell, under and Play-zone bits,
/// position known, position / 10.
pub const KNOWN_NUMS: usize = 8;

/// The number of parameter arrays of a network with the token reader.
pub const N_ARRAYS: usize = 29;
const BASE_ARRAYS: usize = 24;
/// The parameter arrays of a network with the token reader, in the parameter vector's and the file's order: the token
/// embeddings E_h and E_a, the ability layer W_a b_a, the card layer W_c b_c, the entity layer W_e b_e, the known-card
/// layer, the pending-ability layer, the pick layer, the trunk W1 b1 W2 b2, the value w_v b_v, the policy U_m U_h b_p
/// w_p.
pub const ARRAYS: [&str; N_ARRAYS] = ["eh", "ea", "wa", "ba", "wc", "bc", "we", "be", "wknown", "bknown", "wpend", "bpend",
                                       "wpick", "bpick", "w1", "b1", "w2", "b2", "wv", "bv", "um", "uh", "bp", "wp", "efx", "bfx", "wfxe", "wfxg", "wfxc"];
/// Which of `ARRAYS` get weight decay: the weight matrices and output weights (as crate::az_train `DECAYED`), not the
/// biases and not the token embeddings.
pub const DECAYED: [bool; N_ARRAYS] = [false, false, true, false, true, false, true, false, true, false, true, false, true, false,
                                        true, false, true, false, true, false, true, true, false, true, false, false, true, true, true];
/// Every array either reader has: `ARRAYS`, then the parts reader's own: the part embeddings E_verb E_quant E_pos
/// E_branch, the segment layer W_s b_s, E_role E_attr E_value, the leaf layer W_l b_l, the residual E_full. A network
/// holds the other reader's arrays with no values (the parts reader has no E_a).
pub const N_ALL: usize = 41;
pub const ALL_ARRAYS: [&str; N_ALL] = ["eh", "ea", "wa", "ba", "wc", "bc", "we", "be", "wknown", "bknown", "wpend", "bpend", "wpick",
                                        "bpick", "w1", "b1", "w2", "b2", "wv", "bv", "um", "uh", "bp", "wp", "everb", "equant", "epos",
                                        "ebranch", "ws", "bs", "erole", "eattr", "evalue", "wl", "bl", "efull", "efx", "bfx", "wfxe", "wfxg", "wfxc"];
/// The parameter arrays of a network with the parts reader, in the file's order (`ALL_ARRAYS` without E_a).
pub const PARTS_ARRAYS: [&str; N_ALL - 1] = ["eh", "wa", "ba", "wc", "bc", "we", "be", "wknown", "bknown", "wpend", "bpend", "wpick",
                                              "bpick", "w1", "b1", "w2", "b2", "wv", "bv", "um", "uh", "bp", "wp", "everb", "equant",
                                              "epos", "ebranch", "ws", "bs", "erole", "eattr", "evalue", "wl", "bl", "efull", "efx", "bfx", "wfxe", "wfxg", "wfxc"];
/// `DECAYED` over `ALL_ARRAYS`: W_s and W_l too; not the part embeddings (as the token embeddings), and not E_full,
/// whose decay is the residual's own (`Adam::update_with`).
const DECAYED_ALL: [bool; N_ALL] = [false, false, true, false, true, false, true, false, true, false, true, false, true, false, true,
                                     false, true, false, true, false, true, true, false, true, false, false, false, false, true, false,
                                     false, false, false, true, false, false, false, false, true, true, true];
const EH: usize = 0;
const EA: usize = 1;
const WA: usize = 2;
const BA: usize = 3;
const WC: usize = 4;
const BC: usize = 5;
const WE: usize = 6;
const BE: usize = 7;
const WK: usize = 8;
const BK: usize = 9;
const WQ: usize = 10;
const BQ: usize = 11;
const WPK: usize = 12;
const BPK: usize = 13;
const W1: usize = 14;
const B1: usize = 15;
const W2: usize = 16;
const B2: usize = 17;
const WV: usize = 18;
const BV: usize = 19;
const UM: usize = 20;
const UH: usize = 21;
const BP: usize = 22;
const WP: usize = 23;
const EVERB: usize = 24;
const EQUANT: usize = 25;
const EPOS: usize = 26;
const EBRANCH: usize = 27;
const WS: usize = 28;
const BS: usize = 29;
const EROLE: usize = 30;
const EATTR: usize = 31;
const EVALUE: usize = 32;
const WL: usize = 33;
const BL: usize = 34;
const EFULL: usize = 35;
const EFX: usize = 36;
const BFX: usize = 37;
const WFXE: usize = 38;
const WFXG: usize = 39;
const WFXC: usize = 40;
/// The part embeddings, `parts::PART_KINDS` order.
const PART_ARRAYS: [usize; 7] = [EVERB, EQUANT, EPOS, EBRANCH, EROLE, EATTR, EVALUE];
/// The weight matrices: by input in memory, by output in the file.
const MATRIX: [bool; N_ALL] = [false, false, true, false, true, false, true, false, true, false, true, false, true, false, true, false,
                               true, false, false, false, true, true, false, false, false, false, false, false, true, false, false,
                               false, false, true, false, false, false, false, true, true, true];
/// The hidden layers drawn He-scaled by `CardNet::init`, in drawing order (after the embeddings).
const HE_INIT: [usize; 10] = [WA, WC, WE, WK, WQ, WPK, W1, W2, UM, UH];

/// Embedding tables, [row][width] in memory and in the file.
fn is_embedding(k: usize) -> bool {
    k == EH || k == EA || k == EFULL || k == EFX || PART_ARRAYS.contains(&k)
}

// ------------------------------------------------------------------ the card reader
/// A network's card reader (docs/CARDNET.md 1 and 9.1; module notes).
#[derive(Clone, Debug, PartialEq)]
pub enum Reader {
    /// Each ability as the bag of its whole-string tokens (section 1).
    Tokens,
    /// Each ability as its leaves of shared parts, with the whole-string residual (9.1).
    Parts(PartsReader),
}

/// The parts reader's settings.
#[derive(Clone, Debug, PartialEq)]
pub struct PartsReader {
    /// Each part embedding's width (verb, quantifier, position, branch, role, attribute, value).
    pub d_part: usize,
    /// A segment encoding's width.
    pub d_seg: usize,
    /// The part vocabularies it was made with (`parts::PART_KINDS` order): a parts table must have exactly these.
    pub vocab: [Vec<String>; 7],
    /// The parts table it was made with (its file's sha256), for the record.
    pub parts_sha256: String,
    /// Whether e_leaf adds the residual E_full[token]: true unless switched off for an evaluation of the shared parts
    /// alone (docs/CARDNET.md 9.1's diagnostic; crate::cardnet_pilot reads CARDNET_RESIDUAL). Not stored in the file.
    pub residual: bool,
}

impl PartsReader {
    /// Settings for the parts table `parts` (its vocabularies), widths `d_part` and `d_seg`.
    pub fn new(parts: &CardParts, d_part: usize, d_seg: usize) -> PartsReader {
        PartsReader { d_part, d_seg, vocab: parts.vocab.clone(), parts_sha256: parts.sha256.clone(), residual: true }
    }

    /// W_s's input: [E_verb; E_quant; E_pos; E_branch].
    pub fn seg_in(&self) -> usize {
        4 * self.d_part
    }

    /// W_l's input: [s_0; s_1; s_2; s_3; E_role; E_attr; E_value; num].
    pub fn leaf_in(&self) -> usize {
        MAX_SEG * self.d_seg + 3 * self.d_part + 1
    }
}

impl Reader {
    /// "tokens" or "parts".
    pub fn kind(&self) -> &'static str {
        match self {
            Reader::Tokens => "tokens",
            Reader::Parts(_) => "parts",
        }
    }

    /// The parameter arrays of a network with this reader, in the file's order.
    pub fn arrays(&self) -> &'static [&'static str] {
        match self {
            Reader::Tokens => &ARRAYS,
            Reader::Parts(_) => &PARTS_ARRAYS,
        }
    }

    fn to_json(&self) -> J {
        match self {
            Reader::Tokens => J::Obj(vec![("kind".into(), J::str("tokens"))]),
            Reader::Parts(p) => J::Obj(vec![
                ("kind".into(), J::str("parts")),
                ("d_part".into(), J::Int(p.d_part as i64)),
                ("d_seg".into(), J::Int(p.d_seg as i64)),
                ("max_segments".into(), J::Int(MAX_SEG as i64)),
                ("num_scale".into(), J::Float(NUM_SCALE)),
                ("parts_sha256".into(), J::str(p.parts_sha256.clone())),
                ("vocab".into(), J::Obj(PART_KINDS.iter().zip(&p.vocab).map(|(k, v)| (k.to_string(), J::Arr(v.iter().map(|s| J::str(s.clone())).collect()))).collect())),
            ]),
        }
    }

    fn from_json(v: &serde_json::Value) -> Result<Reader, String> {
        match v.get("kind").and_then(|k| k.as_str()) {
            Some("tokens") => Ok(Reader::Tokens),
            Some("parts") => {
                let n = |k: &str| v.get(k).and_then(|x| x.as_u64()).map(|x| x as usize).ok_or_else(|| format!("reader: no {k}"));
                let (d_part, d_seg) = (n("d_part")?, n("d_seg")?);
                if n("max_segments")? != MAX_SEG {
                    return Err(format!("reader: {} segments a leaf; this build reads {MAX_SEG}", n("max_segments")?));
                }
                if v.get("num_scale").and_then(|x| x.as_f64()) != Some(NUM_SCALE) {
                    return Err(format!("reader: num_scale {:?}; this build computes {NUM_SCALE}", v.get("num_scale")));
                }
                let mut vocab: [Vec<String>; 7] = Default::default();
                for (k, name) in PART_KINDS.iter().enumerate() {
                    vocab[k] = v["vocab"]
                        .get(*name)
                        .and_then(|a| a.as_array())
                        .ok_or_else(|| format!("reader: no {name} vocabulary"))?
                        .iter()
                        .map(|s| s.as_str().map(String::from).ok_or_else(|| format!("reader: a {name} entry is not a string")))
                        .collect::<Result<Vec<String>, String>>()?;
                }
                let parts_sha256 = v.get("parts_sha256").and_then(|s| s.as_str()).unwrap_or("").to_string();
                Ok(Reader::Parts(PartsReader { d_part, d_seg, vocab, parts_sha256, residual: true }))
            }
            k => Err(format!("reader: kind {k:?}, not \"tokens\" or \"parts\"")),
        }
    }
}

/// No entity (`Work::arg`).
const NONE: u32 = u32::MAX;

// ------------------------------------------------------------------ configuration and layout
/// The network's sizes (stored in its file).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct CardNetConfig {
    /// Token embedding width (and an ability's e_a).
    pub d_tok: usize,
    /// Card embedding width.
    pub d_card: usize,
    /// Entity encoding width.
    pub d_ent: usize,
    /// Known-card encoding width.
    pub d_known: usize,
    /// Pending-ability encoding width.
    pub d_pend: usize,
    /// Pick encoding width.
    pub d_pick: usize,
    pub h1: usize,
    pub h2: usize,
    /// The policy's hidden width.
    pub p: usize,
    /// `Obs::scalars`' length.
    pub n_scalars: usize,
    /// `Entity::dyn_`'s length (`ENTITY_DYN`).
    pub n_dyn: usize,
    /// `Obs::zones`' count (`N_ZONES`).
    pub n_zones: usize,
    /// Move kinds (az::KINDS): `MoveObs::kind` < n_kinds.
    pub n_kinds: usize,
    /// `MoveObs::nums`' length (`cardnet::move_nums`).
    pub move_nums: usize,
    /// The card token table's vocabulary size.
    pub vocab: usize,
    /// The seed `CardNet::init` drew the weights with.
    pub seed: u64,
    /// Zero is explicit legacy control; otherwise the frozen public effect vocabulary size.
    pub effect_vocab: usize,
}

const CONFIG_KEYS: [&str; 17] = ["d_tok", "d_card", "d_ent", "d_known", "d_pend", "d_pick", "h1", "h2", "p", "n_scalars", "n_dyn",
                                 "n_zones", "n_kinds", "move_nums", "vocab", "seed", "effect_vocab"];

/// Where the parts of the entity layer's input start: [dyn; c(card); sum of c(under); the location's dyn; the
/// location's c(card)].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct EntParts {
    pub dyn_: usize,
    pub card: usize,
    pub under: usize,
    pub loc_dyn: usize,
    pub loc_card: usize,
    pub len: usize,
}

/// Where the parts of the known-card layer's input start: [c(card); `KNOWN_NUMS` numbers; h_e(the entity a facedown
/// card is under)].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct KnownParts {
    pub card: usize,
    pub nums: usize,
    pub entity: usize,
    pub len: usize,
}

/// Where the parts of the pick layer's input start: [one-hot order (`PICK_ORDERS`); one-hot role (`PICK_ROLES`);
/// c(card); h_e(entity)].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PickParts {
    pub order: usize,
    pub role: usize,
    pub card: usize,
    pub entity: usize,
    pub len: usize,
}

/// Where the parts of the pending layer's input start: [e_a; c(card); mine; h_e(source); c(subject); h_e(subject)].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PendParts {
    pub ability: usize,
    pub card: usize,
    pub mine: usize,
    pub source: usize,
    pub subject: usize,
    pub subject_entity: usize,
    pub len: usize,
}

/// Where the parts of the trunk's input x start: [scalars; my sum, my max, their sum, their max; zones; my known,
/// their known; bag; resolving; picks].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct XParts {
    pub pools: usize,
    pub zones: usize,
    pub known: usize,
    pub bag: usize,
    pub resolving: usize,
    pub picked: usize,
    pub len: usize,
}

/// Where the parts of a move's features start: [one-hot kind; card slots; nums; h_e(actor); h_e(target)].
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MoveParts {
    pub cards: usize,
    pub nums: usize,
    pub actor: usize,
    pub target: usize,
    /// V6 role-specific entity embedding blocks (none in legacy contracts).
    pub roles: usize,
    pub len: usize,
}

impl CardNetConfig {
    /// The design's sizes (docs/CARDNET.md 3: d_tok 32, d_card 48, d_ent 64, d_known 32, d_pend 48, d_pick 32, 256, 128,
    /// p 64) for `n_scalars` scalars, a vocabulary of `vocab` tokens, and moves with or without the effect preview.
    pub fn new(n_scalars: usize, vocab: usize, preview: bool, seed: u64) -> CardNetConfig {
        CardNetConfig { d_tok: 32, d_card: 48, d_ent: 64, d_known: 32, d_pend: 48, d_pick: 32, h1: 256, h2: 128, p: 64, n_scalars,
                        n_dyn: ENTITY_DYN, n_zones: N_ZONES, n_kinds: crate::az::KINDS, move_nums: super::move_nums(preview), vocab,
                        seed, effect_vocab:0 }
    }

    /// The card layer's input: [e_h; sum_a e_a; n_abilities].
    /// The serialized move contract. Zero means a synthetic/custom numeric layout.
    pub fn moves_version(&self) -> u8 {
        if self.move_nums == super::move_nums_v6() { super::MOVES_V6 }
        else if self.move_nums == super::move_nums(false) { crate::az::MOVES_V4 }
        else if self.move_nums == super::move_nums(true) { crate::az::MOVES_V5 } else { 0 }
    }
    /// Only these entries are numeric inputs. V6's remaining entries are entity references.
    pub fn numeric_move_nums(&self) -> usize {
        if self.moves_version() == super::MOVES_V6 { super::v6_numeric_nums() } else { self.move_nums }
    }
    pub fn move_roles(&self) -> usize { if self.moves_version() == super::MOVES_V6 { super::V6_ROLES } else { 0 } }

    pub fn card_in(&self) -> usize {
        2 * self.d_tok + 1
    }

    pub fn ent_parts(&self) -> EntParts {
        let (nd, dc) = (self.n_dyn, self.d_card);
        EntParts { dyn_: 0, card: nd, under: nd + dc, loc_dyn: nd + 2 * dc, loc_card: 2 * nd + 2 * dc, len: 2 * nd + 3 * dc }
    }

    pub fn known_parts(&self) -> KnownParts {
        let entity = self.d_card + KNOWN_NUMS;
        KnownParts { card: 0, nums: self.d_card, entity, len: entity + self.d_ent }
    }

    pub fn pick_parts(&self) -> PickParts {
        let card = PICK_ORDERS + PICK_ROLES;
        PickParts { order: 0, role: PICK_ORDERS, card, entity: card + self.d_card, len: card + self.d_card + self.d_ent }
    }

    pub fn pend_parts(&self) -> PendParts {
        let (dt, dc, de) = (self.d_tok, self.d_card, self.d_ent);
        PendParts { ability: 0, card: dt, mine: dt + dc, source: dt + dc + 1, subject: dt + dc + 1 + de, subject_entity: dt + 2 * dc + 1 + de,
                    len: dt + 2 * dc + 1 + 2 * de }
    }

    pub fn x_parts(&self) -> XParts {
        let pools = self.n_scalars;
        let zones = pools + 4 * self.d_ent;
        let known = zones + self.n_zones * self.d_card;
        let bag = known + 2 * self.d_known;
        let resolving = bag + self.d_pend;
        let picked = resolving + self.d_pend;
        XParts { pools, zones, known, bag, resolving, picked, len: picked + self.d_pick }
    }

    pub fn move_parts(&self) -> MoveParts {
        let cards = self.n_kinds;
        let nums = cards + MOVE_CARDS * self.d_card;
        let actor = nums + self.numeric_move_nums();
        let target = actor + self.d_ent;
        let roles = target + self.d_ent;
        MoveParts { cards, nums, actor, target, roles, len: roles + self.move_roles() * self.d_ent }
    }

    /// The sizes the shared types fix (`ENTITY_DYN`, `N_ZONES`, kinds as u8) and nonzero widths.
    pub fn validate(&self) -> Result<(), String> {
        if self.effect_vocab>0 && self.effect_vocab!=super::effects::vocabulary().len() { return Err("public effect vocabulary size mismatch".into()); }
        if self.n_dyn != ENTITY_DYN {
            return Err(format!("n_dyn {} but an entity carries {ENTITY_DYN} numbers", self.n_dyn));
        }
        if self.n_zones != N_ZONES {
            return Err(format!("n_zones {} but an observation has {N_ZONES} zones", self.n_zones));
        }
        if !(1..=256).contains(&self.n_kinds) {
            return Err(format!("n_kinds {}: 1 to 256 (a move's kind is a u8)", self.n_kinds));
        }
        for (name, v) in [("d_tok", self.d_tok), ("d_card", self.d_card), ("d_ent", self.d_ent), ("d_known", self.d_known),
                          ("d_pend", self.d_pend), ("d_pick", self.d_pick), ("h1", self.h1), ("h2", self.h2), ("p", self.p),
                          ("vocab", self.vocab)] {
            if v == 0 {
                return Err(format!("{name} is 0"));
            }
        }
        Ok(())
    }

    fn values(&self) -> [u64; 17] {
        let u = |v: usize| v as u64;
        [u(self.d_tok), u(self.d_card), u(self.d_ent), u(self.d_known), u(self.d_pend), u(self.d_pick), u(self.h1), u(self.h2), u(self.p),
         u(self.n_scalars), u(self.n_dyn), u(self.n_zones), u(self.n_kinds), u(self.move_nums), u(self.vocab), self.seed, u(self.effect_vocab)]
    }

    fn to_json(&self) -> J {
        J::Obj(CONFIG_KEYS.iter().zip(self.values()).map(|(k, v)| (k.to_string(), J::Int(v as i64))).collect())
    }

    fn from_json(v: &serde_json::Value) -> Result<CardNetConfig, String> {
        let mut x = [0u64; 17];
        for (slot, key) in x.iter_mut().zip(CONFIG_KEYS) {
            if key=="effect_vocab" && v.get(key).is_none() { continue; }
            let e = v.get(key).ok_or_else(|| format!("config: no {key}"))?;
            *slot = e.as_u64().or_else(|| e.as_i64().map(|i| i as u64)).ok_or_else(|| format!("config: {key} is {e}"))?;
        }
        let u = |i: usize| x[i] as usize;
        Ok(CardNetConfig { d_tok: u(0), d_card: u(1), d_ent: u(2), d_known: u(3), d_pend: u(4), d_pick: u(5), h1: u(6), h2: u(7), p: u(8),
                           n_scalars: u(9), n_dyn: u(10), n_zones: u(11), n_kinds: u(12), move_nums: u(13), vocab: u(14), seed: x[15], effect_vocab:u(16) })
    }
}

/// Where each array lives in the parameter vector (and, with the same layout, in a gradient vector).
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Layout {
    /// Each array's (rows, cols) as the parameter vector stores it, `ALL_ARRAYS` order: weight matrices by input
    /// ([in][out]), embeddings [row][width], vectors as (1, n) or (n, 1); the other reader's arrays have no rows.
    pub dims: [(usize, usize); N_ALL],
    /// Each array's offset, and the total at the end.
    pub off: [usize; N_ALL + 1],
}

impl Layout {
    pub fn new(c: &CardNetConfig, reader: &Reader) -> Layout {
        let (dt, dc, de, dk, dq, dp) = (c.d_tok, c.d_card, c.d_ent, c.d_known, c.d_pend, c.d_pick);
        let (e, k, q, pk, x, m) = (c.ent_parts(), c.known_parts(), c.pend_parts(), c.pick_parts(), c.x_parts(), c.move_parts());
        let ea_rows = if matches!(reader, Reader::Tokens) { c.vocab } else { 0 };
        let mut dims = [(0usize, 0usize); N_ALL];
        dims[..BASE_ARRAYS].copy_from_slice(&[(c.vocab, dt), (ea_rows, dt), (dt, dt), (1, dt), (c.card_in(), dc), (1, dc), (e.len, de), (1, de),
                                           (k.len, dk), (1, dk), (q.len, dq), (1, dq), (pk.len, dp), (1, dp), (x.len, c.h1), (1, c.h1),
                                           (c.h1, c.h2), (1, c.h2), (c.h2, 1), (1, 1), (m.len, c.p), (c.h2, c.p), (1, c.p), (c.p, 1)]);
        if let Reader::Parts(p) = reader {
            let (dpt, ds) = (p.d_part, p.d_seg);
            for (kind, &a) in PART_ARRAYS.iter().enumerate() {
                dims[a] = (p.vocab[kind].len(), dpt);
            }
            dims[WS] = (p.seg_in(), ds);
            dims[BS] = (1, ds);
            dims[WL] = (p.leaf_in(), dt);
            dims[BL] = (1, dt);
            dims[EFULL] = (c.vocab, dt);
        }
        if c.effect_vocab>0 {
            use super::effects::{WIDTH,ROLES};
            dims[EFX]=(c.effect_vocab,WIDTH); dims[BFX]=(1,WIDTH);
            dims[WFXE]=(ROLES.len()*WIDTH,de); dims[WFXG]=(WIDTH,c.h1);
            dims[WFXC]=(ROLES.len()*dc,WIDTH);
        }
        let mut off = [0usize; N_ALL + 1];
        for k in 0..N_ALL {
            off[k + 1] = off[k] + dims[k].0 * dims[k].1;
        }
        Layout { dims, off }
    }

    /// Array `k`'s values (`ALL_ARRAYS[k]`).
    pub fn range(&self, k: usize) -> Range<usize> {
        self.off[k]..self.off[k + 1]
    }

    /// The index of array `name` in `ALL_ARRAYS`.
    pub fn index(name: &str) -> Option<usize> {
        ALL_ARRAYS.iter().position(|&a| a == name)
    }

    /// The number of parameters.
    pub fn len(&self) -> usize {
        self.off[N_ALL]
    }

    pub fn is_empty(&self) -> bool {
        self.len() == 0
    }

    /// Array `k`'s shape in the file: [out, in] for a weight matrix, [rows, width] for an embedding, [n] otherwise.
    pub fn file_shape(&self, k: usize) -> Vec<usize> {
        let (r, c) = self.dims[k];
        if MATRIX[k] {
            vec![c, r]
        } else if is_embedding(k) {
            vec![r, c]
        } else {
            vec![r * c]
        }
    }
}

// ------------------------------------------------------------------ numbers
#[inline]
fn add<T: Real>(dst: &mut [T], x: &[T]) {
    for (d, &v) in dst.iter_mut().zip(x) {
        *d += v;
    }
}

/// dst += a * x, term by term.
#[inline]
fn axpy<T: Real>(dst: &mut [T], a: T, x: &[T]) {
    for (d, &v) in dst.iter_mut().zip(x) {
        *d += a * v;
    }
}

#[inline]
fn relu_in_place<T: Real>(x: &mut [T]) {
    for a in x.iter_mut() {
        *a = a.relu();
    }
}

/// out += the sum over nonzero x[k] of x[k] * rows[k] (`rows` by input, `n` wide).
#[inline]
fn add_rows<T: Real>(out: &mut [T], x: &[T], rows: &[T], n: usize) {
    for (k, &v) in x.iter().enumerate() {
        if v != T::ZERO {
            axpy(out, v, &rows[k * n..(k + 1) * n]);
        }
    }
}

/// `add_rows` of float32 inputs.
#[inline]
fn add_rows_f32<T: Real>(out: &mut [T], x: &[f32], rows: &[T], n: usize) {
    for (k, &v) in x.iter().enumerate() {
        if v != 0.0 {
            axpy(out, T::of_f32(v), &rows[k * n..(k + 1) * n]);
        }
    }
}

/// The weight gradient of `add_rows`: rows[k] += x[k] * d over nonzero x[k].
#[inline]
fn grad_rows<T: Real>(g: &mut [T], x: &[T], d: &[T], n: usize) {
    for (k, &v) in x.iter().enumerate() {
        if v != T::ZERO {
            axpy(&mut g[k * n..(k + 1) * n], v, d);
        }
    }
}

/// `grad_rows` of float32 inputs.
#[inline]
fn grad_rows_f32<T: Real>(g: &mut [T], x: &[f32], d: &[T], n: usize) {
    for (k, &v) in x.iter().enumerate() {
        if v != 0.0 {
            axpy(&mut g[k * n..(k + 1) * n], T::of_f32(v), d);
        }
    }
}

/// The input gradient of `add_rows`: dx[k] += sum_o d[o] * W[k][o] for k < dx.len(), read from W's transpose `wt`
/// ([out][stride]) from column `col`.
#[inline]
fn back_rows<T: Real>(dx: &mut [T], d: &[T], wt: &[T], stride: usize, col: usize) {
    let len = dx.len();
    for (o, &v) in d.iter().enumerate() {
        if v != T::ZERO {
            axpy(dx, v, &wt[o * stride + col..o * stride + col + len]);
        }
    }
}

/// [rows][cols] row-major -> [cols][rows].
fn transpose<T: Copy>(a: &[T], rows: usize, cols: usize) -> Vec<T> {
    assert_eq!(a.len(), rows * cols);
    let mut out = Vec::with_capacity(a.len());
    for c in 0..cols {
        for r in 0..rows {
            out.push(a[r * cols + c]);
        }
    }
    out
}

/// out = sum_j c[j] * rows[j] (`rows` by input, `n` values each), from zero; zero c[j] skipped. The product of an
/// embedding with a layer's columns for it, computed the same way for a training batch and for the inference tables.
fn card_product<T: Real>(c: &[T], rows: &[T], n: usize, out: &mut [T]) {
    out.fill(T::ZERO);
    add_rows(out, c, rows, n);
}

/// A known card's numbers besides its card and entity (`KNOWN_NUMS`).
fn known_nums(k: &KnownCard) -> [f32; KNOWN_NUMS] {
    let bit = |b: u8| f32::from(u8::from(k.zones & b != 0));
    let known = k.position != NO_POSITION;
    [f32::from(u8::from(k.mine)), bit(KZ_DECK), bit(KZ_HAND), bit(KZ_INK), bit(KZ_UNDER), bit(KZ_PLAY_REST), f32::from(u8::from(known)),
     if known { f32::from(k.position) / 10.0 } else { 0.0 }]
}

/// The order slot a pick reads (`PICK_ORDERS`: the first ones, then "later").
#[inline]
fn order_slot(order: u8) -> usize {
    usize::from(order).min(PICK_ORDERS - 1)
}

/// The entity indexes an observation and its moves carry, and the moves' kinds and numbers, checked against the
/// observation and the network's sizes.
fn check_obs(cfg: &CardNetConfig, obs: &Obs, moves: &[MoveObs]) {
    assert_eq!(obs.scalars.len(), cfg.n_scalars, "an observation of {} scalars for a network that reads {}", obs.scalars.len(),
               cfg.n_scalars);
    let ne = obs.entities.len();
    if cfg.effect_vocab>0 {
        assert_eq!(cfg.effect_vocab,super::effects::vocabulary().len(),"public effect vocabulary mismatch");
        let effects=obs.effects.as_deref().expect("effects-enabled model refuses legacy records missing public effects; replay-reencode required");
        super::effects::validate(effects,&obs.entities,usize::from(NO_CARD)).expect("valid public effects");
    }
    let ok = |e: u16| e == NO_ENTITY || usize::from(e) < ne;
    for (i, ent) in obs.entities.iter().enumerate() {
        assert!(ok(ent.at), "entity {i} is at entity {}, beyond the {ne} entities", ent.at);
    }
    for pd in obs.pending.iter().chain(obs.resolving.iter()) {
        assert!(ok(pd.source) && ok(pd.subject_entity), "a pending ability names an entity beyond the {ne} entities: {pd:?}");
        assert!(pd.keyword == NO_KEYWORD || usize::from(pd.keyword) < KEYWORDS.len(), "a pending ability names keyword {}", pd.keyword);
    }
    for k in &obs.known {
        assert!(ok(k.entity), "a known card names entity {}, beyond the {ne} entities", k.entity);
    }
    for pk in &obs.picked {
        assert!(ok(pk.entity), "a pick names entity {}, beyond the {ne} entities", pk.entity);
        assert!(usize::from(pk.role) < PICK_ROLES, "a pick's role {} for {PICK_ROLES} roles", pk.role);
    }
    for m in moves {
        assert!(usize::from(m.kind) < cfg.n_kinds, "move kind {} for a network of {} kinds", m.kind, cfg.n_kinds);
        assert_eq!(m.nums.len(), cfg.move_nums, "a move of {} numbers for a network that reads {}", m.nums.len(), cfg.move_nums);
        assert!(ok(m.actor) && ok(m.target), "a move names an entity beyond the {ne} entities: {m:?}");
        if cfg.moves_version() == super::MOVES_V6 { super::check_v6_roles(m, ne).expect("valid V6 participant references"); }
    }
}

// ------------------------------------------------------------------ the network
/// The network's parameters: one vector (`params`, arrays at `layout`), its card reader, and the card token vocabulary it
/// reads.
#[derive(Clone, Debug, PartialEq)]
pub struct CardNet<T = f32> {
    pub cfg: CardNetConfig,
    /// How it reads a card's abilities (module notes).
    pub reader: Reader,
    /// The card token table it was made with (`CardTokens::graph_sha256`), for the record.
    pub graph_sha256: String,
    /// The tokens it reads, by index: a card token table must have exactly these (`check_tokens`).
    pub vocabulary: Vec<String>,
    pub layout: Layout,
    pub params: Vec<T>,
}

/// One training decision: the observation, its legal moves, the search's visits and the values.
#[derive(Clone, Debug, PartialEq)]
pub struct Example {
    pub obs: Obs,
    pub moves: Vec<MoveObs>,
    /// The search's visits per move (counts or shares): the policy target is each one's share of their sum.
    pub visits: Vec<f32>,
    /// The game's result from the mover's side (+1 win, -1 loss).
    pub z: f32,
    /// The search's value of the position (mover's side), mixed into the value target by `q_weight`.
    pub q: f32,
}

/// A training decision as the loss reads it: an `Example`, or a self-play record (`record::ObsRecord`) as it is.
pub trait Decision: Sync {
    fn obs(&self) -> &Obs;
    fn moves(&self) -> &[MoveObs];
    /// The number of visit counts (one per move).
    fn n_visits(&self) -> usize;
    /// The search's visits of move `m` (counts or shares: the policy target is their share).
    fn visits(&self, m: usize) -> f32;
    /// The game's result, mover's side.
    fn z(&self) -> f32;
    /// The search's value of the position, mover's side.
    fn q(&self) -> f32;
}

impl Decision for Example {
    fn obs(&self) -> &Obs {
        &self.obs
    }

    fn moves(&self) -> &[MoveObs] {
        &self.moves
    }

    fn n_visits(&self) -> usize {
        self.visits.len()
    }

    fn visits(&self, m: usize) -> f32 {
        self.visits[m]
    }

    fn z(&self) -> f32 {
        self.z
    }

    fn q(&self) -> f32 {
        self.q
    }
}

impl Decision for ObsRecord {
    fn obs(&self) -> &Obs {
        &self.obs
    }

    fn moves(&self) -> &[MoveObs] {
        &self.moves
    }

    fn n_visits(&self) -> usize {
        self.visits.len()
    }

    fn visits(&self, m: usize) -> f32 {
        f32::from(self.visits[m])
    }

    fn z(&self) -> f32 {
        self.z
    }

    fn q(&self) -> f32 {
        self.root_value
    }
}

impl CardNet<f32> {
    /// A fresh network with the token reader for the card token table `tokens` (its vocabulary must be `cfg.vocab`
    /// tokens long), drawn from `cfg.seed` (crate::pycompat `Pcg64`, Box-Muller normals): token embeddings N(0,
    /// EMBED_STD^2), then the hidden layers He-scaled (normal * sqrt(2 / fan-in), in the order W_a, W_c, W_e, W_known,
    /// W_pend, W1, W2, U_m, U_h, each by input), and zero biases and output weights (w_v, b_v, w_p), as az_train's
    /// `init_net`: priors exactly uniform, values exactly 0.
    pub fn init(cfg: CardNetConfig, tokens: &CardTokens) -> Result<CardNet<f32>, String> {
        Self::init_reader(cfg, Reader::Tokens, tokens)
    }

    /// A fresh network with the parts reader at the default widths (`D_PART`, `D_SEG`) for `tokens` and its parts table.
    pub fn init_parts(cfg: CardNetConfig, tokens: &CardTokens) -> Result<CardNet<f32>, String> {
        let parts = tokens.parts.as_deref().ok_or("the parts reader needs the card table's parts table")?;
        Self::init_reader(cfg, Reader::Parts(PartsReader::new(parts, D_PART, D_SEG)), tokens)
    }

    /// A fresh network with `reader`. The token reader's draws are `init`'s. The parts reader draws E_h and the part
    /// embeddings (`parts::PART_KINDS` order) N(0, EMBED_STD^2), then W_s, W_l and `init`'s hidden layers He-scaled; the
    /// residual E_full starts at zero, so a fresh network's meaning comes from the shared parts alone.
    pub fn init_reader(cfg: CardNetConfig, reader: Reader, tokens: &CardTokens) -> Result<CardNet<f32>, String> {
        cfg.validate()?;
        if cfg.vocab != tokens.vocabulary.len() {
            return Err(format!("vocab {} but the card token table has {} tokens", cfg.vocab, tokens.vocabulary.len()));
        }
        if let Reader::Parts(p) = &reader {
            if p.d_part == 0 || p.d_seg == 0 {
                return Err("the parts reader's widths must be positive".into());
            }
        }
        let layout = Layout::new(&cfg, &reader);
        let mut params = vec![0f32; layout.len()];
        let mut r = Pcg64::from_seed(cfg.seed);
        let (embeddings, hidden): (Vec<usize>, Vec<usize>) = match reader {
            Reader::Tokens => (vec![EH, EA], HE_INIT.to_vec()),
            Reader::Parts(_) => ([EH].into_iter().chain(PART_ARRAYS).collect(), [WS, WL].into_iter().chain(HE_INIT).collect()),
        };
        for k in embeddings {
            for x in &mut params[layout.range(k)] {
                *x = (r.standard_normal() * EMBED_STD) as f32;
            }
        }
        for k in hidden {
            let s = (2.0 / layout.dims[k].0 as f64).sqrt();
            for x in &mut params[layout.range(k)] {
                *x = (r.standard_normal() * s) as f32;
            }
        }
        if cfg.effect_vocab>0 {
            for k in [EFX,WFXC] { for x in &mut params[layout.range(k)] { *x=(r.standard_normal()*0.03) as f32; } }
            params[layout.range(BFX)].fill(0.01);
        }
        let net = CardNet { cfg, reader, graph_sha256: tokens.graph_sha256.clone(), vocabulary: tokens.vocabulary.clone(), layout, params };
        net.check_tokens(tokens)?;
        Ok(net)
    }

    /// Expand a legacy V4 actor to the versioned V6 contract. New method and role
    /// inputs start at zero; old learned arrays and actor/target columns are preserved.
    /// Removing arbitrary list-choice bits is an intentional input change, so the
    /// migrated actor is a new baseline and must be evaluated against original G8.
    pub fn migrate_moves_v6(&self) -> Result<CardNet<f32>, String> {
        if self.cfg.moves_version() == super::MOVES_V6 { return Ok(self.clone()); }
        if self.cfg.moves_version() != crate::az::MOVES_V4 { return Err("V6 migration requires a V4 source actor".into()); }
        let mut cfg=self.cfg.clone(); cfg.move_nums=super::move_nums_v6();
        let layout=Layout::new(&cfg,&self.reader);
        let mut out=CardNet { cfg,reader:self.reader.clone(),graph_sha256:self.graph_sha256.clone(),vocabulary:self.vocabulary.clone(),params:vec![0.0;layout.len()],layout };
        for name in self.arrays() {
            let k=Layout::index(name).unwrap();
            if k!=UM { out.params[out.layout.range(k)].copy_from_slice(&self.params[self.layout.range(k)]); }
        }
        let p=self.cfg.p;let a=self.cfg.move_parts();let b=out.cfg.move_parts();
        let src=&self.params[self.layout.range(UM)];let dst=&mut out.params[out.layout.range(UM)];
        dst[..a.actor*p].copy_from_slice(&src[..a.actor*p]);
        dst[b.actor*p..(b.actor+self.cfg.d_ent)*p].copy_from_slice(&src[a.actor*p..(a.actor+self.cfg.d_ent)*p]);
        dst[b.target*p..(b.target+self.cfg.d_ent)*p].copy_from_slice(&src[a.target*p..(a.target+self.cfg.d_ent)*p]);
        Ok(out)
    }

    /// Add the generic public-effect input path. Existing parameters stay exact;
    /// only the outgoing projections start at zero. The new reader itself is active.
    pub fn migrate_public_effects(&self) -> Result<CardNet<f32>,String> {
        if self.cfg.effect_vocab>0 { return Ok(self.clone()); }
        let mut cfg=self.cfg.clone(); cfg.effect_vocab=super::effects::vocabulary().len();
        let layout=Layout::new(&cfg,&self.reader);
        let mut out=CardNet { cfg,reader:self.reader.clone(),graph_sha256:self.graph_sha256.clone(),vocabulary:self.vocabulary.clone(),params:vec![0.0;layout.len()],layout };
        for k in 0..EFX { out.params[out.layout.range(k)].copy_from_slice(&self.params[self.layout.range(k)]); }
        let mut rng=Pcg64::from_seed(self.cfg.seed^0x50465831);
        for x in out.array_mut("efx") { *x=(rng.standard_normal()*0.03) as f32; }
        for x in out.array_mut("wfxc") { *x=(rng.standard_normal()*0.03) as f32; }
        out.array_mut("bfx").fill(0.01);
        Ok(out)
    }

    /// Writes `path` (the JSON header) and its `.bin` (the same name with .bin) and returns the header. `extra` keys
    /// (a training record, made_by, ...) follow the network's own, which they may not replace.
    pub fn save(&self, path: &Path, extra: Vec<(String, J)>) -> Result<J, String> {
        let mut blob: Vec<u8> = Vec::with_capacity(4 * self.params.len());
        let (mut arrays, mut shapes) = (Vec::new(), Vec::new());
        let mut off = 0usize;
        for name in self.reader.arrays() {
            let k = Layout::index(name).expect("one of ALL_ARRAYS");
            let a = self.file_array(k);
            arrays.push((name.to_string(), J::Arr(vec![J::Int(off as i64), J::Int(a.len() as i64)])));
            shapes.push((name.to_string(), J::Arr(self.layout.file_shape(k).into_iter().map(|d| J::Int(d as i64)).collect())));
            for v in &a {
                blob.extend_from_slice(&v.to_le_bytes());
            }
            off += a.len();
        }
        let bin_path = path.with_extension("bin");
        let bin_name =
            bin_path.file_name().and_then(|n| n.to_str()).ok_or_else(|| format!("{}: no file name", path.display()))?.to_string();
        let mut h: Vec<(String, J)> = vec![
            ("format".into(), J::str(FORMAT)),
            ("reader".into(), self.reader.to_json()),
            ("config".into(), self.cfg.to_json()),
            ("zone_scale".into(), J::Float(ZONE_SCALE)),
            ("graph_sha256".into(), J::str(self.graph_sha256.clone())),
            ("vocabulary".into(), J::Arr(self.vocabulary.iter().map(|t| J::str(t.clone())).collect())),
            ("arrays".into(), J::Obj(arrays)),
            ("shapes".into(), J::Obj(shapes)),
            ("bin".into(), J::Str(bin_name)),
            ("bin_sha256".into(), J::Str(sha256_hex(&blob))),
        ];
        if self.cfg.effect_vocab>0 {
            h.push(("effect_contract".into(),J::str(super::effects::CONTRACT)));
            h.push(("effect_vocabulary_sha256".into(),J::str(super::effects::vocabulary_sha256())));
        } else { h.push(("effect_contract".into(),J::str("legacy-missing"))); }
        if self.cfg.moves_version() == super::MOVES_V6 { h.push(("move_contract".into(), J::str(super::MOVE_CONTRACT_V6))); }
        for (k, v) in extra {
            if h.iter().any(|(key, _)| *key == k) {
                return Err(format!("extra header key {k:?} is one of the network's own"));
            }
            h.push((k, v));
        }
        let header = J::Obj(h);
        std::fs::write(&bin_path, &blob).map_err(|e| format!("{}: {e}", bin_path.display()))?;
        std::fs::write(path, dumps(&header) + "\n").map_err(|e| format!("{}: {e}", path.display()))?;
        Ok(header)
    }

    /// Reads a `FORMAT` network written by `save`: the reader, the configuration, the vocabulary, the `.bin` (checked
    /// against its sha256) and every array's length. A `FORMAT_V2` file is a network with the token reader.
    pub fn load(path: &Path) -> Result<CardNet<f32>, String> {
        let header = read_header(path)?;
        let err = |m: String| format!("{}: {m}", path.display());
        let format = header.get("format").and_then(|f| f.as_str()).unwrap_or("");
        let reader = if format == FORMAT_V2 {
            Reader::Tokens
        } else if format == FORMAT {
            Reader::from_json(header.get("reader").ok_or_else(|| err("no reader".into()))?).map_err(err)?
        } else {
            return Err(err(format!("format {format:?}, expected {FORMAT:?} (or {FORMAT_V2:?})")));
        };
        let cfg = CardNetConfig::from_json(header.get("config").ok_or_else(|| err("no config".into()))?).map_err(err)?;
        cfg.validate().map_err(err)?;
        if cfg.effect_vocab>0 && (cfg.effect_vocab!=super::effects::vocabulary().len()
          || header.get("effect_contract").and_then(|v|v.as_str())!=Some(super::effects::CONTRACT)
          || header.get("effect_vocabulary_sha256").and_then(|v|v.as_str())!=Some(super::effects::vocabulary_sha256().as_str())) {
            return Err(err("public effect contract/vocabulary mismatch".into()));
        }
        if cfg.moves_version() == super::MOVES_V6 && header.get("move_contract").and_then(|v|v.as_str()) != Some(super::MOVE_CONTRACT_V6) {
            return Err(err("V6 model missing its explicit move_contract stamp".into()));
        }
        if let Some(z) = header.get("zone_scale") {
            if z.as_f64() != Some(ZONE_SCALE) {
                return Err(err(format!("zone_scale {z}; this build computes {ZONE_SCALE}")));
            }
        }
        let vocabulary = header
            .get("vocabulary")
            .and_then(|v| v.as_array())
            .ok_or_else(|| err("no vocabulary".into()))?
            .iter()
            .map(|t| t.as_str().map(String::from).ok_or_else(|| err(format!("vocabulary entry {t} is not a string"))))
            .collect::<Result<Vec<String>, String>>()?;
        if vocabulary.len() != cfg.vocab {
            return Err(err(format!("{} vocabulary tokens for vocab {}", vocabulary.len(), cfg.vocab)));
        }
        let graph_sha256 = header.get("graph_sha256").and_then(|s| s.as_str()).unwrap_or("").to_string();
        let bin = match header.get("bin").and_then(|b| b.as_str()) {
            Some(b) => path.with_file_name(b),
            None => path.with_extension("bin"),
        };
        let blob = std::fs::read(&bin).map_err(|e| format!("{}: {e}", bin.display()))?;
        if let Some(want) = header.get("bin_sha256").and_then(|s| s.as_str()) {
            if sha256_hex(&blob) != want {
                return Err(err("the .bin does not match its sha256".into()));
            }
        }
        if blob.len() % 4 != 0 {
            return Err(err(format!("the .bin has {} bytes, not whole float32 values", blob.len())));
        }
        let flat: Vec<f32> = blob.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
        let layout = Layout::new(&cfg, &reader);
        let names = reader.arrays();
        let mut net = CardNet { cfg, reader, graph_sha256, vocabulary, params: vec![0f32; layout.len()], layout };
        for name in names {
            let k = Layout::index(name).expect("one of ALL_ARRAYS");
            if net.layout.range(k).is_empty() && k>=EFX { continue; }
            let a = header
                .get("arrays")
                .and_then(|a| a.get(*name))
                .and_then(|a| a.as_array())
                .ok_or_else(|| err(format!("no array {name}")))?;
            let (off, n) = match (a.first().and_then(|v| v.as_u64()), a.get(1).and_then(|v| v.as_u64())) {
                (Some(o), Some(n)) => (o as usize, n as usize),
                _ => return Err(err(format!("array {name}: not [offset, length]"))),
            };
            let want = net.layout.range(k).len();
            if n != want || off + n > flat.len() {
                return Err(err(format!("array {name}: {n} values at {off}, expected {want} within {}", flat.len())));
            }
            net.set_file_array(k, &flat[off..off + n]);
        }
        Ok(net)
    }

    /// The inference tables of this network for the card token table `tokens` (`CardNetEval::new`).
    pub fn evaluator(&self, tokens: &CardTokens) -> Result<CardNetEval, String> {
        CardNetEval::new(self, tokens)
    }
}

/// A network file's JSON header (with any training record `save` was given).
pub fn read_header(path: &Path) -> Result<serde_json::Value, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))
}

impl<T: Real> CardNet<T> {
    /// The same network in another float type (f64 for the finite-difference checks).
    pub fn cast<U: Real>(&self) -> CardNet<U> {
        CardNet { cfg: self.cfg.clone(), reader: self.reader.clone(), graph_sha256: self.graph_sha256.clone(),
                  vocabulary: self.vocabulary.clone(), layout: self.layout.clone(), params: self.params.iter().map(|x| U::of_f64(x.f64())).collect() }
    }

    /// The parameter arrays of its reader, in the file's order (`Reader::arrays`).
    pub fn arrays(&self) -> &'static [&'static str] {
        self.reader.arrays()
    }

    /// Switches the residual E_full on or off for what this network computes from now on (an evaluation of the shared
    /// parts alone: docs/CARDNET.md 9.1). Returns whether the network has a residual (the parts reader).
    pub fn set_residual(&mut self, on: bool) -> bool {
        match &mut self.reader {
            Reader::Parts(p) => {
                p.residual = on;
                true
            }
            Reader::Tokens => false,
        }
    }

    /// Array `name` of `ALL_ARRAYS`, as the parameter vector stores it (`Layout::dims`).
    pub fn array(&self, name: &str) -> &[T] {
        let k = Layout::index(name).unwrap_or_else(|| panic!("no array {name}"));
        &self.params[self.layout.range(k)]
    }

    pub fn array_mut(&mut self, name: &str) -> &mut [T] {
        let k = Layout::index(name).unwrap_or_else(|| panic!("no array {name}"));
        let r = self.layout.range(k);
        &mut self.params[r]
    }

    /// Array `k` in the file's layout.
    fn file_array(&self, k: usize) -> Vec<T> {
        let a = &self.params[self.layout.range(k)];
        let (r, c) = self.layout.dims[k];
        if MATRIX[k] {
            transpose(a, r, c)
        } else {
            a.to_vec()
        }
    }

    /// Sets array `k` from the file's layout.
    fn set_file_array(&mut self, k: usize, a: &[T]) {
        let (r, c) = self.layout.dims[k];
        let range = self.layout.range(k);
        if MATRIX[k] {
            self.params[range].copy_from_slice(&transpose(a, c, r));
        } else {
            self.params[range].copy_from_slice(a);
        }
    }

    /// The card token table must have exactly the network's vocabulary (a token is its index).
    pub fn check_tokens(&self, tokens: &CardTokens) -> Result<(), String> {
        if self.vocabulary.len() != tokens.vocabulary.len() {
            return Err(format!("the network reads {} tokens, the card token table has {}", self.vocabulary.len(),
                               tokens.vocabulary.len()));
        }
        if let Some(k) = (0..self.vocabulary.len()).find(|&k| self.vocabulary[k] != tokens.vocabulary[k]) {
            return Err(format!("token {k} is {:?} in the network but {:?} in the card token table", self.vocabulary[k],
                               tokens.vocabulary[k]));
        }
        if let Reader::Parts(pr) = &self.reader {
            let parts = tokens.parts.as_deref().ok_or("the network reads abilities as parts; the card table has no parts table")?;
            for (k, name) in PART_KINDS.iter().enumerate() {
                if parts.vocab[k] != pr.vocab[k] {
                    return Err(format!("the parts table's {name} vocabulary ({} entries) is not the network's ({})", parts.vocab[k].len(),
                                       pr.vocab[k].len()));
                }
            }
        }
        Ok(())
    }

    fn assert_tokens(&self, tokens: &CardTokens) {
        if let Err(e) = self.check_tokens(tokens) {
            panic!("{e}");
        }
    }

    /// Every card's embedding c_i ([cards][d_card]), every ability's e_a ([abilities][d_tok], card by card), and where
    /// each card's abilities start in that list ([cards + 1]).
    fn read_all(&self, tokens: &CardTokens) -> (Vec<T>, Vec<T>, Vec<usize>) {
        self.assert_tokens(tokens);
        let (dc, dt, ci) = (self.cfg.d_card, self.cfg.d_tok, self.cfg.card_in());
        let mut emb = vec![T::ZERO; tokens.len() * dc];
        let mut u = vec![T::ZERO; ci];
        let (mut s_a, mut e_a) = (Vec::new(), Vec::new());
        let mut ab0 = Vec::with_capacity(tokens.len() + 1);
        let enc = self.leaf_enc(tokens, 0..tokens.len());
        let keep = matches!(&self.reader, Reader::Parts(p) if p.residual);
        for i in 0..tokens.len() {
            ab0.push(e_a.len() / dt);
            read_card(self, tokens, i, enc.as_ref().map(|e| (e, keep)), &mut u, &mut emb[i * dc..(i + 1) * dc], &mut s_a, &mut e_a);
        }
        ab0.push(e_a.len() / dt);
        (emb, e_a, ab0)
    }

    /// The parts reader's leaf encodings for the leaves of `cards` (None for the token reader).
    fn leaf_enc(&self, tokens: &CardTokens, cards: impl Iterator<Item = usize>) -> Option<LeafEnc<T>> {
        match &self.reader {
            Reader::Tokens => None,
            Reader::Parts(pr) => Some(LeafEnc::build(self, pr, tokens.parts.as_deref().expect("checked: the parts table"), cards)),
        }
    }

    /// The parts reader's two channels over the card token table's abilities (None for the token reader): the mean L2
    /// norm of a leaf's shared encoding relu(W_l ...) and of its residual row E_full[token], over every leaf of every
    /// ability (repeats counted). Milestones report the residual's size against the shared part's (docs/CARDNET.md 9.1).
    pub fn residual_report(&self, tokens: &CardTokens) -> Option<(f64, f64)> {
        self.assert_tokens(tokens);
        let enc = self.leaf_enc(tokens, 0..tokens.len())?;
        let parts = tokens.parts.as_deref()?;
        let (dt, efull) = (self.cfg.d_tok, &self.params[self.layout.range(EFULL)]);
        let norm = |x: &[T]| x.iter().map(|v| v.f64() * v.f64()).sum::<f64>().sqrt();
        let (mut shared, mut residual, mut n) = (0f64, 0f64, 0usize);
        for &l in parts.abilities.iter().flatten().flatten() {
            let t = parts.leaves[l as usize].token as usize;
            shared += norm(enc.h(l));
            residual += norm(&efull[t * dt..(t + 1) * dt]);
            n += 1;
        }
        Some((shared / n.max(1) as f64, residual / n.max(1) as f64))
    }

    /// Every card's embedding c_i, [cards][d_card].
    pub fn card_embeddings(&self, tokens: &CardTokens) -> Vec<T> {
        self.read_all(tokens).0
    }

    /// Every ability's e_a, [abilities][d_tok] card by card, and where each card's abilities start ([cards + 1]): the
    /// card reader's output, as the inference tables compute it.
    pub fn ability_embeddings(&self, tokens: &CardTokens) -> (Vec<T>, Vec<usize>) {
        let (_, e_a, ab0) = self.read_all(tokens);
        (e_a, ab0)
    }

    /// The value (mover's side) and the logits of each decision's moves, computed as training computes them (each
    /// distinct card of the batch read once).
    pub fn forward_batch(&self, tokens: &CardTokens, batch: &[(&Obs, &[MoveObs])]) -> (Vec<T>, Vec<Vec<T>>) {
        self.assert_tokens(tokens);
        let cards = Cards::build(self, tokens, batch, None);
        let mut w = Work::new();
        let (mut values, mut logits) = (Vec::with_capacity(batch.len()), Vec::with_capacity(batch.len()));
        for (obs, moves) in batch {
            values.push(forward_one(self, &cards, obs, moves, &mut w));
            logits.push(w.logit.clone());
        }
        (values, logits)
    }

    /// The loss statistics of a batch (no gradients): value against the mixed target, as `loss_and_grads`.
    pub fn stats<D: Decision>(&self, tokens: &CardTokens, batch: &[&D], q_weight: f64, value_weight: f64) -> Stats {
        self.run(tokens, batch, q_weight, value_weight, 1, false, None).0
    }

    /// `stats` with the residual drop `drop`: the loss a training step with that drop sees.
    pub fn stats_with<D: Decision>(&self, tokens: &CardTokens, batch: &[&D], q_weight: f64, value_weight: f64, drop: Option<ResidualDrop>)
                                   -> Stats {
        self.run(tokens, batch, q_weight, value_weight, 1, false, drop.as_ref()).0
    }

    /// The loss statistics of a batch and the gradients of value_weight * value loss + policy loss (planner/az_net.py
    /// `loss_and_grads`), one value per parameter (`layout`), on this thread.
    pub fn loss_and_grads<D: Decision>(&self, tokens: &CardTokens, batch: &[&D], q_weight: f64, value_weight: f64) -> (Stats, Vec<T>) {
        self.run(tokens, batch, q_weight, value_weight, 1, true, None)
    }

    /// `loss_and_grads` with the batch split into `threads` contiguous parts whose sums are added in part order: the
    /// result depends on the thread count only through the order of those sums, and is reproducible for a given count.
    pub fn loss_and_grads_threads<D: Decision>(&self, tokens: &CardTokens, batch: &[&D], q_weight: f64, value_weight: f64,
                                               threads: usize) -> (Stats, Vec<T>) {
        self.run(tokens, batch, q_weight, value_weight, threads, true, None)
    }

    /// `loss_and_grads_threads` with the parts reader's residual left out for the cards `drop` picks (a training batch's
    /// residual drop; no effect for the token reader).
    pub fn loss_and_grads_with<D: Decision>(&self, tokens: &CardTokens, batch: &[&D], q_weight: f64, value_weight: f64, threads: usize,
                                            drop: Option<ResidualDrop>) -> (Stats, Vec<T>) {
        self.run(tokens, batch, q_weight, value_weight, threads, true, drop.as_ref())
    }

    #[allow(clippy::too_many_arguments)]
    fn run<D: Decision>(&self, tokens: &CardTokens, batch: &[&D], q_weight: f64, value_weight: f64, threads: usize, grads: bool,
                        drop: Option<&ResidualDrop>) -> (Stats, Vec<T>) {
        self.assert_tokens(tokens);
        let nb = batch.len();
        let decisions: Vec<(&Obs, &[MoveObs])> = batch.iter().map(|e| (e.obs(), e.moves())).collect();
        let cards = Cards::build(self, tokens, &decisions, drop);
        let prep = if grads { Some(Prep::new(self)) } else { None };
        let parts = threads.max(1).min(nb.max(1));
        let per = nb.div_ceil(parts).max(1);
        let chunks: Vec<&[&D]> = batch.chunks(per).collect();
        let n_params = if grads { self.params.len() } else { 0 };
        let run = |chunk: &[&D]| -> ([f64; 5], Vec<T>, CardGrads<T>) {
            let mut g = vec![T::ZERO; n_params];
            let mut cg = CardGrads::new(&cards, grads);
            let mut w = Work::new();
            let mut sums = [0f64; 5];
            for ex in chunk {
                let back = prep.as_ref().map(|p| (p, g.as_mut_slice(), &mut cg));
                example_pass(self, &cards, *ex, nb, q_weight, value_weight, &mut w, &mut sums, back);
            }
            (sums, g, cg)
        };
        let results: Vec<([f64; 5], Vec<T>, CardGrads<T>)> = if chunks.len() <= 1 {
            vec![run(chunks.first().copied().unwrap_or(&[]))]
        } else {
            let run = &run;
            std::thread::scope(|sc| {
                let handles: Vec<_> = chunks.iter().map(|&c| sc.spawn(move || run(c))).collect();
                handles.into_iter().map(|h| h.join().expect("a training thread panicked")).collect()
            })
        };
        let mut it = results.into_iter();
        let (mut sums, mut g, mut cg) = it.next().expect("one part at least");
        for (s, g2, cg2) in it {
            for k in 0..5 {
                sums[k] += s[k];
            }
            add(&mut g, &g2);
            cg.add(&cg2);
        }
        if let Some(prep) = &prep {
            card_backward(self, prep, tokens, &cards, &mut cg, &mut g);
        }
        let n = nb.max(1) as f64;
        (Stats::from_values(sums.map(|x| x / n)), g)
    }
}

// ------------------------------------------------------------------ training: the batch's cards
/// A layer that reads a card's embedding directly: which array, the first of the card's rows (by input), outputs.
#[derive(Clone, Copy, Debug)]
struct Product {
    array: usize,
    row0: usize,
    n: usize,
}

/// The products: the entity layer's card, under and location-card parts, the known layer's card part, the pending
/// layer's card and subject parts, the pick layer's card part, U_m's move card slots.
const P_ENT: usize = 0;
const P_UNDER: usize = 1;
const P_LOC: usize = 2;
const P_KNOWN: usize = 3;
const P_PEND: usize = 4;
const P_SUBJ: usize = 5;
const P_PICK: usize = 6;
const P_SLOT: usize = 7;
const N_PRODUCTS: usize = P_SLOT + MOVE_CARDS;

fn products(c: &CardNetConfig) -> [Product; N_PRODUCTS] {
    let (e, q, pk, m) = (c.ent_parts(), c.pend_parts(), c.pick_parts(), c.move_parts());
    let mut out = [Product { array: WE, row0: e.card, n: c.d_ent }; N_PRODUCTS];
    out[P_UNDER] = Product { array: WE, row0: e.under, n: c.d_ent };
    out[P_LOC] = Product { array: WE, row0: e.loc_card, n: c.d_ent };
    out[P_KNOWN] = Product { array: WK, row0: 0, n: c.d_known };
    out[P_PEND] = Product { array: WQ, row0: q.card, n: c.d_pend };
    out[P_SUBJ] = Product { array: WQ, row0: q.subject, n: c.d_pend };
    out[P_PICK] = Product { array: WPK, row0: pk.card, n: c.d_pick };
    for s in 0..MOVE_CARDS {
        out[P_SLOT + s] = Product { array: UM, row0: m.cards + s * c.d_card, n: c.p };
    }
    out
}

/// The distinct cards of a batch: their reader's intermediate values and their products with the layers that read them.
struct Cards<T> {
    /// The number of distinct cards.
    n: usize,
    dc: usize,
    dt: usize,
    /// Table card -> its index here + 1 (0: not in the batch).
    local: Vec<u32>,
    /// Index here -> table card.
    ids: Vec<usize>,
    /// Bit k: the batch uses the card in product k.
    roles: Vec<u16>,
    /// The card layer's input [e_h; sum_a e_a; n_abilities], [n][card_in].
    u: Vec<T>,
    /// The embedding, [n][d_card].
    c: Vec<T>,
    /// Card l's abilities are rows ab_start[l] .. ab_start[l + 1] of `s_a` and `e_a` (d_tok each): the token sum and
    /// the activation e_a.
    ab_start: Vec<usize>,
    s_a: Vec<T>,
    e_a: Vec<T>,
    prods: [Product; N_PRODUCTS],
    /// Product k of card l: tabs[k][l * prods[k].n..] (computed for the cards used so).
    tabs: Vec<Vec<T>>,
    /// By `KEYWORDS` index: the header token `kw=<keyword>` a keyword's pending ability reads (`CardTokens::keyword_token`).
    kw: [Option<u32>; KEYWORDS.len()],
    /// The parts reader's leaf encodings for the batch's cards (None for the token reader).
    leaf: Option<LeafEnc<T>>,
    /// Per card here: its leaves add their residual rows (the residual on, and the card not dropped this batch).
    keep: Vec<bool>,
}

impl<T: Real> Cards<T> {
    fn build(net: &CardNet<T>, tokens: &CardTokens, decisions: &[(&Obs, &[MoveObs])], drop: Option<&ResidualDrop>) -> Cards<T> {
        let cfg = &net.cfg;
        let n_cards = tokens.len();
        let mut local = vec![0u32; n_cards];
        let mut ids: Vec<usize> = Vec::new();
        let mut roles: Vec<u16> = Vec::new();
        // a card the batch uses, and the product it takes part in (None: read as it is, in a zone)
        let mut mark = |card: CardIx, product: Option<usize>| {
            if card == NO_CARD {
                return;
            }
            let i = usize::from(card);
            assert!(i < n_cards, "card {i} is beyond the card token table's {n_cards} cards");
            if local[i] == 0 {
                ids.push(i);
                roles.push(0);
                local[i] = ids.len() as u32;
            }
            if let Some(k) = product {
                roles[local[i] as usize - 1] |= 1 << k;
            }
        };
        for (obs, moves) in decisions {
            check_obs(cfg, obs, moves);
            for ent in &obs.entities {
                mark(ent.card, Some(P_ENT));
                for &u in &ent.under {
                    mark(u, Some(P_UNDER));
                }
                if ent.at != NO_ENTITY {
                    mark(obs.entities[usize::from(ent.at)].card, Some(P_LOC));
                }
            }
            for zone in &obs.zones {
                for &c in zone {
                    mark(c, None);
                }
            }
            for k in &obs.known {
                mark(k.card, Some(P_KNOWN));
            }
            for pd in obs.pending.iter().chain(obs.resolving.iter()) {
                mark(pd.card, Some(P_PEND));
                mark(pd.subject, Some(P_SUBJ));
            }
            for pk in &obs.picked { mark(pk.card, Some(P_PICK)); }
            if cfg.effect_vocab>0 { for e in obs.effects.as_deref().unwrap() { for b in &e.bindings { mark(b.card,None); } } }
            for m in moves.iter() {
                for (s, &c) in m.cards.iter().enumerate() {
                    mark(c, Some(P_SLOT + s));
                }
            }
        }
        let n = ids.len();
        let (dt, dc, ci) = (cfg.d_tok, cfg.d_card, cfg.card_in());
        let mut u = vec![T::ZERO; n * ci];
        let mut c = vec![T::ZERO; n * dc];
        let mut ab_start = Vec::with_capacity(n + 1);
        let (mut s_a, mut e_a) = (Vec::new(), Vec::new());
        let leaf = net.leaf_enc(tokens, ids.iter().copied());
        let residual = matches!(&net.reader, Reader::Parts(p) if p.residual);
        let keep: Vec<bool> = ids.iter().map(|&i| residual && !drop.is_some_and(|d| d.dropped(i))).collect();
        for (l, &i) in ids.iter().enumerate() {
            ab_start.push(s_a.len() / dt);
            read_card(net, tokens, i, leaf.as_ref().map(|e| (e, keep[l])), &mut u[l * ci..(l + 1) * ci], &mut c[l * dc..(l + 1) * dc], &mut s_a,
                      &mut e_a);
        }
        ab_start.push(s_a.len() / dt);
        let prods = products(cfg);
        let mut tabs: Vec<Vec<T>> = prods.iter().map(|p| vec![T::ZERO; n * p.n]).collect();
        for l in 0..n {
            let cl = &c[l * dc..(l + 1) * dc];
            for (k, pd) in prods.iter().enumerate() {
                if roles[l] & (1 << k) != 0 {
                    let a = &net.params[net.layout.range(pd.array)];
                    card_product(cl, &a[pd.row0 * pd.n..(pd.row0 + dc) * pd.n], pd.n, &mut tabs[k][l * pd.n..(l + 1) * pd.n]);
                }
            }
        }
        let kw = std::array::from_fn(|k| tokens.keyword_token(k as u8));
        Cards { n, dc, dt, local, ids, roles, u, c, ab_start, s_a, e_a, prods, tabs, kw, leaf, keep }
    }

    /// The batch index of a card that is in the batch.
    #[inline]
    fn l(&self, card: CardIx) -> usize {
        self.local[usize::from(card)] as usize - 1
    }

    #[inline]
    fn c(&self, card: CardIx) -> &[T] {
        let l = self.l(card);
        &self.c[l * self.dc..(l + 1) * self.dc]
    }

    /// Product `k` of a card the batch uses so.
    #[inline]
    fn tab(&self, k: usize, card: CardIx) -> &[T] {
        let (l, n) = (self.l(card), self.prods[k].n);
        &self.tabs[k][l * n..(l + 1) * n]
    }

    /// The ability row (in `e_a`) of `card`'s ability `a`; None for `NO_ABILITY`.
    #[inline]
    fn ability(&self, card: CardIx, a: u8) -> Option<usize> {
        if a == NO_ABILITY {
            return None;
        }
        assert!(card != NO_CARD, "ability {a} of no card");
        let l = self.l(card);
        let count = self.ab_start[l + 1] - self.ab_start[l];
        assert!(usize::from(a) < count, "card {card} has {count} abilities in the token table, not an ability {a}");
        Some(self.ab_start[l] + usize::from(a))
    }

    #[inline]
    fn e_a(&self, row: usize) -> &[T] {
        &self.e_a[row * self.dt..(row + 1) * self.dt]
    }

    /// The header token a pending ability reads in place of its ability's e_a: its keyword's (`kw=<keyword>`), for an
    /// ability with no index in the token table (`NO_ABILITY`) and a keyword whose token the table has; else None.
    #[inline]
    fn keyword_token(&self, ability: u8, keyword: u8) -> Option<usize> {
        if ability != NO_ABILITY || keyword == NO_KEYWORD {
            return None;
        }
        self.kw.get(usize::from(keyword)).copied().flatten().map(|t| t as usize)
    }
}

/// Card `i`'s reader: writes the card layer's input `u` ([e_h; sum_a e_a; n_abilities]) and the embedding `c`, and
/// appends each ability's sum (W_a's input) and activation (d_tok each) to `s_a` and `e_a`. The sum is over the
/// ability's tokens' E_a rows (the token reader, `leaves` None), or over its leaves' encodings from `leaves`, each with
/// its residual row E_full[token] when the flag says so (the parts reader). A token or leaf repeated in an ability
/// counts once per occurrence.
fn read_card<T: Real>(net: &CardNet<T>, tokens: &CardTokens, i: usize, leaves: Option<(&LeafEnc<T>, bool)>, u: &mut [T], c: &mut [T],
                      s_a: &mut Vec<T>, e_a: &mut Vec<T>) {
    let (dt, dc) = (net.cfg.d_tok, net.cfg.d_card);
    let (pr, ly) = (&net.params, &net.layout);
    let (eh, ea, wa, ba, wc, bc) = (&pr[ly.range(EH)], &pr[ly.range(EA)], &pr[ly.range(WA)], &pr[ly.range(BA)], &pr[ly.range(WC)],
                                    &pr[ly.range(BC)]);
    u.fill(T::ZERO);
    for &t in &tokens.header[i] {
        let t = t as usize;
        add(&mut u[..dt], &eh[t * dt..(t + 1) * dt]);
    }
    for (a, toks) in tokens.abilities[i].iter().enumerate() {
        let at = s_a.len();
        s_a.resize(at + dt, T::ZERO);
        match leaves {
            None => {
                for &t in toks {
                    let t = t as usize;
                    add(&mut s_a[at..at + dt], &ea[t * dt..(t + 1) * dt]);
                }
            }
            Some((enc, keep)) => {
                let parts = tokens.parts.as_deref().expect("checked: the parts table");
                let efull = &pr[ly.range(EFULL)];
                for &l in &parts.abilities[i][a] {
                    add(&mut s_a[at..at + dt], enc.h(l));
                    if keep {
                        let t = parts.leaves[l as usize].token as usize;
                        add(&mut s_a[at..at + dt], &efull[t * dt..(t + 1) * dt]);
                    }
                }
            }
        }
        e_a.extend_from_slice(ba);
        let e = &mut e_a[at..at + dt];
        add_rows(e, &s_a[at..at + dt], wa, dt);
        relu_in_place(e);
        add(&mut u[dt..2 * dt], e);
    }
    u[2 * dt] = T::of_f64(tokens.abilities[i].len() as f64);
    c.copy_from_slice(bc);
    add_rows(c, u, wc, dc);
    relu_in_place(c);
}

/// The batch's card gradients, summed over every use: of the embeddings (zones, picks), of each ability's e_a read by
/// a pending ability, and of the products.
struct CardGrads<T> {
    dc: Vec<T>,
    dab: Vec<T>,
    dtabs: Vec<Vec<T>>,
    d_card: usize,
    dt: usize,
    prod_n: [usize; N_PRODUCTS],
}

impl<T: Real> CardGrads<T> {
    /// Zeros for `cards` (empty when `on` is false: a pass without gradients).
    fn new(cards: &Cards<T>, on: bool) -> CardGrads<T> {
        let (n, n_ab) = if on { (cards.n, cards.e_a.len() / cards.dt) } else { (0, 0) };
        CardGrads { dc: vec![T::ZERO; n * cards.dc], dab: vec![T::ZERO; n_ab * cards.dt],
                    dtabs: cards.prods.iter().map(|p| vec![T::ZERO; n * p.n]).collect(), d_card: cards.dc, dt: cards.dt,
                    prod_n: cards.prods.map(|p| p.n) }
    }

    fn add(&mut self, o: &CardGrads<T>) {
        add(&mut self.dc, &o.dc);
        add(&mut self.dab, &o.dab);
        for (a, b) in self.dtabs.iter_mut().zip(&o.dtabs) {
            add(a, b);
        }
    }

    #[inline]
    fn dc_mut(&mut self, l: usize) -> &mut [T] {
        &mut self.dc[l * self.d_card..(l + 1) * self.d_card]
    }

    #[inline]
    fn dab_mut(&mut self, row: usize) -> &mut [T] {
        &mut self.dab[row * self.dt..(row + 1) * self.dt]
    }

    #[inline]
    fn dtab_mut(&mut self, k: usize, l: usize) -> &mut [T] {
        let n = self.prod_n[k];
        &mut self.dtabs[k][l * n..(l + 1) * n]
    }
}

/// The weight matrices by output ([out][in]), for the backward pass's input gradients (empty for other arrays).
struct Prep<T> {
    t: Vec<Vec<T>>,
}

impl<T: Real> Prep<T> {
    fn new(net: &CardNet<T>) -> Prep<T> {
        let t = (0..N_ALL)
            .map(|k| {
                if MATRIX[k] {
                    let (r, c) = net.layout.dims[k];
                    transpose(&net.params[net.layout.range(k)], r, c)
                } else {
                    Vec::new()
                }
            })
            .collect();
        Prep { t }
    }
}

/// Work space for one decision.
struct Work<T> {
    /// Each entity's encoding, [entities][d_ent], and its gradient.
    hf: Vec<T>,
    hfg: Vec<T>,
    he: Vec<T>,
    dhe: Vec<T>,
    /// The entity holding each side's max, [2][d_ent] (`NONE` for a side with none).
    arg: Vec<u32>,
    /// Each known card's encoding, [known][d_known].
    hk: Vec<T>,
    /// Each pending ability's encoding (the bag, then the one resolving), [pending][d_pend].
    hq: Vec<T>,
    /// Each pick's encoding, [picks][d_pick].
    hp: Vec<T>,
    x: Vec<T>,
    h1: Vec<T>,
    nz1: Vec<usize>,
    h2: Vec<T>,
    nz2: Vec<usize>,
    u: Vec<T>,
    /// Each move's policy pre-activation, [moves][p].
    pre: Vec<T>,
    logit: Vec<T>,
    prob: Vec<T>,
    pi: Vec<T>,
    dpre: Vec<T>,
    du: Vec<T>,
    dh2: Vec<T>,
    da2: Vec<T>,
    da1: Vec<T>,
    /// The gradient of x past the scalars.
    dx: Vec<T>,
    d: Vec<T>,
}

impl<T: Real> Work<T> {
    fn new() -> Work<T> {
        Work { hf:Vec::new(),hfg:Vec::new(),he: Vec::new(), dhe: Vec::new(), arg: Vec::new(), hk: Vec::new(), hq: Vec::new(), hp: Vec::new(), x: Vec::new(), h1: Vec::new(),
               nz1: Vec::new(), h2: Vec::new(), nz2: Vec::new(), u: Vec::new(), pre: Vec::new(), logit: Vec::new(), prob: Vec::new(),
               pi: Vec::new(), dpre: Vec::new(), du: Vec::new(), dh2: Vec::new(), da2: Vec::new(), da1: Vec::new(), dx: Vec::new(),
               d: Vec::new() }
    }
}

// Each effect is composed independently before any sum, preserving number/condition association.
fn effect_forward<'a,T:Real+'a>(net:&CardNet<T>,obs:&Obs,card:impl Fn(CardIx)->&'a [T],hf:&mut Vec<T>,global:&mut Vec<T>) {
    use super::effects::WIDTH;
    hf.clear();global.clear();
    if net.cfg.effect_vocab==0 { return; }
    let effects=obs.effects.as_deref().expect("complete effect observations required");
    let dc=net.cfg.d_card;
    let ef=net.array("efx");let fc=net.array("wfxc");
    global.resize(WIDTH,T::ZERO);
    for e in effects {
        let mut h=net.array("bfx").to_vec();
        for (i,x) in super::effects::features(e).expect("frozen effect vocabulary") {
            axpy(&mut h,T::of_f32(x),&ef[i*WIDTH..(i+1)*WIDTH]);
        }
        for b in &e.bindings { if b.card!=NO_CARD {
            let r=super::effects::role(&b.role).expect("known effect binding role");
            add_rows(&mut h,card(b.card),&fc[r*dc*WIDTH..(r+1)*dc*WIDTH],WIDTH);
        } }
        relu_in_place(&mut h);add(global,&h);hf.extend(h);
    }
}
fn effect_entity<T:Real>(net:&CardNet<T>,obs:&Obs,hf:&[T],entity:usize,h:&mut [T]) {
    use super::effects::WIDTH;
    let de=net.cfg.d_ent;let fe=net.array("wfxe");
    for (i,e) in obs.effects.as_deref().unwrap().iter().enumerate() {
        for b in &e.bindings { if b.entity!=NO_ENTITY && b.entity as usize==entity {
            let r=super::effects::role(&b.role).unwrap();
            add_rows(h,&hf[i*WIDTH..(i+1)*WIDTH],&fe[r*WIDTH*de..(r+1)*WIDTH*de],de);
        } }
    }
}
fn effect_backward<T:Real>(net:&CardNet<T>,prep:&Prep<T>,cards:&Cards<T>,obs:&Obs,w:&Work<T>,g:&mut [T],cg:&mut CardGrads<T>) {
    use super::effects::{WIDTH,ROLES};
    let (de,dc,h1)=(net.cfg.d_ent,net.cfg.d_card,net.cfg.h1);
    let o=&net.layout.off;
    grad_rows(&mut g[net.layout.range(WFXG)],&w.hfg,&w.da1,h1);
    let mut dg=vec![T::ZERO;WIDTH];
    back_rows(&mut dg,&w.da1,&prep.t[WFXG],WIDTH,0);
    for (i,e) in obs.effects.as_deref().unwrap().iter().enumerate() {
        let h=&w.hf[i*WIDTH..(i+1)*WIDTH];let mut d=dg.clone();
        for b in &e.bindings { if b.entity!=NO_ENTITY {
            let en=b.entity as usize;let r=super::effects::role(&b.role).unwrap();
            let dh:Vec<T>=(0..de).map(|j|if w.he[en*de+j]>T::ZERO {w.dhe[en*de+j]}else{T::ZERO}).collect();
            grad_rows(&mut g[o[WFXE]+r*WIDTH*de..o[WFXE]+(r+1)*WIDTH*de],h,&dh,de);
            back_rows(&mut d,&dh,&prep.t[WFXE],ROLES.len()*WIDTH,r*WIDTH);
        } }
        for (x,&a) in d.iter_mut().zip(h) { if a<=T::ZERO {*x=T::ZERO;} }
        add(&mut g[net.layout.range(BFX)],&d);
        for (row,x) in super::effects::features(e).unwrap() {
            axpy(&mut g[o[EFX]+row*WIDTH..o[EFX]+(row+1)*WIDTH],T::of_f32(x),&d);
        }
        for b in &e.bindings {if b.card!=NO_CARD {
            let r=super::effects::role(&b.role).unwrap();
            grad_rows(&mut g[o[WFXC]+r*dc*WIDTH..o[WFXC]+(r+1)*dc*WIDTH],cards.c(b.card),&d,WIDTH);
            back_rows(cg.dc_mut(cards.l(b.card)),&d,&prep.t[WFXC],ROLES.len()*dc,r*dc);
        }}
    }
}

// ------------------------------------------------------------------ training: one decision
/// The forward pass of one decision (checked by `Cards::build`): its value, its logits in `w.logit`, and what the
/// backward pass reads in `w`.
fn forward_one<T: Real>(net: &CardNet<T>, cards: &Cards<T>, obs: &Obs, moves: &[MoveObs], w: &mut Work<T>) -> T {
    let cfg = &net.cfg;
    let (dt, dc, de, dk, dq, dpk, h1n, h2n, p) = (cfg.d_tok, cfg.d_card, cfg.d_ent, cfg.d_known, cfg.d_pend, cfg.d_pick, cfg.h1, cfg.h2, cfg.p);
    let (ep, kp, qp, pp, xp, mp) = (cfg.ent_parts(), cfg.known_parts(), cfg.pend_parts(), cfg.pick_parts(), cfg.x_parts(), cfg.move_parts());
    let (pr, ly) = (&net.params, &net.layout);
    let ents = &obs.entities;
    effect_forward(net,obs,|card|cards.c(card),&mut w.hf,&mut w.hfg);
    // the entities
    let we = &pr[ly.range(WE)];
    w.he.clear();
    w.he.resize(ents.len() * de, T::ZERO);
    for (e, ent) in ents.iter().enumerate() {
        let h = &mut w.he[e * de..(e + 1) * de];
        h.copy_from_slice(&pr[ly.range(BE)]);
        if ent.card != NO_CARD {
            add(h, cards.tab(P_ENT, ent.card));
        }
        for &u in &ent.under {
            if u != NO_CARD {
                add(h, cards.tab(P_UNDER, u));
            }
        }
        add_rows_f32(h, &ent.dyn_, &we[ep.dyn_ * de..], de);
        if ent.at != NO_ENTITY {
            let loc = &ents[usize::from(ent.at)];
            add_rows_f32(h, &loc.dyn_, &we[ep.loc_dyn * de..], de);
            if loc.card != NO_CARD {
                add(h, cards.tab(P_LOC, loc.card));
            }
        }
        if cfg.effect_vocab>0 {
            effect_entity(net,obs,&w.hf,e,h);
        }
        relu_in_place(h);
    }
    // x: the scalars, the entity pools
    w.x.clear();
    w.x.extend(obs.scalars.iter().map(|&s| T::of_f32(s)));
    w.x.resize(xp.len, T::ZERO);
    w.arg.clear();
    w.arg.resize(2 * de, NONE);
    for (e, ent) in ents.iter().enumerate() {
        let h = &w.he[e * de..(e + 1) * de];
        let side = usize::from(!ent.mine);
        let (sum, max) = w.x[xp.pools + 2 * side * de..xp.pools + (2 * side + 2) * de].split_at_mut(de);
        add(sum, h);
        for ((m, a), &v) in max.iter_mut().zip(&mut w.arg[side * de..(side + 1) * de]).zip(h) {
            if *a == NONE || v > *m {
                *m = v;
                *a = e as u32;
            }
        }
    }
    // the zones
    let scale = T::of_f64(ZONE_SCALE);
    for (k, zone) in obs.zones.iter().enumerate() {
        let z = &mut w.x[xp.zones + k * dc..xp.zones + (k + 1) * dc];
        for &card in zone {
            if card != NO_CARD {
                add(z, cards.c(card));
            }
        }
        for a in z.iter_mut() {
            *a = *a * scale;
        }
    }
    // the known cards, summed per owner
    let wk = &pr[ly.range(WK)];
    w.hk.clear();
    w.hk.resize(obs.known.len() * dk, T::ZERO);
    for (i, kc) in obs.known.iter().enumerate() {
        let h = &mut w.hk[i * dk..(i + 1) * dk];
        h.copy_from_slice(&pr[ly.range(BK)]);
        if kc.card != NO_CARD {
            add(h, cards.tab(P_KNOWN, kc.card));
        }
        add_rows_f32(h, &known_nums(kc), &wk[kp.nums * dk..], dk);
        if kc.entity != NO_ENTITY {
            let e = usize::from(kc.entity);
            add_rows(h, &w.he[e * de..(e + 1) * de], &wk[kp.entity * dk..], dk);
        }
        relu_in_place(h);
        let side = usize::from(!kc.mine);
        add(&mut w.x[xp.known + side * dk..xp.known + (side + 1) * dk], h);
    }
    // the pending abilities: the bag (summed), then the one resolving (its own slot)
    let wq = &pr[ly.range(WQ)];
    let eh = &pr[ly.range(EH)];
    let n_pend = obs.pending.len() + usize::from(obs.resolving.is_some());
    w.hq.clear();
    w.hq.resize(n_pend * dq, T::ZERO);
    for (i, pd) in obs.pending.iter().chain(obs.resolving.iter()).enumerate() {
        let h = &mut w.hq[i * dq..(i + 1) * dq];
        h.copy_from_slice(&pr[ly.range(BQ)]);
        if let Some(row) = cards.ability(pd.card, pd.ability) {
            add_rows(h, cards.e_a(row), &wq[qp.ability * dq..], dq);
        } else if let Some(t) = cards.keyword_token(pd.ability, pd.keyword) {
            add_rows(h, &eh[t * dt..(t + 1) * dt], &wq[qp.ability * dq..], dq);
        }
        if pd.card != NO_CARD {
            add(h, cards.tab(P_PEND, pd.card));
        }
        if pd.mine {
            add(h, &wq[qp.mine * dq..(qp.mine + 1) * dq]);
        }
        if pd.source != NO_ENTITY {
            let s = usize::from(pd.source);
            add_rows(h, &w.he[s * de..(s + 1) * de], &wq[qp.source * dq..], dq);
        }
        if pd.subject != NO_CARD {
            add(h, cards.tab(P_SUBJ, pd.subject));
        }
        if pd.subject_entity != NO_ENTITY {
            let s = usize::from(pd.subject_entity);
            add_rows(h, &w.he[s * de..(s + 1) * de], &wq[qp.subject_entity * dq..], dq);
        }
        relu_in_place(h);
        let at = if i < obs.pending.len() { xp.bag } else { xp.resolving };
        add(&mut w.x[at..at + dq], h);
    }
    // the picks: each one's order, role, card and copy through the pick layer, summed
    let wpk = &pr[ly.range(WPK)];
    w.hp.clear();
    w.hp.resize(obs.picked.len() * dpk, T::ZERO);
    for (i, pk) in obs.picked.iter().enumerate() {
        let h = &mut w.hp[i * dpk..(i + 1) * dpk];
        h.copy_from_slice(&pr[ly.range(BPK)]);
        let (o, r) = (pp.order + order_slot(pk.order), pp.role + usize::from(pk.role));
        add(h, &wpk[o * dpk..(o + 1) * dpk]);
        add(h, &wpk[r * dpk..(r + 1) * dpk]);
        if pk.card != NO_CARD {
            add(h, cards.tab(P_PICK, pk.card));
        }
        if pk.entity != NO_ENTITY {
            let e = usize::from(pk.entity);
            add_rows(h, &w.he[e * de..(e + 1) * de], &wpk[pp.entity * dpk..], dpk);
        }
        relu_in_place(h);
        add(&mut w.x[xp.picked..xp.picked + dpk], h);
    }
    // the trunk
    let w1 = &pr[ly.range(W1)];
    w.h1.clear();
    w.h1.extend_from_slice(&pr[ly.range(B1)]);
    add_rows(&mut w.h1, &w.x, w1, h1n);
    if cfg.effect_vocab>0 { add_rows(&mut w.h1,&w.hfg,&pr[ly.range(WFXG)],h1n); }
    w.nz1.clear();
    for j in 0..h1n {
        let h = w.h1[j].relu();
        w.h1[j] = h;
        if h > T::ZERO {
            w.nz1.push(j);
        }
    }
    let w2 = &pr[ly.range(W2)];
    w.h2.clear();
    w.h2.extend_from_slice(&pr[ly.range(B2)]);
    for &j in &w.nz1 {
        axpy(&mut w.h2, w.h1[j], &w2[j * h2n..(j + 1) * h2n]);
    }
    w.nz2.clear();
    for k in 0..h2n {
        let h = w.h2[k].relu();
        w.h2[k] = h;
        if h > T::ZERO {
            w.nz2.push(k);
        }
    }
    let wv = &pr[ly.range(WV)];
    let mut vp = pr[ly.range(BV)][0];
    for &k in &w.nz2 {
        vp += wv[k] * w.h2[k];
    }
    let v = vp.tanh();
    // the policy: the trunk's part, then each move's
    let uh = &pr[ly.range(UH)];
    w.u.clear();
    w.u.extend_from_slice(&pr[ly.range(BP)]);
    for &k in &w.nz2 {
        axpy(&mut w.u, w.h2[k], &uh[k * p..(k + 1) * p]);
    }
    let um = &pr[ly.range(UM)];
    let wp = &pr[ly.range(WP)];
    w.pre.clear();
    w.pre.resize(moves.len() * p, T::ZERO);
    w.logit.clear();
    for (t, m) in moves.iter().enumerate() {
        let pre = &mut w.pre[t * p..(t + 1) * p];
        pre.copy_from_slice(&w.u);
        let k = usize::from(m.kind);
        add(pre, &um[k * p..(k + 1) * p]);
        for (s, &card) in m.cards.iter().enumerate() {
            if card != NO_CARD {
                add(pre, cards.tab(P_SLOT + s, card));
            }
        }
        add_rows_f32(pre, &m.nums[..cfg.numeric_move_nums()], &um[mp.nums * p..], p);
        for (e, part) in [(m.actor, mp.actor), (m.target, mp.target)] {
            if e != NO_ENTITY {
                let e = usize::from(e);
                add_rows(pre, &w.he[e * de..(e + 1) * de], &um[part * p..], p);
            }
        }
        if cfg.moves_version() == super::MOVES_V6 {
            for (role,e) in super::v6_participants(m) {
                add_rows(pre, &w.he[e*de..(e+1)*de], &um[(mp.roles+role*de)*p..],p);
            }
        }
        let mut l = T::ZERO;
        for (a, &q) in pre.iter().zip(wp) {
            l += a.relu() * q;
        }
        w.logit.push(l);
    }
    v
}

/// One training decision: the forward pass, the statistics (added to `sums`), and with `back` the backward pass, added
/// to the gradients and the card gradients.
#[allow(clippy::too_many_arguments)]
fn example_pass<T: Real, D: Decision>(net: &CardNet<T>, cards: &Cards<T>, ex: &D, nb: usize, q_weight: f64, value_weight: f64,
                                      w: &mut Work<T>, sums: &mut [f64; 5], back: Option<(&Prep<T>, &mut [T], &mut CardGrads<T>)>) {
    let (obs, moves) = (ex.obs(), ex.moves());
    let nm = moves.len();
    assert!(nm > 0, "a training decision without moves");
    assert_eq!(ex.n_visits(), nm, "{} visit counts for {nm} moves", ex.n_visits());
    let total: f32 = (0..nm).map(|m| ex.visits(m)).sum();
    assert!(total > 0.0, "a training decision without visits");
    let v = forward_one(net, cards, obs, moves, w);
    // the targets, as crate::az_train `Data::fill_batch` makes them (in float32)
    w.pi.clear();
    w.pi.extend((0..nm).map(|m| T::of_f32(ex.visits(m) / total)));
    let (qz, qq) = ((1.0 - q_weight) as f32, q_weight as f32);
    let zt = T::of_f32(if q_weight != 0.0 { qz * ex.z() + qq * ex.q() } else { ex.z() });
    // softmax over the decision's moves
    let mx = w.logit.iter().copied().fold(w.logit[0], |a, b| if b > a { b } else { a });
    w.prob.clear();
    let mut tot = T::ZERO;
    for &l in &w.logit {
        let e = (l - mx).exp();
        w.prob.push(e);
        tot += e;
    }
    for q in w.prob.iter_mut() {
        *q = *q / tot;
    }
    // the statistics (crate::az_train `run`)
    let dz = (v - zt).f64();
    sums[0] += dz * dz;
    let (mut best_pi, mut at) = (w.pi[0], 0usize);
    let mut maxp = w.prob[0];
    for t in 0..nm {
        let (pp, pt) = (w.prob[t].f64(), w.pi[t].f64());
        sums[1] -= pt * pp.max(1e-12).ln();
        sums[2] -= pp * pp.max(1e-12).ln();
        sums[3] -= pt * pt.max(1e-12).ln();
        if w.pi[t] > best_pi {
            best_pi = w.pi[t];
            at = t;
        }
        if w.prob[t] > maxp {
            maxp = w.prob[t];
        }
    }
    if w.prob[at] == maxp {
        sums[4] += 1.0;
    }
    let Some((prep, g, cg)) = back else { return };
    backward_one(net, prep, cards, obs, moves, v, zt, nb, value_weight, w, g, cg);
}

/// The backward pass of one decision, after `forward_one` and the softmax (`w.prob`, `w.pi`).
#[allow(clippy::too_many_arguments)]
fn backward_one<T: Real>(net: &CardNet<T>, prep: &Prep<T>, cards: &Cards<T>, obs: &Obs, moves: &[MoveObs], v: T, zt: T, nb: usize,
                         value_weight: f64, w: &mut Work<T>, g: &mut [T], cg: &mut CardGrads<T>) {
    let cfg = &net.cfg;
    let (dt, dc, de, dk, dq, dpk, h1n, h2n, p, ns) =
        (cfg.d_tok, cfg.d_card, cfg.d_ent, cfg.d_known, cfg.d_pend, cfg.d_pick, cfg.h1, cfg.h2, cfg.p, cfg.n_scalars);
    let (ep, kp, qp, pp, xp, mp) = (cfg.ent_parts(), cfg.known_parts(), cfg.pend_parts(), cfg.pick_parts(), cfg.x_parts(), cfg.move_parts());
    let (pr, ly) = (&net.params, &net.layout);
    let o = &ly.off;
    let ents = &obs.entities;
    let nb_t = T::of_f64(nb as f64);
    let wp = &pr[ly.range(WP)];
    let md = mp.len;
    w.dhe.clear();
    w.dhe.resize(ents.len() * de, T::ZERO);
    // the policy: dlogit = (p - pi) / B
    w.du.clear();
    w.du.resize(p, T::ZERO);
    w.dpre.resize(p, T::ZERO);
    for (t, m) in moves.iter().enumerate() {
        let dl = (w.prob[t] - w.pi[t]) / nb_t;
        let pre = &w.pre[t * p..(t + 1) * p];
        for q in 0..p {
            g[o[WP] + q] += pre[q].relu() * dl;
            w.dpre[q] = if pre[q] > T::ZERO { dl * wp[q] } else { T::ZERO };
        }
        let k = usize::from(m.kind);
        add(&mut g[o[UM] + k * p..o[UM] + (k + 1) * p], &w.dpre);
        for (s, &card) in m.cards.iter().enumerate() {
            if card != NO_CARD {
                add(cg.dtab_mut(P_SLOT + s, cards.l(card)), &w.dpre);
            }
        }
        grad_rows_f32(&mut g[o[UM] + mp.nums * p..], &m.nums[..cfg.numeric_move_nums()], &w.dpre, p);
        for (e, part) in [(m.actor, mp.actor), (m.target, mp.target)] {
            if e != NO_ENTITY {
                let e = usize::from(e);
                grad_rows(&mut g[o[UM] + part * p..], &w.he[e * de..(e + 1) * de], &w.dpre, p);
                back_rows(&mut w.dhe[e * de..(e + 1) * de], &w.dpre, &prep.t[UM], md, part);
            }
        }
        if cfg.moves_version() == super::MOVES_V6 {
            for (role,e) in super::v6_participants(m) {
                let part=mp.roles+role*de;
                grad_rows(&mut g[o[UM]+part*p..],&w.he[e*de..(e+1)*de],&w.dpre,p);
                back_rows(&mut w.dhe[e*de..(e+1)*de],&w.dpre,&prep.t[UM],md,part);
            }
        }
        add(&mut w.du, &w.dpre);
    }
    add(&mut g[o[BP]..o[BP] + p], &w.du);
    for &k in &w.nz2 {
        axpy(&mut g[o[UH] + k * p..o[UH] + (k + 1) * p], w.h2[k], &w.du);
    }
    // dh2 = U_h^T du
    w.dh2.clear();
    w.dh2.resize(h2n, T::ZERO);
    back_rows(&mut w.dh2, &w.du, &prep.t[UH], h2n, 0);
    // the value: d/dvp of value_weight * mean (v - target)^2
    let cv = T::of_f64(2.0 * value_weight / nb as f64);
    let dvp = cv * (v - zt) * (T::ONE - v * v);
    g[o[BV]] += dvp;
    let wv = &pr[ly.range(WV)];
    w.da2.clear();
    w.da2.resize(h2n, T::ZERO);
    for &k in &w.nz2 {
        g[o[WV] + k] += w.h2[k] * dvp;
        w.da2[k] = w.dh2[k] + dvp * wv[k];
    }
    // layer 2 (da2 is 0 where h2 is)
    add(&mut g[o[B2]..o[B2] + h2n], &w.da2);
    for &j in &w.nz1 {
        axpy(&mut g[o[W2] + j * h2n..o[W2] + (j + 1) * h2n], w.h1[j], &w.da2);
    }
    // layer 1: da1 = W2^T da2 where h1 > 0
    w.da1.clear();
    w.da1.resize(h1n, T::ZERO);
    for &k in &w.nz2 {
        if w.da2[k] != T::ZERO {
            axpy(&mut w.da1, w.da2[k], &prep.t[W2][k * h1n..(k + 1) * h1n]);
        }
    }
    for (d, &h) in w.da1.iter_mut().zip(&w.h1) {
        if h <= T::ZERO {
            *d = T::ZERO;
        }
    }
    add(&mut g[o[B1]..o[B1] + h1n], &w.da1);
    grad_rows(&mut g[o[W1]..o[W1] + xp.len * h1n], &w.x, &w.da1, h1n);
    // the gradient of x past the scalars: W1^T da1 (dx[i - ns] for input i)
    w.dx.clear();
    w.dx.resize(xp.len - ns, T::ZERO);
    back_rows(&mut w.dx, &w.da1, &prep.t[W1], xp.len, ns);
    let dx = |part: usize| part - ns;
    // the pools: the side's sum gradient to each entity, the max gradient to the entity holding it
    for (e, ent) in ents.iter().enumerate() {
        let side = usize::from(!ent.mine);
        let base = dx(xp.pools) + 2 * side * de;
        let arg = &w.arg[side * de..(side + 1) * de];
        for j in 0..de {
            let mut d = w.dx[base + j];
            if arg[j] == e as u32 {
                d += w.dx[base + de + j];
            }
            w.dhe[e * de + j] += d;
        }
    }
    // the zones: each card of zone k gets ZONE_SCALE * dz_k
    let scale = T::of_f64(ZONE_SCALE);
    w.d.resize(dc.max(de).max(dk).max(dq).max(dpk), T::ZERO);
    for (k, zone) in obs.zones.iter().enumerate() {
        let base = dx(xp.zones) + k * dc;
        for j in 0..dc {
            w.d[j] = w.dx[base + j] * scale;
        }
        for &card in zone {
            if card != NO_CARD {
                add(cg.dc_mut(cards.l(card)), &w.d[..dc]);
            }
        }
    }
    // the picks
    for (i, pk) in obs.picked.iter().enumerate() {
        let base = dx(xp.picked);
        let h = &w.hp[i * dpk..(i + 1) * dpk];
        for j in 0..dpk {
            w.d[j] = if h[j] > T::ZERO { w.dx[base + j] } else { T::ZERO };
        }
        let d = &w.d[..dpk];
        add(&mut g[o[BPK]..o[BPK] + dpk], d);
        let (or, rr) = (pp.order + order_slot(pk.order), pp.role + usize::from(pk.role));
        add(&mut g[o[WPK] + or * dpk..o[WPK] + (or + 1) * dpk], d);
        add(&mut g[o[WPK] + rr * dpk..o[WPK] + (rr + 1) * dpk], d);
        if pk.card != NO_CARD {
            add(cg.dtab_mut(P_PICK, cards.l(pk.card)), d);
        }
        if pk.entity != NO_ENTITY {
            let e = usize::from(pk.entity);
            grad_rows(&mut g[o[WPK] + pp.entity * dpk..], &w.he[e * de..(e + 1) * de], d, dpk);
            back_rows(&mut w.dhe[e * de..(e + 1) * de], d, &prep.t[WPK], pp.len, pp.entity);
        }
    }
    // the known cards
    for (i, kc) in obs.known.iter().enumerate() {
        let side = usize::from(!kc.mine);
        let base = dx(xp.known) + side * dk;
        let h = &w.hk[i * dk..(i + 1) * dk];
        for j in 0..dk {
            w.d[j] = if h[j] > T::ZERO { w.dx[base + j] } else { T::ZERO };
        }
        let d = &w.d[..dk];
        add(&mut g[o[BK]..o[BK] + dk], d);
        grad_rows_f32(&mut g[o[WK] + kp.nums * dk..], &known_nums(kc), d, dk);
        if kc.card != NO_CARD {
            add(cg.dtab_mut(P_KNOWN, cards.l(kc.card)), d);
        }
        if kc.entity != NO_ENTITY {
            let e = usize::from(kc.entity);
            grad_rows(&mut g[o[WK] + kp.entity * dk..], &w.he[e * de..(e + 1) * de], d, dk);
            back_rows(&mut w.dhe[e * de..(e + 1) * de], d, &prep.t[WK], kp.len, kp.entity);
        }
    }
    // the pending abilities
    for (i, pd) in obs.pending.iter().chain(obs.resolving.iter()).enumerate() {
        let base = dx(if i < obs.pending.len() { xp.bag } else { xp.resolving });
        let h = &w.hq[i * dq..(i + 1) * dq];
        for j in 0..dq {
            w.d[j] = if h[j] > T::ZERO { w.dx[base + j] } else { T::ZERO };
        }
        let d = &w.d[..dq];
        add(&mut g[o[BQ]..o[BQ] + dq], d);
        if let Some(row) = cards.ability(pd.card, pd.ability) {
            grad_rows(&mut g[o[WQ] + qp.ability * dq..], cards.e_a(row), d, dq);
            back_rows(cg.dab_mut(row), d, &prep.t[WQ], qp.len, qp.ability);
        } else if let Some(t) = cards.keyword_token(pd.ability, pd.keyword) {
            // the keyword's header token embedding E_h[kw=<keyword>], read in place of an e_a
            let eh = &pr[ly.range(EH)];
            grad_rows(&mut g[o[WQ] + qp.ability * dq..], &eh[t * dt..(t + 1) * dt], d, dq);
            back_rows(&mut g[o[EH] + t * dt..o[EH] + (t + 1) * dt], d, &prep.t[WQ], qp.len, qp.ability);
        }
        if pd.card != NO_CARD {
            add(cg.dtab_mut(P_PEND, cards.l(pd.card)), d);
        }
        if pd.mine {
            add(&mut g[o[WQ] + qp.mine * dq..o[WQ] + (qp.mine + 1) * dq], d);
        }
        for (e, part) in [(pd.source, qp.source), (pd.subject_entity, qp.subject_entity)] {
            if e != NO_ENTITY {
                let e = usize::from(e);
                grad_rows(&mut g[o[WQ] + part * dq..], &w.he[e * de..(e + 1) * de], d, dq);
                back_rows(&mut w.dhe[e * de..(e + 1) * de], d, &prep.t[WQ], qp.len, part);
            }
        }
        if pd.subject != NO_CARD {
            add(cg.dtab_mut(P_SUBJ, cards.l(pd.subject)), d);
        }
    }
    if cfg.effect_vocab>0 { effect_backward(net,prep,cards,obs,w,g,cg); }
    // the entities, with every gradient their encodings received (pools, picks, pending abilities, moves)
    for (e, ent) in ents.iter().enumerate() {
        let h = &w.he[e * de..(e + 1) * de];
        for j in 0..de {
            w.d[j] = if h[j] > T::ZERO { w.dhe[e * de + j] } else { T::ZERO };
        }
        let d = &w.d[..de];
        add(&mut g[o[BE]..o[BE] + de], d);
        grad_rows_f32(&mut g[o[WE] + ep.dyn_ * de..], &ent.dyn_, d, de);
        if ent.card != NO_CARD {
            add(cg.dtab_mut(P_ENT, cards.l(ent.card)), d);
        }
        for &u in &ent.under {
            if u != NO_CARD {
                add(cg.dtab_mut(P_UNDER, cards.l(u)), d);
            }
        }
        if ent.at != NO_ENTITY {
            let loc = &ents[usize::from(ent.at)];
            grad_rows_f32(&mut g[o[WE] + ep.loc_dyn * de..], &loc.dyn_, d, de);
            if loc.card != NO_CARD {
                add(cg.dtab_mut(P_LOC, cards.l(loc.card)), d);
            }
        }
    }
}

/// The batch's card gradients back through the products (into those layers' weights and the embeddings), then through
/// the card reader into W_c, W_a and the token embeddings of the batch's cards (the token reader), or their leaves'
/// encodings and residual rows, then through the leaf and segment layers into the part embeddings (the parts reader); a
/// pending ability's gradient joins its e_a's.
fn card_backward<T: Real>(net: &CardNet<T>, prep: &Prep<T>, tokens: &CardTokens, cards: &Cards<T>, cg: &mut CardGrads<T>, g: &mut [T]) {
    let cfg = &net.cfg;
    let (dt, dc, ci) = (cfg.d_tok, cfg.d_card, cfg.card_in());
    let ly = &net.layout;
    let o = &ly.off;
    let mut dpre = vec![T::ZERO; dc];
    let mut du = vec![T::ZERO; ci];
    let mut dpa = vec![T::ZERO; dt];
    let mut dsa = vec![T::ZERO; dt];
    // the parts reader: the gradient of each leaf encoding the batch computed, summed over every ability that holds it
    let parts = tokens.parts.as_deref();
    let mut dh = vec![T::ZERO; cards.leaf.as_ref().map_or(0, |e| e.ids.len() * dt)];
    for l in 0..cards.n {
        let i = cards.ids[l];
        let c = &cards.c[l * dc..(l + 1) * dc];
        let dcl = &mut cg.dc[l * dc..(l + 1) * dc];
        for (k, pd) in cards.prods.iter().enumerate() {
            if cards.roles[l] & (1 << k) == 0 {
                continue;
            }
            let d = &cg.dtabs[k][l * pd.n..(l + 1) * pd.n];
            let at = o[pd.array] + pd.row0 * pd.n;
            grad_rows(&mut g[at..at + dc * pd.n], c, d, pd.n);
            back_rows(dcl, d, &prep.t[pd.array], ly.dims[pd.array].0, pd.row0);
        }
        // the card layer
        for ((dp, &dv), &cv) in dpre.iter_mut().zip(dcl.iter()).zip(c) {
            *dp = if cv > T::ZERO { dv } else { T::ZERO };
        }
        add(&mut g[o[BC]..o[BC] + dc], &dpre);
        grad_rows(&mut g[o[WC]..o[WC] + ci * dc], &cards.u[l * ci..(l + 1) * ci], &dpre, dc);
        du.fill(T::ZERO);
        back_rows(&mut du, &dpre, &prep.t[WC], ci, 0);
        // the header tokens get d e_h
        for &t in &tokens.header[i] {
            let t = t as usize;
            add(&mut g[o[EH] + t * dt..o[EH] + (t + 1) * dt], &du[..dt]);
        }
        // each ability gets d sum_a e_a and what a pending ability sent it, through its layer, into its tokens
        for (a, toks) in tokens.abilities[i].iter().enumerate() {
            let row = cards.ab_start[l] + a;
            let (sa, ea) = (&cards.s_a[row * dt..(row + 1) * dt], &cards.e_a[row * dt..(row + 1) * dt]);
            let direct = &cg.dab[row * dt..(row + 1) * dt];
            for (j, d) in dpa.iter_mut().enumerate() {
                *d = if ea[j] > T::ZERO { du[dt + j] + direct[j] } else { T::ZERO };
            }
            add(&mut g[o[BA]..o[BA] + dt], &dpa);
            grad_rows(&mut g[o[WA]..o[WA] + dt * dt], sa, &dpa, dt);
            dsa.fill(T::ZERO);
            back_rows(&mut dsa, &dpa, &prep.t[WA], dt, 0);
            match &cards.leaf {
                None => {
                    for &t in toks {
                        let t = t as usize;
                        add(&mut g[o[EA] + t * dt..o[EA] + (t + 1) * dt], &dsa);
                    }
                }
                Some(enc) => {
                    let parts = parts.expect("checked: the parts table");
                    for &lf in &parts.abilities[i][a] {
                        let r = enc.row(lf);
                        add(&mut dh[r * dt..(r + 1) * dt], &dsa);
                        if cards.keep[l] {
                            let t = parts.leaves[lf as usize].token as usize;
                            add(&mut g[o[EFULL] + t * dt..o[EFULL] + (t + 1) * dt], &dsa);
                        }
                    }
                }
            }
        }
    }
    if let (Some(enc), Reader::Parts(pr)) = (&cards.leaf, &net.reader) {
        enc.backward(net, pr, prep, parts.expect("checked: the parts table"), &dh, g);
    }
}

/// The parts reader's encodings of some distinct leaves of the parts table (module notes), computed once for a training
/// batch or for the inference tables: each needed segment's input [E_verb; E_quant; E_pos; E_branch] and
/// s = relu(W_s . + b_s), each leaf's input [s_0; s_1; s_2; s_3; E_role; E_attr; E_value; NUM_SCALE num] (empty slots
/// and a missing number zero) and h = relu(W_l . + b_l).
struct LeafEnc<T> {
    /// Distinct leaf -> its row here + 1 (0: not computed).
    local: Vec<u32>,
    /// Row -> distinct leaf.
    ids: Vec<u32>,
    /// Distinct segment -> its row here + 1, and row -> segment.
    seg_local: Vec<u32>,
    seg_ids: Vec<u32>,
    dt: usize,
    /// Each segment's input and encoding, [segments][4 d_part], [segments][d_seg].
    sx: Vec<T>,
    s: Vec<T>,
    /// Each leaf's input and encoding, [leaves][leaf_in], [leaves][d_tok].
    x: Vec<T>,
    h: Vec<T>,
}

impl<T: Real> LeafEnc<T> {
    /// The encodings of the leaves of `cards`' abilities.
    fn build(net: &CardNet<T>, pr: &PartsReader, parts: &CardParts, cards: impl Iterator<Item = usize>) -> LeafEnc<T> {
        let (dp, ds, dt, li) = (pr.d_part, pr.d_seg, net.cfg.d_tok, pr.leaf_in());
        let mut local = vec![0u32; parts.leaves.len()];
        let mut ids = Vec::new();
        for i in cards {
            for &l in parts.abilities[i].iter().flatten() {
                if local[l as usize] == 0 {
                    ids.push(l);
                    local[l as usize] = ids.len() as u32;
                }
            }
        }
        let mut seg_local = vec![0u32; parts.segs.len()];
        let mut seg_ids = Vec::new();
        for &l in &ids {
            let leaf = &parts.leaves[l as usize];
            for &sg in &leaf.seg[..usize::from(leaf.n_seg)] {
                if seg_local[sg as usize] == 0 {
                    seg_ids.push(sg);
                    seg_local[sg as usize] = seg_ids.len() as u32;
                }
            }
        }
        let (prm, ly) = (&net.params, &net.layout);
        let emb = |k: usize, row: u32| &prm[ly.range(k)][row as usize * dp..(row as usize + 1) * dp];
        let (ws, bs) = (&prm[ly.range(WS)], &prm[ly.range(BS)]);
        let mut sx = vec![T::ZERO; seg_ids.len() * 4 * dp];
        let mut s = vec![T::ZERO; seg_ids.len() * ds];
        for (j, &sg) in seg_ids.iter().enumerate() {
            let four = parts.segs[sg as usize];
            let xin = &mut sx[j * 4 * dp..(j + 1) * 4 * dp];
            for p in 0..4 {
                xin[p * dp..(p + 1) * dp].copy_from_slice(emb(PART_ARRAYS[p], four[p]));
            }
            let out = &mut s[j * ds..(j + 1) * ds];
            out.copy_from_slice(bs);
            add_rows(out, xin, ws, ds);
            relu_in_place(out);
        }
        let (wl, bl) = (&prm[ly.range(WL)], &prm[ly.range(BL)]);
        let mut x = vec![T::ZERO; ids.len() * li];
        let mut h = vec![T::ZERO; ids.len() * dt];
        let o = MAX_SEG * ds;
        for (j, &l) in ids.iter().enumerate() {
            let leaf = &parts.leaves[l as usize];
            let xin = &mut x[j * li..(j + 1) * li];
            for (k, &sg) in leaf.seg[..usize::from(leaf.n_seg)].iter().enumerate() {
                let r = seg_local[sg as usize] as usize - 1;
                xin[k * ds..(k + 1) * ds].copy_from_slice(&s[r * ds..(r + 1) * ds]);
            }
            for (p, row) in [leaf.role, leaf.attr, leaf.value].into_iter().enumerate() {
                xin[o + p * dp..o + (p + 1) * dp].copy_from_slice(emb(PART_ARRAYS[4 + p], row));
            }
            xin[o + 3 * dp] = if leaf.has_num { T::of_f64(f64::from(leaf.num) * NUM_SCALE) } else { T::ZERO };
            let out = &mut h[j * dt..(j + 1) * dt];
            out.copy_from_slice(bl);
            add_rows(out, xin, wl, dt);
            relu_in_place(out);
        }
        LeafEnc { local, ids, seg_local, seg_ids, dt, sx, s, x, h }
    }

    /// The row of leaf `l` (computed).
    #[inline]
    fn row(&self, l: u32) -> usize {
        let r = self.local[l as usize];
        debug_assert!(r != 0, "leaf {l} was not encoded");
        r as usize - 1
    }

    /// Leaf `l`'s encoding h.
    #[inline]
    fn h(&self, l: u32) -> &[T] {
        let r = self.row(l);
        &self.h[r * self.dt..(r + 1) * self.dt]
    }

    /// `dh` (the gradient of each row's h, [leaves][d_tok]) back through the leaf layer into W_l, b_l and the role,
    /// attribute and value embeddings, and through each segment into W_s, b_s and the verb, quantifier, position and
    /// branch embeddings.
    fn backward(&self, net: &CardNet<T>, pr: &PartsReader, prep: &Prep<T>, parts: &CardParts, dh: &[T], g: &mut [T]) {
        let (dp, ds, dt, li) = (pr.d_part, pr.d_seg, self.dt, pr.leaf_in());
        let o = &net.layout.off;
        let base = MAX_SEG * ds;
        let mut d_s = vec![T::ZERO; self.seg_ids.len() * ds];
        let (mut dpre, mut dx) = (vec![T::ZERO; dt], vec![T::ZERO; li]);
        for (j, &l) in self.ids.iter().enumerate() {
            let (h, d) = (&self.h[j * dt..(j + 1) * dt], &dh[j * dt..(j + 1) * dt]);
            let mut any = false;
            for k in 0..dt {
                dpre[k] = if h[k] > T::ZERO { d[k] } else { T::ZERO };
                any |= dpre[k] != T::ZERO;
            }
            if !any {
                continue;
            }
            add(&mut g[o[BL]..o[BL] + dt], &dpre);
            grad_rows(&mut g[o[WL]..o[WL] + li * dt], &self.x[j * li..(j + 1) * li], &dpre, dt);
            dx.fill(T::ZERO);
            back_rows(&mut dx, &dpre, &prep.t[WL], li, 0);
            let leaf = &parts.leaves[l as usize];
            for (k, &sg) in leaf.seg[..usize::from(leaf.n_seg)].iter().enumerate() {
                let r = self.seg_local[sg as usize] as usize - 1;
                add(&mut d_s[r * ds..(r + 1) * ds], &dx[k * ds..(k + 1) * ds]);
            }
            for (p, row) in [leaf.role, leaf.attr, leaf.value].into_iter().enumerate() {
                let at = o[PART_ARRAYS[4 + p]] + row as usize * dp;
                add(&mut g[at..at + dp], &dx[base + p * dp..base + (p + 1) * dp]);
            }
        }
        let si = pr.seg_in();
        let (mut dps, mut dsx) = (vec![T::ZERO; ds], vec![T::ZERO; si]);
        for (j, &sg) in self.seg_ids.iter().enumerate() {
            let (s, d) = (&self.s[j * ds..(j + 1) * ds], &d_s[j * ds..(j + 1) * ds]);
            let mut any = false;
            for k in 0..ds {
                dps[k] = if s[k] > T::ZERO { d[k] } else { T::ZERO };
                any |= dps[k] != T::ZERO;
            }
            if !any {
                continue;
            }
            add(&mut g[o[BS]..o[BS] + ds], &dps);
            grad_rows(&mut g[o[WS]..o[WS] + si * ds], &self.sx[j * si..(j + 1) * si], &dps, ds);
            dsx.fill(T::ZERO);
            back_rows(&mut dsx, &dps, &prep.t[WS], si, 0);
            let four = parts.segs[sg as usize];
            for p in 0..4 {
                let at = o[PART_ARRAYS[p]] + four[p] as usize * dp;
                add(&mut g[at..at + dp], &dsx[p * dp..(p + 1) * dp]);
            }
        }
    }
}

/// A training batch's residual drop (docs/CARDNET.md 9.1): each card's whole residual (every E_full row its leaves add)
/// is left out of this batch with probability `p`, independently per card, decided by `salt` (a fresh value per batch
/// from the trainer's own stream).
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ResidualDrop {
    pub p: f64,
    pub salt: u64,
}

impl ResidualDrop {
    /// Whether card `card` (a row of the card token table) loses its residual in this batch.
    pub fn dropped(&self, card: usize) -> bool {
        if self.p <= 0.0 {
            return false;
        }
        // splitmix64 of the salt and the card: a uniform draw per (batch, card)
        let mut z = self.salt ^ (card as u64 + 1).wrapping_mul(0x9E37_79B9_7F4A_7C15);
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^= z >> 31;
        ((z >> 11) as f64) / ((1u64 << 53) as f64) < self.p
    }
}

// ------------------------------------------------------------------ Adam and training
/// Adam with L2 weight decay added to the gradients of the `DECAYED` arrays (W_s and W_l too): crate::az_train `Adam`'s
/// arithmetic (float32, numpy's casts of the Python constants, Python's order of operations) over the one parameter
/// vector. The parts reader's residual E_full has its own decay (`update_with`).
pub struct Adam {
    pub step: u32,
    m: Vec<f32>,
    v: Vec<f32>,
}

impl Adam {
    pub fn new(net: &CardNet) -> Adam {
        Adam { step: 0, m: vec![0.0; net.params.len()], v: vec![0.0; net.params.len()] }
    }

    /// One update with gradients `g` (changed: the weight decay is added to them, as az_train does).
    pub fn update(&mut self, net: &mut CardNet, g: &mut [f32], lr: f64, wd: f64) {
        self.update_with(net, g, lr, wd, 0.0);
    }

    /// `update`, and the residual E_full (the parts reader's; no other array) decayed by `residual_decay`: each value
    /// shrinks by lr * residual_decay * itself a step, decoupled from its gradient (AdamW's form). Inside Adam's
    /// normalisation an L2 term would pull every row a batch lacks towards zero by about lr a step whatever the decay,
    /// so the decay would be on or off rather than a strength. The other arrays' arithmetic is `update`'s, unchanged.
    pub fn update_with(&mut self, net: &mut CardNet, g: &mut [f32], lr: f64, wd: f64, residual_decay: f64) {
        assert_eq!(g.len(), net.params.len(), "gradients of another network's size");
        const B1: f64 = 0.9;
        const B2: f64 = 0.999;
        const EPS: f64 = 1e-8;
        self.step += 1;
        let wdf = wd as f32;
        let c1 = (1.0 - B1.powf(f64::from(self.step))) as f32;
        let c2 = (1.0 - B2.powf(f64::from(self.step))) as f32;
        let (b1, omb1, b2, omb2) = (B1 as f32, (1.0 - B1) as f32, B2 as f32, (1.0 - B2) as f32);
        let (lrf, eps) = (lr as f32, EPS as f32);
        let shrink = (lr * residual_decay) as f32;
        for k in 0..N_ALL {
            let r = net.layout.range(k);
            let (p, gk) = (&mut net.params[r.clone()], &mut g[r.clone()]);
            if DECAYED_ALL[k] {
                for (gv, &pv) in gk.iter_mut().zip(p.iter()) {
                    *gv += wdf * pv;
                }
            }
            let decoupled = k == EFULL && residual_decay != 0.0;
            let (m, v) = (&mut self.m[r.clone()], &mut self.v[r]);
            for (((pi, mi), vi), &gi) in p.iter_mut().zip(m.iter_mut()).zip(v.iter_mut()).zip(gk.iter()) {
                *mi = b1 * *mi + omb1 * gi;
                *vi = b2 * *vi + omb2 * gi * gi;
                if decoupled {
                    *pi = *pi - lrf * (*mi / c1) / ((*vi / c2).sqrt() + eps) - shrink * *pi;
                } else {
                    *pi = *pi - lrf * (*mi / c1) / ((*vi / c2).sqrt() + eps);
                }
            }
        }
    }
}

/// The parts reader's residual settings for training (docs/CARDNET.md 9.1): `decay`, E_full's own decay
/// (`Adam::update_with`); `drop`, the chance that a card's whole residual is left out of a batch (`ResidualDrop`).
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct ResidualOpts {
    pub decay: f64,
    pub drop: f64,
}

impl ResidualOpts {
    /// Settings for `net`: an error for nonzero settings on a network without a residual, or a drop outside [0, 1].
    pub fn check(&self, net_reader: &Reader) -> Result<(), String> {
        if !(0.0..=1.0).contains(&self.drop) || !(self.decay >= 0.0) {
            return Err(format!("residual drop {} (0 to 1) and decay {} (0 or more)", self.drop, self.decay));
        }
        if matches!(net_reader, Reader::Tokens) && (self.drop != 0.0 || self.decay != 0.0) {
            return Err("residual decay and drop are for the parts reader; this network reads tokens".into());
        }
        Ok(())
    }
}

/// The stream a training run's residual drops are drawn from: its own, so the batches' draws are the same with or
/// without a drop.
pub const DROP_STREAM: u64 = 0x5245_5349_4455_414c;

impl ResidualOpts {
    /// The drop for the next batch, drawn from `rng` (None without a drop; nothing is drawn then).
    pub fn next_drop(&self, rng: &mut Pcg64) -> Option<ResidualDrop> {
        (self.drop > 0.0).then(|| ResidualDrop { p: self.drop, salt: rng.next_u64() })
    }
}

/// `train`'s settings (crate::az_train `TrainOpts`).
#[derive(Clone, Debug)]
pub struct TrainOpts {
    pub steps: usize,
    pub batch: usize,
    pub lr: f64,
    pub wd: f64,
    pub value_weight: f64,
    pub q_weight: f64,
    /// The batches' draws: `batch` decision ids a step from numpy's default_rng(seed) stream (`Pcg64::integers`).
    pub seed: u64,
    pub threads: usize,
}

/// Trains `net` in place on `decisions` (`Example`s or self-play records), `o.steps` Adam steps of `o.batch` decisions
/// drawn with replacement (as crate::az_train draws them), and returns the running averages of the batches'
/// statistics (0.98 old + 0.02 new, as az_train). `log` gets each step's number and statistics. Deterministic for a
/// seed and a thread count.
pub fn train<D: Decision>(net: &mut CardNet, adam: &mut Adam, tokens: &CardTokens, decisions: &[D], o: &TrainOpts,
                          log: &mut dyn FnMut(usize, &Stats)) -> Stats {
    train_with(net, adam, tokens, decisions, o, &ResidualOpts::default(), log)
}

/// `train` with the parts reader's residual settings `r`: each step's residual drop drawn from its own stream (seeded
/// from `o.seed` and `DROP_STREAM`), and E_full's decay in each Adam step.
pub fn train_with<D: Decision>(net: &mut CardNet, adam: &mut Adam, tokens: &CardTokens, decisions: &[D], o: &TrainOpts, r: &ResidualOpts,
                               log: &mut dyn FnMut(usize, &Stats)) -> Stats {
    assert!(!decisions.is_empty(), "no decisions to train on");
    if let Err(e) = r.check(&net.reader) {
        panic!("{e}");
    }
    let mut rng = Pcg64::from_seed(o.seed);
    let mut drop_rng = Pcg64::from_seed(o.seed ^ DROP_STREAM);
    let mut draws = vec![0u64; o.batch];
    let mut run: Option<[f64; 5]> = None;
    for step in 1..=o.steps {
        rng.integers(decisions.len() as u64, &mut draws);
        let batch: Vec<&D> = draws.iter().map(|&d| &decisions[d as usize]).collect();
        let drop = r.next_drop(&mut drop_rng);
        let (s, mut g) = net.loss_and_grads_with(tokens, &batch, o.q_weight, o.value_weight, o.threads, drop);
        adam.update_with(net, &mut g, o.lr, o.wd, r.decay);
        let vals = s.values();
        let mut r = run.unwrap_or(vals);
        for k in 0..5 {
            r[k] = 0.98 * r[k] + 0.02 * vals[k];
        }
        run = Some(r);
        log(step, &s);
    }
    Stats::from_values(run.unwrap_or([0.0; 5]))
}

// ------------------------------------------------------------------ inference
/// Where an evaluation's rows sit in the `CardNetEval` tables (cards = the card token table's rows, A = all cards'
/// abilities).
#[derive(Clone, Copy, Debug)]
struct EvalRows {
    /// The entity table: [cards: card part; cards: under part; cards: location-card part; n_dyn; n_dyn location].
    e_under: usize,
    e_loc: usize,
    e_dyn: usize,
    e_loc_dyn: usize,
    /// The known table: [cards: card part; KNOWN_NUMS; d_ent entity].
    k_nums: usize,
    k_entity: usize,
    /// The pending table: [A: ability part; KEYWORDS: keyword token part; cards: card part; mine; d_ent source; cards:
    /// subject part; d_ent subject].
    q_kw: usize,
    q_card: usize,
    q_mine: usize,
    q_source: usize,
    q_subject: usize,
    q_subject_entity: usize,
    /// The pick table: [PICK_ORDERS orders; PICK_ROLES roles; cards: card part; d_ent entity].
    p_card: usize,
    p_entity: usize,
    /// Layer 1: [n_scalars; 4 d_ent pools; n_zones * cards zone parts; 2 d_known; 2 d_pend; d_pick picks].
    x_zones: usize,
    x_known: usize,
    x_pend: usize,
    x_picked: usize,
    /// The policy: [n_kinds; MOVE_CARDS * cards slot parts; move_nums].
    m_nums: usize,
}

/// The network ready for a search: every product that depends only on a card precomputed for every card of the card
/// token table, so an evaluation computes only what depends on the position. Each layer is one table of rows
/// (`Blocks`, row layouts in `EvalRows`), and an evaluation adds the rows its inputs name, each scaled by the input's
/// value: a card counts once per copy; an entity encoding read by a pending ability or a pick enters as its nonzero
/// values; U_m's actor and target parts are applied once per entity the moves name (`act`, `tgt`).
pub struct CardNetEval {
    effect_net: Option<CardNet<f32>>,
    cfg: CardNetConfig,
    n_cards: usize,
    /// Every card's embedding, [cards][d_card].
    emb: Vec<f32>,
    /// Where card i's abilities start in the pending table ([cards + 1]).
    ab0: Vec<usize>,
    rows: EvalRows,
    ent: Blocks,
    be: Vec<f32>,
    known: Blocks,
    bk: Vec<f32>,
    pend: Blocks,
    bq: Vec<f32>,
    /// By `KEYWORDS` index: whether the card token table has the keyword's header token (its pending table row).
    kw_rows: [bool; KEYWORDS.len()],
    pick: Blocks,
    bpk: Vec<f32>,
    l1: Blocks,
    b1: Vec<f32>,
    w2: Blocks,
    b2: Vec<f32>,
    /// w_v, zero-padded to whole blocks.
    wv: Vec<f32>,
    bv: f32,
    uh: Blocks,
    bp: Vec<f32>,
    pol: Blocks,
    act: Blocks,
    tgt: Blocks,
    roles: Vec<Blocks>,
    zero_p: Vec<f32>,
    /// w_p, zero-padded to whole blocks (`Blocks::relu_dot` reads whole blocks).
    wp: Vec<f32>,
}

/// Work space for `CardNetEval::evaluate_with`.
#[derive(Default)]
pub struct EvalScratch {
    nz: Entries,
    hf: Vec<f32>,
    hfg: Vec<f32>,
    /// Each entity's encoding, [entities][d_ent].
    he: Vec<f32>,
    h: Vec<f32>,
    pools: Vec<f32>,
    kpool: Vec<f32>,
    /// The bag's sum, then the resolving ability's encoding: [2][d_pend].
    pend: Vec<f32>,
    /// The picks' sum, [d_pick].
    pick: Vec<f32>,
    h1: Vec<f32>,
    h2: Vec<f32>,
    u: Vec<f32>,
    /// U_m's actor and target parts times the encoding of each entity a move names, [entities][p], and which are made
    /// (bit 1: actor, bit 2: target).
    act: Vec<f32>,
    tgt: Vec<f32>,
    done: Vec<u16>,
    role_proj: Vec<f32>,
    bias: Vec<f32>,
    tmp: Vec<f32>,
}

/// A layer's inputs as (row, value), in a buffer that only grows (no clearing or filling per call).
#[derive(Default)]
struct Entries {
    buf: Vec<(u32, f32)>,
    n: usize,
}

impl Entries {
    #[inline]
    fn clear(&mut self) {
        self.n = 0;
    }

    #[inline]
    fn room(&mut self, extra: usize) -> &mut [(u32, f32)] {
        if self.buf.len() < self.n + extra {
            self.buf.resize(self.n + extra, (0, 0.0));
        }
        &mut self.buf[self.n..self.n + extra]
    }

    #[inline]
    fn push(&mut self, row: usize, v: f32) {
        self.room(1)[0] = (row as u32, v);
        self.n += 1;
    }

    /// (offset + i, x[i]) for each nonzero x[i], branch-free: every value is written and the length moves past the
    /// nonzero ones (input patterns vary from call to call, so a branch per value would mispredict).
    #[inline]
    fn push_nonzeros(&mut self, offset: usize, x: &[f32]) {
        let buf = self.room(x.len());
        let mut k = 0usize;
        for (i, &v) in x.iter().enumerate() {
            buf[k] = ((offset + i) as u32, v);
            k += usize::from(v != 0.0);
        }
        self.n += k;
    }

    #[inline]
    fn get(&self) -> &[(u32, f32)] {
        &self.buf[..self.n]
    }
}

thread_local! {
    static SCRATCH: RefCell<EvalScratch> = RefCell::new(EvalScratch::default());
}

/// Outputs summed at a time, in registers (16 NEON vectors).
const BLOCK: usize = 64;

/// A layer's weights by input row, a block of `BLOCK` outputs at a time: block b of row i is
/// `w[(b * rows + i) * BLOCK..][..BLOCK]` (outputs past `n` are zero), so the rows of one block sit next to each other
/// and inputs read in row order stream through memory.
struct Blocks {
    rows: usize,
    n: usize,
    w: Vec<f32>,
}

impl Blocks {
    /// The table whose row i is what `row(i, out)` writes (`n` outputs).
    fn new(rows: usize, n: usize, mut row: impl FnMut(usize, &mut [f32])) -> Blocks {
        let nb = n.div_ceil(BLOCK);
        let mut w = vec![0f32; nb * rows * BLOCK];
        let mut tmp = vec![0f32; nb * BLOCK];
        for i in 0..rows {
            tmp.fill(0.0);
            row(i, &mut tmp[..n]);
            for b in 0..nb {
                w[(b * rows + i) * BLOCK..(b * rows + i + 1) * BLOCK].copy_from_slice(&tmp[b * BLOCK..(b + 1) * BLOCK]);
            }
        }
        Blocks { rows, n, w }
    }

    /// Block `b`'s part of `bias`, zero past `n`.
    #[inline(always)]
    fn bias_block(&self, b: usize, bias: &[f32]) -> ([f32; BLOCK], usize) {
        let mut x = [0f32; BLOCK];
        let lo = b * BLOCK;
        let len = (self.n - lo).min(BLOCK);
        x[..len].copy_from_slice(&bias[lo..lo + len]);
        (x, len)
    }

    /// out = bias + sum of v * row i over `nz` = (i, v) (fused multiply-adds, summed in `nz`'s order).
    #[inline]
    fn affine(&self, bias: &[f32], nz: &[(u32, f32)], out: &mut Vec<f32>) {
        debug_assert_eq!(bias.len(), self.n);
        out.clear();
        for b in 0..self.n.div_ceil(BLOCK) {
            let (x, len) = self.bias_block(b, bias);
            let mut acc = [0f32; BLOCK];
            #[cfg(target_arch = "aarch64")]
            neon::store(&neon::acc(&self.w, b * self.rows, &x, nz), &mut acc);
            #[cfg(not(target_arch = "aarch64"))]
            {
                acc = portable::acc(&self.w, b * self.rows, &x, nz);
            }
            out.extend_from_slice(&acc[..len]);
        }
    }

    /// w . relu(bias + sum of v * row i over `nz`), `w` zero-padded to whole blocks (`pad_blocks`).
    #[inline]
    fn relu_dot(&self, bias: &[f32], nz: &[(u32, f32)], w: &[f32]) -> f32 {
        let mut s = 0f32;
        for b in 0..self.n.div_ceil(BLOCK) {
            let (x, _) = self.bias_block(b, bias);
            let wb: &[f32; BLOCK] = w[b * BLOCK..(b + 1) * BLOCK].try_into().expect("w padded to whole blocks");
            #[cfg(target_arch = "aarch64")]
            {
                s += neon::relu_dot(&neon::acc(&self.w, b * self.rows, &x, nz), wb);
            }
            #[cfg(not(target_arch = "aarch64"))]
            {
                s += portable::relu_dot(&portable::acc(&self.w, b * self.rows, &x, nz), wb);
            }
        }
        s
    }

    fn bytes(&self) -> usize {
        4 * self.w.len()
    }
}

/// The kernel of `Blocks` in plain Rust: one block of `BLOCK` outputs. Used where NEON is not available, and checked
/// against the NEON kernel by this module's tests.
#[cfg_attr(target_arch = "aarch64", allow(dead_code))]
mod portable {
    use super::BLOCK;

    /// bias + sum of v * w[(base + i) * BLOCK..][..BLOCK] over nz = (i, v).
    #[inline(always)]
    pub(super) fn acc(w: &[f32], base: usize, bias: &[f32; BLOCK], nz: &[(u32, f32)]) -> [f32; BLOCK] {
        let mut a = *bias;
        for &(i, v) in nz {
            let row: &[f32; BLOCK] = w[(base + i as usize) * BLOCK..][..BLOCK].try_into().expect("a whole block");
            for k in 0..BLOCK {
                a[k] = v.mul_add(row[k], a[k]);
            }
        }
        a
    }

    /// sum of max(a, 0) * w, in sixteen partial sums.
    #[inline(always)]
    pub(super) fn relu_dot(a: &[f32; BLOCK], w: &[f32; BLOCK]) -> f32 {
        let mut s = [0f32; 16];
        for k in 0..BLOCK {
            s[k % 16] = a[k].max(0.0).mul_add(w[k], s[k % 16]);
        }
        super::lanes_sum(&s)
    }
}

/// The kernel of `Blocks` on NEON: a block's `BLOCK` sums held in sixteen vector registers while the rows stream past.
#[cfg(target_arch = "aarch64")]
mod neon {
    use super::BLOCK;
    use std::arch::aarch64::*;

    pub(super) type Acc = [float32x4_t; BLOCK / 4];

    /// bias + sum of v * w[(base + i) * BLOCK..][..BLOCK] over nz = (i, v), fused multiply-adds in `nz`'s order.
    #[inline(always)]
    pub(super) fn acc(w: &[f32], base: usize, bias: &[f32; BLOCK], nz: &[(u32, f32)]) -> Acc {
        // SAFETY: NEON is always present on aarch64; every load reads `bias` or a row whose end was checked against
        // `w`'s length.
        unsafe {
            let mut a: Acc = [vdupq_n_f32(0.0); BLOCK / 4];
            for (j, x) in a.iter_mut().enumerate() {
                *x = vld1q_f32(bias.as_ptr().add(4 * j));
            }
            for &(i, v) in nz {
                let off = (base + i as usize) * BLOCK;
                assert!(off + BLOCK <= w.len(), "row {i} is beyond the table");
                let p = w.as_ptr().add(off);
                for (j, x) in a.iter_mut().enumerate() {
                    *x = vfmaq_n_f32(*x, vld1q_f32(p.add(4 * j)), v);
                }
            }
            a
        }
    }

    #[inline(always)]
    pub(super) fn store(a: &Acc, out: &mut [f32; BLOCK]) {
        // SAFETY: `out` holds BLOCK values, 4 per vector.
        unsafe {
            for (j, x) in a.iter().enumerate() {
                vst1q_f32(out.as_mut_ptr().add(4 * j), *x);
            }
        }
    }

    /// sum of max(a, 0) * w (a NaN counts as 0), in four vector partial sums.
    #[inline(always)]
    pub(super) fn relu_dot(a: &Acc, w: &[f32; BLOCK]) -> f32 {
        // SAFETY: `w` holds BLOCK values, 4 per vector.
        unsafe {
            let z = vdupq_n_f32(0.0);
            let mut s = [z; 4];
            for (j, x) in a.iter().enumerate() {
                s[j % 4] = vfmaq_f32(s[j % 4], vmaxnmq_f32(*x, z), vld1q_f32(w.as_ptr().add(4 * j)));
            }
            vaddvq_f32(vaddq_f32(vaddq_f32(s[0], s[1]), vaddq_f32(s[2], s[3])))
        }
    }
}

/// The sum of sixteen partial sums, pairwise.
#[inline(always)]
fn lanes_sum(s: &[f32; 16]) -> f32 {
    let mut t = [0f32; 8];
    for j in 0..8 {
        t[j] = s[j] + s[j + 8];
    }
    let u = [t[0] + t[4], t[1] + t[5], t[2] + t[6], t[3] + t[7]];
    (u[0] + u[2]) + (u[1] + u[3])
}

/// `w` with zeros after it, to whole blocks of `BLOCK`.
fn pad_blocks(w: &[f32]) -> Vec<f32> {
    let mut v = w.to_vec();
    v.resize(w.len().div_ceil(BLOCK) * BLOCK, 0.0);
    v
}

impl CardNetEval {
    /// The tables of `net` for the card token table `tokens` (whose vocabulary must be the network's).
    pub fn new(net: &CardNet<f32>, tokens: &CardTokens) -> Result<CardNetEval, String> {
        net.check_tokens(tokens)?;
        let cfg = net.cfg.clone();
        let (dt, dc, de, dk, dq, dpk, h1n, h2n, p) =
            (cfg.d_tok, cfg.d_card, cfg.d_ent, cfg.d_known, cfg.d_pend, cfg.d_pick, cfg.h1, cfg.h2, cfg.p);
        let (ns, nd, nk, nz, mn) = (cfg.n_scalars, cfg.n_dyn, cfg.n_kinds, cfg.n_zones, cfg.numeric_move_nums());
        let (ep, kp, qp, pp, xp, mp) = (cfg.ent_parts(), cfg.known_parts(), cfg.pend_parts(), cfg.pick_parts(), cfg.x_parts(), cfg.move_parts());
        let n = tokens.len();
        let (pr, ly) = (&net.params, &net.layout);
        let (emb, eas, ab0) = net.read_all(tokens);
        let n_ab = *ab0.last().expect("cards + 1 starts");
        let c = |i: usize| &emb[i * dc..(i + 1) * dc];
        let zb = ns + 4 * de;
        let nkw = KEYWORDS.len();
        let rows = EvalRows {
            e_under: n,
            e_loc: 2 * n,
            e_dyn: 3 * n,
            e_loc_dyn: 3 * n + nd,
            k_nums: n,
            k_entity: n + KNOWN_NUMS,
            q_kw: n_ab,
            q_card: n_ab + nkw,
            q_mine: n_ab + nkw + n,
            q_source: n_ab + nkw + n + 1,
            q_subject: n_ab + nkw + n + 1 + de,
            q_subject_entity: n_ab + nkw + 2 * n + 1 + de,
            p_card: PICK_ORDERS + PICK_ROLES,
            p_entity: PICK_ORDERS + PICK_ROLES + n,
            x_zones: zb,
            x_known: zb + nz * n,
            x_pend: zb + nz * n + 2 * dk,
            x_picked: zb + nz * n + 2 * dk + 2 * dq,
            m_nums: nk + MOVE_CARDS * n,
        };
        // the entity layer
        let we = &pr[ly.range(WE)];
        let ent = Blocks::new(3 * n + 2 * nd, de, |i, out| {
            if i < 3 * n {
                let (part, card) = (i / n, i % n);
                let row0 = [ep.card, ep.under, ep.loc_card][part];
                card_product(c(card), &we[row0 * de..(row0 + dc) * de], de, out);
            } else if i < 3 * n + nd {
                let r = ep.dyn_ + i - 3 * n;
                out.copy_from_slice(&we[r * de..(r + 1) * de]);
            } else {
                let r = ep.loc_dyn + i - 3 * n - nd;
                out.copy_from_slice(&we[r * de..(r + 1) * de]);
            }
        });
        // the known-card layer
        let wk = &pr[ly.range(WK)];
        let known = Blocks::new(n + KNOWN_NUMS + de, dk, |i, out| {
            if i < n {
                card_product(c(i), &wk[kp.card * dk..(kp.card + dc) * dk], dk, out);
            } else {
                let r = kp.nums + i - n; // the numbers, then the entity's d_ent rows
                out.copy_from_slice(&wk[r * dk..(r + 1) * dk]);
            }
        });
        // the pending layer
        let wq = &pr[ly.range(WQ)];
        let eh = &pr[ly.range(EH)];
        let kw_tokens: [Option<u32>; KEYWORDS.len()] = std::array::from_fn(|k| tokens.keyword_token(k as u8));
        let pend = Blocks::new(rows.q_subject_entity + de, dq, |i, out| {
            let r = &rows;
            if i < r.q_kw {
                card_product(&eas[i * dt..(i + 1) * dt], &wq[qp.ability * dq..(qp.ability + dt) * dq], dq, out);
            } else if i < r.q_card {
                if let Some(t) = kw_tokens[i - r.q_kw] {
                    let t = t as usize;
                    card_product(&eh[t * dt..(t + 1) * dt], &wq[qp.ability * dq..(qp.ability + dt) * dq], dq, out);
                }
            } else if i < r.q_mine {
                card_product(c(i - r.q_card), &wq[qp.card * dq..(qp.card + dc) * dq], dq, out);
            } else if i < r.q_subject {
                let k = qp.mine + i - r.q_mine; // mine, then the source's d_ent rows
                out.copy_from_slice(&wq[k * dq..(k + 1) * dq]);
            } else if i < r.q_subject_entity {
                card_product(c(i - r.q_subject), &wq[qp.subject * dq..(qp.subject + dc) * dq], dq, out);
            } else {
                let k = qp.subject_entity + i - r.q_subject_entity;
                out.copy_from_slice(&wq[k * dq..(k + 1) * dq]);
            }
        });
        // the pick layer
        let wpk = &pr[ly.range(WPK)];
        let pick = Blocks::new(rows.p_entity + de, dpk, |i, out| {
            if i < rows.p_card {
                out.copy_from_slice(&wpk[(pp.order + i) * dpk..(pp.order + i + 1) * dpk]); // orders, then roles
            } else if i < rows.p_entity {
                card_product(c(i - rows.p_card), &wpk[pp.card * dpk..(pp.card + dc) * dpk], dpk, out);
            } else {
                let r = pp.entity + i - rows.p_entity;
                out.copy_from_slice(&wpk[r * dpk..(r + 1) * dpk]);
            }
        });
        // layer 1
        let w1 = &pr[ly.range(W1)];
        let w1row = |k: usize, out: &mut [f32]| out.copy_from_slice(&w1[k * h1n..(k + 1) * h1n]);
        let scale = ZONE_SCALE as f32;
        let l1 = Blocks::new(rows.x_picked + dpk, h1n, |i, out| {
            let r = &rows;
            if i < zb {
                w1row(i, out); // scalars and pools: x's first inputs
            } else if i < r.x_known {
                let (k, card) = ((i - zb) / n, (i - zb) % n);
                let cols = &w1[(xp.zones + k * dc) * h1n..(xp.zones + (k + 1) * dc) * h1n];
                for (j, &x) in c(card).iter().enumerate() {
                    if x != 0.0 {
                        axpy(out, x * scale, &cols[j * h1n..(j + 1) * h1n]);
                    }
                }
            } else if i < r.x_pend {
                w1row(xp.known + i - r.x_known, out);
            } else if i < r.x_picked {
                w1row(xp.bag + i - r.x_pend, out); // the bag, then the resolving slot
            } else {
                w1row(xp.picked + i - r.x_picked, out);
            }
        });
        // the policy
        let um = &pr[ly.range(UM)];
        let umrow = |k: usize, out: &mut [f32]| out.copy_from_slice(&um[k * p..(k + 1) * p]);
        let pol = Blocks::new(rows.m_nums + mn, p, |i, out| {
            if i < nk {
                umrow(i, out);
            } else if i < rows.m_nums {
                let (s, card) = ((i - nk) / n, (i - nk) % n);
                let r0 = mp.cards + s * dc;
                card_product(c(card), &um[r0 * p..(r0 + dc) * p], p, out);
            } else {
                umrow(mp.nums + i - rows.m_nums, out);
            }
        });
        let act = Blocks::new(de, p, |i, out| umrow(mp.actor + i, out));
        let tgt = Blocks::new(de, p, |i, out| umrow(mp.target + i, out));
        let roles:Vec<Blocks>=(0..cfg.move_roles()).map(|role| Blocks::new(de,p,|i,out|umrow(mp.roles+role*de+i,out))).collect();
        let w2 = &pr[ly.range(W2)];
        let uh = &pr[ly.range(UH)];
        Ok(CardNetEval {
            effect_net: if cfg.effect_vocab>0 {Some(net.clone())}else{None},
            n_cards: n,
            ab0,
            rows,
            ent,
            be: pr[ly.range(BE)].to_vec(),
            known,
            bk: pr[ly.range(BK)].to_vec(),
            pend,
            bq: pr[ly.range(BQ)].to_vec(),
            kw_rows: kw_tokens.map(|t| t.is_some()),
            pick,
            bpk: pr[ly.range(BPK)].to_vec(),
            l1,
            b1: pr[ly.range(B1)].to_vec(),
            w2: Blocks::new(h1n, h2n, |i, out| out.copy_from_slice(&w2[i * h2n..(i + 1) * h2n])),
            b2: pr[ly.range(B2)].to_vec(),
            wv: pad_blocks(&pr[ly.range(WV)]),
            bv: pr[ly.range(BV)][0],
            uh: Blocks::new(h2n, p, |i, out| out.copy_from_slice(&uh[i * p..(i + 1) * p])),
            bp: pr[ly.range(BP)].to_vec(),
            pol,
            act,
            tgt,
            roles,
            zero_p: vec![0.0; p],
            wp: pad_blocks(&pr[ly.range(WP)]),
            emb,
            cfg,
        })
    }

    pub fn config(&self) -> &CardNetConfig {
        &self.cfg
    }

    /// The number of cards of the card token table the tables were made for.
    pub fn n_cards(&self) -> usize {
        self.n_cards
    }

    /// Card `card`'s embedding c (zeros for `NO_CARD`).
    pub fn card_embedding(&self, card: CardIx) -> Vec<f32> {
        let dc = self.cfg.d_card;
        if card == NO_CARD {
            return vec![0.0; dc];
        }
        self.emb[usize::from(card) * dc..(usize::from(card) + 1) * dc].to_vec()
    }

    /// The tables' size in bytes.
    pub fn table_bytes(&self) -> usize {
        let vecs = [&self.emb, &self.be, &self.bk, &self.bq, &self.bpk, &self.b1, &self.b2, &self.wv, &self.bp, &self.wp];
        let blocks = [&self.ent, &self.known, &self.pend, &self.pick, &self.l1, &self.w2, &self.uh, &self.pol, &self.act, &self.tgt];
        4 * vecs.iter().map(|v| v.len()).sum::<usize>() + blocks.iter().map(|b| b.bytes()).sum::<usize>() + self.roles.iter().map(|b|b.bytes()).sum::<usize>()
    }

    /// The value (mover's side, in [-1, 1]) of `obs` and one logit per move (a work space per thread, reused).
    pub fn evaluate(&self, obs: &Obs, moves: &[MoveObs]) -> (f32, Vec<f32>) {
        let mut logits = Vec::with_capacity(moves.len());
        let v = SCRATCH.with(|s| self.evaluate_with(obs, moves, &mut s.borrow_mut(), &mut logits));
        (v, logits)
    }

    /// `evaluate` with the caller's work space, the logits into `logits`.
    pub fn evaluate_with(&self, obs: &Obs, moves: &[MoveObs], s: &mut EvalScratch, logits: &mut Vec<f32>) -> f32 {
        check_obs(&self.cfg, obs, moves);
        if let Some(net)=&self.effect_net {
            let dc=self.cfg.d_card;
            effect_forward(net,obs,|c|&self.emb[c as usize*dc..(c as usize+1)*dc],&mut s.hf,&mut s.hfg);
        }
        self.encode_entities(obs, s);
        self.encode_known(obs, s);
        self.encode_pending(obs, s);
        self.encode_picks(obs, s);
        let v = self.trunk(obs, s);
        self.move_logits(obs, moves, s, logits);
        v
    }

    /// A card's table row (panics for a card beyond the table; never for `NO_CARD`, which callers skip).
    #[inline]
    fn card_row(&self, card: CardIx) -> usize {
        let n = self.n_cards;
        assert!(usize::from(card) < n, "card {card} is beyond the card token table's {n} cards");
        usize::from(card)
    }

    /// The pending table's row of `card`'s ability `a`; None for `NO_ABILITY`.
    #[inline]
    fn ability_row(&self, card: CardIx, a: u8) -> Option<usize> {
        if a == NO_ABILITY {
            return None;
        }
        assert!(card != NO_CARD, "ability {a} of no card");
        let i = self.card_row(card);
        let count = self.ab0[i + 1] - self.ab0[i];
        assert!(usize::from(a) < count, "card {card} has {count} abilities in the token table, not an ability {a}");
        Some(self.ab0[i] + usize::from(a))
    }

    /// Each entity's encoding into `s.he`, and the pools into `s.pools` ([my sum; my max; their sum; their max]).
    #[inline(never)]
    fn encode_entities(&self, obs: &Obs, s: &mut EvalScratch) {
        let (de, r) = (self.cfg.d_ent, &self.rows);
        s.he.clear();
        s.he.resize(obs.entities.len() * de, 0.0);
        s.pools.clear();
        s.pools.resize(4 * de, 0.0);
        let mut seen = [false; 2];
        for (e, ent) in obs.entities.iter().enumerate() {
            s.nz.clear();
            if ent.card != NO_CARD {
                s.nz.push(self.card_row(ent.card), 1.0);
            }
            for &u in &ent.under {
                if u != NO_CARD {
                    s.nz.push(r.e_under + self.card_row(u), 1.0);
                }
            }
            s.nz.push_nonzeros(r.e_dyn, &ent.dyn_);
            if ent.at != NO_ENTITY {
                let loc = &obs.entities[usize::from(ent.at)];
                s.nz.push_nonzeros(r.e_loc_dyn, &loc.dyn_);
                if loc.card != NO_CARD {
                    s.nz.push(r.e_loc + self.card_row(loc.card), 1.0);
                }
            }
            self.ent.affine(&self.be, s.nz.get(), &mut s.h);
            if let Some(net)=&self.effect_net { effect_entity(net,obs,&s.hf,e,&mut s.h); }
            relu_in_place(&mut s.h);
            s.he[e * de..(e + 1) * de].copy_from_slice(&s.h);
            let side = usize::from(!ent.mine);
            let (sum, max) = s.pools[2 * side * de..(2 * side + 2) * de].split_at_mut(de);
            add(sum, &s.h);
            if seen[side] {
                for (m, &x) in max.iter_mut().zip(&s.h) {
                    if x > *m {
                        *m = x;
                    }
                }
            } else {
                max.copy_from_slice(&s.h);
                seen[side] = true;
            }
        }
    }

    /// The known cards' encodings, summed per owner into `s.kpool` ([mine; theirs]).
    #[inline(never)]
    fn encode_known(&self, obs: &Obs, s: &mut EvalScratch) {
        let (dk, de) = (self.cfg.d_known, self.cfg.d_ent);
        s.kpool.clear();
        s.kpool.resize(2 * dk, 0.0);
        for kc in &obs.known {
            s.nz.clear();
            if kc.card != NO_CARD {
                s.nz.push(self.card_row(kc.card), 1.0);
            }
            s.nz.push_nonzeros(self.rows.k_nums, &known_nums(kc));
            if kc.entity != NO_ENTITY {
                let e = usize::from(kc.entity);
                s.nz.push_nonzeros(self.rows.k_entity, &s.he[e * de..(e + 1) * de]);
            }
            self.known.affine(&self.bk, s.nz.get(), &mut s.h);
            relu_in_place(&mut s.h);
            let side = usize::from(!kc.mine);
            add(&mut s.kpool[side * dk..(side + 1) * dk], &s.h);
        }
    }

    /// The pending abilities' encodings: the bag's sum, then the resolving one's, into `s.pend`.
    #[inline(never)]
    fn encode_pending(&self, obs: &Obs, s: &mut EvalScratch) {
        let (de, dq, r) = (self.cfg.d_ent, self.cfg.d_pend, &self.rows);
        s.pend.clear();
        s.pend.resize(2 * dq, 0.0);
        for (i, pd) in obs.pending.iter().chain(obs.resolving.iter()).enumerate() {
            s.nz.clear();
            if let Some(row) = self.ability_row(pd.card, pd.ability) {
                s.nz.push(row, 1.0);
            } else if pd.ability == NO_ABILITY && pd.keyword != NO_KEYWORD && self.kw_rows.get(usize::from(pd.keyword)) == Some(&true) {
                s.nz.push(r.q_kw + usize::from(pd.keyword), 1.0);
            }
            if pd.card != NO_CARD {
                s.nz.push(r.q_card + self.card_row(pd.card), 1.0);
            }
            if pd.mine {
                s.nz.push(r.q_mine, 1.0);
            }
            if pd.source != NO_ENTITY {
                let e = usize::from(pd.source);
                s.nz.push_nonzeros(r.q_source, &s.he[e * de..(e + 1) * de]);
            }
            if pd.subject != NO_CARD {
                s.nz.push(r.q_subject + self.card_row(pd.subject), 1.0);
            }
            if pd.subject_entity != NO_ENTITY {
                let e = usize::from(pd.subject_entity);
                s.nz.push_nonzeros(r.q_subject_entity, &s.he[e * de..(e + 1) * de]);
            }
            self.pend.affine(&self.bq, s.nz.get(), &mut s.h);
            relu_in_place(&mut s.h);
            let slot = usize::from(i >= obs.pending.len());
            add(&mut s.pend[slot * dq..(slot + 1) * dq], &s.h);
        }
    }

    /// The picks' encodings, summed into `s.pick`.
    #[inline(never)]
    fn encode_picks(&self, obs: &Obs, s: &mut EvalScratch) {
        let (de, dpk, r) = (self.cfg.d_ent, self.cfg.d_pick, &self.rows);
        s.pick.clear();
        s.pick.resize(dpk, 0.0);
        for pk in &obs.picked {
            s.nz.clear();
            s.nz.push(order_slot(pk.order), 1.0);
            s.nz.push(PICK_ORDERS + usize::from(pk.role), 1.0);
            if pk.card != NO_CARD {
                s.nz.push(r.p_card + self.card_row(pk.card), 1.0);
            }
            if pk.entity != NO_ENTITY {
                let e = usize::from(pk.entity);
                s.nz.push_nonzeros(r.p_entity, &s.he[e * de..(e + 1) * de]);
            }
            self.pick.affine(&self.bpk, s.nz.get(), &mut s.h);
            relu_in_place(&mut s.h);
            add(&mut s.pick, &s.h);
        }
    }

    /// Layers 1 and 2, the value, and the trunk's policy part in `s.u`.
    #[inline(never)]
    fn trunk(&self, obs: &Obs, s: &mut EvalScratch) -> f32 {
        let (ns, n, r) = (self.cfg.n_scalars, self.n_cards, &self.rows);
        s.nz.clear();
        s.nz.push_nonzeros(0, &obs.scalars);
        s.nz.push_nonzeros(ns, &s.pools);
        for (k, zone) in obs.zones.iter().enumerate() {
            let base = r.x_zones + k * n;
            let mut a = 0;
            while a < zone.len() {
                let card = zone[a];
                let mut b = a + 1;
                while b < zone.len() && zone[b] == card {
                    b += 1;
                }
                if card != NO_CARD {
                    s.nz.push(base + self.card_row(card), (b - a) as f32);
                }
                a = b;
            }
        }
        s.nz.push_nonzeros(r.x_known, &s.kpool);
        s.nz.push_nonzeros(r.x_pend, &s.pend);
        s.nz.push_nonzeros(r.x_picked, &s.pick);
        self.l1.affine(&self.b1, s.nz.get(), &mut s.h1);
        if let Some(net)=&self.effect_net { add_rows(&mut s.h1,&s.hfg,net.array("wfxg"),self.cfg.h1); }
        relu_in_place(&mut s.h1);
        s.nz.clear();
        s.nz.push_nonzeros(0, &s.h1);
        self.w2.affine(&self.b2, s.nz.get(), &mut s.h2);
        relu_in_place(&mut s.h2);
        let mut lanes = [0f32; 16];
        for (k, (&h, &w)) in s.h2.iter().zip(&self.wv).enumerate() {
            lanes[k % 16] = h.mul_add(w, lanes[k % 16]);
        }
        let v = (self.bv + lanes_sum(&lanes)).tanh();
        s.nz.clear();
        s.nz.push_nonzeros(0, &s.h2);
        self.uh.affine(&self.bp, s.nz.get(), &mut s.u);
        v
    }

    /// One logit per move, from the trunk's policy part `s.u` and the encodings of the entities the moves name.
    #[inline(never)]
    fn move_logits(&self, obs: &Obs, moves: &[MoveObs], s: &mut EvalScratch, logits: &mut Vec<f32>) {
        let (de, p, nk, n) = (self.cfg.d_ent, self.cfg.p, self.cfg.n_kinds, self.n_cards);
        let ne = obs.entities.len();
        s.done.clear();
        s.done.resize(ne, 0);
        s.act.resize(ne * p, 0.0);
        s.tgt.resize(ne * p, 0.0);
        s.role_proj.resize(self.roles.len()*ne*p,0.0);
        logits.clear();
        for m in moves {
            s.bias.clear();
            s.bias.extend_from_slice(&s.u);
            for (e, bit) in [(m.actor, 1u16), (m.target, 2u16)] {
                if e == NO_ENTITY {
                    continue;
                }
                let e = usize::from(e);
                if s.done[e] & bit == 0 {
                    s.nz.clear();
                    s.nz.push_nonzeros(0, &s.he[e * de..(e + 1) * de]);
                    let table = if bit == 1 { &self.act } else { &self.tgt };
                    table.affine(&self.zero_p, s.nz.get(), &mut s.tmp);
                    let dst = if bit == 1 { &mut s.act } else { &mut s.tgt };
                    dst[e * p..(e + 1) * p].copy_from_slice(&s.tmp);
                    s.done[e] |= bit;
                }
                let src = if bit == 1 { &s.act } else { &s.tgt };
                add(&mut s.bias, &src[e * p..(e + 1) * p]);
            }
            if self.cfg.moves_version()==super::MOVES_V6 {
                for (role,e) in super::v6_participants(m) {
                    let bit=1u16<<(role+2);let start=(role*ne+e)*p;
                    if s.done[e]&bit==0 {
                        s.nz.clear();s.nz.push_nonzeros(0,&s.he[e*de..(e+1)*de]);
                        self.roles[role].affine(&self.zero_p,s.nz.get(),&mut s.tmp);
                        s.role_proj[start..start+p].copy_from_slice(&s.tmp);s.done[e]|=bit;
                    }
                    add(&mut s.bias,&s.role_proj[start..start+p]);
                }
            }
            s.nz.clear();
            s.nz.push(usize::from(m.kind), 1.0);
            for (slot, &card) in m.cards.iter().enumerate() {
                if card != NO_CARD {
                    s.nz.push(nk + slot * n + self.card_row(card), 1.0);
                }
            }
            s.nz.push_nonzeros(self.rows.m_nums, &m.nums[..self.cfg.numeric_move_nums()]);
            logits.push(self.pol.relu_dot(&s.bias, s.nz.get(), &self.wp));
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The NEON kernel against the plain one (where NEON exists): the same sums within rounding.
    #[test]
    fn kernels_agree() {
        let mut r = Pcg64::from_seed(3);
        let (rows, n) = (40, 150);
        let src: Vec<f32> = (0..rows * n).map(|_| r.standard_normal() as f32).collect();
        let b = Blocks::new(rows, n, |i, out| out.copy_from_slice(&src[i * n..(i + 1) * n]));
        let bias: Vec<f32> = (0..n).map(|_| r.standard_normal() as f32).collect();
        let nz: Vec<(u32, f32)> = (0..rows as u32).filter(|i| i % 3 != 1).map(|i| (i, r.standard_normal() as f32)).collect();
        let w = pad_blocks(&(0..n).map(|_| r.standard_normal() as f32).collect::<Vec<f32>>());
        let mut out = Vec::new();
        b.affine(&bias, &nz, &mut out);
        let dense: Vec<f64> = (0..n)
            .map(|k| f64::from(bias[k]) + nz.iter().map(|&(i, v)| f64::from(v) * f64::from(src[i as usize * n + k])).sum::<f64>())
            .collect();
        for k in 0..n {
            assert!((f64::from(out[k]) - dense[k]).abs() < 1e-4, "{k}: {} vs {}", out[k], dense[k]);
        }
        let want: f64 = dense.iter().zip(&w).map(|(&a, &x)| a.max(0.0) * f64::from(x)).sum();
        let got = b.relu_dot(&bias, &nz, &w);
        assert!((f64::from(got) - want).abs() < 1e-3, "{got} vs {want}");
        let (mut plain, mut s) = (Vec::new(), 0f32);
        for blk in 0..n.div_ceil(BLOCK) {
            let (x, len) = b.bias_block(blk, &bias);
            let a = portable::acc(&b.w, blk * b.rows, &x, &nz);
            plain.extend_from_slice(&a[..len]);
            s += portable::relu_dot(&a, w[blk * BLOCK..(blk + 1) * BLOCK].try_into().unwrap());
        }
        for k in 0..n {
            assert!((out[k] - plain[k]).abs() <= 1e-5 * (1.0 + plain[k].abs()), "{k}: {} vs {}", out[k], plain[k]);
        }
        assert!((s - got).abs() <= 1e-4 * (1.0 + got.abs()), "{s} vs {got}");
    }

    /// The input layouts tile their vectors, in the order the module's note gives.
    #[test]
    fn parts_tile_their_inputs() {
        let c = CardNetConfig::new(17, 100, false, 0);
        let e = c.ent_parts();
        assert_eq!((e.card - e.dyn_, e.under - e.card, e.loc_dyn - e.under, e.loc_card - e.loc_dyn, e.len - e.loc_card),
                   (c.n_dyn, c.d_card, c.d_card, c.n_dyn, c.d_card));
        let q = c.pend_parts();
        assert_eq!((q.card, q.mine - q.card, q.source - q.mine, q.subject - q.source, q.subject_entity - q.subject, q.len - q.subject_entity),
                   (c.d_tok, c.d_card, 1, c.d_ent, c.d_card, c.d_ent));
        let x = c.x_parts();
        assert_eq!((x.pools, x.zones - x.pools, x.known - x.zones, x.bag - x.known, x.resolving - x.bag, x.picked - x.resolving,
                    x.len - x.picked),
                   (17, 4 * c.d_ent, N_ZONES * c.d_card, 2 * c.d_known, c.d_pend, c.d_pend, c.d_pick));
        let m = c.move_parts();
        assert_eq!((m.cards, m.nums - m.cards, m.actor - m.nums, m.target - m.actor, m.len - m.target),
                   (c.n_kinds, MOVE_CARDS * c.d_card, c.move_nums, c.d_ent, c.d_ent));
        let k = c.known_parts();
        assert_eq!((k.card, k.nums, k.entity - k.nums, k.len - k.entity), (0, c.d_card, KNOWN_NUMS, c.d_ent));
        let pk = c.pick_parts();
        assert_eq!((pk.order, pk.role - pk.order, pk.card - pk.role, pk.entity - pk.card, pk.len - pk.entity),
                   (0, PICK_ORDERS, PICK_ROLES, c.d_card, c.d_ent));
    }
}
