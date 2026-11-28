//! An AlphaZero-style pilot (Nov 20, 2026; Alex: "use new techniques a la alpha0", "Yes, build it").
//!
//! A policy-value network and a determinized PUCT tree search, trained from scratch by self-play
//! (planner/az_train.py, planner/az_loop.py). Nothing here comes from v4: not its weights and not its games.
//!
//! The network reads the encoder's position from the mover's side (crate::encode, the deck-aware layout) and gives
//! * a value v = tanh(wv . h + bv): the mover's expected result (+1 win, -1 loss);
//! * a logit per legal move m: w2 . relu(Ua a(m) + Uh h + bp) + b2, a(m) the move's features (`move_dim`).
//!
//! h is the trunk: two ReLU layers over the standardised position (the standardisation is folded into the first
//! layer at load time, so the sparse position is read as it is).
//!
//! Move features: the move's kind (`KINDS` one-hot), the vector of the card it uses (from hand, board or discard), the
//! vector of the card it acts on (challenge defender, shift base, relocation target, first singer or duo partner), and
//! `EXTRAS` small numbers. The same features are rebuilt in Python (planner/az_net.py `move_features`) from a move's
//! code (`MoveCode`: kind, flag, extra, source row, target row) and the encoder's card table, so records stay small.
//!
//! Move features version 2 (Nov 21, 2026; a network says which it reads: its header's `"moves"`, absent = 1) keeps
//! version 1's columns as they are, in order and value, and appends: the decision's bucket (`CTX` one-hot,
//! `lorcana_engine::choice`), the vectors of the card a choice picks, of the card the decision is about and of a
//! second card the move involves, and `EXTRAS2` numbers (`extras2`): the state of the permanent the move acts on
//! (damage, willpower, exerted, whose, at a location), whether the picked card is hidden from the mover, the flags
//! packed into the answer, its number and the picked card's zone. `MoveCode` carries every field; version 1's are
//! unchanged, so a version 1 network sees exactly what it always saw. `move_dim(card_dim, version)`.
//!
//! Versions 3 to 5 append in the same way (`MOVES_V3`, `MOVES_V4`, `MOVES_V5`). Version 5 (Nov 23, 2026) is the effect
//! preview: every legal move made on a copy of the position, and how a fixed set of public counters changed
//! (`Game::effect_previews`, `EXTRAS5`). `move_codes` makes the previews once per position it encodes, so a search
//! makes them once per node it expands, on its re-dealt copy (the preview reads no hidden card the mover can't see).
//!
//! The search: at a decision, one re-deal of everything the mover cannot see (`Redeal`: `Game::redeal_known` for move
//! features version 2, which keeps what the player legitimately saw; `Game::search_redeal_with` for version 1), then
//! `sims` PUCT simulations from that position (with `AzPilot::redeals` K > 1: K re-deals, each searched by its own
//! tree with `sims` / K simulations, and the root visits summed over the trees, so the move is chosen against several
//! guesses at what the mover can't see instead of one). Each selects by Q + c * P * sqrt(N) / (1 + n), expands one new
//! position with one network call (or reads the result at a finished game), and backs the value up from each node's
//! mover's side. The root's visit counts are the policy target. Moves with a single choice are played without a
//! search.
//!
//! With `AzConfig::gumbel_m` M > 0 the root is searched as in Gumbel AlphaZero (Danihelka et al., "Policy improvement by
//! planning with Gumbel", ICLR 2022; DeepMind mctx `gumbel_muzero_policy`): sequential halving over the M root moves
//! with the largest g + logit (g is Gumbel noise in self-play, 0 in matches), each simulation forced down the considered
//! move whose visits are due, and the move chosen by g + logit + sigma(completed Q) among the most visited. Nodes below
//! the root keep PUCT. The policy target is softmax(logit + sigma(completed Q)) (`Search::run_gumbel`).
//!
//! Unvisited moves are valued at the node's value less `fpu * sqrt(prior mass already visited)` (KataGo's dynamic
//! first-play urgency: no reduction before anything is tried). Each expanded node's moves are put in a random order
//! and the most visited move is chosen with ties broken at random, so ties never favour the engine's move order.
//!
//! Mulligans (tasks with `"opening": "mulligan"`, 2.2.2) are not searched by PUCT: one re-deal fixes the cards drawn
//! back, so the tree would pick the set that happens to draw well in that one re-deal. `MulliganMode::Value` scores
//! each set by the network's value of the first position after it, averaged over many re-deals instead.
//!
//! The search may hold a CardNet instead (Nov 23, 2026; `PilotNet`, crate::cardnet_pilot, docs/CARDNET.md): every
//! position it expands is observed from the mover's side and every legal move coded as CardNet reads it, and the value
//! and logits are used exactly as an AzNet's (priors by softmax, values the mover's). A CardNet pilot re-deals by
//! knowledge with `Game::redeal_known_tracked` (its observation reads the knowledge record), and records CardNet
//! decisions (`AzPilot::card_decisions`). The AzNet path is unchanged (tests/az_unchanged.rs pins its games).
use lorcana_engine::choice::{self, ChoiceTarget};
use lorcana_engine::{Game, How, Move, Outcome, Rng, ENCODE_STATUS_BITS, KW_ALERT, KW_BODYGUARD, KW_EVASIVE, KW_RECKLESS, KW_RUSH, KW_SUPPORT,
                     KW_WARD, PREVIEW_FIELDS};
use serde::Deserialize;
use serde_json::Value;

use crate::cardnet_pilot::{CardDecision, CardNetPilot, CardWork};
use crate::encode::Encoder;
use crate::lines::Forbid;

pub const NET_FORMAT: &str = "lorcana-az-net/1";
pub const KINDS: usize = 19;
pub const EXTRAS: usize = 8;
/// Version 2's decision buckets (`Game::choice_context`, a one-hot of `CTX` columns).
pub const CTX: usize = choice::CHOICE_CONTEXTS;
/// Version 2's numbers (`extras2`).
pub const EXTRAS2: usize = 23;
/// The move-feature versions a network may read (its header's `"moves"`, absent = 1).
pub const MOVES_V1: u8 = 1;
pub const MOVES_V2: u8 = 2;
/// Version 3 (Nov 22, 2026): version 2 plus `EXTRAS3`, a challenge's preview (`Game::challenge_preview`).
pub const MOVES_V3: u8 = 3;
/// Version 3's numbers (`extras3`): the defender banished, the attacker banished, damage to each / 10.
pub const EXTRAS3: usize = 4;
/// `MoveCode::fight` bits (version 3): the code holds a challenge preview; it banishes the defender; the attacker.
pub const FIGHT_PREVIEW: u8 = 1;
pub const FIGHT_DEF_BANISHED: u8 = 2;
pub const FIGHT_ATK_BANISHED: u8 = 4;
/// Version 4 (Nov 22, 2026): version 3 plus `EXTRAS4`, the current state of the permanent a move uses (its actor) and
/// of the permanent it acts on (its target), and how exposed an exerted actor would be (`PermCode`, `extras4`).
pub const MOVES_V4: u8 = 4;
/// Numbers per permanent in version 4 (`perm_feats`).
pub const PERM_FEATS: usize = 20 + ENCODE_STATUS_BITS as usize;
/// Version 4's numbers: the actor's `PERM_FEATS`, the target's, then the exposure (2).
pub const EXTRAS4: usize = 2 * PERM_FEATS + 2;
/// `PermCode::flags` bits.
pub const PERM_PRESENT: u8 = 1;
pub const PERM_READY: u8 = 2;
pub const PERM_DRY: u8 = 4;
pub const PERM_AT_LOCATION: u8 = 8;
/// The keywords `PermCode::kw` holds, bit i = `PERM_KEYWORDS[i]` (the encoder's slot keywords plus Alert).
pub const PERM_KEYWORDS: [u16; 7] = [KW_EVASIVE, KW_WARD, KW_BODYGUARD, KW_RUSH, KW_SUPPORT, KW_RECKLESS, KW_ALERT];
/// Version 5 (Nov 23, 2026): version 4 plus `EXTRAS5`, the effect preview: each legal move made on a copy of the position
/// (the search's re-dealt copy) and how a fixed set of public counters changed (`Game::effect_previews`; `MoveCode::preview`,
/// `extras5`). It tells the network what each move does right now, as version 3's challenge preview did for challenges.
pub const MOVES_V5: u8 = 5;
/// Version 5's numbers: one per `lorcana_engine::PREVIEW_FIELDS` (22).
pub const EXTRAS5: usize = PREVIEW_FIELDS;
/// What `extras5` divides each preview field by (a typical change within about ±1), by `lorcana_engine::PREVIEW_NAMES`
/// index: lore / 4 (a quest's 1-3, as `perm_feats` reads lore); characters, items and locations in play / 2 (one
/// played or banished: ±0.5); damage / 5 (a challenge's 1-5); banished / 2; cards in hand / 3 (a draw of 1-3); ready
/// ink / 5 (a cost of 1-7); inkwell / 2; exerted characters / 2; deck / 3 (draws); the five flags / 1.
pub const PREVIEW_SCALE: [f32; EXTRAS5] =
    [4.0, 4.0, 2.0, 2.0, 2.0, 2.0, 5.0, 5.0, 2.0, 2.0, 3.0, 3.0, 5.0, 2.0, 2.0, 2.0, 3.0, 1.0, 1.0, 1.0, 1.0, 1.0];

/// A permanent's current state as version 4 records it (`perm_code`): what any player sees on the table (rule
/// 7.4.2). Stats are the engine's (`Game::encode_character`), clamped to i8; `status` is `Game::encode_status`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PermCode {
    pub flags: u8,
    pub strength: i8,
    pub willpower: i8,
    pub damage: u8,
    pub lore: i8,
    pub under: u8,
    pub kw: u8,
    pub challenger: i8,
    pub resist: i8,
    pub singer: i8,
    pub status: u16,
}

impl PermCode {
    pub const NONE: PermCode =
        PermCode { flags: 0, strength: 0, willpower: 0, damage: 0, lore: 0, under: 0, kw: 0, challenger: 0, resist: 0, singer: 0, status: 0 };
}
/// Moves kept per recorded decision (the most visited first).
pub const MAX_RECORDED_MOVES: usize = 64;
const NONE: u32 = u32::MAX;

/// The width of a move's features for a card table of `card_dim` columns: version 1 is
/// `[KINDS one-hot | source card | target card | EXTRAS]`; version 2 appends
/// `[CTX one-hot | picked card | about card | aux card | EXTRAS2]`; version 3 appends `EXTRAS3`, version 4 `EXTRAS4`,
/// version 5 `EXTRAS5`.
pub fn move_dim(card_dim: usize, version: u8) -> usize {
    let v1 = KINDS + 2 * card_dim + EXTRAS;
    if version >= MOVES_V5 {
        v1 + CTX + 3 * card_dim + EXTRAS2 + EXTRAS3 + EXTRAS4 + EXTRAS5
    } else if version >= MOVES_V4 {
        v1 + CTX + 3 * card_dim + EXTRAS2 + EXTRAS3 + EXTRAS4
    } else if version >= MOVES_V3 {
        v1 + CTX + 3 * card_dim + EXTRAS2 + EXTRAS3
    } else if version >= MOVES_V2 {
        v1 + CTX + 3 * card_dim + EXTRAS2
    } else {
        v1
    }
}

/// `MoveCode::tflags`: the permanent the move acts on (`state`) is exerted.
pub const TF_EXERTED: u8 = 0x01;
/// `MoveCode::tflags`: the move names the mover's own card, permanent or player (`pick`, else the player named, else
/// the permanent acted on, else the card the decision is about).
pub const TF_MINE: u8 = 0x02;
/// `MoveCode::tflags`: … the opponent's.
pub const TF_THEIRS: u8 = 0x04;
/// `MoveCode::tflags`: the permanent the move acts on is at a location.
pub const TF_AT_LOCATION: u8 = 0x08;
/// `MoveCode::tflags`: the answer plays the picked card exerted (`PICK_EXERTED`).
pub const TF_PICK_EXERTED: u8 = choice::CF_PICK_EXERTED;
/// `MoveCode::tflags`: the answer puts the picked card on the bottom of its deck (`PICK_BOTTOM`).
pub const TF_PICK_BOTTOM: u8 = choice::CF_PICK_BOTTOM;
/// `MoveCode::tflags`: the picked card is hidden from the mover (its row is -1).
pub const TF_HIDDEN: u8 = 0x40;
/// `MoveCode::tflags`: the answer uses a move discount (`MOVE_DISC`).
pub const TF_DISCOUNT: u8 = choice::CF_DISCOUNT;

/// A move as the network sees it, without the game: rebuilt into features from the card table.
///
/// Version 1 reads `kind`, `flag`, `extra`, `src`, `dst`. Version 2 also reads the rest (-1: no card, or a card the
/// mover can't see):
/// - `ctx`: the decision's bucket (`Game::choice_context`, 0 outside a Choose/Decline decision);
/// - `pick`, `about`, `aux`: card rows of what a choice picks, what the decision is about, and a second card the move
///   involves (`lorcana_engine::choice::ChoiceTarget`). For main-phase moves `aux` is `How::Duo`'s second base, and a
///   `Move::PlayRule` (whose v1 `dst` stays -1) has its played card in `about`, the card its `how` acts on (Shift
///   base, first Duo base, singer) in `aux` and a Duo's second base in `pick`;
/// - `damage`, `willpower` and `tflags` (`TF_*`): the state of the permanent the move acts on (a challenge's defender
///   and every move whose v1 `dst` is a permanent, a permission play's base, a picked permanent, or the permanent a
///   decision concerns), and the answer's flags;
/// - `nval`: the answer's small number (drops, an amount, an option, a mode; at most 255);
/// - `zone`: where the picked card is (`lorcana_engine::choice::CZ_*`, 0 for none);
/// - version 3, a challenge only: `fight` (`FIGHT_*` bits) and `to_def`, `to_atk`, the damage each combatant would
///   be dealt (`Game::challenge_preview`);
/// - version 4: `actor` and `target`, the current state of the permanent the move uses and of the one it acts on
///   (`perm_slots`, `perm_code`), and for a quest or a sing `exposed`, `exposed_free`
///   (`Game::exposures_if_exerted`);
/// - version 5: `preview`, the move's effect preview (`Game::effect_previews`: the move made on a copy of the
///   position, and the change of `lorcana_engine::PREVIEW_FIELDS` public counters; counts only, never a card).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct MoveCode {
    pub kind: u8,
    pub flag: u8,
    pub extra: u8,
    pub src: i16,
    pub dst: i16,
    pub ctx: u8,
    pub pick: i16,
    pub about: i16,
    pub aux: i16,
    pub damage: u8,
    pub willpower: u8,
    pub tflags: u8,
    pub nval: u8,
    pub zone: u8,
    pub fight: u8,
    pub to_def: u8,
    pub to_atk: u8,
    pub actor: PermCode,
    pub target: PermCode,
    pub exposed: u8,
    pub exposed_free: u8,
    pub preview: [i8; EXTRAS5],
}

impl MoveCode {
    /// No card anywhere, every number 0.
    pub const NONE: MoveCode = MoveCode { kind: 0, flag: 0, extra: 0, src: -1, dst: -1, ctx: 0, pick: -1, about: -1, aux: -1,
                                          damage: 0, willpower: 0, tflags: 0, nval: 0, zone: 0, fight: 0, to_def: 0, to_atk: 0,
                                          actor: PermCode::NONE, target: PermCode::NONE, exposed: 0, exposed_free: 0,
                                          preview: [0; EXTRAS5] };
}

impl Default for MoveCode {
    fn default() -> Self {
        MoveCode::NONE
    }
}

/// `me`'s move `m` in `g` as a code. Kinds: 0 mulligan, 1 ink, 2 ink from discard, 3 cast, 4 cast exerted, 5 shift,
/// 6 duo, 7 sing, 8 sing all, 9 sing together, 10 quest, 11 challenge, 12 relocate, 13 activate, 14 boost,
/// 15 play through a permission, 16 end turn, 17 choose, 18 decline.
pub fn move_code(g: &Game, me: u8, enc: &Encoder, m: Move) -> MoveCode {
    let hand = g.encode_hand(me);
    let discard = g.encode_discard(me);
    let row = |card: Option<u16>| -> i16 { card.and_then(|c| enc.card_row(c)).map_or(-1, |r| r as i16) };
    let in_hand = |i: u8| hand.get(i as usize).copied();
    let perm = |s: u8| -> Option<u16> { (usize::from(s) < lorcana_engine::MAX_SLOTS).then(|| g.encode_perm(s).0) };
    let mut c = MoveCode::NONE;
    match m {
        Move::Mulligan(n) => {
            c.kind = 0;
            c.extra = n;
        }
        Move::Ink(h) => {
            c.kind = 1;
            c.src = row(in_hand(h));
        }
        Move::InkDiscard(i) => {
            c.kind = 2;
            c.src = row(discard.get(i as usize).copied());
        }
        Move::Play { hand: h, how } => {
            c.src = row(in_hand(h));
            match how {
                How::Cast { exerted } => {
                    c.kind = if exerted { 4 } else { 3 };
                    c.flag = u8::from(exerted);
                }
                How::Shift { onto, exerted } => {
                    c.kind = 5;
                    c.dst = row(perm(onto));
                    c.flag = u8::from(exerted);
                }
                How::Duo { a, .. } => {
                    c.kind = 6;
                    c.dst = row(perm(a));
                }
                How::Sing { a, .. } => {
                    c.kind = 7;
                    c.dst = row(perm(a));
                }
                How::SingAll => c.kind = 8,
                How::Together => c.kind = 9,
            }
        }
        Move::Quest(s) => {
            c.kind = 10;
            c.src = row(perm(s));
        }
        Move::Challenge { attacker, defender } => {
            c.kind = 11;
            c.src = row(perm(attacker));
            c.dst = row(perm(defender));
        }
        Move::Relocate { character, location } => {
            c.kind = 12;
            c.src = row(perm(character));
            c.dst = row(perm(location));
        }
        Move::Activate { slot, ability } => {
            c.kind = 13;
            c.src = row(perm(slot));
            c.extra = ability;
        }
        Move::Boost(s) => {
            c.kind = 14;
            c.src = row(perm(s));
        }
        Move::PlayRule { zone, index, .. } => {
            c.kind = 15;
            c.extra = zone;
            c.src = match zone {
                0 => row(in_hand(index)),
                1 => row(discard.get(index as usize).copied()),
                _ => -1,
            };
        }
        Move::EndTurn => c.kind = 16,
        Move::Choose(k) => {
            c.kind = 17;
            c.extra = k.min(255) as u8;
        }
        Move::Decline => c.kind = 18,
    }
    c
}

/// The codes of `me`'s moves `legal` at `g` for a network reading move features `version`: version 1 is `move_code`
/// for each, as it always was; version 2 adds what `Game::choice_targets` names (one call for the decision); version 3
/// adds each challenge's preview (`Game::challenge_previews`, one copy of the game for the decision); version 4 the
/// actor's and target's states and the exposure; version 5 every move's effect preview (`Game::effect_previews`: one
/// copy of the game per legal move, made once per position encoded: a search computes it once per node it expands).
///
/// Version 5's preview is made on `g` itself: it must be a position whose hidden cards are re-dealt for `me` (the
/// search's copy), or a move that draws or reveals would show where the real hidden cards are. `AzPilot` records
/// previews made on its searched copy (`previews_from_copy` for the re-deals that record the real game).
pub fn move_codes(g: &Game, me: u8, enc: &Encoder, legal: &[Move], version: u8, out: &mut Vec<MoveCode>) {
    move_codes_impl(g, me, enc, legal, version, out, None);
}

/// `move_codes`, the same codes, and each move's actor and target slots (`perm_slots`, which version 4's `actor` and
/// `target` describe) into `slots` (CardNet's moves, crate::cardnet::obs, read them as entities).
pub fn move_codes_with_slots(g: &Game, me: u8, enc: &Encoder, legal: &[Move], version: u8, out: &mut Vec<MoveCode>,
                             slots: &mut Vec<(Option<u8>, Option<u8>)>) {
    move_codes_impl(g, me, enc, legal, version, out, Some(slots));
}

