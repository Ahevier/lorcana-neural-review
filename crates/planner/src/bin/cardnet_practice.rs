//! cardnet_practice: practice positions labelled by the teacher (crate::teacher; docs/CARDNET.md 9.2, 9.5.1 and 9.7,
//! interfaces 5 and 6), written as CardNet practice records.
//!
//! ```text
//! cardnet_practice --net NET --encoder ENC --out DIR [--families counted,copy,state,discount,known_hand,shift]
//!                  [--sims 1024] [--seeds 4] [--min-visits 64] [--min-gap 0.05] [--saturation 0.9] [--cpuct 0.75] [--fpu 0.2] [--threads 4]
//!                  [--max-per-family 40] [--seed 20261124] [--no-balance | --balance-net NET] [--preview | --no-preview]
//!                  [--exclude-cards FILE] [--no-held-out] [--hold-back GROUP,...]
//!                  [--verify K [--verify-playouts 8] [--verify-net NET] [--verify-encoder ENC] [--verify-sims 64]
//!                   [--verify-max-plies 3000]] [--label search|playout|auto] [--playouts 64] [--continuation NET
//!                  [--continuation-encoder ENC]] [--playout-sims 64] [--playout-tau 0.1] [--playout-max-plies 3000]
//! cardnet_practice --net NET --encoder ENC --out DIR --combos MECHANISMS.json (--split SPLIT.json | --no-split)
//!                  --balance-net AZNET [--per-kind 8] [--kinds help,prepare,waste,lethal,disrupt,keep,ink,dig]
//!                  [--max-combinations 0] [--max-playout-pairs N] [the teacher's, --threads, --seed, --preview, --hold-back, --verify and label
//!                  options as above]
//! ```
//!
//! The positions come from one of two sources. Without `--combos`, the families (below). With `--combos`, the
//! combination positions of crate::scenarios::combos (docs/CARDNET.md 9.2 and 9.7 interface 4): `combos::practice`
//! over the split's `train` combinations only (never validation, final or reported), `--per-kind` attempts of each of
//! `--kinds` per combination, of at most `--max-combinations` combinations (0: all; otherwise a sample with `--seed`),
//! deterministic per (combination, cards, kind, seed). The holdouts on this path are the split's `excluded_cards`
//! (with its `rules.always_excluded`; the reported Karnage -> Phillip line's Prince Phillip - Vanquisher of Foes is
//! among them): the generator applies them (`Split::banned`: never a partner, a filler or a train pair's card; the
//! pairs never built are counted per holdout card), every built pair is checked for a holdout anywhere in either
//! position (left out and listed on a hit), and no held-out meta line is taught. No other card is left out:
//! `--exclude-cards` is the families' option. Each pair is balanced with
//! scenarios::harness::balance_combo and the `--balance-net` AzNet, which `--combos` requires (the champion, read with
//! `--verify-encoder`, default `--encoder`). A pair whose candidates need more than `--sims` simulations for their
//! minimum is skipped and listed. The groups are then the properties: `--verify K` samples K positions per property, a
//! flagged property's records are all written value-only, and the records go to `practice-<kind>-<property>.cnr` (since
//! docs/CARDNET.md 9.11, so the trainer counts draws per kind; `practice-<property>.cnr` before). `--no-split` instead of
//! `--split`: practice from every combination mechanisms.json links (combos::practice_every on `Split::derive`'s set
//! `all`, no holdouts: the full Core pool, after T39). summary.json
//! tallies the labels per kind (the recipe), per property, per property and kind, and per combination (the 30 with the
//! most positions; `combinations.json` has every attempted combination with its generation counts and labels), and
//! states the source: the mechanisms and split files with their sha256 (of the bytes read), `per_kind`, the kinds, the
//! seed and the sample size.
//!
//! `--net`: the teacher's network, a CardNet (its header's format "lorcana-cardnet/2") or an AzNet such as the champion;
//! `--encoder`: the champion's encoder (an AzNet's own; a CardNet's observer reads the champion's numbers and card rows
//! with it, as in az_selfplay and eval_games). The positions are the paired scenarios of `--families`
//! (crate::scenarios::generate, at most `--max-per-family` pairs each, sampled with `--seed`), both sides of each pair.
//! Each pair is balanced first (teacher::balance: the mover's lore, the same on both sides, where a network judges the
//! pair closest to even) with the teacher's own network, or with `--balance-net NET` (an AzNet read with
//! `--verify-encoder`, default `--encoder`, or a CardNet), unless `--no-balance`. Balancing with the champion makes the
//! positions the same whichever network teaches.
//!
//! The meta boundary (docs/CARDNET.md 9.2 "Exclusions"): the held-out meta line (scenarios::families::held_out, Don
//! Karnage then Prince Phillip) is taught for the report only and never written into a record, and every pair holding
//! one of the experiment's holdouts, the cards of `--exclude-cards FILE` (a split.json's `excluded_cards`, a JSON list
//! of card names, or one name a line), anywhere (hand, deck, discard, inkwell, board, under a permanent, or among the
//! generator's named cards) is left out of practice altogether. No card is left out by its name otherwise (Codex, Nov
//! 24: the listed holdouts replaced the blanket rule for every Don Karnage and Prince Phillip card).
//!
//! Each position is taught (teacher::teach: `--seeds` searches of `--sims` simulations, every X and Y candidate given at
//! least `--min-visits` root visits, `--cpuct`, `--fpu`, no root noise) on `--threads` threads. Writes to `DIR` (new or
//! empty):
//! Labels (`--label`, docs/CARDNET.md 9.11): `search` labels every position by the teacher's searches (above); `playout`
//! by outcome playouts (teacher::teach_by_playouts: every candidate of X and Y played out `--playouts` R times to the end
//! of the game by the continuation pilot `--continuation NET`, a CardNet or an AzNet, default the teacher's network, read
//! with `--continuation-encoder`, default `--encoder`; `--playout-sims` per move, the match settings otherwise; reliable
//! iff |gap| > 2 se, |gap| >= `--min-gap` and not saturated; the policy target on the preferred set by softmax(mean /
//! `--playout-tau`)); `auto` (the default) by kind: search for help, prepare, waste and lethal, playouts for disrupt, keep,
//! ink and dig (the families: search). A pair labelled by playouts needs no room for the minimum. Every position's line
//! names its `label_source`, and a playout label its continuation pilot (file and sha256) and `playout` (R, the moves
//! played, `stable_from`); summary.json's `kinds` (or `families`) give each its `labelling`: the label source, the
//! continuation pilot, the playouts per candidate, the seconds summed over threads, the positions per thread-minute, and
//! the distribution of `stable_from` over the reliable labels (how many playouts a reliable label needed).
//!
//! * `practice-<family>.cnr` (`practice-<kind>-<property>.cnr` with `--combos`): crate::cardnet::record (format 5)
//!   records, one per position: origin 2 (reliable: policy
//!   and value) or 3 (unsure or one-sided: value only), the observation and moves as the trainee CardNet reads them
//!   (the teacher CardNet's own reading, or for an AzNet teacher the champion encoder's observer with version 4's move
//!   numbers, `--preview` for version 5's), the pruned visits as the policy target, `z` = `root_value` = the teacher's
//!   value. bin cardnet_train `--practice DIR`, bin cardnet_loop `--practice-dir DIR`.
//! * `positions.jsonl`: every taught position (held-out ones too, marked): its pair, side, family, recipe, label, gap,
//!   standard error, per-search differences, each candidate's Qs, prior and visits (searched, forced, kept), the targets,
//!   the record written (or why none).
//! * `summary.json`: per family and per family/recipe, the positions, the reliable, unsure and one-sided counts and
//!   shares, the mean gap (signed: X preferred when positive; and its absolute value), the mean standard error, and on
//!   the pair's X side and the other side apart how often a reliable label prefers X; how often a reliable position's
//!   policy target follows its label (its most visited move in the preferred set) and the target's mean share on that
//!   set; the saturated positions (|value target| > 0.9: one side is all but won); the held-out positions' labels
//!   (reported only); the teacher's throughput (positions a minute, evaluations); the exclusions (each pair left out,
//!   with its excluded cards and where they sit: the pair's named cards, or a seat's hand, deck, discard, inkwell, board
//!   or a card under a permanent, in A or B); the records written.
//! * With `--verify K`: a fixed sample of K comparable positions a family (not one-sided, held-out never; sampled with
//!   `--seed`) is played out (teacher::verify: every candidate `--verify-playouts` times by the champion,
//!   `--verify-net`/`--verify-encoder`, default the teacher's own network when it is an AzNet, on both seats with
//!   `--verify-sims` simulations, cpuct 0.75, fpu 0.2, the knowledge re-deal and the value mulligan, from a knowledge
//!   re-deal of the position, to the end or `--verify-max-plies` moves). `verify.jsonl` gets one line a position and
//!   summary.json the agreement per family (all, reliable, unsure; ties apart) and the contradictions: a reliable label
//!   the playouts contradict by more than twice their standard error. A family with a contradiction, or with at least 3
//!   decisive reliable checks of which fewer than half agree, is flagged, and its labels are held back: its records are
//!   all written as value-only (origin 3). `--hold-back GROUP,...` holds back the named families (properties with
//!   `--combos`) the same way without a check (a review's verdict); summary.json lists the held-back groups, flagged and
//!   requested apart.
use std::collections::{BTreeMap, BTreeSet};
use std::io::{BufWriter, Write};
use std::path::{Path, PathBuf};
use std::time::Instant;

use lorcana_engine::{db, Game, Rng, MAX_SLOTS};
use lorcana_planner::az::{AzNet, PilotNet};
use lorcana_planner::cardnet::move_nums;
use lorcana_planner::cardnet::obs::Observer;
use lorcana_planner::cardnet::record::{self, Origin};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet_pilot::{self, CardNetPilot};
use lorcana_planner::encode::Encoder;
use lorcana_planner::net::{sha256_file, sha256_hex};
use lorcana_planner::scenarios::combos::{self, CardNames, ComboConfig, Kind, Mechanisms, Split};
use lorcana_planner::scenarios::{self, families, fnv, harness, Catalog, Family, Scenario};
use lorcana_planner::teacher::{self, Label, PlayoutConfig, PlayoutInfo, Teaching, TeacherConfig, VerifyConfig};
use serde_json::{json, Value};

