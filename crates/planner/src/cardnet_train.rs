//! Training CardNet on self-play records (docs/CARDNET.md 4): the machinery of bin cardnet_train and bin cardnet_loop.
//!
//! * The records (`Records`): crate::cardnet::record files (bin az_selfplay's `obs-NN.cnr`, bin cardnet_reencode's), or
//!   folders of them (every `.cnr` file in name order), kept in memory as the files' bytes (about 2-4 KB a decision)
//!   and decoded batch by batch, so a window of generations fits where decoded observations would not. Every record is
//!   decoded and checked once when it is read: against the network's sizes (scalars, move numbers, kinds) and the card
//!   token table (cards, abilities), and every entity link against its observation, so a bad record stops the run
//!   before any training. A decision with no recorded move or no visit is kept out of training (as crate::az_train).
//! * The held-out split (`Records::split`): about one deal in `every`, by pair id (game id / 2: both starts of a deal share
//!   its decks), never trained on; crate::az_train `Data::split`'s rule.
//! * Training (`train`): `passes` passes over the training decisions, a pass being (training decisions / batch) steps
//!   (rounded; the last pass ends at round(passes x decisions / batch) steps), each step `batch` decisions drawn with
//!   replacement from numpy's default_rng(seed) stream (crate::pycompat `Pcg64::integers`, the draws crate::az_train
//!   makes), CardNet's loss and gradients (`CardNet::loss_and_grads_threads`: value loss against (1 - q_weight) z +
//!   q_weight q, policy cross-entropy against the visit shares, value_weight times the value loss plus the policy loss)
//!   and an Adam step with weight decay (`cardnet::model::Adam`, fresh for each call, as crate::az_train). After each
//!   pass: the pass's mean training statistics and the held-out statistics (the value against the games' results alone,
//!   as crate::az_train `evaluate`). Deterministic for a seed and a thread count (the threads change only the order of
//!   the gradient sums).
//! * The parts reader's residual (`train_with`, docs/CARDNET.md 9.1): E_full's own decay in each Adam step
//!   (`Adam::update_with`) and each batch's residual drop (`ResidualDrop`, drawn from a stream of its own, so the
//!   batches are the same with or without it); the record adds the reader, the settings, and the mean size of a leaf's
//!   shared encoding and of its residual row before and after (`CardNet::residual_report`).
//! * Practice (`train_mixed`, `Practice`; docs/CARDNET.md 9.2 and 9.7, interface 6): with practice records (bin
//!   cardnet_practice's, origins 2 and 3, crate::cardnet::record `Origin`) and a share F, every batch draws
//!   round(F x batch) of its examples from the practice records, with replacement, from their own stream (numpy's
//!   default_rng(seed ^ `PRACTICE_STREAM`)), and the rest from the self-play records exactly as before (the self-play
//!   draws are the first batch - round(F x batch) numbers of the seed's stream at each step). The step count is
//!   unchanged (passes x self-play training decisions / batch), so practice displaces self-play examples and an arm
//!   with practice trains the same number of examples as one without. The practice records are split like the
//!   self-play ones (one scenario in `held_out_every` by pair id, never trained on) and their held-out statistics are
//!   reported before training and after every pass. A practice position the teacher was unsure of (origin 3) is a
//!   value example only (`as_trained`). With F = 0 (the default) or no practice records nothing of this runs: the
//!   network trained is bit for bit the one `train` gives (tests/teacher.rs). Self-play data holding a practice record
//!   is refused (practice goes through `Practice`, never through the self-play pool).
//! * Practice per file and per kind (docs/CARDNET.md 9.11; planner/COUPLED_LOOP.md 5): the training record's
//!   `practice.by_file` counts, per practice file, its records, its training and held-out records by origin, the examples
//!   drawn into training and the value-only ones among them, and gives its held-out statistics before and after
//!   training, reliable and value-only apart; `practice.by_kind` sums its files per kind (a file's kind is in its name,
//!   `practice-<kind>-<property>.cnr`; an older file's is `UNSPLIT_KIND`) and evaluates all their held-out records together.
//!   `top1_reliable_end`, the held-out top-1 agreement on reliable positions after training, is the curriculum's
//!   advance statistic. Counting draws reads no random number: the network trained is unchanged.
use std::path::{Path, PathBuf};
use std::time::Instant;

use serde_json::{json, Value};

use crate::az_train::{Stats, EVAL_BATCH};
use crate::cardnet::model::{Adam, CardNet, CardNetConfig, ResidualOpts, DROP_STREAM};
use crate::cardnet::record::{self, ObsRecord, Origin};
use crate::cardnet::tokens::CardTokens;
use crate::cardnet::{CardIx, NO_ABILITY, NO_CARD, NO_ENTITY};
use crate::pycompat::Pcg64;

/// One deal in this many is held out by default (crate::az_train `VALIDATION_EVERY`).
pub const HELD_OUT_EVERY: u64 = crate::az_train::VALIDATION_EVERY;

/// What a record must fit: the network's sizes and the card token table.
pub struct Fit<'a> {
    pub cfg: &'a CardNetConfig,
    pub tokens: &'a CardTokens,
}