fn move_codes_impl(g: &Game, me: u8, enc: &Encoder, legal: &[Move], version: u8, out: &mut Vec<MoveCode>,
                   mut slots: Option<&mut Vec<(Option<u8>, Option<u8>)>>) {
    out.clear();
    if let Some(s) = slots.as_deref_mut() {
        s.clear();
    }
    if version < MOVES_V2 {
        out.extend(legal.iter().map(|&m| move_code(g, me, enc, m)));
        if let Some(s) = slots {
            let targets = g.choice_targets(me, legal);
            s.extend(legal.iter().zip(&targets).map(|(&m, t)| perm_slots(m, t)));
        }
        return;
    }
    let ctx = g.choice_context();
    let targets = g.choice_targets(me, legal);
    if version < MOVES_V4 {
        if let Some(s) = slots.as_deref_mut() {
            s.extend(legal.iter().zip(&targets).map(|(&m, t)| perm_slots(m, t)));
        }
    }
    for (&m, t) in legal.iter().zip(&targets) {
        let mut c = move_code(g, me, enc, m);
        add_v2(&mut c, me & 1, enc, ctx, t);
        out.push(c);
    }
    if version >= MOVES_V3 {
        let at: Vec<usize> = (0..legal.len()).filter(|&i| matches!(legal[i], Move::Challenge { .. })).collect();
        if !at.is_empty() {
            let pairs: Vec<(u8, u8)> = at
                .iter()
                .map(|&i| match legal[i] {
                    Move::Challenge { attacker, defender } => (attacker, defender),
                    _ => unreachable!(),
                })
                .collect();
            let mut previews = Vec::with_capacity(pairs.len());
            g.challenge_previews(&pairs, &mut previews);
            for (&i, &(to_def, to_atk, def_banished, atk_banished)) in at.iter().zip(&previews) {
                let c = &mut out[i];
                c.to_def = to_def;
                c.to_atk = to_atk;
                c.fight = FIGHT_PREVIEW
                    | if def_banished { FIGHT_DEF_BANISHED } else { 0 }
                    | if atk_banished { FIGHT_ATK_BANISHED } else { 0 };
            }
        }
    }
    if version >= MOVES_V4 {
        for (i, (&m, t)) in legal.iter().zip(&targets).enumerate() {
            let (actor, target) = perm_slots(m, t);
            if let Some(s) = slots.as_deref_mut() {
                s.push((actor, target));
            }
            if let Some(a) = actor {
                out[i].actor = perm_code(g, a);
            }
            if let Some(b) = target {
                out[i].target = perm_code(g, b);
            }
        }
        let ex: Vec<(usize, u8)> = legal
            .iter()
            .enumerate()
            .filter_map(|(i, &m)| match m {
                Move::Quest(s) => Some((i, s)),
                Move::Play { how: How::Sing { a, .. }, .. } => Some((i, a)),
                _ => None,
            })
            .collect();
        if !ex.is_empty() {
            let slots: Vec<u8> = ex.iter().map(|x| x.1).collect();
            let mut res = Vec::with_capacity(slots.len());
            g.exposures_if_exerted(&slots, &mut res);
            for (&(i, _), &(n, free)) in ex.iter().zip(&res) {
                out[i].exposed = n;
                out[i].exposed_free = free;
            }
        }
    }
    if version >= MOVES_V5 {
        let mut pv = Vec::with_capacity(legal.len());
        g.effect_previews(me, legal, &mut pv);
        for (c, p) in out.iter_mut().zip(&pv) {
            c.preview = *p;
        }
    }
}

/// Version 5: `codes`' previews (`MoveCode::preview`) made on `copy`, the searched copy of the position (re-dealt for
/// `me`), in place of the ones made on the recorded game, for the re-deals that record the real game
/// (`Redeal::Legacy`): a preview made on the real game would read where its hidden cards really are. A move of `legal`
/// the copy doesn't offer gets no preview (all 0).
pub fn previews_from_copy(copy: &Game, me: u8, legal: &[Move], codes: &mut [MoveCode]) {
    let offered = copy.legal();
    let offered = offered.as_slice();
    let ok: Vec<bool> = legal.iter().map(|m| offered.contains(m)).collect();
    let moves: Vec<Move> = legal.iter().zip(&ok).filter(|(_, &o)| o).map(|(&m, _)| m).collect();
    let mut pv = Vec::with_capacity(moves.len());
    copy.effect_previews(me, &moves, &mut pv);
    let mut it = pv.into_iter();
    for (c, &o) in codes.iter_mut().zip(&ok) {
        c.preview = if o { it.next().expect("one preview per offered move") } else { [0; EXTRAS5] };
    }
}

/// Version 4: the permanent a move uses (its actor) and the one it acts on (its target). The actor: a quester, a
/// booster, an activated permanent, a challenger, a character moving to a location, a singer. The target: a challenge's
/// defender, a location moved to, and the permanent `Game::choice_targets` names (a Shift or Duo base, a permission
/// play's base, a picked permanent).
pub fn perm_slots(m: Move, t: &ChoiceTarget) -> (Option<u8>, Option<u8>) {
    let named = t.state.map(|s| s.slot);
    match m {
        Move::Quest(s) | Move::Boost(s) => (Some(s), None),
        Move::Activate { slot, .. } => (Some(slot), None),
        Move::Challenge { attacker, defender } => (Some(attacker), Some(defender)),
        Move::Relocate { character, location } => (Some(character), Some(location)),
        Move::Play { how: How::Sing { a, .. }, .. } => (Some(a), None),
        Move::Play { .. } | Move::PlayRule { .. } | Move::Choose(_) | Move::Decline => (None, named),
        _ => (None, None),
    }
}

/// Version 4's state of the permanent in `slot` (`PermCode`); `PermCode::NONE` for an empty slot.
pub fn perm_code(g: &Game, slot: u8) -> PermCode {
    if usize::from(slot) >= lorcana_engine::MAX_SLOTS || g.slot_owner(slot).is_none() {
        return PermCode::NONE;
    }
    let (_card, ready, dry, damage, at, _seq) = g.encode_perm(slot);
    let (strength, willpower, lore, kw, challenger, resist, singer) = g.encode_character(slot);
    let (under, _facedown) = g.encode_under(slot);
    let c = |v: i16| v.clamp(-128, 127) as i8;
    let mut kwb = 0u8;
    for (i, &k) in PERM_KEYWORDS.iter().enumerate() {
        if kw & k != 0 {
            kwb |= 1 << i;
        }
    }
    PermCode {
        flags: PERM_PRESENT
            | if ready { PERM_READY } else { 0 }
            | if dry { PERM_DRY } else { 0 }
            | if at { PERM_AT_LOCATION } else { 0 },
        strength: c(strength),
        willpower: c(willpower),
        damage,
        lore: c(lore),
        under,
        kw: kwb,
        challenger: c(challenger),
        resist: c(resist),
        singer: c(singer),
        status: g.encode_status(slot),
    }
}

/// `me`'s move `m` in `g` as a version 2 code (`move_codes` for one move).
pub fn move_code_v2(g: &Game, me: u8, enc: &Encoder, m: Move) -> MoveCode {
    let mut c = move_code(g, me, enc, m);
    add_v2(&mut c, me & 1, enc, g.choice_context(), &g.choice_target(me, m));
    c
}

/// Version 2's fields of a code from the decision's bucket and what the move names.
fn add_v2(c: &mut MoveCode, me: u8, enc: &Encoder, ctx: u8, t: &ChoiceTarget) {
    let row = |card: Option<choice::ChoiceCard>| -> i16 {
        card.and_then(|x| x.card).and_then(|x| enc.card_row(x)).map_or(-1, |r| r as i16)
    };
    c.ctx = ctx;
    c.pick = row(t.pick);
    c.about = row(t.about);
    c.aux = row(t.aux);
    c.zone = t.pick.map_or(0, |x| x.zone);
    c.nval = t.num.min(255) as u8;
    let mut fl = t.flags & (TF_PICK_EXERTED | TF_PICK_BOTTOM | TF_DISCOUNT);
    if t.pick.is_some_and(|x| x.card.is_none()) {
        fl |= TF_HIDDEN;
    }
    if let Some(s) = t.state {
        c.damage = s.damage;
        c.willpower = s.willpower.clamp(0, 255) as u8;
        if s.exerted {
            fl |= TF_EXERTED;
        }
        if s.at_location {
            fl |= TF_AT_LOCATION;
        }
    }
    let whose = t.pick.map(|x| x.owner).or(t.player).or(t.state.map(|s| s.owner)).or(t.about.map(|x| x.owner));
    match whose {
        Some(o) if o & 1 == me => fl |= TF_MINE,
        Some(_) => fl |= TF_THEIRS,
        None => {}
    }
    c.tflags = fl;
}

/// The `EXTRAS` numbers of a code (planner/az_net.py `extras` computes the same).
pub fn extras(c: &MoveCode) -> [f32; EXTRAS] {
    let mut e = [0f32; EXTRAS];
    if c.kind == 17 {
        e[(c.extra as usize).min(3)] = 1.0;
    }
    if c.kind == 13 {
        e[4] = f32::from(c.extra) / 4.0;
    }
    if c.kind == 0 {
        // a mulligan's extra is the mask of the hand cards put back
        e[5] = c.extra.count_ones() as f32 / 7.0;
    }
    e[6] = f32::from(c.flag);
    if c.kind == 15 {
        e[7] = f32::from(c.extra) / 2.0;
    }
    e
}

/// Version 2's `EXTRAS2` numbers of a code (planner/az_net.py `extras2` computes the same, in float32):
///
/// | column | value |
/// |---:|---|
/// | 0 | the picked card is hidden from the mover (`TF_HIDDEN`) |
/// | 1 | the move names the mover's own card, permanent or player (`TF_MINE`) |
/// | 2 | … the opponent's (`TF_THEIRS`) |
/// | 3 | the permanent acted on is exerted (`TF_EXERTED`) |
/// | 4 | … is at a location (`TF_AT_LOCATION`) |
/// | 5 | its damage / 10 |
/// | 6 | its willpower / 10 |
/// | 7 | max(willpower - damage, 0) / 10 |
/// | 8 | play the picked card exerted (`TF_PICK_EXERTED`) |
/// | 9 | put it on the bottom (`TF_PICK_BOTTOM`) |
/// | 10 | a move discount used (`TF_DISCOUNT`) |
/// | 11-14 | a Choose's number: one-hot of min(nval, 3) (kind 17 only) |
/// | 15 | nval / 10 |
/// | 16-22 | the picked card's zone, one-hot of zones 1-7 (play, hand, deck, discard, inkwell, under, other) |
pub fn extras2(c: &MoveCode) -> [f32; EXTRAS2] {
    let mut e = [0f32; EXTRAS2];
    let bit = |b: u8| if c.tflags & b != 0 { 1.0 } else { 0.0 };
    e[0] = bit(TF_HIDDEN);
    e[1] = bit(TF_MINE);
    e[2] = bit(TF_THEIRS);
    e[3] = bit(TF_EXERTED);
    e[4] = bit(TF_AT_LOCATION);
    e[5] = f32::from(c.damage) / 10.0;
    e[6] = f32::from(c.willpower) / 10.0;
    e[7] = f32::from(c.willpower.saturating_sub(c.damage)) / 10.0;
    e[8] = bit(TF_PICK_EXERTED);
    e[9] = bit(TF_PICK_BOTTOM);
    e[10] = bit(TF_DISCOUNT);
    if c.kind == 17 {
        e[11 + usize::from(c.nval.min(3))] = 1.0;
    }
    e[15] = f32::from(c.nval) / 10.0;
    if (1..=7).contains(&c.zone) {
        e[15 + usize::from(c.zone)] = 1.0;
    }
    e
}

/// Version 3's `EXTRAS3` numbers of a code (planner/az_net.py `extras3` computes the same, in float32): the
/// challenge banishes the defender, it banishes the attacker, the damage the defender would be dealt / 10, the
/// attacker's / 10 (`Game::challenge_preview`). All 0 for any other move.
pub fn extras3(c: &MoveCode) -> [f32; EXTRAS3] {
    let bit = |b: u8| if c.fight & b != 0 { 1.0 } else { 0.0 };
    [bit(FIGHT_DEF_BANISHED), bit(FIGHT_ATK_BANISHED), f32::from(c.to_def) / 10.0, f32::from(c.to_atk) / 10.0]
}

/// One permanent's `PERM_FEATS` numbers (planner/az_net.py `perm_feats` computes the same, in float32), all 0 when
/// `p` holds no permanent: present, strength / 10, willpower / 10, damage / 10, max(willpower - damage, 0) / 10,
/// lore / 4, ready, dry, at a location, cards under / 5, the seven `PERM_KEYWORDS`, Challenger / 5, Resist / 5,
/// Singer / 10, then the `ENCODE_STATUS_BITS` status bits.
pub fn perm_feats(p: &PermCode, out: &mut [f32]) {
    assert_eq!(out.len(), PERM_FEATS);
    out.fill(0.0);
    if p.flags & PERM_PRESENT == 0 {
        return;
    }
    let b = |x: bool| if x { 1.0 } else { 0.0 };
    out[0] = 1.0;
    out[1] = f32::from(p.strength) / 10.0;
    out[2] = f32::from(p.willpower) / 10.0;
    out[3] = f32::from(p.damage) / 10.0;
    out[4] = (i16::from(p.willpower) - i16::from(p.damage)).max(0) as f32 / 10.0;
    out[5] = f32::from(p.lore) / 4.0;
    out[6] = b(p.flags & PERM_READY != 0);
    out[7] = b(p.flags & PERM_DRY != 0);
    out[8] = b(p.flags & PERM_AT_LOCATION != 0);
    out[9] = f32::from(p.under) / 5.0;
    for i in 0..PERM_KEYWORDS.len() {
        out[10 + i] = b(p.kw & (1 << i) != 0);
    }
    out[17] = f32::from(p.challenger) / 5.0;
    out[18] = f32::from(p.resist) / 5.0;
    out[19] = f32::from(p.singer) / 10.0;
    for i in 0..ENCODE_STATUS_BITS as usize {
        out[20 + i] = b(p.status & (1 << i) != 0);
    }
}

/// Version 4's `EXTRAS4` numbers of a code: the actor's `perm_feats`, the target's, exposed / 4, exposed_free / 4.
pub fn extras4(c: &MoveCode) -> [f32; EXTRAS4] {
    let mut e = [0f32; EXTRAS4];
    perm_feats(&c.actor, &mut e[..PERM_FEATS]);
    perm_feats(&c.target, &mut e[PERM_FEATS..2 * PERM_FEATS]);
    e[2 * PERM_FEATS] = f32::from(c.exposed) / 4.0;
    e[2 * PERM_FEATS + 1] = f32::from(c.exposed_free) / 4.0;
    e
}

/// Version 5's `EXTRAS5` numbers of a code (planner/az_net.py `extras5` computes the same, in float32): each preview
/// field divided by its `PREVIEW_SCALE` (`lorcana_engine::PREVIEW_NAMES` order).
pub fn extras5(c: &MoveCode) -> [f32; EXTRAS5] {
    let mut e = [0f32; EXTRAS5];
    for (k, v) in e.iter_mut().enumerate() {
        *v = f32::from(c.preview[k]) / PREVIEW_SCALE[k];
    }
    e
}

/// The full feature vector of a code for move features `version` (for tests and parity checks; the network uses the
/// precomputed projections).
pub fn move_features(c: &MoveCode, enc: &Encoder, version: u8, out: &mut [f32]) {
    let d = enc.card_dim();
    assert_eq!(out.len(), move_dim(d, version));
    out.fill(0.0);
    out[c.kind as usize] = 1.0;
    if c.src >= 0 {
        out[KINDS..KINDS + d].copy_from_slice(enc.row_vector(c.src as usize));
    }
    if c.dst >= 0 {
        out[KINDS + d..KINDS + 2 * d].copy_from_slice(enc.row_vector(c.dst as usize));
    }
    let b = KINDS + 2 * d;
    out[b..b + EXTRAS].copy_from_slice(&extras(c));
    if version < MOVES_V2 {
        return;
    }
    let b = b + EXTRAS;
    out[b + usize::from(c.ctx).min(CTX - 1)] = 1.0;
    let b = b + CTX;
    for (k, r) in [c.pick, c.about, c.aux].into_iter().enumerate() {
        if r >= 0 {
            out[b + k * d..b + (k + 1) * d].copy_from_slice(enc.row_vector(r as usize));
        }
    }
    let b = b + 3 * d;
    out[b..b + EXTRAS2].copy_from_slice(&extras2(c));
    if version >= MOVES_V3 {
        let b = b + EXTRAS2;
        out[b..b + EXTRAS3].copy_from_slice(&extras3(c));
        if version >= MOVES_V4 {
            let b = b + EXTRAS3;
            out[b..b + EXTRAS4].copy_from_slice(&extras4(c));
            if version >= MOVES_V5 {
                let b = b + EXTRAS4;
                out[b..b + EXTRAS5].copy_from_slice(&extras5(c));
            }
        }
    }
}

// ------------------------------------------------------------------ the network
#[derive(Deserialize)]
struct NetHeader {
    format: String,
    dim: usize,
    h1: usize,
    h2: usize,
    p: usize,
    card_dim: usize,
    move_dim: usize,
    schema_id: String,
    /// Name -> [offset, length] in f32 values of the .bin file.
    arrays: std::collections::HashMap<String, [usize; 2]>,
    #[serde(default)]
    bin: String,
    /// The move-feature version the network reads (`move_dim`); absent = 1.
    #[serde(default)]
    moves: Option<u8>,
}

/// The policy-value network, ready for a search.
pub struct AzNet {
    pub dim: usize,
    h1: usize,
    h2: usize,
    p: usize,
    /// First layer, standardisation folded in, by input: [dim][h1].
    w1t: Vec<f32>,
    b1: Vec<f32>,
    /// Second layer by input: [h1][h2] (the file's `w2` is [h2][h1]).
    w2t: Vec<f32>,
    b2: Vec<f32>,
    wv: Vec<f32>,
    bv: f32,
    /// The policy's hidden layer by input: [h2][p] (the file's `uh` is [p][h2]).
    uht: Vec<f32>,
    bp: Vec<f32>,
    w2p: Vec<f32>,
    b2p: f32,
    /// Ua applied to each card row as the source and as the target, to each kind and to each extra: [rows][p], [KINDS][p],
    /// [EXTRAS][p].
    src_proj: Vec<f32>,
    dst_proj: Vec<f32>,
    kind_proj: Vec<f32>,
    extra_proj: Vec<f32>,
    /// The move-feature version it reads (`MOVES_V1` or `MOVES_V2`).
    moves: u8,
    /// Version 2: Ua applied to each bucket, to each card row as the picked, the about and the aux card, and to each
    /// of `EXTRAS2`: [CTX][p], [rows][p] (three), [EXTRAS2][p]. Empty for version 1.
    ctx_proj: Vec<f32>,
    pick_proj: Vec<f32>,
    about_proj: Vec<f32>,
    aux_proj: Vec<f32>,
    extra2_proj: Vec<f32>,
    /// Version 3: Ua applied to each of `EXTRAS3`: [EXTRAS3][p]. Empty below version 3.
    extra3_proj: Vec<f32>,
    /// Version 4: Ua applied to each of `EXTRAS4`: [EXTRAS4][p]. Empty below version 4.
    extra4_proj: Vec<f32>,
    /// Version 5: Ua applied to each of `EXTRAS5`: [EXTRAS5][p]. Empty below version 5.
    extra5_proj: Vec<f32>,
    pub schema_id: String,
    pub header: Value,
    /// Unique among the networks this process loaded (`EvalCache` holds one network's outputs).
    id: u64,
}

/// Networks loaded so far (`AzNet::id`).
static NETS_LOADED: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);

/// The outputs of the network calls made since the last `clear`, keyed by their exact inputs (`AzNet::eval_cached`):
/// a search reaches many positions by two or more move orders, and each such node calls the network on the same
/// input (in champion-against-champion games at 64 simulations, 39% of the calls that expand a node).
#[derive(Default)]
pub struct EvalCache {
    /// The network (`AzNet::id`) whose outputs it holds.
    net: u64,
    /// Open addressing over `entries`: index + 1, 0 for an empty slot; a power of two long.
    slots: Vec<u32>,
    entries: Vec<CacheEntry>,
    /// The entries' nonzero inputs (index, value bits), their codes, and their logits (one per code, alongside).
    xs: Vec<(u32, u32)>,
    codes: Vec<MoveCode>,
    logits: Vec<f32>,
    /// Calls answered from the cache, and all calls.
    pub hits: u64,
    pub calls: u64,
}

#[derive(Clone, Copy)]
struct CacheEntry {
    hash: u64,
    x: u32,
    nx: u32,
    c: u32,
    nc: u32,
    value: f32,
}

/// Entries an `EvalCache` holds before it starts over (a search adds one per network call).
const CACHE_MAX: usize = 4096;

impl EvalCache {
    /// Forgets every entry (the counts stay).
    pub fn clear(&mut self) {
        self.entries.clear();
        self.xs.clear();
        self.codes.clear();
        self.logits.clear();
        self.slots.fill(0);
    }