const USAGE: &str = "cardnet_practice --net NET --encoder ENC --out DIR [--families counted,copy,state,discount,known_hand,shift] \
[--sims 1024] [--seeds 4] [--min-visits 64] [--min-gap 0.05] [--saturation 0.9] [--cpuct 0.75] [--fpu 0.2] [--threads 4] [--max-per-family 40] [--seed 20261124] \
[--no-balance | --balance-net NET] [--preview | --no-preview] [--exclude-cards FILE] [--no-held-out] [--hold-back GROUP,...] [--verify K [--verify-playouts 8] \
[--verify-net NET] [--verify-encoder ENC] [--verify-sims 64] [--verify-max-plies 3000]] \
[--label search|playout|auto] [--playouts 64] [--continuation NET [--continuation-encoder ENC]] [--playout-sims 64] [--playout-tau 0.1] \
[--playout-max-plies 3000]\n\
cardnet_practice --net NET --encoder ENC --out DIR --combos MECHANISMS.json (--split SPLIT.json | --no-split) --balance-net AZNET [--per-kind 8] \
[--kinds help,prepare,waste,lethal,disrupt,keep,ink,dig] [--max-combinations 0] [--max-playout-pairs N] [the teacher's, --threads, --seed, --preview, --hold-back, --verify \
and label options]";
const FORMAT: &str = "lorcana-cardnet-practice/1";
const COMBINATIONS_FORMAT: &str = "lorcana-cardnet-practice-combinations/1";
/// The combinations summary.json lists (by positions); combinations.json has every attempted one.
const TOP_COMBINATIONS: usize = 30;

fn fail(msg: &str) -> ! {
    eprintln!("cardnet_practice: {msg}");
    std::process::exit(2)
}

/// Every card in a position with where it is (seat and zone): both seats' hands, decks, discards and inkwells (by name,
/// `Game::summary`), the permanents in play and the faceup cards under them.
fn position_cards(g: &Game) -> BTreeSet<(u16, String)> {
    let mut ids = BTreeSet::new();
    let s = g.summary();
    for p in 0..2 {
        for zone in ["hand", "deck", "discard", "inkwell", "board"] {
            for v in s["players"][p][zone].as_array().into_iter().flatten() {
                let name = v.as_str().unwrap_or("").split('|').next().unwrap_or("");
                if let Some(id) = g.db.get(name) {
                    ids.insert((id, format!("seat {p} {zone}")));
                }
            }
        }
    }
    for slot in 0..MAX_SLOTS as u8 {
        if let Some(owner) = g.slot_owner(slot) {
            ids.insert((g.encode_perm(slot).0, format!("seat {owner} board")));
            g.cardnet_under_faceup(slot, |c| {
                ids.insert((c, format!("seat {owner} under a permanent")));
            });
        }
    }
    ids
}

/// `position_cards`, and the facedown cards under permanents and set aside (a Boost pile): every card a combination
/// position holds, with where it is.
fn combo_position_cards(g: &Game) -> BTreeSet<(u16, String)> {
    let mut ids = position_cards(g);
    for p in 0..2u8 {
        let [_, _, _, under, rest] = g.test_hidden_cards(p);
        ids.extend(under.into_iter().map(|c| (c, format!("seat {p} under a permanent (facedown)"))));
        ids.extend(rest.into_iter().map(|c| (c, format!("seat {p} set aside facedown"))));
    }
    ids
}

/// A group's name as a file name part (letters, digits, `_`).
fn file_part(s: &str) -> String {
    let v: String = s.chars().map(|c| if c.is_ascii_alphanumeric() || c == '_' { c.to_ascii_lowercase() } else { '_' }).collect();
    if v.is_empty() {
        "none".into()
    } else {
        v
    }
}

/// The group a position is verified and held back by: its family, or for a combination its property.
fn group_of(sc: &Scenario) -> String {
    match &sc.combo {
        Some(t) => t.prop.clone(),
        None => sc.family.name().to_string(),
    }
}

/// The record file a position is written to: `practice-<family>.cnr`, or for a combination `practice-<kind>-<property>.cnr`
/// (docs/CARDNET.md 9.11: the trainer counts its draws and held-out statistics per file, and so per kind).
fn file_of(sc: &Scenario) -> String {
    match &sc.combo {
        Some(t) => format!("practice-{}-{}.cnr", file_part(&t.kind), file_part(&t.prop)),
        None => format!("practice-{}.cnr", file_part(sc.family.name())),
    }
}

/// A position's label source.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Source {
    Search,
    Playout,
}

impl Source {
    fn name(self) -> &'static str {
        match self {
            Source::Search => "search",
            Source::Playout => "playout",
        }
    }
}

/// How a position is labelled (`--label`): search or playout for every position, or by its kind with auto
/// (`Kind::default_label`: search for help, prepare, waste and lethal, playouts for disrupt, keep, ink and dig; the
/// families: search).
fn source_of(o: &Opts, sc: &Scenario) -> Source {
    let word = match o.label.as_str() {
        "auto" => sc.combo.as_ref().and_then(|t| Kind::parse(&t.kind)).map_or("search", |k| k.default_label()),
        other => other,
    };
    if word == "playout" {
        Source::Playout
    } else {
        Source::Search
    }
}

/// The excluded card names of `--exclude-cards FILE`: a JSON object's `excluded_cards`, a JSON list, or one name a line.
fn read_exclusions(path: &Path) -> Result<Vec<String>, String> {
    let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let names = |v: &Value| -> Option<Vec<String>> { v.as_array().map(|a| a.iter().filter_map(|x| x.as_str().map(String::from)).collect()) };
    match serde_json::from_str::<Value>(&text) {
        Ok(v) => names(&v).or_else(|| names(&v["excluded_cards"])).ok_or_else(|| format!("{}: no excluded_cards list", path.display())),
        Err(_) => Ok(text.lines().map(str::trim).filter(|l| !l.is_empty() && !l.starts_with('#')).map(String::from).collect()),
    }
}

#[derive(Default)]
struct Tally {
    positions: usize,
    labels: [usize; teacher::N_LABELS],
    /// Comparable positions: the sum of the gap, of its absolute value and of its standard error.
    comparable: usize,
    gap: f64,
    abs_gap: f64,
    se: f64,
    /// [X side, other side]: positions, reliable, reliable preferring X.
    sides: [[usize; 3]; 2],
    /// Reliable positions whose target's most visited move is in the preferred set, and the sum of the target's share on
    /// that set.
    follows: usize,
    pref_share: f64,
    /// |value target| > 0.9.
    saturated: usize,
    evals: u64,
}

impl Tally {
    fn add(&mut self, t: &Teaching, x_side: bool) {
        self.positions += 1;
        let l = Label::ALL.iter().position(|&l| l == t.label).expect("a label");
        self.labels[l] += 1;
        if t.label != Label::OneSided {
            self.comparable += 1;
            self.gap += f64::from(t.gap);
            self.abs_gap += f64::from(t.gap.abs());
            self.se += f64::from(t.se);
        }
        let s = &mut self.sides[usize::from(!x_side)];
        s[0] += 1;
        if let Some(p) = t.preference() {
            s[1] += 1;
            s[2] += usize::from(p == 0);
            let (share, top) = t.target_on(p);
            self.follows += usize::from(top);
            self.pref_share += f64::from(share);
        }
        self.saturated += usize::from(t.value.abs() > 0.9);
        self.evals += t.evals;
    }

    fn to_json(&self) -> Value {
        let share = |n: usize| if self.positions == 0 { Value::Null } else { json!(n as f64 / self.positions as f64) };
        let mean = |x: f64| if self.comparable == 0 { Value::Null } else { json!(x / self.comparable as f64) };
        let side = |s: &[usize; 3]| json!({"positions": s[0], "reliable": s[1], "reliable_prefers_x": s[2], "reliable_prefers_y": s[1] - s[2]});
        // every final label (teacher::Label), its count and share: they add up to the positions
        let labels: serde_json::Map<String, Value> = Label::ALL.iter().zip(&self.labels).map(|(l, &n)| (l.name().to_string(), json!(n))).collect();
        let shares: serde_json::Map<String, Value> = Label::ALL.iter().zip(&self.labels).map(|(l, &n)| (l.name().to_string(), share(n))).collect();
        json!({"positions": self.positions, "reliable": self.labels[0], "unsure": self.labels[1], "one_sided": self.labels[2],
               "reliable_share": share(self.labels[0]), "unsure_share": share(self.labels[1]), "one_sided_share": share(self.labels[2]),
               "labels": labels, "label_shares": shares, "value_only": self.positions - self.labels[0],
               "comparable": self.comparable, "mean_gap": mean(self.gap), "mean_abs_gap": mean(self.abs_gap), "mean_se": mean(self.se),
               "x_side": side(&self.sides[0]), "other_side": side(&self.sides[1]),
               "reliable_target_follows_label": self.follows,
               "reliable_target_share_on_preferred": if self.labels[0] == 0 { Value::Null } else { json!(self.pref_share / self.labels[0] as f64) },
               "saturated": self.saturated, "saturated_share": share(self.saturated),
               "evals_per_position": if self.positions == 0 { Value::Null } else { json!(self.evals as f64 / self.positions as f64) }})
    }
}

#[derive(Default)]
struct VerifyTally {
    sampled: usize,
    /// [all, reliable, unsure]: agree, disagree, tie.
    counts: [[usize; 3]; 3],
    contradictions: usize,
    plies: u64,
}

impl VerifyTally {
    fn flagged(&self) -> bool {
        let [a, d, _] = self.counts[1];
        self.contradictions > 0 || (a + d >= 3 && 2 * a < a + d)
    }

    fn to_json(&self) -> Value {
        let group = |c: &[usize; 3]| {
            let decisive = c[0] + c[1];
            json!({"agree": c[0], "disagree": c[1], "ties": c[2], "agreement": if decisive == 0 { Value::Null } else { json!(c[0] as f64 / decisive as f64) }})
        };
        json!({"sampled": self.sampled, "all": group(&self.counts[0]), "reliable": group(&self.counts[1]), "unsure": group(&self.counts[2]),
               "contradictions": self.contradictions, "flagged": self.flagged(), "plies": self.plies})
    }
}

