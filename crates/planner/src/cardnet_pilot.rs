//! CardNet as a search pilot (docs/CARDNET.md 4 and 7, build order 4): what az.rs `Search` and `AzPilot` call when they
//! hold a CardNet instead of an AzNet (`az::PilotNet::Card`), the detection and loading of network files, and the
//! decisions a CardNet search records (`CardDecision`, written as crate::cardnet::record files by bin az_selfplay).
//!
//! A CardNet pilot owns an `Observer` (the champion's encoder, for the champion's numbers and the move codes' card rows,
//! and the card token table) and the network's inference tables (`CardNetEval`). At every position the search expands
//! it observes the position from the mover's side (`Observer::observe_into`), takes every legal move's `MoveObs` in
//! `Game::legal` order (`CardNetPilot::moves_into`: exactly `Observer::moves_of`'s, with the work space reused), and
//! evaluates: the value is the mover's, the logits are one per legal move, and the search turns them into priors by a
//! softmax as it does an AzNet's. The observation reads the game's knowledge record for the hidden zones, so the copies a
//! CardNet search runs on are `Game::redeal_known_tracked` copies (`az::Redeal::Known`, the default for a CardNet).
//!
//! The network file is recognised by its header's format, "lorcana-cardnet/3" or "lorcana-cardnet/2" (`net_format`,
//! `is_cardnet`); an AzNet's is "lorcana-az-net/1". A CardNet reads move features version 4's numbers, or version 5's (the
//! effect preview) when its `move_nums` says so (`cardnet::move_nums`).
//!
//! The residual switch (docs/CARDNET.md 9.1): with the environment variable CARDNET_RESIDUAL=off, every CardNet this
//! process loads as a pilot (`CardNetPilot::load`: bins eval_games, az_selfplay and scenario_suite) reads its abilities
//! from the shared parts alone, the whole-string residual E_full left out; `on` (or unset) keeps it. A network with the
//! token reader has no residual, and the switch changes nothing for it. The pilot records what it read with (`reader`,
//! `residual`), and the bins write it into their run records.
use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, OnceLock};

use lorcana_engine::{Game, Move};
use serde_json::Value;

use crate::az::{self, MoveCode, MOVES_V4, MOVES_V5};
use crate::cardnet::model::{self, CardNet, CardNetConfig, CardNetEval, EvalScratch};
use crate::cardnet::obs::{Observer, N_SCALARS};
use crate::cardnet::record::{ObsRecord, Origin, NO_MOVE};
use crate::cardnet::tokens::CardTokens;
use crate::cardnet::{move_nums, MoveObs, Obs, MOVE_CARDS, NO_CARD, NO_ENTITY};
use crate::encode::Encoder;
use crate::net::sha256_hex;

/// The card token table built into this binary, as text (crates/planner/data/card-tokens.json; the same text
/// `CardTokens::builtin` parses). Its sha256 identifies it in run records (`tokens_sha256`).
pub const TOKENS_JSON: &str = include_str!("../data/card-tokens.json");

/// The sha256 of the built-in card token table's file (docs/CARDNET.md 1 pins it).
pub fn tokens_sha256() -> String {
    sha256_hex(TOKENS_JSON.as_bytes())
}

/// A network file's `format`: "lorcana-az-net/1" for an AzNet (az.rs `NET_FORMAT`), "lorcana-cardnet/3" (or /2) for a
/// CardNet (crate::cardnet::model `FORMAT`, `FORMAT_V2`).
pub fn net_format(path: &Path) -> Result<String, String> {
    let h = model::read_header(path)?;
    h.get("format").and_then(|f| f.as_str()).map(String::from).ok_or_else(|| format!("{}: no format in the header", path.display()))
}

/// Whether `path` is a CardNet file (its header's format is "lorcana-cardnet/3" or "lorcana-cardnet/2").
pub fn is_cardnet(path: &Path) -> Result<bool, String> {
    let f = net_format(path)?;
    Ok(f == model::FORMAT || f == model::FORMAT_V2)
}

/// The environment variable of the residual switch (module notes).
pub const RESIDUAL_ENV: &str = "CARDNET_RESIDUAL";