    /// The entry for these inputs, if any: a full comparison of the inputs, not only of their hash.
    fn find(&self, hash: u64, nz: &[(u32, f32)], codes: &[MoveCode]) -> Option<CacheEntry> {
        if self.slots.is_empty() {
            return None;
        }
        let mask = self.slots.len() - 1;
        let mut i = hash as usize & mask;
        loop {
            let e = self.slots[i];
            if e == 0 {
                return None;
            }
            let en = self.entries[e as usize - 1];
            if en.hash == hash
                && en.nx as usize == nz.len()
                && en.nc as usize == codes.len()
                && self.codes[en.c as usize..][..codes.len()] == *codes
                && self.xs[en.x as usize..][..nz.len()].iter().zip(nz).all(|(a, b)| a.0 == b.0 && a.1 == b.1.to_bits())
            {
                return Some(en);
            }
            i = (i + 1) & mask;
        }
    }

    fn insert(&mut self, hash: u64, nz: &[(u32, f32)], codes: &[MoveCode], value: f32, logits: &[f32]) {
        if self.entries.len() >= CACHE_MAX {
            self.clear();
        }
        if self.slots.len() < 2 * (self.entries.len() + 1) {
            let n = (2 * (self.entries.len() + 1)).next_power_of_two().max(256);
            self.slots = vec![0; n];
            for (k, en) in self.entries.iter().enumerate() {
                Self::place(&mut self.slots, en.hash, k as u32 + 1);
            }
        }
        let en = CacheEntry { hash, x: self.xs.len() as u32, nx: nz.len() as u32, c: self.codes.len() as u32, nc: codes.len() as u32,
                              value };
        self.xs.extend(nz.iter().map(|&(i, v)| (i, v.to_bits())));
        self.codes.extend_from_slice(codes);
        self.logits.extend_from_slice(logits);
        self.entries.push(en);
        Self::place(&mut self.slots, hash, self.entries.len() as u32);
    }

    fn place(slots: &mut [u32], hash: u64, e: u32) {
        let mask = slots.len() - 1;
        let mut i = hash as usize & mask;
        while slots[i] != 0 {
            i = (i + 1) & mask;
        }
        slots[i] = e;
    }
}

/// A hash of a network call's inputs (`EvalCache`): its nonzero inputs and its codes' main fields.
fn input_hash(nz: &[(u32, f32)], codes: &[MoveCode]) -> u64 {
    const K: u64 = 0x517c_c1b7_2722_0a95;
    let mix = |h: u64, v: u64| (h.rotate_left(5) ^ v).wrapping_mul(K);
    // two independent chains, so the multiplies overlap
    let (mut a, mut b) = (nz.len() as u64, codes.len() as u64);
    let mut pairs = nz.chunks_exact(2);
    for p in &mut pairs {
        a = mix(a, u64::from(p[0].0) << 32 | u64::from(p[0].1.to_bits()));
        b = mix(b, u64::from(p[1].0) << 32 | u64::from(p[1].1.to_bits()));
    }
    if let [(i, v)] = pairs.remainder() {
        a = mix(a, u64::from(*i) << 32 | u64::from(v.to_bits()));
    }
    for c in codes {
        let w = u64::from(c.kind) | u64::from(c.flag) << 8 | u64::from(c.extra) << 16 | u64::from(c.src as u16) << 24
            | u64::from(c.dst as u16) << 40 | u64::from(c.ctx) << 56;
        let w2 = u64::from(c.pick as u16) | u64::from(c.about as u16) << 16 | u64::from(c.aux as u16) << 32 | u64::from(c.nval) << 48
            | u64::from(c.tflags) << 56;
        a = mix(a, w);
        b = mix(b, w2);
    }
    mix(a, b)
}

/// Work space for one network call.
#[derive(Default)]
pub struct Scratch {
    h1: Vec<f32>,
    h: Vec<f32>,
    u: Vec<f32>,
    pre: Vec<f32>,
    /// The position's nonzero inputs as (index, value), in index order (the first n, `nonzeros`).
    nz: Vec<(u32, f32)>,
    /// The same for a hidden layer.
    nz2: Vec<(u32, f32)>,
}

/// `out = bias + Σ v · w[i]` over a layer's nonzero inputs `nz` = (i, v), where `w` is the layer's weights by input,
/// [inputs][n] row-major. Output j starts at `bias[j]` and adds `v * w[i * n + j]` term by term in `nz`'s order, a
/// separate multiply and add each (Rust never fuses them): the arithmetic of the dot product
/// `acc = bias[j]; for i in 0..inputs { acc += w[j][i] * x[i] }`, less the zero inputs. Adding a zero product leaves a
/// sum as it was, except that a zero sum's sign can differ, and each caller's next step maps both zeros to +0.0 (a
/// ReLU, or for the policy's hidden layer the move terms added on top and then a ReLU; AArch64's max(-0.0, 0.0) is
/// +0.0), so values and logits come out bit for bit the dot product's.
///
/// The outputs are summed `AFFINE_BLOCK` at a time so their partial sums stay in registers, and each output's sum
/// keeps its order, so the blocking changes nothing but the speed.
#[inline]
fn affine(bias: &[f32], w: &[f32], n: usize, nz: &[(u32, f32)], out: &mut Vec<f32>) {
    debug_assert_eq!(bias.len(), n);
    out.clear();
    out.extend_from_slice(bias);
    let full = n - n % AFFINE_BLOCK;
    for j in (0..full).step_by(AFFINE_BLOCK) {
        let mut acc: [f32; AFFINE_BLOCK] = out[j..j + AFFINE_BLOCK].try_into().expect("a whole block");
        for &(i, v) in nz {
            let row: &[f32; AFFINE_BLOCK] = w[i as usize * n + j..][..AFFINE_BLOCK].try_into().expect("a whole block");
            for k in 0..AFFINE_BLOCK {
                acc[k] += v * row[k];
            }
        }
        out[j..j + AFFINE_BLOCK].copy_from_slice(&acc);
    }
    if full < n {
        let tail = &mut out[full..];
        for &(i, v) in nz {
            let row = &w[i as usize * n + full..][..n - full];
            for (a, r) in tail.iter_mut().zip(row) {
                *a += v * r;
            }
        }
    }
}

/// Outputs `affine` sums at a time (in registers: 16 NEON vectors).
const AFFINE_BLOCK: usize = 64;

/// The nonzero values of `x` as (index, value), in index order (`x[i] != 0.0`, so -0.0 counts as zero): the first
/// `n` entries of `nz`, n returned. Branch-free: every value is written, and the count moves past the nonzero ones.
#[inline]
fn nonzeros(x: &[f32], nz: &mut Vec<(u32, f32)>) -> usize {
    if nz.len() < x.len() {
        nz.resize(x.len(), (0, 0.0));
    }
    let buf = &mut nz[..x.len()];
    let mut n = 0usize;
    for (i, &v) in x.iter().enumerate() {
        buf[n] = (i as u32, v);
        n += usize::from(v != 0.0);
    }
    n
}

impl AzNet {
    /// `path` is the .json header; its `bin` (default: the same name with .bin) holds the f32 arrays, little-endian.
    /// The encoder must be the one the network was trained with (the schema ids must match).
    pub fn load(path: &std::path::Path, enc: &Encoder) -> Result<AzNet, String> {
        let text = std::fs::read_to_string(path).map_err(|e| format!("{}: {e}", path.display()))?;
        let raw: Value = serde_json::from_str(&text).map_err(|e| format!("{}: {e}", path.display()))?;
        let h: NetHeader = serde_json::from_value(raw.clone()).map_err(|e| format!("{}: {e}", path.display()))?;
        if h.format != NET_FORMAT {
            return Err(format!("{}: format {:?}, expected {NET_FORMAT:?}", path.display(), h.format));
        }
        if h.schema_id != enc.schema_id() {
            return Err(format!("{}: schema {} but the encoder is {}", path.display(), h.schema_id, enc.schema_id()));
        }
        let moves = h.moves.unwrap_or(MOVES_V1);
        if !(MOVES_V1..=MOVES_V5).contains(&moves) {
            return Err(format!("{}: move features version {moves}; this build reads {MOVES_V1} to {MOVES_V5}", path.display()));
        }
        if h.dim != enc.dim() || h.card_dim != enc.card_dim() || h.move_dim != move_dim(enc.card_dim(), moves) {
            return Err(format!("{}: dims {}/{}/{} (move features {moves}) do not fit the encoder", path.display(), h.dim, h.card_dim,
                               h.move_dim));
        }
        let bin = if h.bin.is_empty() { path.with_extension("bin") } else { path.with_file_name(&h.bin) };
        let bytes = std::fs::read(&bin).map_err(|e| format!("{}: {e}", bin.display()))?;
        let all: Vec<f32> = bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
        let get = |name: &str, len: usize| -> Result<Vec<f32>, String> {
            let [off, n] = *h.arrays.get(name).ok_or_else(|| format!("no array {name}"))?;
            if n != len || off + n > all.len() {
                return Err(format!("array {name}: {n} values at {off}, expected {len} within {}", all.len()));
            }
            Ok(all[off..off + n].to_vec())
        };
        let (d, h1, h2, p, md) = (h.dim, h.h1, h.h2, h.p, h.move_dim);
        let mean = get("mean", d)?;
        let std = get("std", d)?;
        let w1 = get("w1", h1 * d)?; // [h1][d]
        let mut b1 = get("b1", h1)?;
        let w2 = get("w2", h2 * h1)?;
        let b2 = get("b2", h2)?;
        let wv = get("wv", h2)?;
        let bv = get("bv", 1)?[0];
        let ua = get("ua", p * md)?; // [p][md]
        let uh = get("uh", p * h2)?;
        let bp = get("bp", p)?;
        let w2p = get("w2p", p)?;
        let b2p = get("b2p", 1)?[0];
        // fold z = (x - mean) / std into layer 1: W1' = W1 / std, b1' = b1 - W1 (mean / std); stored by input
        let mut w1t = vec![0f32; d * h1];
        for j in 0..h1 {
            let mut shift = 0f64;
            for i in 0..d {
                let s = if std[i] > 0.0 { std[i] } else { 1.0 };
                let w = w1[j * d + i] / s;
                w1t[i * h1 + j] = w;
                shift += f64::from(w) * f64::from(mean[i]);
            }
            b1[j] -= shift as f32;
        }
        let cd = enc.card_dim();
        let rows = enc.card_rows();
        let proj = |block: usize, vec: &[f32], out: &mut [f32]| {
            for k in 0..p {
                let base = k * md + block;
                let mut s = 0f32;
                for (i, v) in vec.iter().enumerate() {
                    if *v != 0.0 {
                        s += ua[base + i] * v;
                    }
                }
                out[k] = s;
            }
        };
        let mut src_proj = vec![0f32; rows * p];
        let mut dst_proj = vec![0f32; rows * p];
        for r in 0..rows {
            proj(KINDS, enc.row_vector(r), &mut src_proj[r * p..(r + 1) * p]);
            proj(KINDS + cd, enc.row_vector(r), &mut dst_proj[r * p..(r + 1) * p]);
        }
        let mut kind_proj = vec![0f32; KINDS * p];
        for kind in 0..KINDS {
            for k in 0..p {
                kind_proj[kind * p + k] = ua[k * md + kind];
            }
        }
        let mut extra_proj = vec![0f32; EXTRAS * p];
        for e in 0..EXTRAS {
            for k in 0..p {
                extra_proj[e * p + k] = ua[k * md + KINDS + 2 * cd + e];
            }
        }
        // Version 2's columns follow version 1's: [CTX | pick card | about card | aux card | EXTRAS2].
        let (mut ctx_proj, mut pick_proj, mut about_proj, mut aux_proj, mut extra2_proj) = (Vec::new(), Vec::new(), Vec::new(), Vec::new(), Vec::new());
        if moves >= MOVES_V2 {
            let b = KINDS + 2 * cd + EXTRAS;
            ctx_proj = vec![0f32; CTX * p];
            for x in 0..CTX {
                for k in 0..p {
                    ctx_proj[x * p + k] = ua[k * md + b + x];
                }
            }
            let b = b + CTX;
            pick_proj = vec![0f32; rows * p];
            about_proj = vec![0f32; rows * p];
            aux_proj = vec![0f32; rows * p];
            for r in 0..rows {
                proj(b, enc.row_vector(r), &mut pick_proj[r * p..(r + 1) * p]);
                proj(b + cd, enc.row_vector(r), &mut about_proj[r * p..(r + 1) * p]);
                proj(b + 2 * cd, enc.row_vector(r), &mut aux_proj[r * p..(r + 1) * p]);
            }
            let b = b + 3 * cd;
            extra2_proj = vec![0f32; EXTRAS2 * p];
            for e in 0..EXTRAS2 {
                for k in 0..p {
                    extra2_proj[e * p + k] = ua[k * md + b + e];
                }
            }
        }
        // Version 3's columns follow version 2's: [EXTRAS3].
        let mut extra3_proj = Vec::new();
        if moves >= MOVES_V3 {
            let b = KINDS + 2 * cd + EXTRAS + CTX + 3 * cd + EXTRAS2;
            extra3_proj = vec![0f32; EXTRAS3 * p];
            for e in 0..EXTRAS3 {
                for k in 0..p {
                    extra3_proj[e * p + k] = ua[k * md + b + e];
                }
            }
        }
        // Version 4's columns follow version 3's: [EXTRAS4].
        let mut extra4_proj = Vec::new();
        if moves >= MOVES_V4 {
            let b = KINDS + 2 * cd + EXTRAS + CTX + 3 * cd + EXTRAS2 + EXTRAS3;
            extra4_proj = vec![0f32; EXTRAS4 * p];
            for e in 0..EXTRAS4 {
                for k in 0..p {
                    extra4_proj[e * p + k] = ua[k * md + b + e];
                }
            }
        }
        // Version 5's columns follow version 4's: [EXTRAS5].
        let mut extra5_proj = Vec::new();
        if moves >= MOVES_V5 {
            let b = KINDS + 2 * cd + EXTRAS + CTX + 3 * cd + EXTRAS2 + EXTRAS3 + EXTRAS4;
            extra5_proj = vec![0f32; EXTRAS5 * p];
            for e in 0..EXTRAS5 {
                for k in 0..p {
                    extra5_proj[e * p + k] = ua[k * md + b + e];
                }
            }
        }
        // The second layer and the policy's hidden layer by input, for `affine`.
        let mut w2t = vec![0f32; h1 * h2];
        for j in 0..h2 {
            for i in 0..h1 {
                w2t[i * h2 + j] = w2[j * h1 + i];
            }
        }
        let mut uht = vec![0f32; h2 * p];
        for k in 0..p {
            for j in 0..h2 {
                uht[j * p + k] = uh[k * h2 + j];
            }
        }
        Ok(AzNet { dim: d, h1, h2, p, w1t, b1, w2t, b2, wv, bv, uht, bp, w2p, b2p, src_proj, dst_proj, kind_proj, extra_proj, moves,
                   ctx_proj, pick_proj, about_proj, aux_proj, extra2_proj, extra3_proj, extra4_proj, extra5_proj, schema_id: h.schema_id,
                   header: raw, id: NETS_LOADED.fetch_add(1, std::sync::atomic::Ordering::Relaxed) + 1 })
    }

    /// The move-feature version the network reads (`MOVES_V1` to `MOVES_V5`): the codes it is given must be made for
    /// it (`move_codes`).
    pub fn moves(&self) -> u8 {
        self.moves
    }

    /// The value (mover's side, in [-1, 1]) of position `x`, and one logit per code into `logits`.
    ///
    /// Bit for bit what `eval_reference` computes (and every build before Nov 22, 2026): each layer reads only its
    /// nonzero inputs (`affine`), and the per-move logits are summed in the same order.
    pub fn eval(&self, x: &[f32], codes: &[MoveCode], s: &mut Scratch, logits: &mut Vec<f32>) -> f32 {
        let n = nonzeros(x, &mut s.nz);
        self.eval_nonzeros(n, codes, s, logits)
    }

    /// `eval`, or `cache`'s copy of its outputs for the same inputs (the position's nonzero values, bit for bit, and
    /// the same codes): the outputs are identical either way.
    pub fn eval_cached(&self, x: &[f32], codes: &[MoveCode], s: &mut Scratch, cache: &mut EvalCache, logits: &mut Vec<f32>)
                       -> f32 {
        if cache.net != self.id {
            cache.clear();
            cache.net = self.id;
        }
        cache.calls += 1;
        let n = nonzeros(x, &mut s.nz);
        let hash = input_hash(&s.nz[..n], codes);
        if let Some(en) = cache.find(hash, &s.nz[..n], codes) {
            cache.hits += 1;
            logits.clear();
            logits.extend_from_slice(&cache.logits[en.c as usize..][..en.nc as usize]);
            return en.value;
        }
        let v = self.eval_nonzeros(n, codes, s, logits);
        cache.insert(hash, &s.nz[..n], codes, v, logits);
        v
    }

    /// `eval` of the position whose nonzero inputs are `s.nz[..n]`.
    fn eval_nonzeros(&self, n: usize, codes: &[MoveCode], s: &mut Scratch, logits: &mut Vec<f32>) -> f32 {
        affine(&self.b1, &self.w1t, self.h1, &s.nz[..n], &mut s.h1);
        for a in s.h1.iter_mut() {
            *a = a.max(0.0);
        }
        let n = nonzeros(&s.h1, &mut s.nz2);
        affine(&self.b2, &self.w2t, self.h2, &s.nz2[..n], &mut s.h);
        for a in s.h.iter_mut() {
            *a = a.max(0.0);
        }
        let mut v = self.bv;
        for (a, b) in self.wv.iter().zip(&s.h) {
            v += a * b;
        }
        let v = v.tanh();
        let n = nonzeros(&s.h, &mut s.nz2);
        affine(&self.bp, &self.uht, self.p, &s.nz2[..n], &mut s.u);
        self.move_logits(codes, s, logits);
        v
    }

    /// The network as it was computed before Nov 22, 2026 (dense dot products over every input, one layer after the
    /// other), kept as the reference `eval` must match bit for bit (tests/az_eval_exact.rs). Slow: not for searches.
    #[doc(hidden)]
    pub fn eval_reference(&self, x: &[f32], codes: &[MoveCode], s: &mut Scratch, logits: &mut Vec<f32>) -> f32 {
        let (h1n, h2n, p) = (self.h1, self.h2, self.p);
        s.h1.clear();
        s.h1.extend_from_slice(&self.b1);
        for (i, &xi) in x.iter().enumerate() {
            if xi != 0.0 {
                let w = &self.w1t[i * h1n..(i + 1) * h1n];
                for (a, wv) in s.h1.iter_mut().zip(w) {
                    *a += xi * wv;
                }
            }
        }
        for a in s.h1.iter_mut() {
            *a = a.max(0.0);
        }
        s.h.clear();
        for j in 0..h2n {
            // w2[j][i], read from its transpose
            let mut acc = self.b2[j];
            for i in 0..h1n {
                acc += self.w2t[i * h2n + j] * s.h1[i];
            }
            s.h.push(acc.max(0.0));
        }
        let mut v = self.bv;
        for (a, b) in self.wv.iter().zip(&s.h) {
            v += a * b;
        }
        let v = v.tanh();
        s.u.clear();
        for k in 0..p {
            // uh[k][j], read from its transpose
            let mut acc = self.bp[k];
            for j in 0..h2n {
                acc += self.uht[j * p + k] * s.h[j];
            }
            s.u.push(acc);
        }
        self.move_logits(codes, s, logits);
        v
    }