/// A kind's labelling (per family without --combos): its positions by label source, and for its playout labels the
/// playouts per candidate, the moves played, the seconds (summed over threads), and `stable_from` of each reliable label.
#[derive(Default)]
struct KindExtra {
    search: usize,
    playout: usize,
    playouts: usize,
    plies: u64,
    playout_seconds: f64,
    search_seconds: f64,
    stable: Vec<usize>,
}

impl KindExtra {
    fn add(&mut self, src: Source, info: Option<&PlayoutInfo>, secs: f64) {
        match (src, info) {
            (Source::Playout, Some(p)) => {
                self.playout += 1;
                self.playouts = self.playouts.max(p.playouts);
                self.plies += p.plies;
                self.playout_seconds += secs;
                self.stable.extend(p.stable_from);
            }
            _ => {
                self.search += 1;
                self.search_seconds += secs;
            }
        }
    }

    fn to_json(&self, continuation: Option<&Value>) -> Value {
        let source = match (self.search > 0, self.playout > 0) {
            (true, true) => "search and playout",
            (false, true) => "playout",
            _ => "search",
        };
        let mut v = json!({"label_source": source, "search_positions": self.search, "playout_positions": self.playout,
                           "search_seconds_summed_over_threads": self.search_seconds});
        if self.playout > 0 {
            let mut st = self.stable.clone();
            st.sort_unstable();
            let q = |f: f64| -> Value { if st.is_empty() { Value::Null } else { json!(st[((st.len() - 1) as f64 * f).round() as usize]) } };
            v["continuation"] = continuation.cloned().unwrap_or(Value::Null);
            v["playouts_per_candidate"] = json!(self.playouts);
            v["plies"] = json!(self.plies);
            v["playout_seconds_summed_over_threads"] = json!(self.playout_seconds);
            v["playout_positions_per_thread_minute"] = json!(self.playout as f64 * 60.0 / self.playout_seconds.max(1e-9));
            v["reliable_stable_from"] = json!({"labels": st.len(), "min": st.first(), "p25": q(0.25), "median": q(0.5), "p75": q(0.75), "p90": q(0.9),
                                               "max": st.last(), "values": st});
        }
        v
    }
}

struct Opts {
    net: PathBuf,
    encoder: PathBuf,
    out: PathBuf,
    families: Vec<Family>,
    tc: TeacherConfig,
    threads: usize,
    max_per_family: usize,
    seed: u64,
    balance: bool,
    balance_net: Option<PathBuf>,
    preview: Option<bool>,
    exclude: Option<PathBuf>,
    held_out: bool,
    verify: usize,
    vc: VerifyConfig,
    verify_net: Option<PathBuf>,
    verify_encoder: Option<PathBuf>,
    /// The combination source (`--combos MECHANISMS.json --split SPLIT.json`, or no split with `--no-split`); None: the
    /// families.
    combos: Option<(PathBuf, Option<PathBuf>)>,
    per_kind: usize,
    kinds: Vec<Kind>,
    max_combinations: usize,
    /// Groups held back without a check (`--hold-back`).
    hold_back: Vec<String>,
    /// The label source (`--label`): search, playout, or auto (by kind, `Kind::default_label`).
    label: String,
    /// The playout labels' settings (`--playouts`, `--playout-sims`, `--playout-tau`, `--playout-max-plies`; the teacher's
    /// `--min-gap` and `--saturation`; `--seed`).
    pc: PlayoutConfig,
    /// The continuation pilot (default the teacher's network) and its encoder (default `--encoder`).
    continuation: Option<PathBuf>,
    continuation_encoder: Option<PathBuf>,
    /// At most this many playout-labelled pairs are taught, the first in generation order (`--max-playout-pairs`): a cap by
    /// count that a caller sizes to its time budget (playout labels run at about 10-15 positions a minute on 4 threads,
    /// CARDNET.md 9.11), so the same inputs always give the same positions; the time taken is logged.
    max_playout_pairs: Option<usize>,
}

fn parse() -> Opts {
    let mut args = std::env::args().skip(1);
    let (mut net, mut encoder, mut out) = (None::<PathBuf>, None::<PathBuf>, None::<PathBuf>);
    let (mut mechanisms, mut split) = (None::<PathBuf>, None::<PathBuf>);
    // the options of one source only, as given
    let (mut family_opts, mut combo_opts): (Vec<String>, Vec<String>) = (Vec::new(), Vec::new());
    let mut o = Opts {
        net: PathBuf::new(),
        encoder: PathBuf::new(),
        out: PathBuf::new(),
        families: Family::ALL.to_vec(),
        tc: TeacherConfig::default(),
        threads: 4,
        max_per_family: 40,
        seed: 20_261_124,
        balance: true,
        balance_net: None,
        preview: None,
        exclude: None,
        held_out: true,
        verify: 0,
        vc: VerifyConfig::default(),
        verify_net: None,
        verify_encoder: None,
        combos: None,
        per_kind: 8,
        kinds: Kind::ALL.to_vec(),
        max_combinations: 0,
        hold_back: Vec::new(),
        label: "auto".into(),
        pc: PlayoutConfig::default(),
        continuation: None,
        continuation_encoder: None,
        max_playout_pairs: None,
    };
    let mut no_split = false;
    while let Some(a) = args.next() {
        let mut val = |n: &str| args.next().unwrap_or_else(|| fail(&format!("{n} needs a value\n{USAGE}")));
        fn num<T: std::str::FromStr>(n: &str, v: String) -> T {
            v.parse().unwrap_or_else(|_| fail(&format!("{n}: not a number: {v}")))
        }
        match a.as_str() {
            "--families" | "--max-per-family" => family_opts.push(a.clone()),
            "--combos" | "--split" | "--no-split" | "--per-kind" | "--kinds" | "--max-combinations" => combo_opts.push(a.clone()),
            _ => {}
        }
        match a.as_str() {
            "--net" => net = Some(PathBuf::from(val("--net"))),
            "--encoder" => encoder = Some(PathBuf::from(val("--encoder"))),
            "--out" => out = Some(PathBuf::from(val("--out"))),
            "--families" => {
                o.families = val("--families").split(',').map(|s| Family::parse(s).unwrap_or_else(|| fail(&format!("no family {s}")))).collect()
            }
            "--combos" => mechanisms = Some(PathBuf::from(val("--combos"))),
            "--split" => split = Some(PathBuf::from(val("--split"))),
            "--per-kind" => o.per_kind = num("--per-kind", val("--per-kind")),
            "--no-split" => no_split = true,
            "--kinds" => {
                o.kinds.clear();
                for s in val("--kinds").split(',') {
                    let k = Kind::parse(s).unwrap_or_else(|| fail(&format!("no kind {s} (help, prepare, waste, lethal, disrupt, keep, ink, dig)")));
                    if !o.kinds.contains(&k) {
                        o.kinds.push(k);
                    }
                }
            }
            "--max-combinations" => o.max_combinations = num("--max-combinations", val("--max-combinations")),
            "--sims" => o.tc.sims = num("--sims", val("--sims")),
            "--seeds" => o.tc.seeds = num("--seeds", val("--seeds")),
            "--min-visits" => o.tc.min_visits = num("--min-visits", val("--min-visits")),
            "--min-gap" => o.tc.min_gap = num("--min-gap", val("--min-gap")),
            "--saturation" => o.tc.saturation = num("--saturation", val("--saturation")),
            "--cpuct" => o.tc.cpuct = num("--cpuct", val("--cpuct")),
            "--fpu" => o.tc.fpu = num("--fpu", val("--fpu")),
            "--threads" => o.threads = num("--threads", val("--threads")),
            "--max-per-family" => o.max_per_family = num("--max-per-family", val("--max-per-family")),
            "--seed" => o.seed = num("--seed", val("--seed")),
            "--no-balance" => o.balance = false,
            "--balance-net" => o.balance_net = Some(PathBuf::from(val("--balance-net"))),
            "--preview" => o.preview = Some(true),
            "--no-preview" => o.preview = Some(false),
            "--exclude-cards" => o.exclude = Some(PathBuf::from(val("--exclude-cards"))),
            "--no-held-out" => o.held_out = false,
            "--hold-back" => o.hold_back = val("--hold-back").split(',').map(str::trim).filter(|g| !g.is_empty()).map(String::from).collect(),
            "--verify" => o.verify = num("--verify", val("--verify")),
            "--verify-playouts" => o.vc.playouts = num("--verify-playouts", val("--verify-playouts")),
            "--verify-net" => o.verify_net = Some(PathBuf::from(val("--verify-net"))),
            "--verify-encoder" => o.verify_encoder = Some(PathBuf::from(val("--verify-encoder"))),
            "--verify-sims" => o.vc.sims = num("--verify-sims", val("--verify-sims")),
            "--verify-max-plies" => o.vc.max_plies = num("--verify-max-plies", val("--verify-max-plies")),
            "--max-playout-pairs" => o.max_playout_pairs = Some(num("--max-playout-pairs", val("--max-playout-pairs"))),
            "--label" => {
                o.label = val("--label");
                if !matches!(o.label.as_str(), "search" | "playout" | "auto") {
                    fail(&format!("--label {}: search, playout or auto", o.label));
                }
            }
            "--playouts" => o.pc.pilot.playouts = num("--playouts", val("--playouts")),
            "--playout-sims" => o.pc.pilot.sims = num("--playout-sims", val("--playout-sims")),
            "--playout-tau" => o.pc.tau = num("--playout-tau", val("--playout-tau")),
            "--playout-max-plies" => o.pc.pilot.max_plies = num("--playout-max-plies", val("--playout-max-plies")),
            "--continuation" => o.continuation = Some(PathBuf::from(val("--continuation"))),
            "--continuation-encoder" => o.continuation_encoder = Some(PathBuf::from(val("--continuation-encoder"))),
            "-h" | "--help" => {
                println!("{USAGE}");
                std::process::exit(0)
            }
            other => fail(&format!("unknown argument {other}\n{USAGE}")),
        }
    }
    (o.net, o.encoder, o.out) = match (net, encoder, out) {
        (Some(n), Some(e), Some(d)) => (n, e, d),
        _ => fail(&format!("--net, --encoder and --out are required\n{USAGE}")),
    };
    if o.tc.sims == 0 || o.tc.seeds == 0 || o.threads == 0 || o.vc.playouts == 0 || o.vc.sims == 0 || o.pc.pilot.playouts == 0 || o.pc.pilot.sims == 0 {
        fail("--sims, --seeds, --threads, --verify-playouts, --verify-sims, --playouts and --playout-sims must be positive");
    }
    if !(o.pc.tau > 0.0) {
        fail("--playout-tau must be positive");
    }
    if o.continuation_encoder.is_some() && o.continuation.is_none() {
        fail("--continuation-encoder goes with --continuation NET");
    }
    if !o.balance && o.balance_net.is_some() {
        fail("--no-balance and --balance-net are exclusive");
    }
    if no_split && split.is_some() {
        fail("--no-split and --split are exclusive");
    }
    match (mechanisms, split) {
        (Some(m), s) if s.is_some() || no_split => {
            if o.exclude.is_some() {
                fail("--exclude-cards lists the families' holdouts; with --combos the holdouts are the split's excluded_cards");
            }
            if !family_opts.is_empty() {
                fail(&format!("{} choose the families; --combos takes its positions from the split's train combinations instead", family_opts.join(", ")));
            }
            if !o.balance || o.balance_net.is_none() {
                fail("--combos needs --balance-net NET, an AzNet (the champion): combination pairs are balanced with \
                      scenarios::harness::balance_combo, which reads an AzNet");
            }
            if o.per_kind == 0 || o.kinds.is_empty() {
                fail("--per-kind must be positive and --kinds name at least one kind");
            }
            o.combos = Some((m, s));
        }
        (Some(_), _) => fail("--combos MECHANISMS.json needs --split SPLIT.json (practice is built from its train combinations), or --no-split \
                              (practice from every combination mechanisms.json links: the full Core pool, after T39)"),
        (None, _) if !combo_opts.is_empty() => fail(&format!("{} need --combos MECHANISMS.json", combo_opts.join(", "))),
        (None, _) => {}
    }
    o.tc.seed = o.seed;
    o.vc.seed = o.seed;
    o.pc.pilot.seed = o.seed;
    (o.pc.min_gap, o.pc.saturation) = (o.tc.min_gap, o.tc.saturation);
    o
}