/// Every record of some record files, as the files' bytes, with each record's place, game and usability.
pub struct Records {
    /// Each file's bytes (length-prefixed payloads).
    bytes: Vec<Vec<u8>>,
    /// Per record: (file, payload offset, payload length).
    at: Vec<(u32, u64, u32)>,
    /// Per record: its game id.
    pub game: Vec<u64>,
    /// Per record: it has a recorded move and a visit (trainable; a value-only practice record needs a move only).
    pub usable: Vec<bool>,
    /// Per record: where it came from (self-play, assisted self-play, practice, practice value-only).
    pub origin: Vec<Origin>,
    /// The files read, in order, with their record counts.
    pub files: Vec<(PathBuf, usize)>,
}

/// The record files of `inputs`: a file is itself; a folder gives its `.cnr` files in name order.
pub fn record_files(inputs: &[PathBuf]) -> Result<Vec<PathBuf>, String> {
    let mut out = Vec::new();
    for p in inputs {
        if p.is_dir() {
            let mut fs: Vec<PathBuf> = std::fs::read_dir(p)
                .map_err(|e| format!("{}: {e}", p.display()))?
                .filter_map(|e| e.ok().map(|e| e.path()))
                .filter(|f| f.extension().is_some_and(|x| x == "cnr") && f.is_file())
                .collect();
            fs.sort();
            if fs.is_empty() {
                return Err(format!("{}: no .cnr record files", p.display()));
            }
            out.extend(fs);
        } else if p.is_file() {
            out.push(p.clone());
        } else {
            return Err(format!("{}: no such file or folder", p.display()));
        }
    }
    Ok(out)
}

/// Checks a decoded record against the network's sizes and the card token table.
pub fn check_record(r: &ObsRecord, fit: &Fit) -> Result<(), String> {
    let (cfg, n_cards) = (fit.cfg, fit.tokens.len());
    let card_ok = |c: CardIx| c == NO_CARD || usize::from(c) < n_cards;
    let o = &r.obs;
    if o.scalars.len() != cfg.n_scalars {
        return Err(format!("{} scalars, the network reads {}", o.scalars.len(), cfg.n_scalars));
    }
    let ne = o.entities.len();
    if cfg.effect_vocab>0 {
        if cfg.effect_vocab!=crate::cardnet::effects::vocabulary().len() {return Err("public effect vocabulary mismatch".into());}
        let effects=o.effects.as_deref().ok_or("record lacks public effects; replay re-encode before training")?;
        crate::cardnet::effects::validate(effects,&o.entities,n_cards)?;
    }
    let ent_ok = |e: u16| e == NO_ENTITY || usize::from(e) < ne;
    for (i, e) in o.entities.iter().enumerate() {
        if !card_ok(e.card) || !e.under.iter().all(|&c| card_ok(c)) || !ent_ok(e.at) {
            return Err(format!("entity {i}: a card beyond the table's {n_cards} or a location beyond the {ne} entities"));
        }
    }
    if !o.zones.iter().flatten().all(|&c| card_ok(c)) || !o.known.iter().all(|k| card_ok(k.card) && ent_ok(k.entity)) {
        return Err(format!("a zone or known card beyond the table's {n_cards} cards"));
    }
    for p in o.pending.iter().chain(o.resolving.iter()) {
        if !card_ok(p.card) || !card_ok(p.subject) || !ent_ok(p.source) || !ent_ok(p.subject_entity) {
            return Err(format!("a pending ability names a card or an entity out of range: {p:?}"));
        }
        if p.ability != NO_ABILITY && (p.card == NO_CARD || usize::from(p.ability) >= fit.tokens.abilities[usize::from(p.card)].len()) {
            return Err(format!("a pending ability's index is beyond its card's abilities: {p:?}"));
        }
    }
    if !o.picked.iter().all(|p| card_ok(p.card) && ent_ok(p.entity)) {
        return Err("a pick names a card or an entity out of range".into());
    }
    if r.visits.len() != r.moves.len() {
        return Err(format!("{} visit counts for {} moves", r.visits.len(), r.moves.len()));
    }
    for (k, m) in r.moves.iter().enumerate() {
        if cfg.moves_version() == crate::cardnet::MOVES_V6 { crate::cardnet::check_v6_roles(m,ne).map_err(|e|format!("move {k}: {e}"))?; }
        if usize::from(m.kind) >= cfg.n_kinds || m.nums.len() != cfg.move_nums || !m.cards.iter().all(|&c| card_ok(c))
            || !ent_ok(m.actor) || !ent_ok(m.target) {
            return Err(format!("move {k}: kind {}, {} numbers (the network reads {} kinds, {} numbers), or a card or entity out of range",
                               m.kind, m.nums.len(), cfg.n_kinds, cfg.move_nums));
        }
    }
    if r.played != record::NO_MOVE && usize::from(r.played) >= r.moves.len() {
        return Err(format!("played {} of {} recorded moves", r.played, r.moves.len()));
    }
    Ok(())
}