    /// One logit per code from the policy's hidden layer `s.u`.
    fn move_logits(&self, codes: &[MoveCode], s: &mut Scratch, logits: &mut Vec<f32>) {
        let p = self.p;
        logits.clear();
        s.pre.resize(p, 0.0);
        for c in codes {
            s.pre.copy_from_slice(&s.u);
            let kp = &self.kind_proj[c.kind as usize * p..(c.kind as usize + 1) * p];
            for (a, b) in s.pre.iter_mut().zip(kp) {
                *a += b;
            }
            if c.src >= 0 {
                let sp = &self.src_proj[c.src as usize * p..(c.src as usize + 1) * p];
                for (a, b) in s.pre.iter_mut().zip(sp) {
                    *a += b;
                }
            }
            if c.dst >= 0 {
                let dp = &self.dst_proj[c.dst as usize * p..(c.dst as usize + 1) * p];
                for (a, b) in s.pre.iter_mut().zip(dp) {
                    *a += b;
                }
            }
            for (e, ev) in extras(c).iter().enumerate() {
                if *ev != 0.0 {
                    let ep = &self.extra_proj[e * p..(e + 1) * p];
                    for (a, b) in s.pre.iter_mut().zip(ep) {
                        *a += ev * b;
                    }
                }
            }
            // Version 2's columns, after version 1's in the same order as before: a version 1 network computes
            // exactly what it always did, and a widened one (version 2 columns all zero) adds only zeros.
            if self.moves >= MOVES_V2 {
                let xp = &self.ctx_proj[usize::from(c.ctx).min(CTX - 1) * p..][..p];
                for (a, b) in s.pre.iter_mut().zip(xp) {
                    *a += b;
                }
                for (r, table) in [(c.pick, &self.pick_proj), (c.about, &self.about_proj), (c.aux, &self.aux_proj)] {
                    if r >= 0 {
                        let rp = &table[r as usize * p..(r as usize + 1) * p];
                        for (a, b) in s.pre.iter_mut().zip(rp) {
                            *a += b;
                        }
                    }
                }
                for (e, ev) in extras2(c).iter().enumerate() {
                    if *ev != 0.0 {
                        let ep = &self.extra2_proj[e * p..(e + 1) * p];
                        for (a, b) in s.pre.iter_mut().zip(ep) {
                            *a += ev * b;
                        }
                    }
                }
            }
            // Version 3's columns, after version 2's: a network widened from version 2 (these columns zero) computes
            // exactly what it did.
            if self.moves >= MOVES_V3 && c.fight != 0 {
                for (e, ev) in extras3(c).iter().enumerate() {
                    if *ev != 0.0 {
                        let ep = &self.extra3_proj[e * p..(e + 1) * p];
                        for (a, b) in s.pre.iter_mut().zip(ep) {
                            *a += ev * b;
                        }
                    }
                }
            }
            // Version 4's columns, after version 3's (zero in a widened network: the same logits).
            if self.moves >= MOVES_V4 && (c.actor.flags | c.target.flags) & PERM_PRESENT != 0 {
                for (e, ev) in extras4(c).iter().enumerate() {
                    if *ev != 0.0 {
                        let ep = &self.extra4_proj[e * p..(e + 1) * p];
                        for (a, b) in s.pre.iter_mut().zip(ep) {
                            *a += ev * b;
                        }
                    }
                }
            }
            // Version 5's columns, after version 4's (zero in a network widened from version 4: the same logits).
            if self.moves >= MOVES_V5 && c.preview != [0; EXTRAS5] {
                for (e, ev) in extras5(c).iter().enumerate() {
                    if *ev != 0.0 {
                        let ep = &self.extra5_proj[e * p..(e + 1) * p];
                        for (a, b) in s.pre.iter_mut().zip(ep) {
                            *a += ev * b;
                        }
                    }
                }
            }
            let mut l = self.b2p;
            for (a, b) in s.pre.iter().zip(&self.w2p) {
                l += a.max(0.0) * b;
            }
            logits.push(l);
        }
    }
}

// ------------------------------------------------------------------ randomness for exploration
fn uniform(r: &mut Rng) -> f64 {
    ((r.next_u64() >> 11) as f64 + 0.5) / (1u64 << 53) as f64
}

fn normal(r: &mut Rng) -> f64 {
    let (u1, u2) = (uniform(r), uniform(r));
    (-2.0 * u1.ln()).sqrt() * (std::f64::consts::TAU * u2).cos()
}

/// Gamma(alpha, 1) by Marsaglia and Tsang (alpha < 1 through Gamma(alpha + 1) * U^(1/alpha)).
fn gamma(alpha: f64, r: &mut Rng) -> f64 {
    if alpha < 1.0 {
        return gamma(alpha + 1.0, r) * uniform(r).powf(1.0 / alpha);
    }
    let d = alpha - 1.0 / 3.0;
    let c = 1.0 / (9.0 * d).sqrt();
    loop {
        let x = normal(r);
        let v = (1.0 + c * x).powi(3);
        if v <= 0.0 {
            continue;
        }
        let u = uniform(r);
        if u.ln() < 0.5 * x * x + d - d * v + d * v.ln() {
            return d * v;
        }
    }
}

// ------------------------------------------------------------------ the search
#[derive(Clone, Copy, Debug)]
pub struct AzConfig {
    pub sims: usize,
    pub cpuct: f32,
    /// Unvisited moves are valued at the node's own value less this times the square root of the prior mass of the
    /// moves already visited.
    pub fpu: f32,
    pub dirichlet_alpha: f32,
    pub dirichlet_eps: f32,
    /// Gumbel root (`Search::run_gumbel`): the most root moves considered; 0 searches the root by PUCT, as before.
    pub gumbel_m: usize,
    /// sigma(q) = (gumbel_visit_init + most visits) * gumbel_scale * q, q the completed Q min-max scaled to [0, 1]
    /// (mctx `qtransform_completed_by_mix_value` defaults 50 and 0.1).
    pub gumbel_visit_init: f32,
    pub gumbel_scale: f32,
}

impl Default for AzConfig {
    fn default() -> Self {
        AzConfig { sims: 64, cpuct: 1.5, fpu: 0.2, dirichlet_alpha: 0.3, dirichlet_eps: 0.25, gumbel_m: 0,
                   gumbel_visit_init: 50.0, gumbel_scale: 0.1 }
    }
}

struct Edge {
    mv: Move,
    prior: f32,
    n: u32,
    /// Sum of the values backed up through this move, from its node's mover's side.
    w: f32,
    child: u32,
}

struct Node {
    to_move: u8,
    /// The finished game's result from seat 0's side.
    terminal: Option<f32>,
    /// The network's value at expansion, from `to_move`'s side.
    v: f32,
    n: u32,
    /// The prior mass of the moves visited at least once.
    visited_prior: f32,
    expanded: bool,
    edges: Vec<Edge>,
}

/// One search's outcome at the root: (move, visits) per root move, and the root's mean value from the mover's side.
pub struct SearchResult {
    pub visits: Vec<(Move, u32)>,
    pub value: f32,
    /// The Gumbel root's chosen move (None from PUCT: the caller picks by visits).
    pub pick: Option<Move>,
    /// The Gumbel root's improved policy, softmax(logit + sigma(completed Q)) per root move (empty from PUCT).
    pub improved: Vec<(Move, f32)>,
}

/// The network a search calls (Nov 23, 2026): the champion's kind, an `AzNet` (the encoder's position and the move
/// codes), or a CardNet (crate::cardnet_pilot: the observation and the moves as CardNet reads them). Either gives the
/// mover's value and one logit per legal move; the search is the same.
#[derive(Clone, Copy)]
pub enum PilotNet<'a> {
    Az(&'a AzNet),
    Card(&'a CardNetPilot<'a>),
}

impl<'a> PilotNet<'a> {
    pub fn is_card(&self) -> bool {
        matches!(self, PilotNet::Card(_))
    }

    /// The move-code version of its moves: an AzNet's own (`AzNet::moves`), a CardNet's 4 or 5
    /// (`CardNetPilot::moves_version`).
    pub fn moves(&self) -> u8 {
        match self {
            PilotNet::Az(n) => n.moves(),
            PilotNet::Card(c) => c.moves_version(),
        }
    }

    pub fn az(&self) -> Option<&'a AzNet> {
        match *self {
            PilotNet::Az(n) => Some(n),
            PilotNet::Card(_) => None,
        }
    }

    pub fn card(&self) -> Option<&'a CardNetPilot<'a>> {
        match *self {
            PilotNet::Az(_) => None,
            PilotNet::Card(c) => Some(c),
        }
    }
}

/// Where a search's network calls spend their time (`Search::timing`, counted only while `on`): for an AzNet the
/// encoder's position (`observe_ns`), the move codes (`moves_ns`) and the network (`eval_ns`); for a CardNet the
/// observation, the moves (`CardNetPilot::moves_into`) and the network (`CardNetEval::evaluate_with`).
#[derive(Clone, Copy, Debug, Default)]
pub struct EvalTiming {
    pub on: bool,
    /// Network calls timed.
    pub calls: u64,
    pub observe_ns: u64,
    pub moves_ns: u64,
    pub eval_ns: u64,
}

impl EvalTiming {
    /// Adds `o`'s counts (`on` is kept).
    pub fn add(&mut self, o: &EvalTiming) {
        self.calls += o.calls;
        self.observe_ns += o.observe_ns;
        self.moves_ns += o.moves_ns;
        self.eval_ns += o.eval_ns;
    }
}

/// Nanoseconds since the last lap, when timing (no clock read otherwise).
struct Lap(Option<std::time::Instant>);

impl Lap {
    #[inline]
    fn start(on: bool) -> Lap {
        Lap(on.then(std::time::Instant::now))
    }

    #[inline]
    fn next(&mut self) -> u64 {
        match self.0 {
            None => 0,
            Some(t) => {
                let now = std::time::Instant::now();
                self.0 = Some(now);
                (now - t).as_nanos() as u64
            }
        }
    }
}

pub struct Search<'a> {
    pub net: PilotNet<'a>,
    pub enc: &'a Encoder,
    pub cfg: AzConfig,
    nodes: Vec<Node>,
    x: Vec<f32>,
    logits: Vec<f32>,
    codes: Vec<MoveCode>,
    scratch: Scratch,
    /// The network's outputs for the inputs this search has evaluated (cleared when a search starts).
    cache: EvalCache,
    /// Orders each expanded node's moves at random.
    order: Rng,
    pub evals: u64,
    /// A CardNet's work space (unused with an AzNet).
    card: CardWork,
    /// Optional frozen critic. It reads exactly the same knowledge-safe state,
    /// mover and legal-prefix information as the actor, with independent work.
    value_card_net: Option<&'a CardNetPilot<'a>>,
    value_card: CardWork,
    value_logits: Vec<f32>,
    /// Where the network calls spend their time, while `timing.on` (off by default).
    pub timing: EvalTiming,
    /// A refused card use (crate::lines::Forbid; bin eval_games, a task's `forbid`): the refused seat's moves that use
    /// the cards are left out of every position this search expands for that seat. None (the default): nothing changes.
    pub forbid: Option<Forbid>,
}

impl<'a> Search<'a> {
    pub fn new(net: &'a AzNet, enc: &'a Encoder, cfg: AzConfig, seed: u64) -> Self {
        Self::with_net(PilotNet::Az(net), enc, cfg, seed)
    }

    /// A search over either network; `enc` is the AzNet's encoder, or the CardNet's observer's (`CardNetPilot::encoder`).
    pub fn with_net(net: PilotNet<'a>, enc: &'a Encoder, cfg: AzConfig, seed: u64) -> Self {
        Search { net, enc, cfg, nodes: Vec::new(), x: vec![0.0; enc.dim()], logits: Vec::new(), codes: Vec::new(),
                 scratch: Scratch::default(), cache: EvalCache::default(), order: Rng::new(seed), evals: 0, card: CardWork::new(),
                 value_card_net: None, value_card: CardWork::new(), value_logits: Vec::new(),
                 timing: EvalTiming::default(), forbid: None }
    }

    /// Keep the main policy while using a separate compatible CardNet's value
    /// at every nonterminal evaluation. None is the unchanged historical path.
    pub fn set_value_card_net(&mut self, delegate: Option<&'a CardNetPilot<'a>>) -> Result<(), String> {
        if let Some(delegate) = delegate {
            let PilotNet::Card(actor) = self.net else {
                return Err("a separate value network requires a CardNet actor".into());
            };
            // V6 changes only the actor's move contract. Its observation is
            // deliberately unchanged, so the accepted V4 G8 value model can
            // remain frozen while the new policy learns the richer actions.
            let compatible_moves = delegate.moves_version() == actor.moves_version()
                || (actor.moves_version() == crate::cardnet::MOVES_V6 && delegate.moves_version() == MOVES_V4);
            if !compatible_moves
                || delegate.graph_sha256 != actor.graph_sha256
                || delegate.encoder().schema_id() != actor.encoder().schema_id()
                || delegate.cfg.n_scalars != actor.cfg.n_scalars
                || delegate.cfg.n_kinds != actor.cfg.n_kinds {
                return Err("value CardNet must share the actor's observation, graph and encoder schema; moves must match or be a V6 actor with a frozen V4 delegate".into());
            }
        }
        self.value_card_net = delegate;
        Ok(())
    }

    /// The network's value of `st` from `me`'s side (`me` = the mover), and its logits for the moves `legal` into
    /// `self.logits` (None: no moves, the value alone). An AzNet reads the encoder's position and the move codes of its
    /// version and is called through the evaluation cache, exactly as every search did before CardNet; a CardNet
    /// observes `st` and codes its moves (crate::cardnet_pilot).
    fn evaluate(&mut self, st: &Game, me: u8, legal: Option<&[Move]>) -> f32 {
        let mut lap = Lap::start(self.timing.on);
        let v = match self.net {
            PilotNet::Az(net) => {
                self.enc.position(st, me, &mut self.x);
                self.timing.observe_ns += lap.next();
                match legal {
                    Some(l) => move_codes(st, me, self.enc, l, net.moves(), &mut self.codes),
                    None => self.codes.clear(),
                }
                self.timing.moves_ns += lap.next();
                let v = net.eval_cached(&self.x, &self.codes, &mut self.scratch, &mut self.cache, &mut self.logits);
                self.timing.eval_ns += lap.next();
                v
            }
            PilotNet::Card(cp) => {
                cp.observer.observe_into(st, me, &mut self.card.obs);
                self.timing.observe_ns += lap.next();
                match legal {
                    Some(l) => cp.moves_into(st, me, l, &mut self.card),
                    None => self.card.n_moves = 0,
                }
                self.timing.moves_ns += lap.next();
                let v = cp.eval_work(&mut self.card, &mut self.logits);
                self.timing.eval_ns += lap.next();
                v
            }
        };
        let distinct_critic = self.value_card_net.is_some_and(|critic|
            !matches!(self.net, PilotNet::Card(actor) if std::ptr::eq(actor, critic)));
        let v = if let Some(critic) = self.value_card_net {
            if matches!(self.net, PilotNet::Card(actor) if std::ptr::eq(actor, critic)) {
                // Collection often explicitly delegates G8's value to the same
                // immutable G8 instance. Its value was just computed above;
                // avoid a second observation and full network evaluation.
                v
            } else {
            // Do not change actor logits, its workspace/cache, the search's
            // state, or any RNG. The critic gets no extra referee information.
            critic.observer.observe_into(st, me, &mut self.value_card.obs);
            self.timing.observe_ns += lap.next();
            // The critic's value depends only on the observation. Encoding its
            // legal moves and computing policy logits would be discarded work.
            self.value_card.n_moves = 0;
            self.timing.moves_ns += lap.next();
            let value = critic.eval_work(&mut self.value_card, &mut self.value_logits);
            self.timing.eval_ns += lap.next();
            value
            }
        } else { v };
        if self.timing.on {
            self.timing.calls += 1;
            self.timing.calls += u64::from(distinct_critic);
        }
        v
    }

    fn new_node(&mut self, st: &Game) -> u32 {
        let terminal = match st.outcome() {
            Outcome::Ongoing => None,
            Outcome::Win(w) => Some(if w == 0 { 1.0 } else { -1.0 }),
            Outcome::Draw => Some(0.0),
        };
        self.nodes.push(Node { to_move: st.to_move(), terminal, v: 0.0, n: 0, visited_prior: 0.0, expanded: false, edges: Vec::new() });
        (self.nodes.len() - 1) as u32
    }

    /// Expands `node` at position `st`: priors from the network, the value returned from seat 0's side.
    fn expand(&mut self, node: usize, st: &Game, noise: Option<&mut Rng>) -> f32 {
        let full = st.legal();
        let kept = self.forbid.as_ref().and_then(|f| f.filter(st, full.as_slice()));
        let legal = kept.as_deref().unwrap_or(full.as_slice());
        let me = st.to_move();
        if legal.is_empty() {
            self.nodes[node].terminal = Some(0.0);
            return 0.0;
        }
        let v = self.evaluate(st, me, Some(legal));
        self.evals += 1;
        let top = self.logits.iter().cloned().fold(f32::NEG_INFINITY, f32::max);
        let mut sum = 0f32;
        let mut pri: Vec<f32> = self.logits.iter().map(|l| {
            let e = (l - top).exp();
            sum += e;
            e
        }).collect();
        for p in pri.iter_mut() {
            *p /= sum;
        }
        if let Some(r) = noise {
            if legal.len() > 1 && self.cfg.dirichlet_eps > 0.0 {
                let g: Vec<f64> = (0..legal.len()).map(|_| gamma(f64::from(self.cfg.dirichlet_alpha), r)).collect();
                let gs: f64 = g.iter().sum::<f64>().max(1e-12);
                let eps = self.cfg.dirichlet_eps;
                for (p, gi) in pri.iter_mut().zip(&g) {
                    *p = (1.0 - eps) * *p + eps * (*gi / gs) as f32;
                }
            }
        }
        let mut edges: Vec<Edge> = legal.iter().zip(pri).map(|(&mv, prior)| Edge { mv, prior, n: 0, w: 0.0, child: NONE }).collect();
        for i in (1..edges.len()).rev() {
            let j = self.order.gen_index(i + 1);
            edges.swap(i, j);
        }
        let n = &mut self.nodes[node];
        n.edges = edges;
        n.expanded = true;
        n.v = v;
        if me == 0 { v } else { -v }
    }

    /// The network's value of position `st` from `me`'s side; a finished game's result (+1 win, -1 loss, 0 draw).
    pub fn value_of(&mut self, st: &Game, me: u8) -> f32 {
        match st.outcome() {
            Outcome::Win(w) => return if w == me { 1.0 } else { -1.0 },
            Outcome::Draw => return 0.0,
            Outcome::Ongoing => {}
        }
        let mover = st.to_move();
        let v = self.evaluate(st, mover, None);
        self.evals += 1;
        if mover == me { v } else { -v }
    }

    /// The mover's move with the highest policy logit at `st` (the first of equal ones), without a search; a
    /// mulligan decision keeps. None when nothing is legal.
    pub fn greedy(&mut self, st: &Game) -> Option<Move> {
        let full = st.legal();
        let kept = self.forbid.as_ref().and_then(|f| f.filter(st, full.as_slice()));
        let legal = kept.as_deref().unwrap_or(full.as_slice());
        if legal.len() <= 1 {
            return legal.first().copied();
        }
        if legal.iter().all(|m| matches!(m, Move::Mulligan(_))) {
            return Some(Move::Mulligan(0));
        }
        let me = st.to_move();
        self.evaluate(st, me, Some(legal));
        self.evals += 1;
        let mut best = 0usize;
        for (i, l) in self.logits.iter().enumerate() {
            if *l > self.logits[best] {
                best = i;
            }
        }
        Some(legal[best])
    }

    fn select(&self, node: usize) -> usize {
        let n = &self.nodes[node];
        let sqrt_n = (n.n.max(1) as f32).sqrt();
        let fpu = n.v - self.cfg.fpu * n.visited_prior.sqrt();
        let mut best = (f32::NEG_INFINITY, 0usize);
        for (i, e) in n.edges.iter().enumerate() {
            let q = if e.n > 0 { e.w / e.n as f32 } else { fpu };
            let u = self.cfg.cpuct * e.prior * sqrt_n / (1.0 + e.n as f32);
            if q + u > best.0 {
                best = (q + u, i);
            }
        }
        best.1
    }

    /// `cfg.sims` simulations from `root` (already re-dealt for the mover). `noise`: Dirichlet noise at the root.
    pub fn run(&mut self, root: &Game, noise: Option<&mut Rng>) -> SearchResult {
        self.run_sims(root, noise, self.cfg.sims)
    }

    /// `sims` simulations from `root`.
    pub fn run_sims(&mut self, root: &Game, mut noise: Option<&mut Rng>, sims: usize) -> SearchResult {
        self.nodes.clear();
        self.cache.clear();
        self.new_node(root);
        let mut path: Vec<(usize, usize)> = Vec::with_capacity(64);
        for _ in 0..sims.max(1) {
            let mut st = root.clone();
            path.clear();
            let mut node = 0usize;
            let v0 = loop {
                if let Some(t) = self.nodes[node].terminal {
                    break t;
                }
                if !self.nodes[node].expanded {
                    let nz = if node == 0 { noise.as_deref_mut() } else { None };
                    break self.expand(node, &st, nz);
                }
                let e = self.select(node);
                path.push((node, e));
                let mv = self.nodes[node].edges[e].mv;
                st.apply(mv);
                let child = self.nodes[node].edges[e].child;
                node = if child == NONE {
                    let c = self.new_node(&st);
                    self.nodes[node].edges[e].child = c;
                    c as usize
                } else {
                    child as usize
                };
            };
            for &(nd, e) in &path {
                let p = self.nodes[nd].to_move;
                let val = if p == 0 { v0 } else { -v0 };
                let n = &mut self.nodes[nd];
                n.n += 1;
                if n.edges[e].n == 0 {
                    n.visited_prior += n.edges[e].prior;
                }
                n.edges[e].n += 1;
                n.edges[e].w += val;
            }
            if path.is_empty() {
                self.nodes[0].n += 1;
            }
        }
        let root_n = &self.nodes[0];
        let total: u32 = root_n.edges.iter().map(|e| e.n).sum();
        let wsum: f32 = root_n.edges.iter().map(|e| e.w).sum();
        SearchResult {
            visits: root_n.edges.iter().map(|e| (e.mv, e.n)).collect(),
            value: if total > 0 { wsum / total as f32 } else { root_n.v },
            pick: None,
            improved: Vec::new(),
        }
    }