/// The positions to teach, from either source, before teaching.
struct Positions {
    /// Practice pairs (balanced), and the held-out meta line's (reported only; families only).
    kept: Vec<Scenario>,
    held_out: Vec<Scenario>,
    /// Per pair id, how it was balanced (families: the mover's lore; combinations: the mover's and the opponent's).
    lore: BTreeMap<String, Value>,
    /// summary.json's `source`, `generation` and `exclusions`.
    source: Value,
    generation: Value,
    exclusions: Value,
    /// Combinations: per attempted combination, its description and generation counts (combinations.json).
    combinations: BTreeMap<String, Value>,
    /// Lines printed before the teaching.
    notes: Vec<String>,
}

/// The families' positions: every family's pairs, the holdouts of `--exclude-cards` applied anywhere in the
/// positions, the held-out line (reported only), the balance, and the check that the simulations leave room for every
/// candidate's minimum (an error otherwise).
fn family_positions(o: &Opts, cat: &Catalog, balance_net: PilotNet, balance_enc: &Encoder) -> Positions {
    let (scs, gen_stats) = scenarios::generate(cat, &o.families, o.max_per_family, o.seed);
    // the experiment's holdouts: --exclude-cards's cards, and no other
    let mut excluded_names: BTreeSet<String> = BTreeSet::new();
    let mut unknown = Vec::new();
    if let Some(f) = &o.exclude {
        for n in read_exclusions(f).unwrap_or_else(|e| fail(&e)) {
            if cat.db.get(&n).is_none() {
                unknown.push(n.clone());
            }
            excluded_names.insert(n);
        }
    }
    let excluded_ids: BTreeSet<u16> = excluded_names.iter().filter_map(|n| cat.db.get(n)).collect();
    // per family, the pairs left out, each with the excluded cards it holds and where
    let mut dropped: BTreeMap<&'static str, Vec<Value>> = BTreeMap::new();
    let mut kept: Vec<Scenario> = Vec::new();
    for sc in scs {
        let mut hits: BTreeSet<String> =
            sc.cards.iter().filter(|(_, c)| excluded_names.contains(c)).map(|(role, c)| format!("{c}: the pair's {role}")).collect();
        for (k, g) in [&sc.a, &sc.b].into_iter().enumerate() {
            for (c, at) in position_cards(g) {
                if excluded_ids.contains(&c) {
                    hits.insert(format!("{}: {at} ({})", cat.name(c), ["A", "B"][k]));
                }
            }
        }
        if !hits.is_empty() {
            dropped.entry(sc.family.name()).or_default().push(json!({"id": sc.id, "cards": hits}));
        } else {
            kept.push(sc);
        }
    }
    let mut held_out: Vec<Scenario> = if o.held_out { families::held_out(cat, o.seed) } else { Vec::new() };
    let mut lore: BTreeMap<String, Value> = BTreeMap::new();
    if o.balance {
        for sc in kept.iter_mut().chain(held_out.iter_mut()) {
            let l = teacher::balance(sc, balance_net, balance_enc);
            lore.insert(sc.id.clone(), json!(l));
        }
    }
    for sc in kept.iter().chain(held_out.iter()).filter(|sc| source_of(o, sc) == Source::Search) {
        let n = candidates(sc);
        let need = o.tc.min_visits as usize * n + 1;
        if o.tc.sims < need {
            fail(&format!("{}: {n} candidates need at least {need} simulations for {} root visits each (--sims {})", sc.id, o.tc.min_visits, o.tc.sims));
        }
    }
    let gen: BTreeMap<&str, Value> = gen_stats.iter().map(|(f, st)| {
        let mut j = st.to_json();
        j["excluded"] = json!(dropped.get(f.name()).map_or(0, Vec::len));
        j["kept"] = json!(kept.iter().filter(|s| s.family == *f).count());
        (f.name(), j)
    }).collect();
    let notes = vec![format!("{} pairs from {} families ({} left out by the exclusions), {} held out", kept.len(), o.families.len(),
                             dropped.values().map(Vec::len).sum::<usize>(), held_out.len())];
    Positions {
        source: json!({"kind": "families", "families": o.families.iter().map(|f| f.name()).collect::<Vec<_>>(), "max_per_family": o.max_per_family,
                       "seed": o.seed, "held_out_line": o.held_out}),
        generation: json!({"families": gen, "max_per_family": o.max_per_family, "seed": o.seed}),
        exclusions: json!({"rule": "docs/CARDNET.md 9.2, the families: the held-out meta line (Don Karnage then Prince Phillip) is taught for the report only, never written; the experiment's holdouts are the cards of --exclude-cards (a split.json's excluded_cards, or a list), and a pair holding one anywhere in either position is left out of practice; no other card is left out (the listed holdouts replaced the blanket rule for every Don Karnage and Prince Phillip card, Nov 24)",
                           "cards": excluded_names, "unknown_names": unknown, "file": o.exclude.as_ref().map(|p| p.display().to_string()),
                           "pairs_left_out": dropped}),
        kept,
        held_out,
        lore,
        combinations: BTreeMap::new(),
        notes,
    }
}

/// The candidates of a pair's busier side (the legal moves of X and Y, a move in both counted twice): the teacher's
/// minimum needs `min_visits` x this + 1 simulations.
fn candidates(sc: &Scenario) -> usize {
    (0..2)
        .map(|k| {
            let ok = scenarios::legal(sc.side(k));
            sc.x.iter().chain(&sc.y).filter(|m| ok.contains(m)).count()
        })
        .max()
        .unwrap_or(0)
}

/// The two input files of the combination source, read once: their bytes' sha256 is what the run used.
struct ComboInputs {
    mechs: Mechanisms,
    split: Split,
    mechs_json: Value,
    split_json: Value,
}

fn read_combo_inputs(mechanisms: &Path, split: Option<&Path>, tokens: &CardTokens) -> Result<ComboInputs, String> {
    let names = CardNames::new(tokens);
    let read = |p: &Path| -> Result<(String, String), String> {
        let bytes = std::fs::read(p).map_err(|e| format!("{}: {e}", p.display()))?;
        let sha = sha256_hex(&bytes);
        Ok((String::from_utf8(bytes).map_err(|e| format!("{}: {e}", p.display()))?, sha))
    };
    let (mt, msha) = read(mechanisms)?;
    let mechs = Mechanisms::parse(&mt, &names).map_err(|e| format!("{}: {e}", mechanisms.display()))?;
    let mheader: Value = serde_json::from_str(&mt).map_err(|e| format!("{}: {e}", mechanisms.display()))?;
    let mechs_json = json!({"file": mechanisms.display().to_string(), "sha256": msha, "format": mechs.format, "made_by": mheader.get("made_by"),
                            "abilities": mechs.abilities.len(), "unresolved": mechs.unresolved.len(),
                            "unresolved_names": mechs.unresolved.iter().take(20).cloned().collect::<Vec<_>>()});
    // --no-split: every writer -> reader link of mechanisms.json, set all, no holdouts (the full Core pool, after T39)
    let Some(split) = split else {
        let sp = Split::derive(&mechs);
        let split_json = json!({"file": Value::Null, "derived": sp.format, "combinations": sp.combinations.len(), "sets": {"all": sp.combinations.len()},
                                "excluded_cards": 0, "always_excluded": [], "unresolved": 0, "unresolved_names": []});
        return Ok(ComboInputs { mechs, split: sp, mechs_json, split_json });
    };
    let (st, ssha) = read(split)?;
    let sp = Split::parse(&st, &names).map_err(|e| format!("{}: {e}", split.display()))?;
    let header: Value = serde_json::from_str(&st).map_err(|e| format!("{}: {e}", split.display()))?;
    let mut sets: BTreeMap<String, usize> = BTreeMap::new();
    for c in &sp.combinations {
        *sets.entry(if c.set.is_empty() { "(none)".into() } else { combos::norm(&c.set) }).or_default() += 1;
    }
    let few = |v: &[String]| v.iter().take(20).cloned().collect::<Vec<_>>();
    let split_json = json!({"file": split.display().to_string(), "sha256": ssha, "format": sp.format, "made_by": header.get("made_by"),
                            "seed": header.get("seed"), "combinations": sp.combinations.len(), "sets": sets,
                            "excluded_cards": sp.excluded_cards.len(), "always_excluded": sp.always_excluded,
                            "unresolved": sp.unresolved.len(), "unresolved_names": few(&sp.unresolved)});
    Ok(ComboInputs { mechs, split: sp, mechs_json, split_json })
}