impl Records {
    /// Reads every record of `inputs` (`record_files`), decoding and checking each against `fit` when given, on
    /// `threads` threads (a file per thread at a time; the result does not depend on the thread count).
    pub fn load(inputs: &[PathBuf], fit: Option<&Fit>, threads: usize) -> Result<Records, String> {
        let files = record_files(inputs)?;
        type Part = Result<(Vec<u8>, Vec<(u64, u32)>, Vec<u64>, Vec<bool>, Vec<Origin>), String>;
        let read = |path: &Path| -> Part {
            let bytes = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
            let (mut at, mut game, mut usable, mut origin) = (Vec::new(), Vec::new(), Vec::new(), Vec::new());
            let mut i = 0usize;
            while i < bytes.len() {
                if i + 4 > bytes.len() {
                    return Err(format!("{}: truncated after {} records", path.display(), at.len()));
                }
                let n = u32::from_le_bytes(bytes[i..i + 4].try_into().expect("4 bytes")) as usize;
                let (s, e) = (i + 4, i + 4 + n);
                if e > bytes.len() {
                    return Err(format!("{}: record {} is truncated", path.display(), at.len()));
                }
                let r = record::decode(&bytes[s..e]).map_err(|err| format!("{}: record {}: {err}", path.display(), at.len()))?;
                if let Some(fit) = fit {
                    check_record(&r, fit).map_err(|err| format!("{}: record {} (game {} ply {}): {err}", path.display(), at.len(), r.game, r.ply))?;
                }
                at.push((s as u64, n as u32));
                game.push(r.game);
                usable.push(!r.moves.is_empty() && (r.origin == Origin::PracticeValueOnly || r.visits.iter().any(|&v| v > 0)));
                origin.push(r.origin);
                i = e;
            }
            Ok((bytes, at, game, usable, origin))
        };
        let threads = threads.max(1).min(files.len().max(1));
        let mut parts: Vec<Option<Part>> = (0..files.len()).map(|_| None).collect();
        std::thread::scope(|sc| {
            let handles: Vec<_> = (0..threads)
                .map(|t| {
                    let (files, read) = (&files, &read);
                    sc.spawn(move || (t..files.len()).step_by(threads).map(|k| (k, read(&files[k]))).collect::<Vec<_>>())
                })
                .collect();
            for h in handles {
                for (k, p) in h.join().expect("a record reader panicked") {
                    parts[k] = Some(p);
                }
            }
        });
        let mut out = Records { bytes: Vec::new(), at: Vec::new(), game: Vec::new(), usable: Vec::new(), origin: Vec::new(), files: Vec::new() };
        for (k, (path, part)) in files.iter().zip(parts).enumerate() {
            let (bytes, at, game, usable, origin) = part.expect("every file read")?;
            out.files.push((path.clone(), at.len()));
            out.at.extend(at.into_iter().map(|(s, n)| (k as u32, s, n)));
            out.game.extend(game);
            out.usable.extend(usable);
            out.origin.extend(origin);
            out.bytes.push(bytes);
        }
        Ok(out)
    }

    /// The number of records.
    pub fn len(&self) -> usize {
        self.at.len()
    }

    pub fn is_empty(&self) -> bool {
        self.at.is_empty()
    }

    /// The bytes held.
    pub fn bytes(&self) -> usize {
        self.bytes.iter().map(|b| b.len()).sum()
    }

    /// Record `k`, decoded.
    pub fn get(&self, k: usize) -> ObsRecord {
        let (f, s, n) = self.at[k];
        let b = &self.bytes[f as usize][s as usize..s as usize + n as usize];
        record::decode(b).expect("a record checked when it was read")
    }

    /// Record `k` as the loss reads it (`as_trained`): `get`'s record, a value-only practice record reduced to its value.
    pub fn get_trained(&self, k: usize) -> ObsRecord {
        as_trained(self.get(k))
    }

    /// The file record `k` came from (its index in `files`).
    pub fn file_of(&self, k: usize) -> usize {
        self.at[k].0 as usize
    }

    /// The number of records of each origin among `ids`, in `Origin::ALL` order.
    pub fn origins(&self, ids: &[usize]) -> [usize; 4] {
        let mut n = [0usize; 4];
        for &k in ids {
            n[self.origin[k] as usize] += 1;
        }
        n
    }

    /// (training ids, held-out ids): about one deal in `every` by pair id (game / 2), as crate::az_train `Data::split`
    /// chooses it, is held out (none for `every` 0); records not `usable` are in neither.
    pub fn split(&self, every: u64) -> (Vec<usize>, Vec<usize>) {
        let (mut tr, mut va) = (Vec::new(), Vec::new());
        for k in 0..self.len() {
            if !self.usable[k] {
                continue;
            }
            let pair = self.game[k] / 2;
            if every > 0 && (pair.wrapping_mul(2_654_435_761) & 0xFFFF_FFFF) % every == 0 {
                va.push(k);
            } else {
                tr.push(k);
            }
        }
        (tr, va)
    }
}