    /// One simulation from `root` (as `run_sims`'s loop, without root noise), going down root edge `forced` when given.
    fn simulate_forced(&mut self, root: &Game, forced: Option<usize>, path: &mut Vec<(usize, usize)>) {
        let mut st = root.clone();
        path.clear();
        let mut node = 0usize;
        let v0 = loop {
            if let Some(t) = self.nodes[node].terminal {
                break t;
            }
            if !self.nodes[node].expanded {
                break self.expand(node, &st, None);
            }
            let e = match forced {
                Some(f) if node == 0 => f,
                _ => self.select(node),
            };
            path.push((node, e));
            let mv = self.nodes[node].edges[e].mv;
            st.apply(mv);
            let child = self.nodes[node].edges[e].child;
            node = if child == NONE {
                let c = self.new_node(&st);
                self.nodes[node].edges[e].child = c;
                c as usize
            } else {
                child as usize
            };
        };
        for &(nd, e) in path.iter() {
            let p = self.nodes[nd].to_move;
            let val = if p == 0 { v0 } else { -v0 };
            let n = &mut self.nodes[nd];
            n.n += 1;
            if n.edges[e].n == 0 {
                n.visited_prior += n.edges[e].prior;
            }
            n.edges[e].n += 1;
            n.edges[e].w += val;
        }
        if path.is_empty() {
            self.nodes[0].n += 1;
        }
    }

    /// sigma(completed Q) for each move of `node` (mctx `qtransform_completed_by_mix_value`): a visited move's Q, an
    /// unvisited move the mixed value (the network's value and the visited moves' prior-weighted Q, by visit count),
    /// min-max scaled to [0, 1], times (gumbel_visit_init + the most visits) * gumbel_scale.
    fn sigma_completed(&self, node: usize) -> Vec<f32> {
        let nd = &self.nodes[node];
        let sumn: u32 = nd.edges.iter().map(|e| e.n).sum();
        let maxn = nd.edges.iter().map(|e| e.n).max().unwrap_or(0);
        let sum_p: f64 = nd.edges.iter().filter(|e| e.n > 0).map(|e| f64::from(e.prior.max(1e-30))).sum();
        let mut wq = 0f64;
        if sum_p > 0.0 {
            for e in nd.edges.iter().filter(|e| e.n > 0) {
                wq += f64::from(e.prior.max(1e-30)) * f64::from(e.w / e.n as f32) / sum_p;
            }
        }
        let vmix = (f64::from(nd.v) + f64::from(sumn) * wq) / (f64::from(sumn) + 1.0);
        let q: Vec<f64> = nd.edges.iter().map(|e| if e.n > 0 { f64::from(e.w / e.n as f32) } else { vmix }).collect();
        let lo = q.iter().cloned().fold(f64::INFINITY, f64::min);
        let hi = q.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
        let span = (hi - lo).max(1e-8);
        let scale = (f64::from(self.cfg.gumbel_visit_init) + f64::from(maxn)) * f64::from(self.cfg.gumbel_scale);
        q.iter().map(|x| (scale * (x - lo) / span) as f32).collect()
    }

    /// `sims` simulations from `root` with Gumbel AlphaZero's root (module notes): the first expands the root; the rest
    /// follow `considered_visits(m, sims - 1)`, each forced down the considered move whose visits equal the scheduled
    /// count and whose g + logit + sigma(completed Q) is largest. `gumbel`: the noise source (None: g = 0). The pick is
    /// the move with the largest g + logit + sigma among the most visited; `improved` is softmax(logit + sigma).
    pub fn run_gumbel(&mut self, root: &Game, sims: usize, mut gumbel: Option<&mut Rng>) -> SearchResult {
        self.nodes.clear();
        self.cache.clear();
        self.new_node(root);
        let mut path: Vec<(usize, usize)> = Vec::with_capacity(64);
        self.simulate_forced(root, None, &mut path);
        let k = self.nodes[0].edges.len();
        if k > 0 && self.nodes[0].terminal.is_none() {
            let logits: Vec<f32> = self.nodes[0].edges.iter().map(|e| e.prior.max(1e-30).ln()).collect();
            let g: Vec<f32> = (0..k)
                .map(|_| match gumbel.as_deref_mut() {
                    Some(r) => (-(-uniform(r).ln()).ln()) as f32,
                    None => 0.0,
                })
                .collect();
            let m = self.cfg.gumbel_m.clamp(1, k);
            for want in considered_visits(m, sims.saturating_sub(1)) {
                let sigma = self.sigma_completed(0);
                let mut best = (f32::NEG_INFINITY, usize::MAX);
                for (i, e) in self.nodes[0].edges.iter().enumerate() {
                    if e.n == want && g[i] + logits[i] + sigma[i] > best.0 {
                        best = (g[i] + logits[i] + sigma[i], i);
                    }
                }
                if best.1 == usize::MAX {
                    break;
                }
                self.simulate_forced(root, Some(best.1), &mut path);
            }
            let sigma = self.sigma_completed(0);
            let root_n = &self.nodes[0];
            let maxn = root_n.edges.iter().map(|e| e.n).max().unwrap_or(0);
            let mut best = (f32::NEG_INFINITY, 0usize);
            for (i, e) in root_n.edges.iter().enumerate() {
                if e.n == maxn && g[i] + logits[i] + sigma[i] > best.0 {
                    best = (g[i] + logits[i] + sigma[i], i);
                }
            }
            let z: Vec<f32> = logits.iter().zip(&sigma).map(|(l, s)| l + s).collect();
            let top = z.iter().cloned().fold(f32::NEG_INFINITY, f32::max);
            let ex: Vec<f32> = z.iter().map(|x| (x - top).exp()).collect();
            let sum: f32 = ex.iter().sum();
            let total: u32 = root_n.edges.iter().map(|e| e.n).sum();
            let wsum: f32 = root_n.edges.iter().map(|e| e.w).sum();
            return SearchResult {
                visits: root_n.edges.iter().map(|e| (e.mv, e.n)).collect(),
                value: if total > 0 { wsum / total as f32 } else { root_n.v },
                pick: Some(root_n.edges[best.1].mv),
                improved: root_n.edges.iter().zip(&ex).map(|(e, x)| (e.mv, x / sum)).collect(),
            };
        }
        let root_n = &self.nodes[0];
        SearchResult { visits: root_n.edges.iter().map(|e| (e.mv, e.n)).collect(), value: root_n.v, pick: None,
                       improved: Vec::new() }
    }

    /// `sims` simulations from `root` (already re-dealt for the mover) with a guaranteed minimum of root visits for the
    /// moves of `force` (`RootForce`; the teacher, crate::teacher). The first simulation expands the root; at every later
    /// one, a forced move below `force.min_visits` visits is searched (the one with the fewest visits, the first in the
    /// root's order on a tie), and otherwise PUCT selects as `run_sims` does. A visit the minimum gives a move while PUCT
    /// would have chosen another root move is counted in its `RootStat::forced`. No root noise. Below the root nothing
    /// changes. With no forced move (or `min_visits` 0) the result is exactly `run_sims(root, None, sims)`'s
    /// (tests/teacher.rs). `run`, `run_sims` and `run_gumbel` are not touched by this option.
    pub fn run_forced(&mut self, root: &Game, sims: usize, force: &RootForce) -> ForcedResult {
        self.nodes.clear();
        self.cache.clear();
        self.new_node(root);
        let mut path: Vec<(usize, usize)> = Vec::with_capacity(64);
        // per root move, once the root is expanded: whether it is forced, and its forced visits
        let mut want: Vec<bool> = Vec::new();
        let mut forced: Vec<u32> = Vec::new();
        for _ in 0..sims.max(1) {
            let mut pick = None;
            if force.min_visits > 0 && self.nodes[0].expanded && self.nodes[0].terminal.is_none() {
                if want.is_empty() {
                    want = self.nodes[0].edges.iter().map(|e| force.moves.contains(&e.mv)).collect();
                    forced = vec![0; want.len()];
                }
                let mut low: Option<(u32, usize)> = None;
                for (i, e) in self.nodes[0].edges.iter().enumerate() {
                    if want[i] && e.n < force.min_visits && low.is_none_or(|(n, _)| e.n < n) {
                        low = Some((e.n, i));
                    }
                }
                if let Some((_, i)) = low {
                    if self.select(0) != i {
                        forced[i] += 1;
                    }
                    pick = Some(i);
                }
            }
            self.simulate_forced(root, pick, &mut path);
        }
        let root_n = &self.nodes[0];
        let total: u32 = root_n.edges.iter().map(|e| e.n).sum();
        let wsum: f32 = root_n.edges.iter().map(|e| e.w).sum();
        ForcedResult {
            moves: root_n
                .edges
                .iter()
                .enumerate()
                .map(|(i, e)| RootStat { mv: e.mv, prior: e.prior, n: e.n, w: e.w, forced: forced.get(i).copied().unwrap_or(0) })
                .collect(),
            root_n: root_n.n,
            value: if total > 0 { wsum / total as f32 } else { root_n.v },
            net_value: root_n.v,
        }
    }
}

/// An opt-in root option of the search (Nov 24, 2026; docs/CARDNET.md 9.2 and 9.7, crate::teacher): every root move in
/// `moves` gets at least `min_visits` visits, so a low prior can't hide it (`Search::run_forced`).
#[derive(Clone, Debug, Default, PartialEq)]
pub struct RootForce {
    pub moves: Vec<Move>,
    pub min_visits: u32,
}

/// A root move after `Search::run_forced`.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct RootStat {
    pub mv: Move,
    /// The network's prior (a forced search adds no root noise).
    pub prior: f32,
    pub n: u32,
    /// The sum of the values backed up through the move, from the root mover's side (its Q is w / n).
    pub w: f32,
    /// Visits the minimum gave the move at simulations where PUCT would have chosen another root move.
    pub forced: u32,
}

impl RootStat {
    /// The move's mean value from the root mover's side (None before its first visit).
    pub fn q(&self) -> Option<f32> {
        (self.n > 0).then(|| self.w / self.n as f32)
    }
}

/// `Search::run_forced`'s outcome.
#[derive(Clone, Debug)]
pub struct ForcedResult {
    /// Every root move, in the search's (random) root order.
    pub moves: Vec<RootStat>,
    /// The root node's visits (one per simulation).
    pub root_n: u32,
    /// The root's mean value from the mover's side, as `run_sims` gives it: the visit-weighted mean of every root move's Q.
    pub value: f32,
    /// The network's value of the root, mover's side.
    pub net_value: f32,
}

/// The considered-visit schedule of sequential halving (mctx `get_sequence_of_considered_visits`): entry j is the
/// visit count the move searched at simulation j must have. `m` moves start, each round gives every considered move
/// max(1, n / (ceil(log2 m) * considered)) more visits, then halves the considered moves (to at least 2).
pub fn considered_visits(m: usize, n: usize) -> Vec<u32> {
    if m <= 1 {
        return (0..n as u32).collect();
    }
    let log2m = (m as f64).log2().ceil() as usize;
    let mut seq: Vec<u32> = Vec::with_capacity(n + m);
    let mut visits = vec![0u32; m];
    let mut considered = m;
    while seq.len() < n {
        let extra = (n / (log2m * considered)).max(1);
        for _ in 0..extra {
            seq.extend_from_slice(&visits[..considered]);
            for v in visits[..considered].iter_mut() {
                *v += 1;
            }
        }
        considered = (considered / 2).max(2);
    }
    seq.truncate(n);
    seq
}

/// A CardNet search's recorded decision at `seen` (the searched copy): the observation, and the moves in the order an
/// AzNet's decision keeps them (the most visited first, ties in legal order, at most MAX_RECORDED_MOVES) with `visits`.
fn record_card(cp: &CardNetPilot, seen: &Game, me: u8, legal: &[Move], visits: &[u32], root_value: f32, all_actions: bool) -> CardDecision {
    let mut order: Vec<usize> = (0..legal.len()).collect();
    order.sort_by_key(|&i| (std::cmp::Reverse(visits[i]), i));
    if !all_actions {order.truncate(MAX_RECORDED_MOVES);}
    assert!(order.len()<=usize::from(u16::MAX),"CardNet record move count exceeds CNR u16 capacity");
    cp.decision(seen, me, legal, &order, visits, root_value)
}

/// One recorded decision: the position from the mover's side, its moves' codes and visit counts (the most visited
/// first, at most MAX_RECORDED_MOVES), the mover, and the search's root value.
pub struct Decision {
    /// Moves played in the game before this decision (set by the driver).
    pub ply: u32,
    /// Legal moves at the decision (`codes` keeps at most MAX_RECORDED_MOVES of them).
    pub legal: u16,
    pub mover: u8,
    pub x: Vec<f32>,
    pub codes: Vec<MoveCode>,
    pub visits: Vec<u16>,
    pub root_value: f32,
}

/// How the pilot answers its opening-hand decision (2.2.2; game tasks with `"opening": "mulligan"`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MulliganMode {
    /// Keep the opening hand (`Move::Mulligan(0)`), as every lab pilot did before November 21, 2026.
    Keep,
    /// Put back the cards whose replacements the network values most. Every legal set is scored by the network's
    /// value at the pilot's own first decision after it, averaged over `screen` re-deals of the cards the pilot can't
    /// see, the same re-deals for every set. Until that decision the opponent keeps their hand and plays their moves
    /// greedily by the network's policy (`Search::greedy`), once per re-deal: they can't see the pilot's hand, so
    /// their moves don't depend on the set put back. The `finalists` best sets, and keeping, are then scored again
    /// on `samples` fresh re-deals, and the best of those is played (ties: fewer cards put back, then the smaller
    /// set). The fresh re-deals keep the screen's lucky draws out of the final comparison.
    Value { screen: usize, finalists: usize, samples: usize },
}

impl MulliganMode {
    /// The settings the November 21, 2026 mulligan test pre-registered.
    pub const VALUE: MulliganMode = MulliganMode::Value { screen: 4, finalists: 4, samples: 32 };

    /// "keep", "value" (`VALUE`) or "value:SCREEN,FINALISTS,SAMPLES".
    pub fn parse(s: &str) -> Result<MulliganMode, String> {
        match s {
            "keep" => Ok(MulliganMode::Keep),
            "value" => Ok(MulliganMode::VALUE),
            _ => {
                let rest = s.strip_prefix("value:").ok_or(format!("mulligan {s:?}: keep, value or value:SCREEN,FINALISTS,SAMPLES"))?;
                let n: Vec<usize> = rest.split(',').map(|x| x.parse::<usize>().map_err(|_| format!("mulligan {s:?}: not a number: {x}"))).collect::<Result<_, _>>()?;
                match n[..] {
                    [screen, finalists, samples] if screen > 0 && finalists > 0 && samples > 0 => {
                        Ok(MulliganMode::Value { screen, finalists, samples })
                    }
                    _ => Err(format!("mulligan {s:?}: three numbers, each at least 1")),
                }
            }
        }
    }

    pub fn name(&self) -> String {
        match self {
            MulliganMode::Keep => "keep".into(),
            MulliganMode::Value { screen, finalists, samples } => format!("value:{screen},{finalists},{samples}"),
        }
    }
}

/// How the pilot re-deals the cards its player can't see before each search (and its mulligan's re-deals).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Redeal {
    /// `Game::search_redeal_with(me, rng, keep_looked_at, false)`, as every pilot before November 21, 2026 (with
    /// `keep_looked_at` off). The recorded position and move codes are the real game's, but for version 5's previews,
    /// which are the searched copy's (`previews_from_copy`).
    Legacy { keep_looked_at: bool },
    /// `Game::redeal_known(me, rng)` (engine unit knowledge_v1; AGENTS.md "Perfect memory, approved November 21,
    /// 2026"): every card the player legitimately saw stays where they know it is, and only the rest is re-dealt.
    /// The recorded position and move codes are the re-dealt copy's, the one the search ran on, so training sees what
    /// the search saw: the cards an effect shows the player, and in the deck-aware library block the player's unknown
    /// cards (the deck, plus inkwell and facedown cards they never saw), not the real deck.
    Known,
    /// No re-deal: the search runs on the real game, seeing every card the mover can't (the opponent's hand, both
    /// decks' order, facedown cards). A diagnostic upper bound on what hidden information costs, never a fair player
    /// (Nov 23, 2026).
    Oracle,
}

impl Redeal {
    /// A network's default: move features version 2 describe the cards a choice picks, which the searched copy must
    /// show as the player saw them, so version 2 networks re-deal by knowledge; version 1 networks keep the legacy
    /// re-deal and play exactly as before.
    pub fn for_net(net: &AzNet) -> Redeal {
        if net.moves() >= 2 {
            Redeal::Known
        } else {
            Redeal::Legacy { keep_looked_at: false }
        }
    }

    /// A pilot network's default: an AzNet's (`for_net`); a CardNet always re-deals by knowledge (its observation
    /// reads the knowledge record, which only a `Game::redeal_known_tracked` copy carries).
    pub fn for_pilot(net: &PilotNet) -> Redeal {
        match net {
            PilotNet::Az(n) => Redeal::for_net(n),
            PilotNet::Card(_) => Redeal::Known,
        }
    }

    /// "legacy", "keep" (legacy with `keep_looked_at`), "known" or "oracle" (diagnostic only).
    pub fn parse(s: &str) -> Result<Redeal, String> {
        match s {
            "legacy" => Ok(Redeal::Legacy { keep_looked_at: false }),
            "keep" => Ok(Redeal::Legacy { keep_looked_at: true }),
            "known" => Ok(Redeal::Known),
            "oracle" => Ok(Redeal::Oracle),
            other => Err(format!("redeal {other:?}: legacy, keep, known or oracle")),
        }
    }

    pub fn name(&self) -> &'static str {
        match self {
            Redeal::Legacy { keep_looked_at: false } => "legacy",
            Redeal::Legacy { keep_looked_at: true } => "keep",
            Redeal::Known => "known",
            Redeal::Oracle => "oracle",
        }
    }
}

/// The pilot: a search per decision with two or more moves. `temp_moves`: the first that many searched decisions of a
/// game draw their move in proportion to the visits (with root noise); later ones take the most visited.
///
/// Playout cap randomization (KataGo): with `fast_sims` > 0, each decision is a full search (`cfg.sims`, root noise
/// when `noise`, recorded when `record`) with probability `full_prob`, and otherwise a fast search of `fast_sims`
/// simulations without noise that is never recorded. With `fast_sims` 0 every decision is a full search.
#[derive(Clone, Debug, Default, serde::Serialize)]
pub struct ImmediateWinStats {
    pub checked: u64,
    pub available: u64,
    pub overrides: u64,
    pub already_winning_picks: u64,
    pub turn_searches: u64,
    pub turn_nodes: u64,
    pub turn_proofs: u64,
    pub turn_budget_exhaustions: u64,
    pub turn_unsupported_branches: u64,
}

/// An audit of one certified finishing quest. Indices are private decision data;
/// public human-game responses expose aggregate counters only.
#[derive(Clone, Debug, serde::Serialize)]
pub struct ImmediateWinDecision {
    pub original_pick: usize,
    pub selected_pick: usize,
    pub winning_indices: Vec<usize>,
    pub search_winning_visits: u64,
    pub original_pick_visits: u32,
    pub policy_target: &'static str,
    pub proof_kind: &'static str,
    pub sequence: Vec<String>,
    pub proof_nodes: usize,
}