/// The combination positions (`--combos`, module notes): the split's train combinations through combos::practice, its
/// holdouts (`excluded_cards`, `Split::banned`) applied by the generator, every built pair checked for a holdout anywhere
/// (left out and listed), balanced with harness::balance_combo and the champion, and the pairs whose candidates need
/// more than `--sims` simulations skipped and listed.
fn combo_positions(o: &Opts, cat: &Catalog, tokens: &CardTokens, az: &AzNet, benc: &Encoder) -> Positions {
    let (mpath, spath) = o.combos.as_ref().expect("the combination source");
    let t0 = Instant::now();
    let ComboInputs { mechs, split, mechs_json, split_json } = read_combo_inputs(mpath, spath.as_deref(), tokens).unwrap_or_else(|e| fail(&e));
    if let Some(sp) = spath {
        if !split.combinations.iter().any(|c| combos::norm(&c.set) == "train") {
            fail(&format!("{}: no train combination: practice is built from train combinations only", sp.display()));
        }
    }
    let set_name = if spath.is_some() { "train" } else { "all" };
    // the experiment's holdouts: the split's (excluded_cards, with rules.always_excluded), as the generator applies them
    let banned: BTreeSet<String> = split.banned().into_iter().collect();
    let unknown: Vec<&String> = banned.iter().filter(|n| cat.db.get(n).is_none()).collect();
    let banned_ids: BTreeSet<u16> = banned.iter().filter_map(|n| cat.db.get(n)).collect();
    let cfg = ComboConfig { kinds: o.kinds.clone(), per_kind: o.per_kind, seed: o.seed, set: Some(set_name.into()), max_combinations: o.max_combinations };
    let (scs, report) = if spath.is_some() { combos::practice(cat, &mechs, &split, &cfg) } else { combos::practice_every(cat, &mechs, &split, &cfg) }
        .unwrap_or_else(|e| fail(&e));
    let gen_secs = t0.elapsed().as_secs_f64();
    let by_key: BTreeMap<&str, &combos::Combination> = split.combinations.iter().map(|c| (c.key.as_str(), c)).collect();
    // the holdouts' card pairs in the attempted train combinations: never built (per holdout card: its combinations and
    // pairs; and the combinations every pair of which holds one)
    let mut per_card: BTreeMap<String, [usize; 2]> = BTreeMap::new();
    let (mut never_built, mut every_pair) = (0usize, Vec::new());
    for key in report.by_combination.keys() {
        let Some(c) = by_key.get(key.as_str()) else { continue };
        let pairs = c.card_pairs();
        let held = |p: &combos::CardPick| banned.contains(&p.card);
        let n = pairs.iter().filter(|(w, r)| held(w) || held(r)).count();
        never_built += n;
        if n > 0 && n == pairs.len() {
            every_pair.push(key.clone());
        }
        let cards: BTreeSet<&String> = pairs.iter().flat_map(|(w, r)| [w, r]).filter(|p| held(p)).map(|p| &p.card).collect();
        for card in cards {
            let e = per_card.entry(card.clone()).or_default();
            e[0] += 1;
            e[1] += pairs.iter().filter(|(w, r)| w.card == *card || r.card == *card).count();
        }
    }
    let per_card_json: BTreeMap<&String, Value> = per_card.iter().map(|(c, n)| (c, json!({"combinations": n[0], "pairs": n[1]}))).collect();
    // every built pair: no holdout anywhere (the generator applies them; a hit is left out and listed)
    let mut kept: Vec<Scenario> = Vec::new();
    let mut left_out: Vec<Value> = Vec::new();
    for sc in scs {
        let mut hits: BTreeSet<String> = sc.cards.iter().filter(|(_, c)| banned.contains(c)).map(|(role, c)| format!("{c}: the pair's {role}")).collect();
        for (k, g) in [&sc.a, &sc.b].into_iter().enumerate() {
            for (c, at) in combo_position_cards(g) {
                if banned_ids.contains(&c) {
                    hits.insert(format!("{}: {at} ({})", cat.name(c), ["A", "B"][k]));
                }
            }
        }
        if hits.is_empty() {
            kept.push(sc);
        } else {
            let t = sc.combo.as_ref().expect("a combination scenario");
            left_out.push(json!({"id": sc.id, "combination": t.key, "kind": t.kind, "property": t.prop, "cards": hits}));
        }
    }
    // balance (the champion), then the simulations' room for every candidate's minimum
    let tb = Instant::now();
    let mut lore: BTreeMap<String, Value> = BTreeMap::new();
    for sc in kept.iter_mut() {
        let (mover, opponent) = harness::balance_combo(sc, az, benc);
        lore.insert(sc.id.clone(), json!({"mover": mover, "opponent": opponent}));
    }
    let balance_secs = tb.elapsed().as_secs_f64();
    let mut too_many = Vec::new();
    kept.retain(|sc| {
        if source_of(o, sc) == Source::Playout {
            return true;
        }
        let n = candidates(sc);
        let need = o.tc.min_visits as usize * n + 1;
        if o.tc.sims < need {
            too_many.push(json!({"id": sc.id, "candidates": n, "simulations_needed": need}));
            false
        } else {
            true
        }
    });
    // per attempted combination: what it is and what the generator did (combinations.json)
    let mut combinations: BTreeMap<String, Value> = BTreeMap::new();
    for (key, t) in &report.by_combination {
        let c = by_key.get(key.as_str());
        combinations.insert(key.clone(), json!({
            "writer": c.map(|c| c.writer.key.clone()), "reader": c.map(|c| c.reader.key.clone()), "property": c.map(|c| combos::norm(&c.prop)),
            "side": c.map(|c| c.side.clone()), "timing": c.map(|c| combos::norm(&c.timing)), "set": c.map(|c| c.set.clone()),
            "card_pairs": c.map(|c| c.card_pairs().len()), "generation": t.to_json(),
            "kept": kept.iter().filter(|s| s.combo.as_ref().is_some_and(|tg| tg.key == *key)).count(),
        }));
    }
    let mut generation = report.to_json();
    if let Some(g) = generation.as_object_mut() {
        g.remove("by_combination");
    }
    generation["per_kind"] = json!(o.per_kind);
    generation["kinds"] = json!(o.kinds.iter().map(|k| k.name()).collect::<Vec<_>>());
    generation["seed"] = json!(o.seed);
    generation["max_combinations"] = json!(o.max_combinations);
    generation["built"] = json!(report.total.built);
    generation["left_out"] = json!(left_out.len());
    generation["too_many_candidates"] = json!(too_many);
    generation["kept"] = json!(kept.len());
    generation["seconds"] = json!({"generate": gen_secs, "balance": balance_secs});
    generation["by_combination"] = json!("combinations.json");
    let mut notes = report.lines();
    notes.push(format!("{} combinations attempted, {} pairs built, {} left out holding a holdout, {} with too many candidates for --sims {}; {} pairs \
                        kept, balanced with the champion", report.combinations, report.total.built, left_out.len(), too_many.len(), o.tc.sims,
                       kept.len()));
    notes.push(format!("holdouts (the split's {} excluded cards): {} card pairs of the attempted train combinations never built (they hold {} of \
                        the holdouts); {} combinations with every pair held out", split.excluded_cards.len(), never_built, per_card.len(),
                       every_pair.len()));
    Positions {
        source: json!({"kind": "combos", "mechanisms": mechs_json, "split": split_json, "set": set_name, "per_kind": o.per_kind,
                       "kinds": o.kinds.iter().map(|k| k.name()).collect::<Vec<_>>(), "seed": o.seed, "max_combinations": o.max_combinations,
                       "combinations_attempted": report.combinations}),
        generation,
        exclusions: json!({
            "rule": "docs/CARDNET.md 9.2, the combination path: the experiment's holdouts are the split's excluded_cards (with its rules.always_excluded: the reported Karnage -> Phillip line's Prince Phillip - Vanquisher of Foes is among them), applied by the generator (scenarios::combos Split::banned: never a partner, a filler or a train pair's card; such a pair is never built, counted per holdout card); every built pair is checked for a holdout anywhere in either position and left out on a hit; no other card is left out (the listed holdouts replaced the blanket rule for every Don Karnage and Prince Phillip card, Nov 24); no held-out meta line is taught",
            "split_excluded_cards": split.excluded_cards, "split_always_excluded": split.always_excluded,
            "generator_always_skipped": banned.iter().filter(|n| !split.excluded_cards.contains(n) && !split.always_excluded.contains(n)).collect::<Vec<_>>(),
            "cards": banned, "unknown_names": unknown,
            "holdouts_in_train_combinations": per_card_json, "holdout_pairs_never_built": never_built,
            "combinations_every_pair_held_out": every_pair,
            "generator_excluded_attempts": report.total.excluded, "generator_excluded_reasons": report.excluded,
            "pairs_left_out": left_out,
        }),
        kept,
        held_out: Vec::new(),
        lore,
        combinations,
        notes,
    }
}