/// A record as the loss reads it. A practice position the teacher was unsure of (`Origin::PracticeValueOnly`) keeps only
/// its first move, with one visit: a softmax over one move is exactly 1 and so is its target, so the example's policy
/// loss and policy gradient are exactly 0, and only its value (against `z` and `root_value`, both the teacher's value)
/// trains. The value reads the observation alone (CardNet's trunk, crate::cardnet::model): never the moves, so dropping
/// them changes nothing else. Every other record is returned as it is.
pub fn as_trained(mut r: ObsRecord) -> ObsRecord {
    if r.origin == Origin::PracticeValueOnly && !r.moves.is_empty() {
        r.moves.truncate(1);
        r.visits.clear();
        r.visits.push(1);
    }
    r
}

/// The practice draws' own stream: numpy's default_rng(seed ^ PRACTICE_STREAM), so the self-play draws keep the seed's.
pub const PRACTICE_STREAM: u64 = 0x7072_6163_7469_6365;

/// The kind of a practice file without one in its name (older files: `practice-<property>.cnr`, `practice-<family>.cnr`).
pub const UNSPLIT_KIND: &str = "unsplit";

/// A practice file's kind and property, from its name `practice-<kind>-<property>.cnr` (bin cardnet_practice since
/// docs/CARDNET.md 9.11; the kind one of scenarios::combos `Kind`'s); None for any other name.
pub fn practice_file_kind(path: &Path) -> Option<(String, String)> {
    let stem = path.file_stem()?.to_str()?;
    let (kind, prop) = stem.strip_prefix("practice-")?.split_once('-')?;
    let k = crate::scenarios::combos::Kind::parse(kind)?;
    (k.name() == kind && !prop.is_empty()).then(|| (kind.to_string(), prop.to_string()))
}

/// Practice records drawn at a fixed share of every batch (module notes; docs/CARDNET.md 9.7, interface 6).
pub struct Practice<'a> {
    /// The practice records (bin cardnet_practice's): origins 2 and 3 only.
    pub data: &'a Records,
    /// The share of each batch drawn from them, in [0, 1): round(share x batch) examples (`per_batch`).
    pub share: f64,
}

impl Practice<'_> {
    /// The practice examples of a batch of `batch`.
    pub fn per_batch(&self, batch: usize) -> usize {
        ((self.share * batch as f64).round() as usize).min(batch)
    }
}

/// `train`'s settings (docs/CARDNET.md 4, the P4 recipe: lr 1e-4, 4 passes, q-weight 0.5).
#[derive(Clone, Debug)]
pub struct TrainSettings {
    /// Explicit opt-in for frozen legacy parity/control experiments only.
    pub allow_legacy_effects: bool,
    /// Passes over the training decisions.
    pub passes: f64,
    pub batch: usize,
    pub lr: f64,
    pub wd: f64,
    pub value_weight: f64,
    pub q_weight: f64,
    /// The batches' draws: numpy's default_rng(seed) stream.
    pub seed: u64,
    /// Threads each batch's loss and gradients are split over (and the held-out evaluations).
    pub threads: usize,
    /// One deal in this many is held out (0: none).
    pub held_out_every: u64,
    /// One practice scenario in this many is held out (by pair id), apart from the self-play records' `held_out_every`, so a
    /// curriculum's per-kind held-out statistic has enough positions (COUPLED_LOOP.md 5); the default keeps `HELD_OUT_EVERY`.
    pub practice_held_out_every: u64,
}

impl Default for TrainSettings {
    fn default() -> Self {
        TrainSettings { allow_legacy_effects:false, passes: 4.0, batch: 512, lr: 1e-4, wd: 1e-4, value_weight: 1.0, q_weight: 0.5, seed: 0, threads: 8,
                        held_out_every: HELD_OUT_EVERY, practice_held_out_every: HELD_OUT_EVERY }
    }
}

/// The statistics as a JSON object (`Stats::NAMES`, then `decisions`), or null.
pub fn stats_json(s: Option<Stats>, decisions: usize) -> Value {
    match s {
        None => Value::Null,
        Some(s) => {
            let mut o = serde_json::Map::new();
            for (k, v) in Stats::NAMES.iter().zip(s.values()) {
                o.insert(k.to_string(), json!(v));
            }
            o.insert("decisions".into(), json!(decisions));
            Value::Object(o)
        }
    }
}

/// The loss statistics over `ids` (None for none): the value against the games' results alone (q_weight 0) and the
/// policy against the visits, `EVAL_BATCH` decisions at a time on `threads` threads, each part weighted by its size and
/// added in order.
pub fn evaluate(net: &CardNet, tokens: &CardTokens, data: &Records, ids: &[usize], threads: usize) -> Option<Stats> {
    if ids.is_empty() {
        return None;
    }
    let chunks: Vec<&[usize]> = ids.chunks(EVAL_BATCH).collect();
    let threads = threads.max(1).min(chunks.len());
    let mut parts: Vec<[f64; 5]> = vec![[0.0; 5]; chunks.len()];
    std::thread::scope(|sc| {
        let handles: Vec<_> = (0..threads)
            .map(|t| {
                let chunks = &chunks;
                sc.spawn(move || {
                    (t..chunks.len())
                        .step_by(threads)
                        .map(|c| {
                            let recs: Vec<ObsRecord> = chunks[c].iter().map(|&k| data.get_trained(k)).collect();
                            let batch: Vec<&ObsRecord> = recs.iter().collect();
                            let s = net.stats(tokens, &batch, 0.0, 1.0);
                            (c, s.values().map(|v| v * chunks[c].len() as f64))
                        })
                        .collect::<Vec<_>>()
                })
            })
            .collect();
        for h in handles {
            for (c, v) in h.join().expect("an evaluation thread panicked") {
                parts[c] = v;
            }
        }
    });
    let mut tot = [0f64; 5];
    for p in &parts {
        for k in 0..5 {
            tot[k] += p[k];
        }
    }
    Some(Stats::from_values(tot.map(|t| t / ids.len() as f64)))
}