pub struct AzPilot<'a> {
    search: Search<'a>,
    rng: Rng,
    pub temp_moves: usize,
    pub noise: bool,
    pub record: bool,
    /// Opt-in CardNet recording fidelity. The historical cap and all AzNet
    /// records stay unchanged unless this flag is explicitly enabled.
    pub record_all_card_actions: bool,
    pub fast_sims: usize,
    pub full_prob: f32,
    /// Full and fast searches made.
    pub searches: [u64; 2],
    decided: usize,
    /// The recorded decisions of an AzNet search (empty with a CardNet).
    pub decisions: Vec<Decision>,
    /// The recorded decisions of a CardNet search (empty with an AzNet): the observation and the recorded moves as
    /// CardNet reads them (crate::cardnet_pilot `CardDecision`).
    pub card_decisions: Vec<CardDecision>,
    /// How the opening-hand decision is answered.
    pub mulligan: MulliganMode,
    /// Optional frozen CardNet for value-based opening decisions only. Main-play
    /// search keeps its original network, workspace and caches.
    mulligan_card_net: Option<&'a CardNetPilot<'a>>,
    /// Opening-hand decisions answered, and cards put back in them.
    pub mulligans: [u64; 2],
    /// How the cards the player can't see are re-dealt (`Redeal`; the default is the network's, `Redeal::for_pilot`).
    pub redeal: Redeal,
    /// Re-deals per searched decision (at least 1; 1 = one re-deal and one tree, exactly as before). With K > 1 each
    /// re-deal gets its own tree and `sims` / K simulations (the first `sims` % K one more), and the root visits are
    /// summed over the trees. Mulligans keep their own re-deals (`MulliganMode`).
    pub redeals: usize,
    /// Searched decisions timed and the nanoseconds `choose` spent on them, while the search's timing is on
    /// (`set_timing`): the whole decision, re-deals, the tree, the engine and the network calls together.
    pub timed: [u64; 2],
    /// Take a certified finishing quest or bounded public winning-turn proof.
    /// Disable only for explicitly labelled historical controls/raw-policy probes.
    pub immediate_win_guard: bool,
    pub immediate_wins: ImmediateWinStats,
    pub last_immediate_win: Option<ImmediateWinDecision>,
    pub winning_turn_config: crate::winning_turn::WinningTurnConfig,
    pub last_winning_turn: Option<crate::winning_turn::WinningTurnReport>,
}

impl<'a> AzPilot<'a> {
    pub fn new(net: &'a AzNet, enc: &'a Encoder, cfg: AzConfig, seed: u64) -> Self {
        Self::with_net(PilotNet::Az(net), enc, cfg, seed)
    }

    /// A pilot over either network (`PilotNet`); `enc` is the AzNet's encoder, or the CardNet's observer's.
    pub fn with_net(net: PilotNet<'a>, enc: &'a Encoder, cfg: AzConfig, seed: u64) -> Self {
        AzPilot { search: Search::with_net(net, enc, cfg, seed ^ 0x6a09_e667_f3bc_c909), rng: Rng::new(seed), temp_moves: 0,
                  noise: false, record: false, record_all_card_actions:false, fast_sims: 0, full_prob: 1.0, searches: [0, 0], decided: 0,
                  decisions: Vec::new(), card_decisions: Vec::new(), mulligan: MulliganMode::Keep, mulligan_card_net: None, mulligans: [0, 0],
                  redeal: Redeal::for_pilot(&net), redeals: 1, timed: [0, 0],
                  immediate_win_guard: true, immediate_wins: ImmediateWinStats::default(), last_immediate_win: None,
                  winning_turn_config: crate::winning_turn::WinningTurnConfig::default(), last_winning_turn: None }
    }

    /// A pilot over the CardNet `cp` (crate::cardnet_pilot), which re-deals by knowledge (`Redeal::Known`, its copies
    /// carrying the mover's knowledge).
    pub fn card(cp: &'a CardNetPilot<'a>, cfg: AzConfig, seed: u64) -> Self {
        Self::with_net(PilotNet::Card(cp), cp.encoder(), cfg, seed)
    }

    /// The network the pilot searches with.
    pub fn net(&self) -> PilotNet<'a> {
        self.search.net
    }

    /// Freeze the network choosing value mulligans without changing the main
    /// playing network. Only compatible CardNet pilots are supported. None is
    /// the historical path and consumes exactly the historical random stream.
    pub fn set_mulligan_card_net(&mut self, delegate: Option<&'a CardNetPilot<'a>>) -> Result<(), String> {
        if let Some(delegate) = delegate {
            let PilotNet::Card(main) = self.search.net else {
                return Err("a separate mulligan network currently requires a CardNet main pilot".into());
            };
            let compatible_moves = delegate.moves_version() == main.moves_version()
                || (main.moves_version() == crate::cardnet::MOVES_V6 && delegate.moves_version() == MOVES_V4);
            if !compatible_moves
                || delegate.graph_sha256 != main.graph_sha256
                || delegate.encoder().schema_id() != main.encoder().schema_id()
                || delegate.cfg.n_scalars != main.cfg.n_scalars
                || delegate.cfg.n_kinds != main.cfg.n_kinds {
                return Err("mulligan CardNet must share the main pilot's observation, graph and encoder schema; moves must match or be a V6 actor with a frozen V4 delegate".into());
            }
        }
        self.mulligan_card_net = delegate;
        Ok(())
    }

    /// Freeze the search critic separately from its actor and opening policy.
    pub fn set_value_card_net(&mut self, delegate: Option<&'a CardNetPilot<'a>>) -> Result<(), String> {
        self.search.set_value_card_net(delegate)
    }

    /// Refuses the seat `f.seat` the moves using `f.cards` in every position the search expands for that seat
    /// (crate::lines::Forbid); the caller refuses them at the root (bin eval_games). None: nothing is refused.
    pub fn set_forbid(&mut self, f: Option<Forbid>) {
        self.search.forbid = f;
    }

    /// Times every network call and searched decision from now on (`timing`); off by default. Timing reads the clock
    /// and changes nothing else.
    pub fn set_timing(&mut self, on: bool) {
        self.search.timing.on = on;
    }

    /// Where the network calls spent their time (`EvalTiming`), and `timed`.
    pub fn timing(&self) -> (EvalTiming, [u64; 2]) {
        (self.search.timing, self.timed)
    }

    /// A copy of `g` with every card `me` can't see re-dealt (`Redeal`).
    ///
    /// An encoder with the card evidence block (`Encoder::has_evidence2`) reads the knowledge record of every position
    /// the search encodes, and so does a CardNet's observation (its hidden zones). `Redeal::Known` then makes the copy
    /// with `Game::redeal_known_tracked`: the same deal from the same draws as `redeal_known`, its tracking on and
    /// carrying `me`'s knowledge, so the record follows the search's moves. A legacy copy is a clone of the real game
    /// re-dealt without regard to knowledge, so its record (both players' real knowledge) would no longer match its
    /// cards: its tracking is switched off and the block's known-hand part reads zeros (knowing less; a CardNet's
    /// `known` is empty). The oracle's clone of the real game keeps its record for a CardNet (it matches the cards).
    /// Without the block and with an AzNet, every copy is made exactly as before.
    fn redeal(&mut self, g: &Game, me: u8) -> Game {
        let card = self.search.net.is_card();
        let tracked = card || self.search.enc.has_evidence2();
        match self.redeal {
            Redeal::Legacy { keep_looked_at } => {
                let mut copy = g.search_redeal_with(me, &mut self.rng, keep_looked_at, false);
                if tracked {
                    copy.set_know_tracking(false);
                }
                copy
            }
            Redeal::Known if tracked => g.redeal_known_tracked(me, &mut self.rng),
            Redeal::Known => g.redeal_known(me, &mut self.rng),
            Redeal::Oracle => {
                let mut copy = g.clone();
                if tracked && !card {
                    copy.set_know_tracking(false);
                }
                copy
            }
        }
    }

    /// The opening-hand decision (`MulliganMode`): the index of the chosen `Move::Mulligan` in `legal`.
    fn mulligan(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize {
        if let Some(cp) = self.mulligan_card_net.filter(|_| matches!(self.mulligan, MulliganMode::Value { .. })) {
            // A separate search avoids reusing inference caches with new weights.
            // Carry the exact existing random streams in and out: freezing the
            // opening evaluator must not reseed subsequent main-play searches.
            let mut delegate = AzPilot::card(cp, self.search.cfg, 0);
            delegate.mulligan = self.mulligan;
            delegate.redeal = self.redeal;
            delegate.rng = self.rng;
            delegate.search.order = self.search.order;
            delegate.search.forbid = self.search.forbid.clone();
            delegate.search.timing.on = self.search.timing.on;
            let pick = delegate.mulligan(g, me, legal);
            self.rng = delegate.rng;
            self.search.order = delegate.search.order;
            self.search.evals += delegate.search.evals;
            self.search.timing.add(&delegate.search.timing);
            return pick;
        }
        let keep = legal.iter().position(|m| *m == Move::Mulligan(0)).unwrap_or(0);
        let MulliganMode::Value { screen, finalists, samples } = self.mulligan else {
            return keep;
        };
        let set = |i: usize| match legal[i] {
            Move::Mulligan(s) => s,
            _ => 0,
        };
        // Higher score first; on a tie fewer cards put back, then the smaller set.
        let better = |a: (f64, usize), b: (f64, usize)| -> bool {
            if a.0 != b.0 {
                return a.0 > b.0;
            }
            let (ca, cb) = (set(a.1).count_ones(), set(b.1).count_ones());
            if ca != cb {
                return ca < cb;
            }
            set(a.1) < set(b.1)
        };
        let all: Vec<usize> = (0..legal.len()).collect();
        let first = self.mulligan_scores(g, me, legal, &all, screen);
        let mut order = all.clone();
        order.sort_by(|&a, &b| {
            if better((first[a], a), (first[b], b)) {
                std::cmp::Ordering::Less
            } else if better((first[b], b), (first[a], a)) {
                std::cmp::Ordering::Greater
            } else {
                std::cmp::Ordering::Equal
            }
        });
        let mut fin: Vec<usize> = order.into_iter().take(finalists).collect();
        if !fin.contains(&keep) {
            fin.push(keep);
        }
        fin.sort_unstable();
        let second = self.mulligan_scores(g, me, legal, &fin, samples);
        let mut best = 0usize;
        for k in 1..fin.len() {
            if better((second[k], fin[k]), (second[best], fin[best])) {
                best = k;
            }
        }
        fin[best]
    }

    /// The mean, over `n` re-deals of what `me` can't see (the same re-deals for every set), of the network's value
    /// from `me`'s side at `me`'s first decision after each mulligan in `which` (indexes into `legal`). Until then the
    /// opponent keeps and plays the moves `Search::greedy` picks in the re-deal with `me` keeping; a move that isn't
    /// legal after a set is replaced by the greedy one there.
    fn mulligan_scores(&mut self, g: &Game, me: u8, legal: &[Move], which: &[usize], n: usize) -> Vec<f64> {
        /// Moves played before `me`'s first decision, at most (a turn of the opponent's is far shorter).
        const MAX_SCRIPT: usize = 200;
        let mut sum = vec![0f64; which.len()];
        for _ in 0..n.max(1) {
            let copy = self.redeal(g, me);
            let mut script: Vec<Move> = Vec::new();
            {
                let mut c = copy.clone();
                c.apply(Move::Mulligan(0));
                while c.outcome() == Outcome::Ongoing && c.to_move() != me && script.len() < MAX_SCRIPT {
                    let Some(m) = self.search.greedy(&c) else { break };
                    c.apply(m);
                    script.push(m);
                }
            }
            for (k, &i) in which.iter().enumerate() {
                let mut c = copy.clone();
                c.apply(legal[i]);
                let mut j = 0usize;
                while c.outcome() == Outcome::Ongoing && c.to_move() != me && j < MAX_SCRIPT {
                    let next = c.legal();
                    let m = match script.get(j) {
                        Some(m) if next.as_slice().contains(m) => Some(*m),
                        _ => self.search.greedy(&c),
                    };
                    let Some(m) = m else { break };
                    c.apply(m);
                    j += 1;
                }
                sum[k] += f64::from(self.search.value_of(&c, me));
            }
        }
        sum.iter().map(|s| s / n.max(1) as f64).collect()
    }

    pub fn evals(&self) -> u64 {
        self.search.evals
    }

    /// The index in `legal` of `me`'s move at `g`: a single move is played without a search, an opening-hand decision
    /// by the mulligan mode, any other by a search (PUCT, or the Gumbel root with `AzConfig::gumbel_m` > 0).
    pub fn choose(&mut self, g: &Game, me: u8, legal: &[Move]) -> usize {
        let started = self.search.timing.on.then(std::time::Instant::now);
        self.last_immediate_win = None;
        self.last_winning_turn = None;
        let wins = if self.immediate_win_guard {
            self.immediate_wins.checked += 1;
            let quick = crate::immediate_win::certified_winning_quests(g, me, legal);
            if quick.is_empty() {
                let report = crate::winning_turn::winning_turn(g, me, legal, self.winning_turn_config);
                self.immediate_wins.turn_searches += 1;
                self.immediate_wins.turn_nodes += report.visited_nodes as u64;
                self.immediate_wins.turn_proofs += u64::from(report.proven());
                self.immediate_wins.turn_budget_exhaustions += u64::from(report.node_limited || report.depth_limited);
                self.immediate_wins.turn_unsupported_branches += report.hidden_or_unsupported_branches as u64;
                let wins = report.winning_indices.clone();
                self.last_winning_turn = Some(report);
                wins
            } else { quick }
        } else {
            Vec::new()
        };
        if !self.search.timing.on {
            return self.choose_inner(g, me, legal, &wins);
        }
        let t0 = started.expect("timing enabled");
        let pick = self.choose_inner(g, me, legal, &wins);
        if legal.len() > 1 {
            self.timed[0] += 1;
            self.timed[1] += t0.elapsed().as_nanos() as u64;
        }
        pick
    }

    /// Preserve the unassisted search choice, then make both play and learning
    /// agree with an engine-certified terminal win. These 60,000 target units
    /// are a proof target, not a claim that the search visited that many times.
    fn finish_immediate_win(&mut self, original_pick: usize, wins: &[usize], visits: &mut [u32], root_value: &mut f32, search_winning_visits: u64, original_pick_visits: u32) -> usize {
        if wins.is_empty() {
            return original_pick;
        }
        let selected_pick = if wins.contains(&original_pick) { original_pick } else { wins[0] };
        self.immediate_wins.available += 1;
        if selected_pick != original_pick {
            self.immediate_wins.overrides += 1;
        } else {
            self.immediate_wins.already_winning_picks += 1;
        }
        let turn = self.last_winning_turn.as_ref().filter(|report| report.proven());
        self.last_immediate_win = Some(ImmediateWinDecision {
            original_pick, selected_pick, winning_indices: wins.to_vec(), search_winning_visits, original_pick_visits,
            policy_target: if turn.is_some() { "one_hot_certified_winning_turn_v2" } else { "one_hot_certified_finishing_quest_v1" },
            proof_kind: if turn.is_some() { "winning_turn" } else { "finishing_quest" },
            sequence: turn.map_or_else(Vec::new, |report| report.sequence.clone()),
            proof_nodes: turn.map_or(0, |report| report.visited_nodes),
        });
        visits.fill(0);
        if let Some(v) = visits.get_mut(selected_pick) {
            *v = 60_000;
        }
        *root_value = 1.0;
        selected_pick
    }

    fn choose_inner(&mut self, g: &Game, me: u8, legal: &[Move], wins: &[usize]) -> usize {
        if legal.len() <= 1 {
            return self.finish_immediate_win(0, wins, &mut [], &mut 0.0, 0, 0);
        }
        if legal.iter().all(|m| matches!(m, Move::Mulligan(_))) {
            let pick = self.mulligan(g, me, legal);
            self.mulligans[0] += 1;
            if let Move::Mulligan(set) = legal[pick] {
                self.mulligans[1] += u64::from(set.count_ones());
            }
            return pick;
        }
        if self.search.cfg.gumbel_m > 0 {
            return self.choose_gumbel(g, me, legal, wins);
        }
        // `redeals` copies, drawn first; with one, the draws are exactly as before
        let k = self.redeals.max(1);
        let roots: Vec<Game> = (0..k).map(|_| self.redeal(g, me)).collect();
        let root = &roots[0];
        let nseed = self.rng.next_u64();
        // the draw is made only when the cap is on, so a pilot without it plays exactly as before
        let full = self.fast_sims == 0 || uniform(&mut self.rng) < f64::from(self.full_prob);
        self.searches[usize::from(!full)] += 1;
        let sims = if full { self.search.cfg.sims } else { self.fast_sims };
        // the root's moves are `me`'s moves: the re-deal hides nothing `me` holds
        let mut visits = vec![0u32; legal.len()];
        let (mut wsum, mut nsum, mut first_value) = (0f64, 0u64, None);
        for (j, r) in roots.iter().enumerate() {
            let s = if k == 1 { sims } else { sims / k + usize::from(j < sims % k) };
            if s == 0 {
                continue;
            }
            // every tree gets the same root noise
            let mut nrng = Rng::new(nseed);
            let res = self.search.run_sims(r, if self.noise && full { Some(&mut nrng) } else { None }, s);
            for (i, m) in legal.iter().enumerate() {
                visits[i] += res.visits.iter().find(|(v, _)| v == m).map_or(0, |(_, n)| *n);
            }
            let t: u32 = res.visits.iter().map(|(_, n)| *n).sum();
            wsum += f64::from(res.value) * f64::from(t);
            nsum += u64::from(t);
            first_value.get_or_insert(res.value);
        }
        // one tree: its own value, exactly as before; several: the visit-weighted mean of theirs
        let mut root_value = if k == 1 || nsum == 0 { first_value.unwrap_or(0.0) } else { (wsum / nsum as f64) as f32 };
        let total: u32 = visits.iter().sum();
        let pick = if total == 0 {
            self.rng.gen_index(legal.len())
        } else if self.decided < self.temp_moves {
            let mut t = (uniform(&mut self.rng) * f64::from(total)) as u32;
            let mut pick = 0;
            for (i, &n) in visits.iter().enumerate() {
                if t < n {
                    pick = i;
                    break;
                }
                t -= n;
            }
            pick
        } else {
            // the most visited, ties broken at random
            let top = *visits.iter().max().unwrap_or(&0);
            let tied: Vec<usize> = (0..legal.len()).filter(|&i| visits[i] == top).collect();
            tied[self.rng.gen_index(tied.len())]
        };
        let winning_visits = wins.iter().map(|&i| u64::from(visits[i])).sum();
        let original_visits = visits.get(pick).copied().unwrap_or(0);
        let pick = self.finish_immediate_win(pick, wins, &mut visits, &mut root_value, winning_visits, original_visits);
        // A certified finishing quest supplies an exact target even if search
        // had no visits. Ordinary zero-visit decisions still teach nothing.
        if self.record && full && (total > 0 || !wins.is_empty()) {
            if let PilotNet::Card(cp) = self.search.net {
                // A CardNet records what its search saw: the searched copy (for `Redeal::Known`, whose observation is
                // the real game's; never the real game's hidden cards).
                self.card_decisions.push(record_card(cp, root, me, legal, &visits, root_value,self.record_all_card_actions));
                self.decided += 1;
                return pick;
            }
            let enc = self.search.enc;
            // `Redeal::Known` records the searched copy (what the player knows); the legacy re-deals, the real game.
            let seen = if self.redeal == Redeal::Known { root } else { g };
            let mut x = vec![0f32; enc.dim()];
            enc.position(seen, me, &mut x);
            let mut order: Vec<usize> = (0..legal.len()).collect();
            order.sort_by_key(|&i| (std::cmp::Reverse(visits[i]), i));
            order.truncate(MAX_RECORDED_MOVES);
            // The codes of the recorded position, for the network's version.
            let mut all = Vec::with_capacity(legal.len());
            move_codes(seen, me, enc, legal, self.search.net.moves(), &mut all);
            // Version 5's previews from the searched copy, never from the real game (its hidden cards).
            if self.search.net.moves() >= MOVES_V5 && matches!(self.redeal, Redeal::Legacy { .. }) {
                previews_from_copy(root, me, legal, &mut all);
            }
            self.decisions.push(Decision {
                ply: 0,
                legal: legal.len().min(usize::from(u16::MAX)) as u16,
                mover: me,
                x,
                codes: order.iter().map(|&i| all[i]).collect(),
                visits: order.iter().map(|&i| visits[i].min(u32::from(u16::MAX)) as u16).collect(),
                root_value,
            });
        }
        self.decided += 1;
        pick
    }

    /// `choose` with the Gumbel root (`AzConfig::gumbel_m` > 0): one re-deal, `Search::run_gumbel` with Gumbel noise
    /// on a full search when `noise` is on (the noise is the exploration: no temperature, no Dirichlet noise), the
    /// search's pick played. A recorded decision stores the improved policy as visit counts scaled to 60,000.
    fn choose_gumbel(&mut self, g: &Game, me: u8, legal: &[Move], wins: &[usize]) -> usize {
        let root = self.redeal(g, me);
        let nseed = self.rng.next_u64();
        let full = self.fast_sims == 0 || uniform(&mut self.rng) < f64::from(self.full_prob);
        self.searches[usize::from(!full)] += 1;
        let sims = if full { self.search.cfg.sims } else { self.fast_sims };
        let mut grng = Rng::new(nseed);
        let res = self.search.run_gumbel(&root, sims, if self.noise && full { Some(&mut grng) } else { None });
        let visits: Vec<u32> = legal.iter().map(|m| res.visits.iter().find(|(v, _)| v == m).map_or(0, |(_, n)| *n)).collect();
        let pick = match res.pick.and_then(|p| legal.iter().position(|m| *m == p)) {
            Some(i) => i,
            None => {
                let top = *visits.iter().max().unwrap_or(&0);
                let tied: Vec<usize> = (0..legal.len()).filter(|&i| visits[i] == top).collect();
                tied[self.rng.gen_index(tied.len())]
            }
        };
        let mut target: Vec<u32> = legal
            .iter()
            .map(|m| res.improved.iter().find(|(v, _)| v == m).map_or(0, |(_, p)| (p * 60_000.0).round() as u32))
            .collect();
        let mut root_value = res.value;
        let winning_visits = wins.iter().map(|&i| u64::from(visits[i])).sum();
        let original_visits = visits.get(pick).copied().unwrap_or(0);
        let pick = self.finish_immediate_win(pick, wins, &mut target, &mut root_value, winning_visits, original_visits);
        let total: u32 = target.iter().sum();
        if self.record && full && total > 0 {
            if let PilotNet::Card(cp) = self.search.net {
                self.card_decisions.push(record_card(cp, &root, me, legal, &target, root_value,self.record_all_card_actions));
                self.decided += 1;
                return pick;
            }
            let enc = self.search.enc;
            let seen = if self.redeal == Redeal::Known { &root } else { g };
            let mut x = vec![0f32; enc.dim()];
            enc.position(seen, me, &mut x);
            let mut order: Vec<usize> = (0..legal.len()).collect();
            order.sort_by_key(|&i| (std::cmp::Reverse(target[i]), i));
            order.truncate(MAX_RECORDED_MOVES);
            let mut all = Vec::with_capacity(legal.len());
            move_codes(seen, me, enc, legal, self.search.net.moves(), &mut all);
            if self.search.net.moves() >= MOVES_V5 && matches!(self.redeal, Redeal::Legacy { .. }) {
                previews_from_copy(&root, me, legal, &mut all);
            }
            self.decisions.push(Decision {
                ply: 0,
                legal: legal.len().min(usize::from(u16::MAX)) as u16,
                mover: me,
                x,
                codes: order.iter().map(|&i| all[i]).collect(),
                visits: order.iter().map(|&i| target[i].min(u32::from(u16::MAX)) as u16).collect(),
                root_value,
            });
        }
        self.decided += 1;
        pick
    }
}