/// The residual switch: Some(false) for CARDNET_RESIDUAL=off, Some(true) for on, None when unset or empty.
pub fn residual_switch() -> Result<Option<bool>, String> {
    match std::env::var(RESIDUAL_ENV).as_deref() {
        Err(_) | Ok("") => Ok(None),
        Ok("on") => Ok(Some(true)),
        Ok("off") => Ok(Some(false)),
        Ok(v) => Err(format!("{RESIDUAL_ENV}={v}: on or off")),
    }
}

/// A CardNet ready for a search: the observer and the network's inference tables (module notes).
pub struct CardNetPilot<'a> {
    pub observer: Observer<'a>,
    pub eval: CardNetEval,
    /// The network reads version 5's effect preview in its moves (`MoveObs::nums`).
    pub preview: bool,
    pub cfg: CardNetConfig,
    /// The network file's header without its vocabulary (the training record and the rest, for run records); null for a
    /// network that was not read from a file.
    pub header: Value,
    /// The card token table the network was made with (`CardNet::graph_sha256`).
    pub graph_sha256: String,
    /// The network's card reader: "tokens" or "parts".
    pub reader: &'static str,
    /// For the parts reader, whether this pilot adds the residual E_full (off: the shared parts alone); None for the token
    /// reader.
    pub residual: Option<bool>,
}