/// Trains `net` in place on `data` (module notes) and returns the training record: the settings, the records read, the
/// held-out statistics before and after, each pass's training and held-out statistics, the running averages of the
/// batches' statistics (0.98 old + 0.02 new, as crate::az_train), the seconds and training examples per hour. `log` gets
/// a line per pass.
pub fn train(net: &mut CardNet, tokens: &CardTokens, data: &Records, s: &TrainSettings, log: &mut dyn FnMut(&str)) -> Result<Value, String> {
    train_full(net, tokens, data, None, s, &ResidualOpts::default(), log)
}

/// `train` with the parts reader's residual settings `r` (module notes; an error for nonzero settings on a network with
/// the token reader).
pub fn train_with(net: &mut CardNet, tokens: &CardTokens, data: &Records, s: &TrainSettings, r: &ResidualOpts, log: &mut dyn FnMut(&str))
                  -> Result<Value, String> {
    train_full(net, tokens, data, None, s, r, log)
}

/// The held-out statistics of the practice records `ids` (`as_trained`): the reliable positions (origin 2: value against
/// the teacher's value, policy against the teacher's pruned visits) and the unsure ones (origin 3: value only), apart.
fn practice_held_out(net: &CardNet, tokens: &CardTokens, p: &Records, ids: &[usize], threads: usize) -> Value {
    let (pv, vo): (Vec<usize>, Vec<usize>) = ids.iter().partition(|&&k| p.origin[k] == Origin::Practice);
    json!({"policy_and_value": stats_json(evaluate(net, tokens, p, &pv, threads), pv.len()),
           "value_only": stats_json(evaluate(net, tokens, p, &vo, threads), vo.len())})
}

/// Per practice file: the held-out statistics of its held-out records `va` (`practice_held_out`), in file order.
fn practice_by_file(net: &CardNet, tokens: &CardTokens, p: &Records, va: &[usize], threads: usize) -> Vec<(Value, Value)> {
    let mut per: Vec<Vec<usize>> = vec![Vec::new(); p.files.len()];
    for &k in va {
        per[p.file_of(k)].push(k);
    }
    let mut kinds: std::collections::BTreeMap<String, Vec<usize>> = std::collections::BTreeMap::new();
    for (f, ids) in per.iter().enumerate() {
        kinds.entry(file_kind(p, f).0).or_default().extend(ids);
    }
    let mut out: Vec<(Value, Value)> = per.iter().map(|ids| (practice_held_out(net, tokens, p, ids, threads), Value::Null)).collect();
    // each kind's held-out statistics ride on its first file's entry (`practice_tables` reads them there)
    for (kind, ids) in kinds {
        let first = (0..p.files.len()).find(|&f| file_kind(p, f).0 == kind).expect("a file of the kind");
        out[first].1 = practice_held_out(net, tokens, p, &ids, threads);
    }
    out
}

/// File `f`'s kind and property (`practice_file_kind`; `UNSPLIT_KIND` and the file's stem for an older name).
fn file_kind(p: &Records, f: usize) -> (String, String) {
    let path = &p.files[f].0;
    practice_file_kind(path).unwrap_or_else(|| (UNSPLIT_KIND.to_string(), path.file_stem().map_or(String::new(), |x| x.to_string_lossy().to_string())))
}