/// `n` synthetic version 2 codes for card tables of `rows` rows, for the exact Rust/Python parity tests
/// (tests/az_moves_v2.rs and planner/test_az.py build the same codes and compare digests of their features): with
/// `n` = 1024, every `tflags` value (all 256, so each flag bit alone and in every combination), every bucket and
/// every zone, half of them Choose moves (numbers 0-255, odd and even), non-zero damage, willpower and numbers, and
/// card rows or -1 in every card block. Code i is, with `r(m, k)` = -1 when i % m == k, else i * a % rows:
/// kind 17 when i / 3 % 2 == 0, else i * 5 % 19; flag i / 2 % 2; extra i * 3 % 256; src r(4, 1) with a = 31; dst r(6, 1),
/// 41; ctx i * 7 % 32; pick r(5, 2), 17; about r(7, 3), 19; aux r(3, 1), 23; damage i * 11 % 256; willpower
/// i * 29 % 256; tflags i * 37 % 256; nval i * 13 % 256; zone i * 3 % 8; fight i * 5 % 8; to_def i * 7 % 13; to_atk
/// i * 11 % 9; preview field k (i * (2k + 3) + 5k) % 41 - 20 (every value from -20 to 20 in every field).
pub fn parity_codes(n: usize, rows: usize) -> Vec<MoveCode> {
    let row = |i: usize, m: usize, k: usize, a: usize| -> i16 { if i % m == k { -1 } else { (i * a % rows) as i16 } };
    (0..n)
        .map(|i| MoveCode {
            kind: if i / 3 % 2 == 0 { 17 } else { (i * 5 % 19) as u8 },
            flag: (i / 2 % 2) as u8,
            extra: (i * 3 % 256) as u8,
            src: row(i, 4, 1, 31),
            dst: row(i, 6, 1, 41),
            ctx: (i * 7 % 32) as u8,
            pick: row(i, 5, 2, 17),
            about: row(i, 7, 3, 19),
            aux: row(i, 3, 1, 23),
            damage: (i * 11 % 256) as u8,
            willpower: (i * 29 % 256) as u8,
            tflags: (i * 37 % 256) as u8,
            nval: (i * 13 % 256) as u8,
            zone: (i * 3 % 8) as u8,
            fight: (i * 5 % 8) as u8,
            to_def: (i * 7 % 13) as u8,
            to_atk: (i * 11 % 9) as u8,
            actor: PermCode {
                flags: (i % 16) as u8,
                strength: (i * 3 % 15) as i8 - 2,
                willpower: (i * 5 % 13) as i8 - 1,
                damage: (i * 7 % 9) as u8,
                lore: (i % 5) as i8,
                under: (i % 4) as u8,
                kw: (i * 11 % 128) as u8,
                challenger: (i % 4) as i8,
                resist: (i % 3) as i8,
                singer: (i % 7) as i8,
                status: (i * 37 % 8192) as u16,
            },
            target: PermCode {
                flags: (i * 3 % 16) as u8,
                strength: (i * 7 % 11) as i8,
                willpower: (i * 3 % 17) as i8 - 3,
                damage: (i * 5 % 7) as u8,
                lore: (i * 3 % 4) as i8,
                under: (i * 5 % 3) as u8,
                kw: (i * 13 % 128) as u8,
                challenger: (i * 3 % 5) as i8,
                resist: (i * 5 % 4) as i8,
                singer: (i * 3 % 6) as i8,
                status: (i * 53 % 8192) as u16,
            },
            exposed: (i % 5) as u8,
            exposed_free: (i % 3) as u8,
            preview: std::array::from_fn(|k| ((i * (2 * k + 3) + 5 * k) % 41) as i8 - 20),
        })
        .collect()
}

/// One recorded move as bin az_selfplay writes it to `mov-NN.bin` (planner/az_train.py `MOV`, `MOV2`), little-endian:
/// - move features version 1, 10 bytes: kind u8, flag u8, extra u8, 0 u8, src i16, dst i16, visits u16;
/// - version 2, 24 bytes: kind u8, flag u8, extra u8, ctx u8, src i16, dst i16, pick i16, about i16, aux i16,
///   damage u8, willpower u8, tflags u8, nval u8, zone u8, 0 u8, visits u16, 0 u16 (every version 2 field);
/// - version 3, the same 24 bytes with version 2's padding used: fight u8 in place of the first 0 u8, and to_def u8,
///   to_atk u8 in place of the last 0 u16 (planner/az_train.py `MOV3`). A version 2 record reads as version 3 with
///   no preview;
/// - version 4, 56 bytes: version 3's 24, the actor's `PermCode` (12, `put_perm`), the target's (12), exposed u8,
///   exposed_free u8, 6 zero bytes (planner/az_train.py `MOV4`);
/// - version 5, 80 bytes: version 4's 56, the `EXTRAS5` preview fields as i8 (bytes 56-77, `lorcana_engine::PREVIEW_NAMES`
///   order), 2 zero bytes (planner/az_train.py `MOV5`).
pub fn move_record(c: &MoveCode, visits: u16, version: u8) -> Vec<u8> {
    if version < MOVES_V2 {
        let mut m = vec![0u8; 10];
        m[0] = c.kind;
        m[1] = c.flag;
        m[2] = c.extra;
        m[4..6].copy_from_slice(&c.src.to_le_bytes());
        m[6..8].copy_from_slice(&c.dst.to_le_bytes());
        m[8..10].copy_from_slice(&visits.to_le_bytes());
        return m;
    }
    let mut m = vec![0u8; 24];
    m[0] = c.kind;
    m[1] = c.flag;
    m[2] = c.extra;
    m[3] = c.ctx;
    m[4..6].copy_from_slice(&c.src.to_le_bytes());
    m[6..8].copy_from_slice(&c.dst.to_le_bytes());
    m[8..10].copy_from_slice(&c.pick.to_le_bytes());
    m[10..12].copy_from_slice(&c.about.to_le_bytes());
    m[12..14].copy_from_slice(&c.aux.to_le_bytes());
    m[14] = c.damage;
    m[15] = c.willpower;
    m[16] = c.tflags;
    m[17] = c.nval;
    m[18] = c.zone;
    m[20..22].copy_from_slice(&visits.to_le_bytes());
    if version >= MOVES_V3 {
        m[19] = c.fight;
        m[22] = c.to_def;
        m[23] = c.to_atk;
    }
    if version >= MOVES_V4 {
        m.resize(56, 0);
        put_perm(&mut m[24..36], &c.actor);
        put_perm(&mut m[36..48], &c.target);
        m[48] = c.exposed;
        m[49] = c.exposed_free;
    }
    if version >= MOVES_V5 {
        m.resize(80, 0);
        for (b, &v) in m[56..56 + EXTRAS5].iter_mut().zip(&c.preview) {
            *b = v as u8;
        }
    }
    m
}

/// The bytes of one record of move features `version` (`move_record`): 10, 24, 56 or 80.
pub fn move_record_len(version: u8) -> usize {
    if version >= MOVES_V5 {
        80
    } else if version >= MOVES_V4 {
        56
    } else if version >= MOVES_V2 {
        24
    } else {
        10
    }
}

/// `move_record` read back: the code and the visits of one recorded move of move features `version`
/// (`move_record_len(version)` bytes). The fields an older record lacks are `MoveCode::NONE`'s (no card, every number
/// 0), as planner/az_train.py reads older records (`as_mov2`, `as_mov4`, `as_mov5`); version 2's padding reads as
/// version 3's preview fields (0 in every version 2 record), as Python's `MOV3` view of it does.
pub fn read_move_record(b: &[u8], version: u8) -> (MoveCode, u16) {
    let i16_at = |k: usize| i16::from_le_bytes([b[k], b[k + 1]]);
    let u16_at = |k: usize| u16::from_le_bytes([b[k], b[k + 1]]);
    let mut c = MoveCode::NONE;
    c.kind = b[0];
    c.flag = b[1];
    c.extra = b[2];
    c.src = i16_at(4);
    c.dst = i16_at(6);
    if version < MOVES_V2 {
        return (c, u16_at(8));
    }
    c.ctx = b[3];
    c.pick = i16_at(8);
    c.about = i16_at(10);
    c.aux = i16_at(12);
    c.damage = b[14];
    c.willpower = b[15];
    c.tflags = b[16];
    c.nval = b[17];
    c.zone = b[18];
    c.fight = b[19];
    c.to_def = b[22];
    c.to_atk = b[23];
    if version >= MOVES_V4 {
        c.actor = get_perm(&b[24..36]);
        c.target = get_perm(&b[36..48]);
        c.exposed = b[48];
        c.exposed_free = b[49];
    }
    if version >= MOVES_V5 {
        for (v, &x) in c.preview.iter_mut().zip(&b[56..56 + EXTRAS5]) {
            *v = x as i8;
        }
    }
    (c, u16_at(20))
}

/// `put_perm` read back.
fn get_perm(b: &[u8]) -> PermCode {
    PermCode {
        flags: b[0],
        strength: b[1] as i8,
        willpower: b[2] as i8,
        damage: b[3],
        lore: b[4] as i8,
        under: b[5],
        kw: b[6],
        challenger: b[7] as i8,
        resist: b[8] as i8,
        singer: b[9] as i8,
        status: u16::from_le_bytes([b[10], b[11]]),
    }
}

/// A `PermCode` as 12 bytes of a version 4 record: flags u8, strength i8, willpower i8, damage u8, lore i8, under u8,
/// kw u8, challenger i8, resist i8, singer i8, status u16.
fn put_perm(b: &mut [u8], p: &PermCode) {
    b[0] = p.flags;
    b[1] = p.strength as u8;
    b[2] = p.willpower as u8;
    b[3] = p.damage;
    b[4] = p.lore as u8;
    b[5] = p.under;
    b[6] = p.kw;
    b[7] = p.challenger as u8;
    b[8] = p.resist as u8;
    b[9] = p.singer as u8;
    b[10..12].copy_from_slice(&p.status.to_le_bytes());
}