impl<'a> CardNetPilot<'a> {
    /// The CardNet file `path` (`CardNet::load`) for the encoder `enc` and the card token table `tokens` (the network's
    /// own vocabulary: `CardNet::check_tokens`).
    /// The residual switch (`residual_switch`) applies.
    pub fn load(path: &Path, enc: &'a Encoder, tokens: &CardTokens) -> Result<CardNetPilot<'a>, String> {
        let mut net = CardNet::load(path)?;
        if let Some(on) = residual_switch()? {
            net.set_residual(on);
        }
        let mut header = model::read_header(path)?;
        if let Some(o) = header.as_object_mut() {
            o.remove("vocabulary");
            if let Some(r) = o.get_mut("reader").and_then(|r| r.as_object_mut()) {
                r.remove("vocab");
            }
        }
        Self::new(&net, enc, tokens, header).map_err(|e| format!("{}: {e}", path.display()))
    }

    /// What the pilot reads abilities with, for a run record: {"reader": "tokens" or "parts", "residual": "on", "off"
    /// or null}.
    pub fn reading(&self) -> Value {
        serde_json::json!({"reader": self.reader, "residual": self.residual.map(|on| if on { "on" } else { "off" }), "effect_inputs": if self.cfg.effect_vocab>0 { crate::cardnet::effects::CONTRACT } else {"legacy-control"}, "records_effect_inputs":crate::cardnet::effects::CONTRACT})
    }

    /// `net` as a pilot (`load` without the file).
    pub fn new(net: &CardNet, enc: &'a Encoder, tokens: &CardTokens, header: Value) -> Result<CardNetPilot<'a>, String> {
        net.check_tokens(tokens)?;
        let cfg = net.cfg.clone();
        if cfg.n_scalars != N_SCALARS {
            return Err(format!("the network reads {} scalars, the observation has {N_SCALARS}", cfg.n_scalars));
        }
        if cfg.n_kinds != az::KINDS {
            return Err(format!("the network reads {} move kinds, the move codes have {}", cfg.n_kinds, az::KINDS));
        }
        let preview = if cfg.move_nums == crate::cardnet::move_nums_v6() { false
        } else if cfg.move_nums == move_nums(false) {
            false
        } else if cfg.move_nums == move_nums(true) {
            true
        } else {
            return Err(format!("the network reads {} numbers a move, not {} (version 4) or {} (version 5, the effect preview)",
                               cfg.move_nums, move_nums(false), move_nums(true)));
        };
        let observer = Observer::new(enc, tokens);
        let (_, rows_missing) = observer.coverage();
        if rows_missing > 0 {
            return Err(format!("{rows_missing} of the encoder's card rows are not in the card token table"));
        }
        let eval = CardNetEval::new(net, tokens)?;
        let residual = match &net.reader {
            model::Reader::Parts(p) => Some(p.residual),
            model::Reader::Tokens => None,
        };
        Ok(CardNetPilot { observer, eval, preview, cfg, header, graph_sha256: net.graph_sha256.clone(), reader: net.reader.kind(), residual })
    }

    /// The encoder the observer reads with (the move codes' card rows, the champion's numbers).
    pub fn encoder(&self) -> &'a Encoder {
        self.observer.encoder()
    }

    /// The move-code version the network's moves are made from: 4, or 5 with the effect preview.
    pub fn moves_version(&self) -> u8 {
        if self.cfg.moves_version() == crate::cardnet::MOVES_V6 { return crate::cardnet::MOVES_V6; }
        if self.preview {
            MOVES_V5
        } else {
            MOVES_V4
        }
    }

    /// `g`'s moves `legal` (to move: `me`) as the policy reads them, into `w.moves[..legal.len()]` (`w.n_moves` set):
    /// exactly `Observer::moves_of`'s `MoveObs`, in `legal`'s order, with the work space's buffers reused. Version 5's
    /// preview is made on `g`, so `g` must be the searched copy (re-dealt for `me`).
    pub fn moves_into(&self, g: &Game, me: u8, legal: &[Move], w: &mut CardWork) {
        let version = self.moves_version();
        az::move_codes_with_slots(g, me, self.encoder(), legal, if version == crate::cardnet::MOVES_V6 { MOVES_V4 } else { version }, &mut w.codes, &mut w.slots);
        let index = self.observer.entity_index(g, me);
        let entity = |s: Option<u8>| s.map_or(NO_ENTITY, |s| index[s as usize]);
        let nums = self.cfg.move_nums;
        while w.moves.len() < legal.len() {
            w.moves.push(MoveObs { kind: 0, cards: [NO_CARD; MOVE_CARDS], actor: NO_ENTITY, target: NO_ENTITY, nums: Vec::with_capacity(nums) });
        }
        for (&mv, (m, (c, &(actor, target)))) in legal.iter().zip(w.moves.iter_mut().zip(w.codes.iter().zip(&w.slots))) {
            self.observer.move_obs_into(c, self.preview, m);
            m.actor = entity(actor);
            m.target = entity(target);
            if version == crate::cardnet::MOVES_V6 { self.observer.augment_move_v6(g, mv, c, &index, m); }
        }
        w.n_moves = legal.len();
    }

    /// The network's value of `g` from `me`'s side (`me` = the mover) and one logit per move of `legal` into `logits`
    /// (none when `legal` is None: the value alone), observing and coding the moves in `w`.
    pub fn evaluate(&self, g: &Game, me: u8, legal: Option<&[Move]>, w: &mut CardWork, logits: &mut Vec<f32>) -> f32 {
        self.observer.observe_into(g, me, &mut w.obs);
        match legal {
            Some(l) => self.moves_into(g, me, l, w),
            None => w.n_moves = 0,
        }
        self.eval_work(w, logits)
    }

    /// The network's value of the observation in `w` and one logit per move of `w.moves[..w.n_moves]` into `logits`.
    pub fn eval_work(&self, w: &mut CardWork, logits: &mut Vec<f32>) -> f32 {
        self.eval.evaluate_with(&w.obs, &w.moves[..w.n_moves], &mut w.scratch, logits)
    }

    /// The recorded decision of a search at `seen` (the searched copy for `Redeal::Known`): the observation from `me`'s
    /// side, and the moves of `order` (indexes into `legal`, the most visited first) with their visits.
    pub fn decision(&self, seen: &Game, me: u8, legal: &[Move], order: &[usize], visits: &[u32], root_value: f32) -> CardDecision {
        let obs = self.observer.observe(seen, me);
        let mut all: Vec<(MoveCode, MoveObs)> = Vec::with_capacity(legal.len());
        self.observer.moves_of_version(seen, me, legal, self.moves_version(), &mut all);
        CardDecision {
            ply: 0,
            legal: legal.len().min(usize::from(u16::MAX)) as u16,
            mover: me,
            obs,
            moves: order.iter().map(|&i| all[i].1.clone()).collect(),
            visits: order.iter().map(|&i| visits[i].min(u32::from(u16::MAX)) as u16).collect(),
            legal_index: order.iter().map(|&i| i.min(usize::from(u16::MAX)) as u16).collect(),
            root_value,
            played: NO_MOVE,
            assisted: false,
        }
    }
}

/// The CardNet pilot of the network file `net` read with the encoder file `encoder` and the built-in card token
/// table, made once per process and kept for its lifetime (a driver's workers share it: the tables are read-only). The
/// same pair of paths gives the same pilot.
pub fn load_static(net: &Path, encoder: &Path) -> Result<&'static CardNetPilot<'static>, String> {
    type Key = (PathBuf, PathBuf);
    static LOADED: OnceLock<Mutex<HashMap<Key, &'static CardNetPilot<'static>>>> = OnceLock::new();
    let key = (net.to_path_buf(), encoder.to_path_buf());
    let mut map = LOADED.get_or_init(|| Mutex::new(HashMap::new())).lock().map_err(|_| "a CardNet loader panicked".to_string())?;
    if let Some(p) = map.get(&key) {
        return Ok(p);
    }
    let enc: &'static Encoder = Box::leak(Box::new(Encoder::try_load(encoder)?));
    let pilot: &'static CardNetPilot<'static> = Box::leak(Box::new(CardNetPilot::load(net, enc, &CardTokens::builtin())?));
    map.insert(key, pilot);
    Ok(pilot)
}

/// A CardNet search's work space: the observation, the moves, the move codes and slots they are made from, and the
/// network's scratch.
pub struct CardWork {
    pub obs: Obs,
    /// The moves of the last call, `moves[..n_moves]` (longer: buffers kept for reuse).
    pub moves: Vec<MoveObs>,
    pub n_moves: usize,
    codes: Vec<MoveCode>,
    slots: Vec<(Option<u8>, Option<u8>)>,
    scratch: EvalScratch,
}

impl CardWork {
    pub fn new() -> CardWork {
        CardWork { obs: Observer::empty(), moves: Vec::new(), n_moves: 0, codes: Vec::new(), slots: Vec::new(), scratch: EvalScratch::default() }
    }
}

impl Default for CardWork {
    fn default() -> Self {
        CardWork::new()
    }
}

/// One recorded decision of a CardNet search (az::AzPilot `card_decisions`): what a training record holds but the game
/// id and the result (`into_record`). bin az_selfplay sets `ply`, `played` and `assisted` as the game goes on.
#[derive(Clone, Debug, PartialEq)]
pub struct CardDecision {
    /// Moves played in the game before this decision (set by the driver).
    pub ply: u32,
    /// Legal moves at the decision (`moves` keeps at most `az::MAX_RECORDED_MOVES` of them).
    pub legal: u16,
    pub mover: u8,
    /// The observation from the mover's side (of the searched copy for `Redeal::Known`).
    pub obs: Obs,
    /// The recorded moves, the most visited first.
    pub moves: Vec<MoveObs>,
    /// Visits per recorded move.
    pub visits: Vec<u16>,
    /// Each recorded move's index in the decision's legal moves (`Game::legal`).
    pub legal_index: Vec<u16>,
    /// The search's value at the root, mover's side.
    pub root_value: f32,
    /// The move played, as an index into `moves` (`record::NO_MOVE` if it is not among them; `set_played`).
    pub played: u16,
    /// The move played was chosen by forced practice (crate::combo), not by the pilot.
    pub assisted: bool,
}

impl CardDecision {
    /// Records the move played, by its index `k` in the decision's legal moves, and whether forced practice chose it.
    pub fn set_played(&mut self, k: usize, assisted: bool) {
        self.played = self.legal_index.iter().position(|&i| usize::from(i) == k).map_or(NO_MOVE, |p| p as u16);
        self.assisted = assisted;
    }

    /// The training record of this decision of game `game`, whose result for the mover is `z` (+1 won, -1 lost, 0).
    pub fn into_record(self, game: u64, z: f32) -> ObsRecord {
        assert!(self.obs.effects.is_some(),"new live records must capture public effects");
        ObsRecord {
            game,
            ply: self.ply,
            mover: self.mover,
            legal: self.legal,
            root_value: self.root_value,
            z,
            played: self.played,
            origin: Origin::of_selfplay(self.assisted),
            obs: self.obs,
            moves: self.moves,
            visits: self.visits,
        }
    }
}