/// The practice records' `by_file` and `by_kind` tables (module notes): per file and per kind, the records, the training
/// and held-out records by origin, the draws, and the held-out statistics before (`start`) and after (`end`) training.
fn practice_tables(p: &Records, tr: &[usize], va: &[usize], drawn: &[[usize; 2]], start: &[(Value, Value)], end: &[(Value, Value)]) -> (Value, Value) {
    let n = p.files.len();
    let count = |ids: &[usize]| -> Vec<[usize; 4]> {
        let mut c = vec![[0usize; 4]; n];
        for &k in ids {
            c[p.file_of(k)][p.origin[k] as usize] += 1;
        }
        c
    };
    let (ct, cv) = (count(tr), count(va));
    let row = |records: usize, t: [usize; 4], v: [usize; 4], d: [usize; 2]| -> Value {
        json!({"records": records, "train": t[2] + t[3], "train_reliable": t[2], "train_value_only": t[3], "held_out": v[2] + v[3],
               "held_out_reliable": v[2], "held_out_value_only": v[3], "drawn": d[0], "drawn_value_only": d[1]})
    };
    let mut by_file = Vec::new();
    let mut kinds: std::collections::BTreeMap<String, (Vec<String>, usize, [usize; 4], [usize; 4], [usize; 2], Value, Value)> =
        std::collections::BTreeMap::new();
    for f in 0..n {
        let (kind, prop) = file_kind(p, f);
        let name = p.files[f].0.file_name().map_or(String::new(), |x| x.to_string_lossy().to_string());
        let mut v = row(p.files[f].1, ct[f], cv[f], drawn[f]);
        v["file"] = json!(p.files[f].0.display().to_string());
        v["name"] = json!(name);
        v["kind"] = json!(kind);
        v["property"] = json!(prop);
        v["held_out_start"] = start[f].0.clone();
        v["held_out_end"] = end[f].0.clone();
        by_file.push(v);
        let e = kinds.entry(kind).or_insert_with(|| (Vec::new(), 0, [0; 4], [0; 4], [0; 2], Value::Null, Value::Null));
        e.0.push(name);
        e.1 += p.files[f].1;
        for o in 0..4 {
            e.2[o] += ct[f][o];
            e.3[o] += cv[f][o];
        }
        e.4[0] += drawn[f][0];
        e.4[1] += drawn[f][1];
        if !start[f].1.is_null() {
            (e.5, e.6) = (start[f].1.clone(), end[f].1.clone());
        }
    }
    let by_kind: serde_json::Map<String, Value> = kinds
        .into_iter()
        .map(|(kind, (files, records, t, v, d, hs, he))| {
            let mut row = row(records, t, v, d);
            row["files"] = json!(files);
            row["top1_reliable_end"] = he["policy_and_value"]["top1_agree"].clone();
            row["reliable_held_out_end"] = he["policy_and_value"]["decisions"].as_u64().map_or(json!(0), |x| json!(x));
            row["top1_reliable_start"] = hs["policy_and_value"]["top1_agree"].clone();
            row["held_out_start"] = hs;
            row["held_out_end"] = he;
            (kind, row)
        })
        .collect();
    (json!(by_file), Value::Object(by_kind))
}

/// `train` with practice records drawn at a fixed share of every batch (module notes): None, or a share of 0, trains
/// exactly as `train`. The training record adds `practice` (the records, the share, the examples drawn and the practice
/// held-out statistics) when practice is given.
pub fn train_mixed(net: &mut CardNet, tokens: &CardTokens, data: &Records, practice: Option<&Practice>, s: &TrainSettings,
                   log: &mut dyn FnMut(&str)) -> Result<Value, String> {
    train_full(net, tokens, data, practice, s, &ResidualOpts::default(), log)
}