/// `v` as IEEE half-precision bits, rounded to nearest even (numpy's float16 conversion).
pub fn f16_bits(v: f32) -> u16 {
    let x = v.to_bits();
    let sign = ((x >> 16) & 0x8000) as u16;
    let exp = ((x >> 23) & 0xff) as i32;
    let man = x & 0x7f_ffff;
    if exp == 0xff {
        return sign | 0x7c00 | if man != 0 { 0x200 } else { 0 };
    }
    let e = exp - 127 + 15;
    if e >= 0x1f {
        return sign | 0x7c00;
    }
    let round = |half: u32, rem: u32, mid: u32| if rem > mid || (rem == mid && half & 1 == 1) { half + 1 } else { half };
    if e <= 0 {
        if e < -10 {
            return sign;
        }
        let m = man | 0x80_0000;
        let shift = (14 - e) as u32;
        return sign | round(m >> shift, m & ((1 << shift) - 1), 1 << (shift - 1)) as u16;
    }
    sign | round(((e as u32) << 10) | (man >> 13), man & 0x1fff, 0x1000) as u16
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mulligan_test_cardnet<'a>(enc: &'a Encoder, tokens: &crate::cardnet::tokens::CardTokens, seed: u64, preview: bool) -> CardNetPilot<'a> {
        use crate::cardnet::model::{CardNet, CardNetConfig};
        let mut net = CardNet::init(CardNetConfig::new(crate::cardnet::obs::N_SCALARS, tokens.vocabulary.len(), preview, seed), tokens).unwrap();
        let mut rng = crate::pycompat::Pcg64::from_seed(seed ^ 0x5eed);
        for (name, scale) in [("wv", 0.3), ("bv", 0.1), ("wp", 0.5), ("bp", 0.2)] {
            for value in net.array_mut(name) { *value = (rng.standard_normal() * scale) as f32; }
        }
        CardNetPilot::new(&net, enc, tokens, serde_json::Value::Null).unwrap()
    }

    fn mulligan_test_game(seed: u64) -> Game {
        let db = lorcana_engine::db();
        let ids: Vec<u16> = db.cards.iter().enumerate()
            .filter(|(_, c)| c.implemented && c.inks != 0 && c.inks & !3 == 0)
            .map(|(i, _)| i as u16).take(15).collect();
        assert_eq!(ids.len(), 15);
        let deck: Vec<u16> = ids.iter().flat_map(|&id| std::iter::repeat(id).take(4)).collect();
        Game::begin(db, &deck, &deck, seed, lorcana_engine::Opening::Mulligan)
    }

    #[test]
    fn frozen_mulligan_same_network_preserves_opening_rng_and_next_play() {
        let enc = Encoder::v4();
        let tokens = crate::cardnet::tokens::CardTokens::builtin();
        let cp = mulligan_test_cardnet(&enc, &tokens, 3, false);
        let mut g = mulligan_test_game(7001);
        let cfg = AzConfig { sims: 8, dirichlet_eps: 0.0, ..AzConfig::default() };
        let mut plain = AzPilot::card(&cp, cfg, 99);
        let mut frozen = AzPilot::card(&cp, cfg, 99);
        for p in [&mut plain, &mut frozen] {
            p.mulligan = MulliganMode::Value { screen: 1, finalists: 2, samples: 2 };
            p.immediate_win_guard = false;
        }
        frozen.set_mulligan_card_net(Some(&cp)).unwrap();
        let legal = g.legal();
        let a = plain.choose(&g, g.to_move(), legal.as_slice());
        let b = frozen.choose(&g, g.to_move(), legal.as_slice());
        assert_eq!(a, b);
        let (mut ar, mut br) = (plain.rng, frozen.rng);
        let (mut ao, mut bo) = (plain.search.order, frozen.search.order);
        for _ in 0..8 {
            assert_eq!(ar.next_u64(), br.next_u64());
            assert_eq!(ao.next_u64(), bo.next_u64());
        }
        g.apply(legal.as_slice()[a]);
        g.apply(Move::Mulligan(0));
        let next = g.legal();
        assert!(!next.as_slice().iter().all(|m| matches!(m, Move::Mulligan(_))));
        assert_eq!(plain.choose(&g, g.to_move(), next.as_slice()), frozen.choose(&g, g.to_move(), next.as_slice()));
    }

    #[test]
    fn frozen_mulligan_uses_delegate_and_keeps_main_network() {
        let enc = Encoder::v4();
        let tokens = crate::cardnet::tokens::CardTokens::builtin();
        let baseline = mulligan_test_cardnet(&enc, &tokens, 3, false);
        let changed = mulligan_test_cardnet(&enc, &tokens, 17, false);
        let cfg = AzConfig { sims: 8, dirichlet_eps: 0.0, ..AzConfig::default() };
        let mut differing_main_choices = 0;
        for seed in 0..4 {
            let g = mulligan_test_game(7100 + seed);
            let legal = g.legal();
            let mut normal = AzPilot::card(&baseline, cfg, 100 + seed);
            let mut frozen = AzPilot::card(&changed, cfg, 100 + seed);
            let mut changed_normal = AzPilot::card(&changed, cfg, 100 + seed);
            for p in [&mut normal, &mut frozen, &mut changed_normal] {
                p.mulligan = MulliganMode::Value { screen: 1, finalists: 2, samples: 2 };
                p.immediate_win_guard = false;
            }
            frozen.set_mulligan_card_net(Some(&baseline)).unwrap();
            let expected = normal.choose(&g, g.to_move(), legal.as_slice());
            let observed = frozen.choose(&g, g.to_move(), legal.as_slice());
            assert_eq!(expected, observed);
            assert!(matches!(frozen.net(), PilotNet::Card(cp) if std::ptr::eq(cp, &changed)));
            let (mut a, mut b) = (normal.rng, frozen.rng);
            for _ in 0..4 { assert_eq!(a.next_u64(), b.next_u64()); }
            differing_main_choices += usize::from(changed_normal.choose(&g, g.to_move(), legal.as_slice()) != expected);
        }
        assert!(differing_main_choices > 0, "fixture must distinguish the main and frozen opening evaluator");
    }

    #[test]
    fn frozen_mulligan_rejects_an_incompatible_cardnet() {
        let enc = Encoder::v4();
        let tokens = crate::cardnet::tokens::CardTokens::builtin();
        let main = mulligan_test_cardnet(&enc, &tokens, 3, false);
        let wrong_moves = mulligan_test_cardnet(&enc, &tokens, 3, true);
        let mut p = AzPilot::card(&main, AzConfig::default(), 1);
        assert!(p.set_mulligan_card_net(Some(&wrong_moves)).is_err());
        p.set_mulligan_card_net(None).unwrap();
    }

    fn frozen_critic_positions() -> Vec<Game> {
        let mut g = mulligan_test_game(7301);
        let mut positions = Vec::new();
        for _ in 0..180 {
            if g.outcome() != Outcome::Ongoing { break; }
            let legal = g.legal();
            if g.is_settled() && legal.as_slice().iter().any(|m| matches!(m, Move::Quest(_) | Move::Challenge { .. } | Move::Activate { .. })) {
                positions.push(g.clone());
                if positions.len() == 6 { break; }
            }
            let chosen = legal.as_slice().iter().position(|m| matches!(m, Move::Ink(_)))
                .or_else(|| legal.as_slice().iter().position(|m| matches!(m, Move::Play { .. })))
                .or_else(|| legal.as_slice().iter().position(|m| matches!(m, Move::Quest(_))))
                .or_else(|| legal.as_slice().iter().position(|m| matches!(m, Move::EndTurn)))
                .unwrap_or(0);
            let mv = if legal.as_slice().iter().all(|m| matches!(m, Move::Mulligan(_))) { Move::Mulligan(0) } else { legal.as_slice()[chosen] };
            g.apply(mv);
        }
        assert_eq!(positions.len(), 6, "fixture needs developed boards and real choices");
        positions
    }

    #[test]
    fn frozen_critic_identical_delegate_preserves_full_search_and_rng() {
        let enc = Encoder::v4(); let tokens = crate::cardnet::tokens::CardTokens::builtin();
        let cp = mulligan_test_cardnet(&enc, &tokens, 3, false);
        let cfg = AzConfig { sims: 16, dirichlet_eps: 0.0, ..AzConfig::default() };
        for (i,g) in frozen_critic_positions().iter().enumerate() {
            let legal = g.legal(); let mut plain = AzPilot::card(&cp,cfg,100+i as u64); let mut frozen = AzPilot::card(&cp,cfg,100+i as u64);
            for p in [&mut plain,&mut frozen] {p.immediate_win_guard=false;p.record=true;}
            frozen.set_value_card_net(Some(&cp)).unwrap();
            assert_eq!(plain.choose(g,g.to_move(),legal.as_slice()),frozen.choose(g,g.to_move(),legal.as_slice()));
            assert_eq!(plain.card_decisions,frozen.card_decisions);
            let (mut a,mut b)=(plain.rng,frozen.rng);let(mut x,mut y)=(plain.search.order,frozen.search.order);
            for _ in 0..8 {assert_eq!(a.next_u64(),b.next_u64());assert_eq!(x.next_u64(),y.next_u64());}
        }
    }

    #[test]
    fn identical_critic_fast_path_preserves_guarded_choices_records_and_rng() {
        let enc = Encoder::v4(); let tokens = crate::cardnet::tokens::CardTokens::builtin();
        let cp = mulligan_test_cardnet(&enc, &tokens, 3, false);
        let cfg = AzConfig { sims: 16, dirichlet_eps: 0.0, ..AzConfig::default() };
        for (i, g) in frozen_critic_positions().iter().enumerate() {
            let legal = g.legal();
            let mut plain = AzPilot::card(&cp, cfg, 400 + i as u64);
            let mut delegated = AzPilot::card(&cp, cfg, 400 + i as u64);
            for p in [&mut plain, &mut delegated] {
                p.immediate_win_guard = true;
                p.record = true;
                p.record_all_card_actions = true;
                p.search.timing.on = true;
            }
            delegated.set_value_card_net(Some(&cp)).unwrap();
            assert_eq!(plain.choose(g, g.to_move(), legal.as_slice()), delegated.choose(g, g.to_move(), legal.as_slice()));
            assert_eq!(plain.card_decisions, delegated.card_decisions);
            assert_eq!(plain.search.timing.calls, delegated.search.timing.calls);
            assert_eq!(serde_json::to_value(&plain.last_immediate_win).unwrap(), serde_json::to_value(&delegated.last_immediate_win).unwrap());
            let (mut a, mut b) = (plain.rng, delegated.rng);
            let (mut x, mut y) = (plain.search.order, delegated.search.order);
            for _ in 0..8 { assert_eq!(a.next_u64(), b.next_u64()); assert_eq!(x.next_u64(), y.next_u64()); }
        }
    }

    #[test]
    fn frozen_critic_keeps_actor_logits_but_always_uses_critic_value() {
        let enc=Encoder::v4();let tokens=crate::cardnet::tokens::CardTokens::builtin();
        let actor=mulligan_test_cardnet(&enc,&tokens,17,false);let critic=mulligan_test_cardnet(&enc,&tokens,3,false);
        let mut actor_search=Search::with_net(PilotNet::Card(&actor),&enc,AzConfig::default(),1);
        let mut critic_search=Search::with_net(PilotNet::Card(&critic),&enc,AzConfig::default(),1);
        let mut combined=Search::with_net(PilotNet::Card(&actor),&enc,AzConfig::default(),1);combined.set_value_card_net(Some(&critic)).unwrap();
        let mut differing_values=0;
        for g in frozen_critic_positions() {let legal=g.legal();for moves in [Some(legal.as_slice()),None] {
            let a=actor_search.evaluate(&g,g.to_move(),moves);let c=critic_search.evaluate(&g,g.to_move(),moves);let observed=combined.evaluate(&g,g.to_move(),moves);
            assert_eq!(c.to_bits(),observed.to_bits());assert_eq!(actor_search.logits,combined.logits);differing_values+=usize::from(a.to_bits()!=c.to_bits());
        }}
        assert!(differing_values>0,"fixture must distinguish actor and critic values");
    }

    #[test]
    fn frozen_critic_does_not_use_real_hidden_card_order() {
        let enc=Encoder::v4();let tokens=crate::cardnet::tokens::CardTokens::builtin();
        let actor=mulligan_test_cardnet(&enc,&tokens,17,false);let critic=mulligan_test_cardnet(&enc,&tokens,3,false);
        let cfg=AzConfig{sims:16,dirichlet_eps:0.0,..AzConfig::default()};
        for g in frozen_critic_positions().into_iter().take(3) {
            let changed=g.redeal_known_tracked(g.to_move(),&mut Rng::new(991));let legal=g.legal();assert_eq!(legal.as_slice(),changed.legal().as_slice());
            let mut a=AzPilot::card(&actor,cfg,91);let mut b=AzPilot::card(&actor,cfg,91);
            for p in [&mut a,&mut b] {p.immediate_win_guard=false;p.record=true;p.set_value_card_net(Some(&critic)).unwrap();}
            assert_eq!(a.choose(&g,g.to_move(),legal.as_slice()),b.choose(&changed,changed.to_move(),legal.as_slice()));
            assert_eq!(a.card_decisions,b.card_decisions);
        }
    }

    #[test]
    fn frozen_critic_none_path_and_incompatible_models_fail_closed() {
        let enc=Encoder::v4();let tokens=crate::cardnet::tokens::CardTokens::builtin();
        let main=mulligan_test_cardnet(&enc,&tokens,3,false);let wrong=mulligan_test_cardnet(&enc,&tokens,3,true);
        let mut p=AzPilot::card(&main,AzConfig::default(),7);assert!(p.set_value_card_net(Some(&wrong)).is_err());p.set_value_card_net(None).unwrap();
        for g in frozen_critic_positions().into_iter().take(2) {let legal=g.legal();let mut a=Search::with_net(PilotNet::Card(&main),&enc,AzConfig::default(),5);let mut b=Search::with_net(PilotNet::Card(&main),&enc,AzConfig::default(),5);b.set_value_card_net(None).unwrap();
            assert_eq!(a.evaluate(&g,g.to_move(),Some(legal.as_slice())).to_bits(),b.evaluate(&g,g.to_move(),Some(legal.as_slice())).to_bits());assert_eq!(a.logits,b.logits);
        }
    }

    #[test]
    fn card_record_all_actions_roundtrips_146_real_actions_with_exact_alignment() {
        use lorcana_engine::{CardDb,CardSpec,Opening};
        // Explicit rules-test cards avoid unrelated printed-card abilities.
        // The engine, not a synthetic MoveObs list, generates all146actions.
        let db=CardDb::from_specs(vec![CardSpec::action("Recorder Filler",1),
            CardSpec::character("Recorder A",1,1,3,1),CardSpec::character("Recorder B",1,1,3,1),CardSpec::character("Recorder C",1,1,3,1)]);
        let chars=[1u16,2,3];let filler=0u16;
        let deck=vec![filler;60];let mut g=Game::begin(db,&deck,&deck,991,Opening::Keep);g.test_main(0);g.test_empty_hand(0);g.test_empty_hand(1);g.test_ink(0,0);g.test_drops(0,0);g.test_hand(0,filler);
        for i in 0..12{g.test_spawn(0,chars[i%3],false,false).unwrap();}for i in 0..11{g.test_spawn(1,chars[i%3],true,false).unwrap();}
        let legal=g.legal();assert_eq!(legal.len,146,"12quests+132challenges+ink+endturn");
        let enc=Encoder::v4();let tokens=crate::cardnet::tokens::CardTokens::builtin();let cp=mulligan_test_cardnet(&enc,&tokens,3,false);
        let visits:Vec<u32>=(0..146).map(|i|if i==145{60000}else{i as u32}).collect();
        let capped=record_card(&cp,&g,0,legal.as_slice(),&visits,0.25,false);
        let mut full=record_card(&cp,&g,0,legal.as_slice(),&visits,0.25,true);
        assert_eq!(capped.moves.len(),64);assert_eq!(full.moves.len(),146);assert_eq!(full.legal_index[0],145);assert_eq!(full.visits[0],60000);
        assert!(full.legal_index.contains(&0)&&!capped.legal_index.contains(&0));
        let natural=cp.decision(&g,0,legal.as_slice(),&(0..146).collect::<Vec<_>>(),&visits,0.25);
        for (j,&i)in full.legal_index.iter().enumerate(){assert_eq!(full.moves[j],natural.moves[usize::from(i)]);assert_eq!(full.visits[j],visits[usize::from(i)]as u16);}
        assert_eq!(&full.moves[..64],capped.moves.as_slice());assert_eq!(&full.visits[..64],capped.visits.as_slice());
        full.set_played(145,false);let record=full.into_record(1234,1.0);let bytes=crate::cardnet::record::encode(&record);let decoded=crate::cardnet::record::decode(&bytes).unwrap();
        assert_eq!(decoded.moves.len(),146);assert_eq!(decoded.visits,record.visits);assert_eq!(decoded.played,0);assert_eq!(crate::cardnet::record::encode(&decoded),bytes);
        crate::cardnet_train::check_record(&decoded,&crate::cardnet_train::Fit{cfg:&cp.cfg,tokens:&tokens}).unwrap();
        let (value,logits)=cp.eval.evaluate(&decoded.obs,&decoded.moves);assert!(value.is_finite());assert_eq!(logits.len(),146);assert!(logits.iter().all(|x|x.is_finite()));
    }

    #[test]
    fn card_record_full_action_flag_is_off_by_default() {
        let enc=Encoder::v4();let tokens=crate::cardnet::tokens::CardTokens::builtin();let cp=mulligan_test_cardnet(&enc,&tokens,3,false);
        let p=AzPilot::card(&cp,AzConfig::default(),2);assert!(!p.record_all_card_actions);assert_eq!(MAX_RECORDED_MOVES,64);
    }

    #[test]
    fn the_eval_cache_compares_whole_inputs_not_only_their_hashes() {
        let mut c = EvalCache::default();
        let x1 = [(3u32, 0.5f32), (7, 1.0)];
        let x2 = [(3u32, 0.5f32), (7, 2.0)];
        let code = MoveCode { kind: 3, ..MoveCode::NONE };
        let code2 = MoveCode { tflags: TF_MINE, ..code };
        c.insert(42, &x1, &[code], 0.25, &[1.5]);
        // the same hash with other inputs is not a hit
        assert!(c.find(42, &x2, &[code]).is_none());
        assert!(c.find(42, &x1[..1], &[code]).is_none());
        assert!(c.find(42, &x1, &[code2]).is_none());
        assert!(c.find(42, &x1, &[]).is_none());
        assert!(c.find(43, &x1, &[code]).is_none());
        let e = c.find(42, &x1, &[code]).expect("the same inputs");
        assert_eq!((e.value, &c.logits[e.c as usize..][..e.nc as usize]), (0.25, &[1.5f32][..]));
        // many entries under one hash, past a resize of the table: each found by its own inputs
        for k in 0..600u32 {
            c.insert(7, &[(k, 1.0)], &[], k as f32, &[]);
        }
        for k in 0..600u32 {
            assert_eq!(c.find(7, &[(k, 1.0)], &[]).map(|e| e.value), Some(k as f32));
        }
        assert!(c.find(42, &x1, &[code]).is_some());
        c.clear();
        assert!(c.find(42, &x1, &[code]).is_none());
        assert!(c.find(7, &[(0, 1.0)], &[]).is_none());
    }

    #[test]
    fn mulligan_modes_parse_and_name() {
        assert_eq!(MulliganMode::parse("keep"), Ok(MulliganMode::Keep));
        assert_eq!(MulliganMode::parse("value"), Ok(MulliganMode::VALUE));
        assert_eq!(MulliganMode::parse("value:2,3,8"), Ok(MulliganMode::Value { screen: 2, finalists: 3, samples: 8 }));
        for bad in ["", "values", "value:", "value:1,2", "value:0,1,1", "value:1,x,1", "value:1,2,3,4"] {
            assert!(MulliganMode::parse(bad).is_err(), "{bad:?}");
        }
        for m in [MulliganMode::Keep, MulliganMode::VALUE, MulliganMode::Value { screen: 1, finalists: 1, samples: 1 }] {
            assert_eq!(MulliganMode::parse(&m.name()), Ok(m));
        }
    }

    #[test]
    fn half_precision_matches_numpy() {
        // numpy: np.array([...], np.float32).astype(np.float16).view(np.uint16)
        let cases: [(f32, u16); 11] = [(1.0, 0x3c00), (0.5, 0x3800), (-2.0, 0xc000), (65504.0, 0x7bff), (1e-8, 0),
            (6e-8, 0x0001), (0.1, 0x2e66), (1.0 / 3.0, 0x3555), (70000.0, 0x7c00), (0.0, 0), (-0.0, 0x8000)];
        for (v, h) in cases {
            assert_eq!(f16_bits(v), h, "{v}");
        }
    }

    #[test]
    fn gamma_has_the_right_mean() {
        let mut r = Rng::new(7);
        for alpha in [0.3f64, 1.0, 2.5] {
            let n = 20000;
            let m: f64 = (0..n).map(|_| gamma(alpha, &mut r)).sum::<f64>() / n as f64;
            assert!((m - alpha).abs() < 0.05 * alpha.max(1.0), "alpha {alpha}: mean {m}");
        }
    }

    #[test]
    fn extras_follow_the_code() {
        let c = MoveCode { kind: 17, flag: 0, extra: 9, ..MoveCode::NONE };
        assert_eq!(extras(&c)[3], 1.0);
        let c = MoveCode { kind: 4, flag: 1, extra: 0, src: 3, ..MoveCode::NONE };
        assert_eq!(extras(&c)[6], 1.0);
    }

    #[test]
    fn extras2_follow_the_code() {
        let c = MoveCode { kind: 17, ctx: 8, pick: 3, damage: 2, willpower: 5, nval: 7, zone: 1,
                           tflags: TF_THEIRS | TF_EXERTED | TF_PICK_BOTTOM, ..MoveCode::NONE };
        let e = extras2(&c);
        assert_eq!(e[0..5], [0.0, 0.0, 1.0, 1.0, 0.0]);
        assert_eq!(e[5], 0.2);
        assert_eq!(e[6], 0.5);
        assert_eq!(e[7], 0.3);
        assert_eq!(e[8..11], [0.0, 1.0, 0.0]);
        assert_eq!(e[11..15], [0.0, 0.0, 0.0, 1.0]);
        assert_eq!(e[15], 0.7);
        assert_eq!(e[16..23], [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]);
        // Decline: no number one-hot; the remaining willpower never goes below 0.
        let c = MoveCode { kind: 18, damage: 6, willpower: 4, tflags: TF_HIDDEN | TF_MINE, zone: 3, ..MoveCode::NONE };
        let e = extras2(&c);
        assert_eq!(e[0..3], [1.0, 1.0, 0.0]);
        assert_eq!(e[7], 0.0);
        assert_eq!(e[11..15], [0.0; 4]);
        assert_eq!(e[18], 1.0);
    }

    #[test]
    fn move_records_have_the_layout_python_reads() {
        // planner/test_az.py decodes these same bytes with az_train.MOV / MOV2.
        let mut preview = [0i8; EXTRAS5];
        // a quest of 2 lore by a character that becomes exerted; a turn that ends; a large negative and the limits
        (preview[0], preview[14], preview[17], preview[1], preview[7], preview[21]) = (2, 1, 1, -3, -128, 127);
        let c = MoveCode { kind: 17, flag: 1, extra: 5, src: -1, dst: 300, ctx: 23, pick: 1200, about: -1, aux: 7, damage: 2,
                           willpower: 9, tflags: 0x46, nval: 5, zone: 3, fight: 5, to_def: 3, to_atk: 4,
                           actor: PermCode { flags: 0x0f, strength: 3, willpower: -2, damage: 1, lore: 2, under: 1, kw: 0x41,
                                             challenger: 2, resist: 1, singer: 5, status: 0x1005 },
                           target: PermCode::NONE, exposed: 2, exposed_free: 1, preview };
        let hex = |b: Vec<u8>| b.iter().map(|x| format!("{x:02x}")).collect::<String>();
        assert_eq!(hex(move_record(&c, 513, MOVES_V1)), "11010500ffff2c010102");
        assert_eq!(hex(move_record(&c, 513, MOVES_V2)), "11010517ffff2c01b004ffff070002094605030001020000");
        // Version 3 uses version 2's padding: fight in byte 19, to_def and to_atk in bytes 22-23.
        assert_eq!(hex(move_record(&c, 513, MOVES_V3)), "11010517ffff2c01b004ffff070002094605030501020304");
        // Version 4: version 3's 24 bytes, the actor (12), the target (12), exposed, exposed_free, 6 zeros.
        let v4 = format!("{}{}{}{}{}", "11010517ffff2c01b004ffff070002094605030501020304", "0f03fe010201410201050510",
                         "000000000000000000000000", "0201", "000000000000");
        assert_eq!(hex(move_record(&c, 513, MOVES_V4)), v4);
        // Version 5: version 4's 56 bytes, the 22 preview bytes (i8), 2 zeros.
        assert_eq!(hex(move_record(&c, 513, MOVES_V5)),
                   format!("{v4}{}{}", "02fd000000000080000000000000010000010000007f", "0000"));
        // Versions 1-4 never write the preview: their records are as they were.
        let plain = MoveCode { preview: [0; EXTRAS5], ..c };
        for version in [MOVES_V1, MOVES_V2, MOVES_V3, MOVES_V4] {
            assert_eq!(move_record(&c, 513, version), move_record(&plain, 513, version), "version {version}");
        }
    }

    #[test]
    fn extras5_follow_the_code() {
        let mut c = MoveCode::NONE;
        (c.preview[0], c.preview[2], c.preview[6], c.preview[10], c.preview[12], c.preview[16], c.preview[17]) =
            (2, -1, 3, 1, -4, -1, 1);
        let e = extras5(&c);
        assert_eq!((e[0], e[2], e[6], e[10], e[12], e[16], e[17]), (0.5, -0.5, 0.6, 1.0 / 3.0, -0.8, -1.0 / 3.0, 1.0));
        assert_eq!(e.iter().filter(|v| **v != 0.0).count(), 7);
        assert_eq!(extras5(&MoveCode::NONE), [0.0; EXTRAS5]);
        assert_eq!(EXTRAS5, 22);
        assert_eq!(lorcana_engine::PREVIEW_NAMES.len(), EXTRAS5);
    }

    #[test]
    fn move_records_read_back() {
        // Every field of every synthetic code, written by `move_record` and read by `read_move_record`: a version keeps
        // the fields it records and reads the rest as MoveCode::NONE's (version 2 also reads 0 for version 3's).
        for c in parity_codes(1024, 1227) {
            for version in [MOVES_V1, MOVES_V2, MOVES_V3, MOVES_V4, MOVES_V5] {
                let visits = (u32::from(c.kind) * 997 % 65536) as u16;
                let rec = move_record(&c, visits, version);
                assert_eq!(rec.len(), move_record_len(version));
                let (back, v) = read_move_record(&rec, version);
                assert_eq!(v, visits);
                let mut want = MoveCode::NONE;
                (want.kind, want.flag, want.extra, want.src, want.dst) = (c.kind, c.flag, c.extra, c.src, c.dst);
                if version >= MOVES_V2 {
                    (want.ctx, want.pick, want.about, want.aux) = (c.ctx, c.pick, c.about, c.aux);
                    (want.damage, want.willpower, want.tflags, want.nval, want.zone) = (c.damage, c.willpower, c.tflags, c.nval, c.zone);
                }
                if version >= MOVES_V3 {
                    (want.fight, want.to_def, want.to_atk) = (c.fight, c.to_def, c.to_atk);
                }
                if version >= MOVES_V4 {
                    (want.actor, want.target, want.exposed, want.exposed_free) = (c.actor, c.target, c.exposed, c.exposed_free);
                }
                if version >= MOVES_V5 {
                    want.preview = c.preview;
                }
                assert_eq!(back, want, "version {version}");
            }
        }
    }

    #[test]
    fn move_dims_by_version() {
        assert_eq!(move_dim(134, MOVES_V1), 295);
        assert_eq!(move_dim(134, MOVES_V2), 295 + CTX + 3 * 134 + EXTRAS2);
        assert_eq!(move_dim(134, MOVES_V3), move_dim(134, MOVES_V2) + EXTRAS3);
        assert_eq!(move_dim(134, MOVES_V4), move_dim(134, MOVES_V3) + EXTRAS4);
        assert_eq!(move_dim(134, MOVES_V5), move_dim(134, MOVES_V4) + EXTRAS5);
        assert_eq!(PERM_FEATS, 33);
        assert_eq!(CTX, 32);
    }
}