/// The teacher's network: an AzNet or a CardNet.
enum Teacher<'a> {
    Az(AzNet),
    Card(CardNetPilot<'a>),
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("--identity") {
        println!("{}", lorcana_planner::record::engine_identity());
        return;
    }
    let o = parse();
    let started = Instant::now();
    if o.out.exists() && std::fs::read_dir(&o.out).map(|d| d.count() > 0).unwrap_or(true) {
        fail(&format!("{} is not empty: practice records are written to a new folder", o.out.display()));
    }
    std::fs::create_dir_all(&o.out).unwrap_or_else(|e| fail(&format!("{}: {e}", o.out.display())));
    let tokens = CardTokens::builtin();
    let enc = Encoder::try_load(&o.encoder).unwrap_or_else(|e| fail(&e));
    let is_card = cardnet_pilot::is_cardnet(&o.net).unwrap_or_else(|e| fail(&e));
    let teacher_net = if is_card {
        Teacher::Card(CardNetPilot::load(&o.net, &enc, &tokens).unwrap_or_else(|e| fail(&e)))
    } else {
        Teacher::Az(AzNet::load(&o.net, &enc).unwrap_or_else(|e| fail(&e)))
    };
    let (net, search_enc): (PilotNet, &Encoder) = match &teacher_net {
        Teacher::Az(n) => (PilotNet::Az(n), &enc),
        Teacher::Card(cp) => (PilotNet::Card(cp), cp.encoder()),
    };
    let own_observer;
    let (observer, preview): (&Observer, bool) = match &teacher_net {
        Teacher::Card(cp) => (&cp.observer, o.preview.unwrap_or(cp.preview)),
        Teacher::Az(_) => {
            own_observer = Observer::new(&enc, &tokens);
            let (_, rows_missing) = own_observer.coverage();
            if rows_missing > 0 {
                fail(&format!("{rows_missing} of the encoder's card rows are not in the card token table: the records can't be observed"));
            }
            (&own_observer, o.preview.unwrap_or(false))
        }
    };
    if let (Teacher::Card(cp), Some(p)) = (&teacher_net, o.preview) {
        if p != cp.preview {
            eprintln!("cardnet_practice: the records carry version {}'s move numbers, the teacher CardNet reads version {}'s",
                      if p { 5 } else { 4 }, if cp.preview { 5 } else { 4 });
        }
    }
    // the champion for --verify
    let verify_enc_path = o.verify_encoder.clone().unwrap_or_else(|| o.encoder.clone());
    let verify_tools: Option<(AzNet, Encoder, PathBuf)> = (o.verify > 0).then(|| {
        let path = match (&o.verify_net, &teacher_net) {
            (Some(p), _) => p.clone(),
            (None, Teacher::Az(_)) => o.net.clone(),
            (None, Teacher::Card(_)) => fail("--verify with a CardNet teacher needs --verify-net (the champion)"),
        };
        if cardnet_pilot::is_cardnet(&path).unwrap_or(false) {
            fail("--verify-net is the independent pilot, an AzNet (the champion), not a CardNet");
        }
        let venc = Encoder::try_load(&verify_enc_path).unwrap_or_else(|e| fail(&e));
        let vnet = AzNet::load(&path, &venc).unwrap_or_else(|e| fail(&e));
        (vnet, venc, path)
    });

    // the balancing network: the teacher's, or --balance-net's
    let balance_enc_path = o.verify_encoder.clone().unwrap_or_else(|| o.encoder.clone());
    let balance_tools: Option<(Teacher, Encoder)> = o.balance_net.as_ref().map(|p| {
        let benc = Encoder::try_load(&balance_enc_path).unwrap_or_else(|e| fail(&e));
        let t = if cardnet_pilot::is_cardnet(p).unwrap_or_else(|e| fail(&e)) {
            Teacher::Card(CardNetPilot::load(p, &enc, &tokens).unwrap_or_else(|e| fail(&e)))
        } else {
            Teacher::Az(AzNet::load(p, &benc).unwrap_or_else(|e| fail(&e)))
        };
        (t, benc)
    });
    let (balance_net, balance_enc): (PilotNet, &Encoder) = match &balance_tools {
        None => (net, search_enc),
        Some((Teacher::Az(n), benc)) => (PilotNet::Az(n), benc),
        Some((Teacher::Card(cp), _)) => (PilotNet::Card(cp), cp.encoder()),
    };

    // the playout labels' continuation pilot (--continuation, default the teacher's network), loaded when a position may
    // be labelled by playouts: --label playout, or auto with a curriculum kind (disrupt, keep, ink, dig)
    let playouts_used = o.label == "playout" || (o.label == "auto" && o.combos.is_some() && o.kinds.iter().any(|k| k.default_label() == "playout"));
    let cont_path = o.continuation.clone().unwrap_or_else(|| o.net.clone());
    let cont_enc_path = o.continuation_encoder.clone().unwrap_or_else(|| o.encoder.clone());
    let cont_enc = if playouts_used { Some(Encoder::try_load(&cont_enc_path).unwrap_or_else(|e| fail(&e))) } else { None };
    let cont_tools: Option<Teacher> = cont_enc.as_ref().map(|cenc| {
        if cardnet_pilot::is_cardnet(&cont_path).unwrap_or_else(|e| fail(&e)) {
            Teacher::Card(CardNetPilot::load(&cont_path, cenc, &tokens).unwrap_or_else(|e| fail(&format!("--continuation: {e}"))))
        } else {
            Teacher::Az(AzNet::load(&cont_path, cenc).unwrap_or_else(|e| fail(&format!("--continuation: {e}"))))
        }
    });
    let continuation: Option<(PilotNet, &Encoder)> = match (&cont_tools, &cont_enc) {
        (Some(Teacher::Card(cp)), _) => Some((PilotNet::Card(cp), cp.encoder())),
        (Some(Teacher::Az(n)), Some(cenc)) => Some((PilotNet::Az(n), cenc)),
        _ => None,
    };
    // the continuation pilot's identity, on every playout label
    let cont_json = continuation.map(|(n, _)| {
        json!({"file": cont_path.display().to_string(), "sha256": sha256_file(&cont_path).unwrap_or_default(), "kind": if n.is_card() { "cardnet" } else { "aznet" },
               "encoder": {"file": cont_enc_path.display().to_string(), "sha256": sha256_file(&cont_enc_path).unwrap_or_default()}})
    });

    // ---- the positions
    let cat = Catalog::new(db(), &tokens);
    let combo = o.combos.is_some();
    let Positions { kept, held_out, lore, source, generation, exclusions, combinations, notes } = if combo {
        let (az, benc) = match &balance_tools {
            Some((Teacher::Az(n), benc)) => (n, benc),
            Some((Teacher::Card(_), _)) => fail("--balance-net is a CardNet: --combos balances with scenarios::harness::balance_combo, which reads an \
                                                 AzNet (the champion)"),
            None => fail("--combos needs --balance-net NET (an AzNet: the champion)"),
        };
        combo_positions(&o, &cat, &tokens, az, benc)
    } else {
        family_positions(&o, &cat, balance_net, balance_enc)
    };
    for n in &notes {
        eprintln!("cardnet_practice: {}", n.trim_start());
    }
    // the playout labels' cap by count (`--max-playout-pairs`), in generation order
    let mut kept = kept;
    let playout_cap = o.max_playout_pairs.map(|cap| {
        let (mut taken, mut dropped) = (0usize, Vec::new());
        kept.retain(|sc| {
            if source_of(&o, sc) != Source::Playout {
                return true;
            }
            taken += 1;
            if taken <= cap {
                true
            } else {
                dropped.push(sc.id.clone());
                false
            }
        });
        eprintln!("cardnet_practice: playout-labelled pairs capped at {cap}: {} left out", dropped.len());
        json!({"cap": cap, "taught": taken.min(cap), "left_out": dropped.len(), "left_out_first": dropped.iter().take(10).collect::<Vec<_>>(),
               "rule": "the first --max-playout-pairs playout-labelled pairs in generation order; a count the caller sizes to its time budget"})
    });
    let n_kept = kept.len();
    let all: Vec<&Scenario> = kept.iter().chain(held_out.iter()).collect();
    eprintln!("cardnet_practice: {} pairs ({}), {} held out, balanced {}; {} {} teacher, {} searches x {} simulations, {} root visits a candidate, \
               {} threads", n_kept, if combo { "combinations" } else { "families" }, held_out.len(), o.balance,
              if is_card { "CardNet" } else { "AzNet" }, o.net.display(), o.tc.seeds, o.tc.sims, o.tc.min_visits, o.threads);

    // ---- teaching: the teacher's searches, or playouts by the continuation pilot (`--label`)
    let jobs: Vec<(usize, usize)> = (0..all.len()).flat_map(|i| [(i, 0), (i, 1)]).collect();
    let t0 = Instant::now();
    let taught: Vec<(Teaching, Option<PlayoutInfo>, f64)> = teacher::parallel(jobs.len(), o.threads, |j| {
        let (i, side) = jobs[j];
        let t = Instant::now();
        let (r, p) = match (source_of(&o, all[i]), continuation) {
            (Source::Playout, Some((cn, cenc))) => {
                let (r, p) = teacher::teach_side_by_playouts(all[i], side, cn, cenc, &o.pc, 1);
                (r, Some(p))
            }
            (Source::Playout, None) => fail("a position labelled by playouts, but no continuation pilot was loaded"),
            (Source::Search, _) => (teacher::teach_side(all[i], side, net, search_enc, &o.tc), None),
        };
        (r, p, t.elapsed().as_secs_f64())
    });
    let teach_secs = t0.elapsed().as_secs_f64();
    let n_main_positions = 2 * n_kept;
    let main_secs: f64 = taught[..n_main_positions].iter().map(|x| x.2).sum();
    eprintln!("cardnet_practice: {} positions taught in {teach_secs:.1}s ({:.1} a minute on {} threads)", jobs.len(),
              jobs.len() as f64 * 60.0 / teach_secs.max(1e-9), o.threads);

    // ---- verification (before writing: a flagged group's labels are held back). The groups: the families, or for
    // combinations the properties.
    let groups: Vec<String> = if combo {
        kept.iter().map(group_of).collect::<BTreeSet<_>>().into_iter().collect()
    } else {
        o.families.iter().map(|f| f.name().to_string()).collect()
    };
    let group_word = if combo { "property" } else { "family" };
    let mut verified: BTreeMap<usize, Value> = BTreeMap::new();
    let mut vtally: BTreeMap<String, VerifyTally> = BTreeMap::new();
    let mut verify_secs = 0.0;
    if let Some((vnet, venc, _)) = &verify_tools {
        let tv = Instant::now();
        for gname in &groups {
            let mut pool: Vec<usize> =
                (0..n_main_positions).filter(|&j| group_of(all[jobs[j].0]) == *gname && taught[j].0.label != Label::OneSided).collect();
            let mut rng = Rng::new(o.seed ^ fnv(gname) ^ 0x7e51_f1ed);
            rng.shuffle(&mut pool);
            pool.truncate(o.verify);
            pool.sort_unstable();
            let tally = vtally.entry(gname.clone()).or_default();
            for j in pool {
                let (i, side) = jobs[j];
                let (sc, t) = (all[i], &taught[j].0);
                let src = source_of(&o, sc);
                let Some(v) = teacher::verify(sc.side(side), t, vnet, venc, &o.vc, teacher::pair_key(sc) ^ side as u64, o.threads) else { continue };
                tally.sampled += 1;
                tally.plies += v.plies;
                let k = match v.agree {
                    Some(true) => 0,
                    Some(false) => 1,
                    None => 2,
                };
                tally.counts[0][k] += 1;
                tally.counts[if t.label == Label::Reliable { 1 } else { 2 }][k] += 1;
                tally.contradictions += usize::from(v.contradicts);
                let mut line = v.to_json(t, sc.side(side));
                line["id"] = json!(sc.id);
                line["side"] = json!(["A", "B"][side]);
                line["family"] = json!(sc.family.name());
                line["recipe"] = json!(sc.recipe);
                if let Some(tg) = &sc.combo {
                    line["family"] = json!(sc.family_name());
                    line["property"] = json!(tg.prop);
                    line["kind"] = json!(tg.kind);
                }
                line["label"] = json!(t.label.name());
                line["label_source"] = json!(src.name());
                line["gap"] = json!(t.gap);
                line["se"] = json!(t.se);
                eprintln!("  verify {} {}: {} gap {:+.3} (se {:.3}), playouts {:+.3} (se {:.3}) -> {}", sc.id, ["A", "B"][side], t.label.name(),
                          t.gap, t.se, v.diff, v.diff_se, match v.agree { Some(true) => "agree", Some(false) => "disagree", None => "tie" });
                verified.insert(j, line);
            }
        }
        verify_secs = tv.elapsed().as_secs_f64();
        let mut f = BufWriter::new(std::fs::File::create(o.out.join("verify.jsonl")).unwrap_or_else(|e| fail(&e.to_string())));
        for line in verified.values() {
            writeln!(f, "{line}").unwrap_or_else(|e| fail(&e.to_string()));
        }
    }
    // held back: every flagged group, and the groups --hold-back names
    let flagged: BTreeSet<String> = vtally.iter().filter(|(_, t)| t.flagged()).map(|(f, _)| f.clone()).collect();
    let requested: BTreeSet<String> = o.hold_back.iter().cloned().collect();
    let unknown_groups: Vec<&String> = requested.iter().filter(|g| !groups.contains(*g)).collect();
    if !unknown_groups.is_empty() {
        eprintln!("cardnet_practice: --hold-back names no {group_word} of this run: {unknown_groups:?}");
    }
    let held_back: BTreeSet<String> = flagged.union(&requested).cloned().collect();

    // ---- records, positions, summary
    let mut writers: BTreeMap<String, BufWriter<std::fs::File>> = BTreeMap::new();
    let mut origins: BTreeMap<String, [usize; 4]> = BTreeMap::new();
    // per record file: its kind, property, label source and origins
    let mut file_origins: BTreeMap<String, (Value, [usize; 4])> = BTreeMap::new();
    // per kind (combinations; per family otherwise): the label source and the playout labels' numbers
    let mut kind_extra: BTreeMap<String, KindExtra> = BTreeMap::new();
    // families: per family and per family/recipe; combinations: per kind, property, property/kind and combination
    let mut fam_tally: BTreeMap<String, Tally> = BTreeMap::new();
    let mut rec_tally: BTreeMap<String, Tally> = BTreeMap::new();
    let mut kind_tally: BTreeMap<String, Tally> = BTreeMap::new();
    let mut prop_tally: BTreeMap<String, Tally> = BTreeMap::new();
    let mut prop_kind_tally: BTreeMap<String, Tally> = BTreeMap::new();
    let mut combo_tally: BTreeMap<String, Tally> = BTreeMap::new();
    let mut all_tally = Tally::default();
    let mut held_json = Vec::new();
    let mut pos = BufWriter::new(std::fs::File::create(o.out.join("positions.jsonl")).unwrap_or_else(|e| fail(&e.to_string())));
    let mut unmatched = 0u64;
    for (j, &(i, side)) in jobs.iter().enumerate() {
        let (sc, (t, info, secs)) = (all[i], &taught[j]);
        let g = sc.side(side);
        let x_side = side == sc.x_side;
        let group = group_of(sc);
        let src = source_of(&o, sc);
        unmatched += t.unmatched;
        let mut line = t.to_json(g);
        line["label_source"] = json!(src.name());
        if let Some(info) = info {
            line["playout"] = info.to_json();
            line["continuation"] = cont_json.clone().unwrap_or(Value::Null);
        }
        line["id"] = json!(sc.id);
        line["side"] = json!(["A", "B"][side]);
        line["x_side"] = json!(x_side);
        line["flip"] = json!(sc.flip);
        line["family"] = json!(sc.family.name());
        line["recipe"] = json!(sc.recipe);
        if let Some(tg) = &sc.combo {
            line["family"] = json!(sc.family_name());
            line["property"] = json!(tg.prop);
            line["kind"] = json!(tg.kind);
            line["combo"] = tg.to_json();
            line["fact"] = json!(sc.fact);
        }
        line["held_out"] = json!(sc.held_out);
        line["lore"] = json!(lore.get(&sc.id));
        line["seconds"] = json!(secs);
        if sc.held_out {
            line["record"] = json!(null);
            line["why_no_record"] = json!("held-out meta line: reported only, never practice");
            held_json.push(json!({"id": sc.id, "side": (["A", "B"][side]), "x_side": x_side, "fact": sc.fact, "expect": sc.expect,
                                  "label": t.label.name(), "gap": t.gap, "se": t.se, "prefers": t.preference().map(|s| ["X", "Y"][s]),
                                  "value": t.value, "teaching": t.to_json(g)}));
        } else {
            let mut r = teacher::practice_record(t, g, observer, preview, teacher::record_game(sc, side));
            if held_back.contains(&group) {
                r.origin = Origin::PracticeValueOnly;
            }
            let file = file_of(sc);
            let w = writers.entry(file.clone()).or_insert_with(|| {
                let p = o.out.join(&file);
                BufWriter::new(std::fs::File::create(&p).unwrap_or_else(|e| fail(&format!("{}: {e}", p.display()))))
            });
            record::write(w, &r).unwrap_or_else(|e| fail(&e.to_string()));
            origins.entry(group.clone()).or_default()[r.origin as usize] += 1;
            let what = json!({"kind": sc.combo.as_ref().map(|t| t.kind.clone()), "property": sc.combo.as_ref().map(|t| t.prop.clone()),
                              "family": if sc.combo.is_none() { json!(sc.family.name()) } else { Value::Null }, "label_source": src.name()});
            file_origins.entry(file.clone()).or_insert_with(|| (what, [0; 4])).1[r.origin as usize] += 1;
            let key = sc.combo.as_ref().map_or_else(|| sc.family.name().to_string(), |t| t.kind.clone());
            kind_extra.entry(key).or_default().add(src, info.as_ref(), *secs);
            line["record"] = json!({"origin": r.origin as u8, "origin_name": r.origin.name(), "game": r.game, "moves": r.moves.len(),
                                    "held_back": held_back.contains(&group), "file": file});
            match &sc.combo {
                None => {
                    fam_tally.entry(sc.family.name().to_string()).or_default().add(t, x_side);
                    rec_tally.entry(format!("{}/{}", sc.family.name(), sc.recipe)).or_default().add(t, x_side);
                }
                Some(tg) => {
                    kind_tally.entry(tg.kind.clone()).or_default().add(t, x_side);
                    prop_tally.entry(tg.prop.clone()).or_default().add(t, x_side);
                    prop_kind_tally.entry(format!("{}/{}", tg.prop, tg.kind)).or_default().add(t, x_side);
                    combo_tally.entry(tg.key.clone()).or_default().add(t, x_side);
                }
            }
            all_tally.add(t, x_side);
        }
        writeln!(pos, "{line}").unwrap_or_else(|e| fail(&e.to_string()));
    }
    for (_, mut w) in writers {
        w.flush().unwrap_or_else(|e| fail(&e.to_string()));
    }
    pos.flush().unwrap_or_else(|e| fail(&e.to_string()));
    let tallies = |m: &BTreeMap<String, Tally>| m.iter().map(|(k, t)| (k.clone(), t.to_json())).collect::<BTreeMap<_, _>>();
    // every attempted combination with its generation counts and labels; the summary keeps the 30 with most positions
    if combo {
        let table: BTreeMap<&String, Value> = combinations.iter().map(|(k, v)| {
            let mut v = v.clone();
            v["labels"] = combo_tally.get(k).map_or(Value::Null, Tally::to_json);
            v["verified_property_held_back"] = json!(v["property"].as_str().is_some_and(|p| held_back.contains(p)));
            (k, v)
        }).collect();
        let file = json!({"format": COMBINATIONS_FORMAT, "source": source, "definitions": {
            "generation": "the generator's attempts (combos::ComboReport): built, unsupported, failed, excluded",
            "kept": "built pairs left after the exclusions check and the simulations' room for the minimum (each gives two positions)",
            "labels": "the teacher's labels of the combination's positions (null: none taught)"}, "combinations": table});
        std::fs::write(o.out.join("combinations.json"), serde_json::to_string_pretty(&file).expect("json") + "\n")
            .unwrap_or_else(|e| fail(&e.to_string()));
    }
    let mut top: Vec<(&String, &Tally)> = combo_tally.iter().collect();
    top.sort_by(|a, b| b.1.positions.cmp(&a.1.positions).then_with(|| a.0.cmp(b.0)));
    let top: Vec<Value> = top.iter().take(TOP_COMBINATIONS).map(|(k, t)| {
        let mut v = t.to_json();
        v["key"] = json!(k);
        v
    }).collect();
    let mut summary = json!({
        "format": FORMAT,
        "engine": lorcana_planner::record::engine_identity(),
        "command": std::env::args().collect::<Vec<_>>(),
        "source": source,
        "teacher": {
            "net": {"file": o.net.display().to_string(), "sha256": sha256_file(&o.net).unwrap_or_default(), "kind": if is_card { "cardnet" } else { "aznet" }},
            "encoder": {"file": o.encoder.display().to_string(), "sha256": sha256_file(&o.encoder).unwrap_or_default()},
            "settings": o.tc.to_json(), "threads": o.threads, "balanced": o.balance,
            "balance_net": if !o.balance { Value::Null } else { match &o.balance_net {
                None => json!("the teacher's"),
                Some(p) => json!({"file": p.display().to_string(), "sha256": sha256_file(p).unwrap_or_default(),
                                  "rule": if combo { "scenarios::harness::balance_combo" } else { "teacher::balance" }}),
            } },
            "label": o.label, "label_rule": "--label search or playout labels every position so; auto labels help, prepare, waste and lethal by the teacher's search and disrupt, keep, ink and dig by playouts (scenarios::combos Kind::default_label), the families by search",
            "playout": cont_json.as_ref().map(|c| json!({"continuation": c, "settings": o.pc.to_json(), "definitions": {
                "label": "every candidate of X and Y played out R times by the continuation pilot (paired seeds across candidates); value = mean result, se = sample sd / sqrt R; d_r = the best X candidate's result less the best Y candidate's (best by mean); reliable iff R >= 2, |gap| > 2 se, |gap| >= min_gap and |value target| <= saturation; otherwise unsure, one_sided, small_gap or saturated (value-only)",
                "policy_target": "all the mass on the preferred set's candidates in proportion to softmax(mean / tau), as target_visits visits; value-only positions: softmax over every candidate (never trained)",
                "value_target": "the mean result of the preferred move (the best of the preferred set; without a preference the better of the two sets' best)",
                "stable_from": "for a reliable label, the least n from which every label of the first m playouts (m from n to R) is reliable with the final sign and |gap| >= min_gap"}})),
            "positions": jobs.len(), "practice_positions": n_main_positions, "held_out_positions": jobs.len() - n_main_positions,
            "seconds": teach_secs, "positions_per_minute": jobs.len() as f64 * 60.0 / teach_secs.max(1e-9),
            "practice_seconds_summed_over_threads": main_secs,
            "evals": taught.iter().map(|x| x.0.evals).sum::<u64>(), "unmatched_root_moves": unmatched,
            "definitions": {
                "label": "per position: d_r = best Q of X's candidates - best Q of Y's in search r (paired: one tree, one re-deal); gap = mean d_r, se = sample sd of d_r / sqrt(S); reliable iff S >= 2 and |gap| > 2 se, else unsure; one_sided when X or Y has no legal candidate; then saturated (|value target| > saturation), small_gap (reliable, |gap| < min_gap) and target_disagrees (reliable, the pruned target puts no more on the preferred set): every label but reliable is value-only",
                "policy_target": "root visits summed over the searches after KataGo-style pruning: every move but the most visited loses up to its forced visits (the minimum's, against PUCT's choice) while PUCT with its final Q would still rank it below the most visited; a move left with one visit or none after losing some gets 0",
                "value_target": "mean over the searches of the root value of the pruned visits (mover's side); searched_value keeps the forced visits",
                "mean_gap": "mean over comparable positions of the gap (positive: X preferred); x_side/other_side count how often a reliable label prefers X on the pair's X side and on the other side",
                "labels": "per final label, the positions and their share (they add up to positions); saturated (outside labels) counts the positions whose |value target| > 0.9 whatever their label",
            },
        },
        "generation": generation,
        "playout_cap": playout_cap,
        "exclusions": exclusions,
        "records": {"format": record::FORMAT, "files": writers_list(&o.out),
                    "origins": origins.iter().map(|(f, n)| (f.clone(), json!({"practice": n[2], "practice_value_only": n[3]}))).collect::<BTreeMap<_, _>>(),
                    "grouped_by": group_word,
                    "preview": preview, "move_nums": move_nums(preview),
                    "observer": if is_card { "the teacher CardNet's" } else { "the champion encoder's (Observer::new)" },
                    "z": "the teacher's value target (also root_value)", "played": "65535 (no move played)",
                    "held_back": held_back, "held_back_flagged": flagged, "held_back_requested": requested,
                    "held_back_unknown": unknown_groups},
        "overall": all_tally.to_json(),
        "held_out": if combo {
            json!({"note": "the combination path (--combos) teaches no held-out meta line: practice comes from train combinations only", "positions": held_json})
        } else {
            json!({"note": "the held-out meta line (Karnage then Phillip): reported only, never written into a record, never used for training or selection",
                   "positions": held_json})
        },
        "verify": verify_tools.as_ref().map(|(_, _, path)| json!({
            "k": o.verify, "per": group_word, "settings": o.vc.to_json(), "net": {"file": path.display().to_string(), "sha256": sha256_file(path).unwrap_or_default()},
            "encoder": {"file": verify_enc_path.display().to_string(), "sha256": sha256_file(&verify_enc_path).unwrap_or_default()},
            "seconds": verify_secs,
            (if combo { "properties" } else { "families" }): vtally.iter().map(|(f, t)| (f.clone(), t.to_json())).collect::<BTreeMap<_, _>>(),
            "definitions": {"agree": "the paired mean of (result after the teacher's best X candidate - after its best Y candidate) over the playouts has the gap's sign (tie: 0)",
                            "contradiction": "a reliable label whose playouts disagree by more than twice their standard error",
                            "flagged": format!("a contradiction, or at least 3 decisive reliable checks of which fewer than half agree: the {group_word}'s labels are held back (every record value-only)")}})),
        "seconds": started.elapsed().as_secs_f64(),
    });
    // per kind (per family without --combos): the label source, the continuation pilot of its playout labels, their cost
    // and how many playouts their reliable labels needed
    let extra_json = |k: &str| kind_extra.get(k).map_or(Value::Null, |e| e.to_json(cont_json.as_ref()));
    summary["records"]["origins_by_file"] = json!(file_origins.iter().map(|(f, (what, n))| {
        let mut v = what.clone();
        v["practice"] = json!(n[2]);
        v["practice_value_only"] = json!(n[3]);
        (f.clone(), v)
    }).collect::<BTreeMap<_, _>>());
    if combo {
        summary["records"]["held_back_properties"] = json!(held_back);
        summary["kinds"] = json!(kind_tally.iter().map(|(k, t)| {
            let mut v = t.to_json();
            v["labelling"] = extra_json(k);
            (k.clone(), v)
        }).collect::<BTreeMap<_, _>>());
        summary["properties"] = json!(tallies(&prop_tally));
        summary["property_kinds"] = json!(tallies(&prop_kind_tally));
        summary["combinations"] = json!({"top": top, "listed": TOP_COMBINATIONS, "with_positions": combo_tally.len(), "attempted": combinations.len(),
                                         "file": "combinations.json", "order": "by positions, then key"});
    } else {
        summary["records"]["held_back_families"] = json!(held_back);
        summary["families"] = json!(fam_tally.iter().map(|(k, t)| {
            let mut v = t.to_json();
            v["labelling"] = extra_json(k);
            (k.clone(), v)
        }).collect::<BTreeMap<_, _>>());
        summary["recipes"] = json!(tallies(&rec_tally));
    }
    std::fs::write(o.out.join("summary.json"), serde_json::to_string_pretty(&summary).expect("json") + "\n")
        .unwrap_or_else(|e| fail(&e.to_string()));
    // the table
    let row = |name: &str, t: &Value| {
        let n = |k: &str| t[k].as_u64().unwrap_or(0);
        let l = |k: &str| t["labels"][k].as_u64().unwrap_or(0);
        println!("{:<28} {:>9} {:>9} {:>7} {:>9} {:>9} {:>9} {:>9} {:>9} {:>8} {:>8}", name, n("positions"), n("reliable"), n("unsure"), n("one_sided"),
                 l("small_gap"), l("saturated"), l("target_disagrees"), format!("{:.3}", t["mean_abs_gap"].as_f64().unwrap_or(f64::NAN)),
                 format!("{:.3}", t["mean_se"].as_f64().unwrap_or(f64::NAN)), n("reliable_target_follows_label"));
    };
    let header = |what: &str| {
        println!("{:<28} {:>9} {:>9} {:>7} {:>9} {:>9} {:>9} {:>9} {:>9} {:>8} {:>8}", what, "positions", "reliable", "unsure", "one-sided", "small-gap",
                 "saturated", "disagrees", "mean|gap|", "mean se", "follows");
    };
    let sections: Vec<(&str, &str)> = if combo { vec![("kind", "kinds"), ("property", "properties")] } else { vec![("family", "families")] };
    for (what, key) in sections {
        header(what);
        for (f, t) in summary[key].as_object().into_iter().flatten() {
            row(f, t);
        }
    }
    row("overall", &summary["overall"]);
    for h in summary["held_out"]["positions"].as_array().into_iter().flatten() {
        println!("held out {} {}: {} gap {:+.3} (se {:.3}), prefers {}", h["id"].as_str().unwrap_or(""), h["side"].as_str().unwrap_or(""),
                 h["label"].as_str().unwrap_or(""), h["gap"].as_f64().unwrap_or(f64::NAN), h["se"].as_f64().unwrap_or(f64::NAN),
                 h["prefers"].as_str().unwrap_or("neither"));
    }
    for (f, t) in &vtally {
        let a = &t.counts[0];
        println!("verify {f:<11} sampled {:>3}: agree {} disagree {} tie {} (reliable {}/{}), contradictions {}{}", t.sampled, a[0], a[1], a[2],
                 t.counts[1][0], t.counts[1][0] + t.counts[1][1], t.contradictions, if t.flagged() { " FLAGGED: labels held back" } else { "" });
    }
    eprintln!("cardnet_practice: wrote {} in {:.1}s", o.out.display(), started.elapsed().as_secs_f64());
}

/// The record files written, by name.
fn writers_list(out: &Path) -> Vec<String> {
    let mut v: Vec<String> = std::fs::read_dir(out)
        .map(|it| it.filter_map(|e| e.ok().map(|e| e.file_name().to_string_lossy().to_string())).filter(|n| n.ends_with(".cnr")).collect())
        .unwrap_or_default();
    v.sort();
    v
}