/// The trainer behind `train`, `train_with` and `train_mixed`: practice records at a share (None or 0: none) and the
/// parts reader's residual settings `r` (the defaults: none). With neither, it is `train` bit for bit.
pub fn train_full(net: &mut CardNet, tokens: &CardTokens, data: &Records, practice: Option<&Practice>, s: &TrainSettings,
                  r: &ResidualOpts, log: &mut dyn FnMut(&str)) -> Result<Value, String> {
    if s.batch == 0 || !(s.passes > 0.0) {
        return Err("the batch and the passes must be positive".into());
    }
    if net.cfg.effect_vocab==0 && !s.allow_legacy_effects {
        return Err("training with legacy missing-effect inputs is disabled; migrate_public_effects and replay-reencode records (explicit frozen controls may opt in)".into());
    }
    net.check_tokens(tokens)?;
    r.check(&net.reader)?;
    let norms_start = net.residual_report(tokens);
    if let Some(k) = data.origin.iter().position(|o| o.is_practice()) {
        return Err(format!("record {k} of the self-play data is a practice record ({}): practice records are drawn through the \
                            practice share", data.origin[k].name()));
    }
    let n_p = practice.map_or(0, |p| p.per_batch(s.batch));
    let (ptr, pva) = match practice {
        None => (Vec::new(), Vec::new()),
        Some(p) => {
            if !(0.0..1.0).contains(&p.share) {
                return Err(format!("the practice share {} is not in [0, 1)", p.share));
            }
            if let Some(k) = p.data.origin.iter().position(|o| !o.is_practice()) {
                return Err(format!("practice record {k} has origin {}: practice records are origins 2 and 3", p.data.origin[k].name()));
            }
            p.data.split(s.practice_held_out_every)
        }
    };
    if n_p > 0 && ptr.is_empty() {
        return Err(format!("a practice share of {n_p} a batch, but no practice training records ({} held out)", pva.len()));
    }
    if n_p >= s.batch {
        return Err(format!("the practice share leaves no self-play example in a batch of {}", s.batch));
    }
    let (tr, va) = data.split(s.held_out_every);
    if tr.is_empty() {
        return Err(format!("no training decisions among {} records ({} held out)", data.len(), va.len()));
    }
    let per_pass = tr.len() as f64 / s.batch as f64;
    let steps = ((s.passes * per_pass).round() as usize).max(1);
    let n_passes = s.passes.ceil() as usize;
    let t0 = Instant::now();
    let start = evaluate(net, tokens, data, &va, s.threads);
    if let Some(h) = start {
        log(&format!("  held out before: value {:.4} policy {:.4} ({} decisions)", h.value_loss, h.policy_loss, va.len()));
    }
    let practice_start = practice.map(|p| practice_held_out(net, tokens, p.data, &pva, s.threads));
    let mut adam = Adam::new(net);
    let mut rng = Pcg64::from_seed(s.seed);
    let mut drop_rng = Pcg64::from_seed(s.seed ^ DROP_STREAM);
    // the self-play draws of a step; with no practice share, the whole batch as before
    let mut draws = vec![0u64; s.batch - n_p];
    let mut prng = Pcg64::from_seed(s.seed ^ PRACTICE_STREAM);
    let mut pdraws = vec![0u64; n_p];
    // practice examples drawn: all, value-only; and per practice file
    let mut drawn = [0usize; 2];
    let mut drawn_by_file: Vec<[usize; 2]> = vec![[0usize; 2]; practice.map_or(0, |p| p.data.files.len())];
    let practice_files_start = practice.map(|p| practice_by_file(net, tokens, p.data, &pva, s.threads));
    let mut run: Option<[f64; 5]> = None;
    let (mut step, mut train_secs) = (0usize, 0f64);
    let mut passes = Vec::with_capacity(n_passes);
    let mut end = start;
    for p in 1..=n_passes {
        let last = if p == n_passes { steps } else { ((p as f64 * per_pass).round() as usize).clamp(step, steps) };
        let (first, tp) = (step + 1, Instant::now());
        let mut sums = [0f64; 5];
        while step < last {
            step += 1;
            rng.integers(tr.len() as u64, &mut draws);
            let mut recs: Vec<ObsRecord> = draws.iter().map(|&d| data.get(tr[d as usize])).collect();
            if let (Some(pr), true) = (practice, n_p > 0) {
                prng.integers(ptr.len() as u64, &mut pdraws);
                for &d in &pdraws {
                    let k = ptr[d as usize];
                    let value_only = usize::from(pr.data.origin[k] == Origin::PracticeValueOnly);
                    drawn[0] += 1;
                    drawn[1] += value_only;
                    let f = &mut drawn_by_file[pr.data.file_of(k)];
                    f[0] += 1;
                    f[1] += value_only;
                    recs.push(pr.data.get_trained(k));
                }
            }
            let batch: Vec<&ObsRecord> = recs.iter().collect();
            let drop = r.next_drop(&mut drop_rng);
            let (st, mut g) = net.loss_and_grads_with(tokens, &batch, s.q_weight, s.value_weight, s.threads, drop);
            adam.update_with(net, &mut g, s.lr, s.wd, r.decay);
            let vals = st.values();
            if vals.iter().any(|v| !v.is_finite()) {
                return Err(format!("step {step}: the loss is not finite ({vals:?}): training diverged"));
            }
            let mut r = run.unwrap_or(vals);
            for k in 0..5 {
                r[k] = 0.98 * r[k] + 0.02 * vals[k];
                sums[k] += vals[k];
            }
            run = Some(r);
        }
        let secs = tp.elapsed().as_secs_f64();
        train_secs += secs;
        let n = (step + 1 - first).max(1) as f64;
        let mean = Stats::from_values(sums.map(|x| x / n));
        let held = evaluate(net, tokens, data, &va, s.threads);
        end = held;
        let pheld = practice.map(|pr| practice_held_out(net, tokens, pr.data, &pva, s.threads));
        let pline = |v: &Value, key: &str, what: &str| -> String {
            match v[key]["value_loss"].as_f64() {
                Some(x) if key == "policy_and_value" => format!(" {what} value {x:.4} policy {:.4}", v[key]["policy_loss"].as_f64().unwrap_or(f64::NAN)),
                Some(x) => format!(" {what} value {x:.4}"),
                None => String::new(),
            }
        };
        log(&format!("  pass {p}/{n_passes} (steps {first}-{step}): train value {:.4} policy {:.4} top-1 {:.3}{}{}  [{:.0} decisions/s]",
                     mean.value_loss, mean.policy_loss, mean.top1_agree,
                     held.map_or(String::new(), |h| format!(" | held out value {:.4} policy {:.4}", h.value_loss, h.policy_loss)),
                     pheld.as_ref().map_or(String::new(), |v| {
                         let (a, b) = (pline(v, "policy_and_value", "reliable"), pline(v, "value_only", "unsure"));
                         format!(" | practice held out:{}", if a.is_empty() && b.is_empty() { " none".to_string() } else { a + &b })
                     }),
                     (step + 1 - first) as f64 * s.batch as f64 / secs.max(1e-9)));
        let mut pass = json!({"pass": p, "steps": [first, step], "seconds": secs, "train": stats_json(Some(mean), (step + 1 - first) * s.batch),
                              "held_out": stats_json(held, va.len())});
        if let Some(v) = pheld {
            pass["practice_held_out"] = v;
        }
        passes.push(pass);
    }
    let seconds = t0.elapsed().as_secs_f64();
    let norms = |n: Option<(f64, f64)>| n.map_or(Value::Null, |(a, b)| json!({"shared": a, "residual": b}));
    let reader = match &net.reader {
        crate::cardnet::model::Reader::Tokens => json!({"kind": "tokens"}),
        crate::cardnet::model::Reader::Parts(p) => json!({"kind": "parts", "parts_sha256": p.parts_sha256, "d_part": p.d_part, "d_seg": p.d_seg,
            "residual_decay": r.decay, "residual_drop": r.drop, "leaf_norms_start": norms(norms_start),
            "leaf_norms_end": norms(net.residual_report(tokens)),
            "leaf_norms": "the mean L2 norm of a leaf's shared encoding relu(W_l ...) and of its residual row E_full[token], over every leaf of every ability of the card token table"}),
    };
    let assisted = tr.iter().filter(|&&k| data.origin[k] == Origin::Assisted).count();
    let practice_files_end = practice.map(|p| practice_by_file(net, tokens, p.data, &pva, s.threads));
    let practice_json = practice.map(|p| {
        let o = p.data.origins(&ptr);
        let (by_file, by_kind) = practice_tables(p.data, &ptr, &pva, &drawn_by_file, practice_files_start.as_ref().expect("start"),
                                                 practice_files_end.as_ref().expect("end"));
        json!({"files": p.data.files.iter().map(|(f, n)| json!({"file": f.display().to_string(), "records": n})).collect::<Vec<_>>(),
               "by_file": by_file, "by_kind": by_kind,
               "records": p.data.len(), "usable": p.data.usable.iter().filter(|&&u| u).count(), "train": ptr.len(), "held_out": pva.len(),
               "train_reliable": o[Origin::Practice as usize], "train_value_only": o[Origin::PracticeValueOnly as usize],
               "share": p.share, "per_batch": n_p, "self_play_per_batch": s.batch - n_p, "stream": format!("default_rng(seed ^ {PRACTICE_STREAM:#x})"),
               "drawn": drawn[0], "drawn_value_only": drawn[1], "held_out_start": practice_start, "held_out_end": passes.last().map_or(Value::Null, |x| x["practice_held_out"].clone()),
               "bytes": p.data.bytes(),
               "definitions": {"share": "round(share x batch) examples of every batch are practice records, drawn with replacement from their own stream; the rest are self-play records drawn from the seed's stream as without practice; the step count is unchanged",
                               "value_only": "origin 3 (the teacher was unsure): its first move alone with one visit, so its policy loss and gradient are exactly 0 and only its value trains (cardnet_train::as_trained)",
                               "held_out": "one scenario in held_out_every by pair id (game / 2), never trained on; policy_and_value = origin 2, value_only = origin 3",
                               "batch_statistics": "with practice, the batch statistics include the practice examples; a value-only example adds 0 to the policy loss and counts as a top-1 agreement",
                               "by_file": "per practice file (in the order read): its kind and property (from its name practice-<kind>-<property>.cnr; an older file's kind is \"unsplit\"), records, training and held-out records by origin, the examples drawn into training and the value-only ones among them, and the held-out statistics before and after training, reliable (origin 2) and value-only (origin 3) apart",
                               "by_kind": "the files of each kind together: the same counts summed, and the held-out statistics of all their held-out records; top1_reliable_end is the held-out top-1 agreement on reliable positions after training (the network's most likely move is the teacher's most visited one), reliable_held_out_end its number of positions: the curriculum's advance statistic (planner/COUPLED_LOOP.md 5)"}})
    });
    let mut out = json!({
        "reader": reader,
        "effect_contract": if net.cfg.effect_vocab>0 {crate::cardnet::effects::CONTRACT}else{"legacy-control"},
        "explicit_legacy_effect_control":s.allow_legacy_effects,
        "passes": s.passes, "steps": steps, "batch": s.batch, "lr": s.lr, "wd": s.wd, "value_weight": s.value_weight,
        "q_weight": s.q_weight, "seed": s.seed, "threads": s.threads, "held_out_every": s.held_out_every,
        "records": {"files": data.files.iter().map(|(f, n)| json!({"file": f.display().to_string(), "records": n})).collect::<Vec<_>>(),
                    "decisions": data.len(), "usable": data.usable.iter().filter(|&&u| u).count(), "train": tr.len(),
                    "held_out": va.len(), "train_assisted": assisted, "bytes": data.bytes()},
        "held_out_start": stats_json(start, va.len()),
        "held_out_end": stats_json(end, va.len()),
        "per_pass": passes,
        "running": run.map_or(Value::Null, |r| stats_json(Some(Stats::from_values(r)), steps * s.batch)),
        "seconds": seconds,
        "train_seconds": train_secs,
        "examples_per_hour": (steps * s.batch) as f64 * 3600.0 / train_secs.max(1e-9),
        "definitions": {"held_out": "value against the games' results alone, policy against the visit shares (crate::az_train evaluate)",
                        "train": "the mean of the pass's batch statistics (value against (1 - q_weight) z + q_weight q)",
                        "examples_per_hour": "decisions trained (steps x batch) per hour of training steps, the held-out evaluations excluded"},
        "trainer": {"program": "crates/planner/src/cardnet_train.rs", "threads": s.threads, "build": crate::record::engine_identity()},
    });
    if let Some(p) = practice_json {
        out["practice"] = p;
    }
    Ok(out)
}
