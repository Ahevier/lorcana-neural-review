//! Read-only accessors for crates/planner (planner_choice): what a decision answered with `Move::Choose(k)` or
//! `Move::Decline` is about, for the AlphaZero pilot's move descriptions (crates/planner/src/az.rs, `MoveCode` v2).
//!
//! Nothing here may change a rule or the state: every method takes `&self`.
//!
//! - `choice_context` names the kind of decision waiting: a bucket of the table below (at most `CHOICE_CONTEXTS`).
//! - `choice_target(viewer, m)` says what one answer picks (`ChoiceTarget`): the card it picks (`pick`), the card the
//!   decision is about (`about`: the ability's own card, or the permanent the decision concerns), a second card the
//!   answer involves (`aux`), the permanent whose state describes it (`state`), a player it names, a small number and
//!   the flags packed into `k`. It also describes the non-choice moves' extra cards (a Duo Shift's second base, a play
//!   through a permission's base and card), so one call per decision gives everything `MoveCode` v2 adds.
//! - `choice_targets(viewer, moves)` is the same for every move of a decision, with the work shared (a play
//!   instruction's options are listed once: `pr_options` plays each candidate on a copy).
//!
//! A card the viewer can't see is returned as `ChoiceCard { card: None, .. }`: facedown cards under a permanent, an
//! inkwell its player didn't choose to look at, the cards of a hand the viewer isn't shown, and deck cards the viewer
//! neither looked at nor saw revealed. What the waiting stage shows is `search_shown_to` (planner_search.rs: the top
//! cards of a deck a look or reveal shows, a searched deck, a revealed hand, an inkwell looked at), plus a deck's
//! faceup top card (`public_deck_top`). A stack put on a deck for its player to order (`ZS_ORDER`) is hidden: the
//! engine keeps no record of which of its cards were faceup (planner_search.rs).
//!
//! # Buckets (`choice_context`)
//!
//! | id | name | decision (`Pending` / `Frame::lk_stage`) |
//! |---:|---|---|
//! | 0 | none | not a Choose/Decline decision (main phase, mulligan, game over) |
//! | 1 | may | `YesNo`: an effect's "you may" (`Choose(1)` yes) |
//! | 2 | pay | `YesNo` as a "pay N ⬡" step (`lab_pay`): `Choose(1 + drops)` |
//! | 3 | unless_pay | `UP_PAY`: "… unless their player pays N ⬡": `Choose(drops)` pays |
//! | 4 | choose_one | `Branch`: a "choose one" mode (`Choose(mode)`) |
//! | 5 | or_banish | `Branch` of "[A] or banish this" (gate 2): `Choose(1)` banishes |
//! | 6 | bag | `Bag`: which waiting triggered ability resolves next (`Choose(row)`) |
//! | 7 | move_pay | `Drops` / `MoveDiscount`: how a main-phase move is paid (drops, discount) |
//! | 8 | target_harm | a chosen permanent for a harmful instruction: lab `Slots` for banish, damage, exert, return, bottom, ink …; `CR_TARGET`, `DPAY_TARGET`, `MD_TO`, `DG_CHOICE`, `BB_CHOICE`, `FAM_PICK`, `FAM_DEST` |
//! | 9 | target_help | a chosen permanent for a helpful instruction: lab `Slots` for heal, ready, damage barrier …; `LHS_PICK`; the engine's own `Slots` (Support) |
//! | 10 | target_other | any other chosen permanent: lab `Slots` (stat changes, …), `ZSU_TARGET`, `UD_TARGET`, `PU_ORDER`, `ZCR_CHOICE`, `PC_CHOICE`, `PCH_PICK`, `RV_NP_CHAR` |
//! | 11 | ready_cap | `ReadyCap`: the next character a capped ready step readies |
//! | 12 | singer | `Singers`: the next singer of Sing Together, or finish |
//! | 13 | replacement | `Replacement`: which damage replacement applies |
//! | 14 | shift_cost | `ShiftCost`: the next discard card of an alternate Shift cost (FOOLS!) |
//! | 15 | duo_at | `DuoAt`: where a Duo or Combo Shift enters (a location's slot, or 255 for none) |
//! | 16 | move_char | a character to move: `MV_CHAR`, `MM_CHAR`, `MG_OTHER` |
//! | 17 | move_loc | a location to move to: `MV_LOC`, `MM_LOC`, `MG_LOC` |
//! | 18 | cost_banish | `ACT_BANISH`: the card banished to pay an activated ability's cost |
//! | 19 | hand_discard | the mover's own hand, the card discarded: `Hand` of "choose and discard" (`discard_n`, the lab's discard ops), `ACT_DISCARD`, `DFD_CHOICE`, `DP_CHOICE`, `DOB_CHOICE`, `RF_DISCARD`, `OD_CHOICE` |
//! | 20 | hand_other | the mover's own hand, other: `RV_NP_HAND`, `ZH_BOTTOM`, the engine's own other `Hand` instructions |
//! | 21 | opp_hand | a card of a revealed hand: `RV_HAND_CHOICE` |
//! | 22 | zone_card | a hand or discard (or other zone) card: `ZT_PICK`, `ZC_CARD`, `RC_CHOICE`; the engine's own `Discard`, `Reveal`, `TopCard` |
//! | 23 | deck_take | a card taken from a deck: `LK_TAKE`, `RV_TAKE`, `RV_TOP_CHOICE`, `RV_SEARCH` |
//! | 24 | deck_order | where deck cards go, one at a time: `LK_REST`, `RV_ORDER`, `RV_PART_INK`, `RV_PART_TOP`, `ZS_ORDER` |
//! | 25 | ink_pick | `RV_INK_TAKE`: an inkwell card |
//! | 26 | under_pick | `UI_PICK`: a card under one of the controller's permanents |
//! | 27 | option | a two-way option: `RV_PLACE`, `RV_INK_LOOK`, `CR_BOTTOM`, `CO_CHOICE`, `DROP_REPL`, `PT_REVEAL`, `PR_SINGER_MOVE` (and any stage this table doesn't name) |
//! | 28 | player | a player: `RV_PLAYER`, `RV_HAND_PLAYER`, `ZC_PLAYER`, `ZT_PLAYER`, `PD_CHOICE` |
//! | 29 | amount | a number: `HEAL_AMT`, `MD_AMT` |
//! | 30 | name | a card name: `RV_NAME`, `ACT_REVEAL` |
//! | 31 | play_option | `PR_CHOICE`: one way a play instruction offers to play a card |
//!
//! # What an answer names (`ChoiceTarget`)
//!
//! - `pick`: the card `k` picks: a permanent's card (slot answers), a hand, deck (counted from the top), discard,
//!   inkwell, under or revealed card, the card of the bag row, the play option's card, the Duo position's location;
//!   for a name, one of the player's own cards with that name (the lowest card id among their cards in every zone:
//!   their decklist, which they know). None when `k` picks no card (an option, a number, a player).
//! - `about`: what the decision concerns: the permanent it is about when there is one (the character healed or whose
//!   damage moves, the character moving, the target of a "bottom or draw" choice, the singer of "move them there", the
//!   Duo stack, the card a damage replacement protects, the move a payment pays for, the song of Sing Together, the card
//!   an alternate Shift cost plays, the deck's top card a top/bottom option places); otherwise the resolving ability's
//!   own card (`source_card`, or the action resolving: the first card of the Play zone's `limbo`). None for the bag.
//! - `aux`: a second card the answer involves: the other character a "move him and one of your other characters"
//!   moves with him, the last character a "move any number" moves, the destination of moved damage, the location a
//!   singer may move to, the base of a played option's Shift, the permanent a card under it comes from; otherwise the
//!   ability's own card when `about` holds the permanent the decision concerns.
//!
//! `about` and `aux` are public cards for the player answering (in play, an ability's card that left play, the Play
//! zone's action, a card being played, which its player revealed: 4.3.2.1, or the top card of a deck a look shows its
//! chooser); only `pick` can be a card the viewer can't see.
//! - `state`: the permanent whose damage, willpower, exerted and location describe the answer: the picked permanent,
//!   else the permanent the decision concerns. For the main-phase moves, the permanent the move acts on (a challenge's
//!   defender, a Shift's base, the first Duo base, the singer, the location moved to, a permission play's base).
//! - `player`: the player an answer names (seat).
//! - `num`: the answer's number: drops spent (pay, unless_pay, move_pay, `DPAY_TARGET`, play options), an amount
//!   (`HEAL_AMT`, `MD_AMT`, `LHS_PICK`), a mode or option, the draw bit of `PD_CHOICE`, the "no location" of `DuoAt`
//!   (1), the alternate Shift cost's cards left, Sing Together's number still to reach.
//! - `flags`: the parts packed into `k`: `CF_PICK_EXERTED` (play the card exerted), `CF_PICK_BOTTOM` (put it on the
//!   bottom), `CF_DISCOUNT` (a move discount used).
//!
//! The non-choice moves get the cards `MoveCode` v1 leaves out: `How::Duo`'s second base `b` (`aux`, both for
//! `Move::Play` and inside `Move::PlayRule`, where `pick` holds it), and for `Move::PlayRule` the card played (`about`,
//! from any zone: v1 leaves out the one under an item) and the card its `how` acts on (`aux`: the Shift base, the first
//! Duo base, the singer).
#[allow(unused_imports)]
use super::*;

pub const CTX_NONE: u8 = 0;
pub const CTX_MAY: u8 = 1;
pub const CTX_PAY: u8 = 2;
pub const CTX_UNLESS_PAY: u8 = 3;
pub const CTX_CHOOSE_ONE: u8 = 4;
pub const CTX_OR_BANISH: u8 = 5;
pub const CTX_BAG: u8 = 6;
pub const CTX_MOVE_PAY: u8 = 7;
pub const CTX_TARGET_HARM: u8 = 8;
pub const CTX_TARGET_HELP: u8 = 9;
pub const CTX_TARGET_OTHER: u8 = 10;
pub const CTX_READY_CAP: u8 = 11;
pub const CTX_SINGER: u8 = 12;
pub const CTX_REPLACEMENT: u8 = 13;
pub const CTX_SHIFT_COST: u8 = 14;
pub const CTX_DUO_AT: u8 = 15;
pub const CTX_MOVE_CHAR: u8 = 16;
pub const CTX_MOVE_LOC: u8 = 17;
pub const CTX_COST_BANISH: u8 = 18;
pub const CTX_HAND_DISCARD: u8 = 19;
pub const CTX_HAND_OTHER: u8 = 20;
pub const CTX_OPP_HAND: u8 = 21;
pub const CTX_ZONE_CARD: u8 = 22;
pub const CTX_DECK_TAKE: u8 = 23;
pub const CTX_DECK_ORDER: u8 = 24;
pub const CTX_INK_PICK: u8 = 25;
pub const CTX_UNDER_PICK: u8 = 26;
pub const CTX_OPTION: u8 = 27;
pub const CTX_PLAYER: u8 = 28;
pub const CTX_AMOUNT: u8 = 29;
pub const CTX_NAME: u8 = 30;
pub const CTX_PLAY_OPTION: u8 = 31;
/// How many buckets `choice_context` uses (ids 0 .. CHOICE_CONTEXTS - 1).
pub const CHOICE_CONTEXTS: usize = 32;
/// The buckets' names, by id (for reports and tests).
pub const CHOICE_CONTEXT_NAMES: [&str; CHOICE_CONTEXTS] = [
    "none", "may", "pay", "unless_pay", "choose_one", "or_banish", "bag", "move_pay", "target_harm", "target_help",
    "target_other", "ready_cap", "singer", "replacement", "shift_cost", "duo_at", "move_char", "move_loc", "cost_banish",
    "hand_discard", "hand_other", "opp_hand", "zone_card", "deck_take", "deck_order", "ink_pick", "under_pick", "option",
    "player", "amount", "name", "play_option",
];

/// Where a card a choice names is (`ChoiceCard::zone`).
pub const CZ_NONE: u8 = 0;
pub const CZ_PLAY: u8 = 1;
pub const CZ_HAND: u8 = 2;
pub const CZ_DECK: u8 = 3;
pub const CZ_DISCARD: u8 = 4;
pub const CZ_INKWELL: u8 = 5;
pub const CZ_UNDER: u8 = 6;
/// Anywhere else: a card that has left play (an ability's source), the Play zone's action, a bag row's card, a card
/// the engine holds aside while it resolves (`Frame::revealed`).
pub const CZ_OTHER: u8 = 7;
pub const CHOICE_ZONES: usize = 8;

/// `ChoiceTarget::flags`: play the picked card exerted (`PICK_EXERTED`).
pub const CF_PICK_EXERTED: u8 = 0x10;
/// `ChoiceTarget::flags`: put the picked card on the bottom of its deck (`PICK_BOTTOM`).
pub const CF_PICK_BOTTOM: u8 = 0x20;
/// `ChoiceTarget::flags`: the move discount is used (`MOVE_DISC`).
pub const CF_DISCOUNT: u8 = 0x80;

/// A card an answer names.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct ChoiceCard {
    /// The card (an index of the card database), or None when the viewer can't see it.
    pub card: Option<u16>,
    /// Where it is (`CZ_*`).
    pub zone: u8,
    /// Whose card it is (the player whose zone holds it).
    pub owner: u8,
    /// Its slot when it is a permanent in play (`CZ_PLAY`), else 255.
    pub slot: u8,
}

/// A permanent's state as an answer's description reads it (`ChoiceTarget::state`).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PermState {
    pub slot: u8,
    pub owner: u8,
    /// Damage counters on it.
    pub damage: u8,
    /// Its current ⛉ (`willpower_of`, not clamped).
    pub willpower: i16,
    pub exerted: bool,
    /// It is at a location.
    pub at_location: bool,
}

/// What one answer of a decision names (see the module notes).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ChoiceTarget {
    pub pick: Option<ChoiceCard>,
    pub about: Option<ChoiceCard>,
    pub aux: Option<ChoiceCard>,
    pub state: Option<PermState>,
    pub player: Option<u8>,
    pub num: u16,
    pub flags: u8,
}

/// What the waiting stage shows the viewer (`search_shown_to`), per player.
#[derive(Clone, Copy, Debug, Default)]
struct Seen {
    top: [usize; 2],
    deck: [bool; 2],
    hand: [bool; 2],
    ink: [bool; 2],
}

impl Game {
    /// The bucket of the decision waiting (the module's table): 0 unless the mover answers with `Move::Choose` /
    /// `Move::Decline`.
    pub fn choice_context(&self) -> u8 {
        if self.outcome != Outcome::Ongoing {
            return CTX_NONE;
        }
        match self.pending {
            Pending::None => CTX_NONE,
            Pending::YesNo => {
                if self.choice_pay_step() {
                    CTX_PAY
                } else {
                    CTX_MAY
                }
            }
            Pending::Branch => {
                if self.frame.gate == 2 {
                    CTX_OR_BANISH
                } else {
                    CTX_CHOOSE_ONE
                }
            }
            Pending::Bag => CTX_BAG,
            Pending::Drops { .. } | Pending::MoveDiscount { .. } => CTX_MOVE_PAY,
            Pending::Slots { .. } => {
                if self.frame.pick_sel != 0 {
                    self.choice_op_bucket()
                } else {
                    // The engine's own slot choice: in Core only Support ("another chosen character … adds this
                    // character's ¤", 8.13.1).
                    CTX_TARGET_HELP
                }
            }
            // "Choose and discard" (`discard_n`, which the lab's discard ops run too, and which marks its frame
            // `multi` 2), or the engine's own hand instructions (a card to ink, a character to play for free).
            Pending::Hand { .. } => {
                if self.frame.multi == 2 {
                    CTX_HAND_DISCARD
                } else {
                    CTX_HAND_OTHER
                }
            }
            Pending::Discard { .. } | Pending::Reveal { .. } | Pending::TopCard => CTX_ZONE_CARD,
            Pending::Look => choice_stage_bucket(self.frame.lk_stage),
            Pending::ReadyCap => CTX_READY_CAP,
            Pending::Singers => CTX_SINGER,
            Pending::Replacement { .. } => CTX_REPLACEMENT,
            Pending::ShiftCost { .. } => CTX_SHIFT_COST,
            Pending::DuoAt { .. } => CTX_DUO_AT,
        }
    }

    /// What `m` names at this decision, as `viewer` may know it (see the module notes). The default (nothing) for a
    /// move with nothing to add.
    pub fn choice_target(&self, viewer: u8, m: Move) -> ChoiceTarget {
        self.choice_targets(viewer, std::slice::from_ref(&m)).pop().unwrap_or_default()
    }

    /// `choice_target` for each of `moves` (one decision's moves), the work shared.
    pub fn choice_targets(&self, viewer: u8, moves: &[Move]) -> Vec<ChoiceTarget> {
        let viewer = viewer & 1;
        let ctx = self.choice_context();
        let mut cx = ChoiceCx { g: self, viewer, seen: Seen::default(), source: None, options: None };
        if ctx != CTX_NONE {
            let (top, deck, hand, ink) = self.search_shown_to(viewer);
            cx.seen = Seen { top, deck, hand, ink };
            cx.source = self.choice_source();
        }
        moves.iter().map(|&m| if ctx == CTX_NONE { cx.main_move(m) } else { cx.answer(ctx, m) }).collect()
    }

    /// The pending yes/no is a "pay N ⬡" step (`pay_moves`' test).
    fn choice_pay_step(&self) -> bool {
        self.frame.active
            && self.frame.lab
            && self.frame.gate == 0
            && self.db.lab.ops.get(self.frame.ip as usize).is_some_and(|op| op.kind == OpKind::Pay)
    }

    /// A lab target pick (`ensure_target`, the op at `frame.ip`): its bucket by what the instruction does.
    fn choice_op_bucket(&self) -> u8 {
        let Some(op) = self.db.lab.ops.get(self.frame.ip as usize) else { return CTX_TARGET_OTHER };
        match op.kind {
            OpKind::Banish
            | OpKind::BanishAll
            | OpKind::BatchBanish
            | OpKind::BatchDamage
            | OpKind::BatchExert
            | OpKind::BottomDeck
            | OpKind::Damage
            | OpKind::DamageAll
            | OpKind::Exert
            | OpKind::ReturnHand
            | OpKind::ToInk
            | OpKind::LinkedBanishDraw
            | OpKind::LinkedSameNameBanish
            | OpKind::LinkedShuffleTarget => CTX_TARGET_HARM,
            OpKind::Heal | OpKind::Ready | OpKind::DamageBarrier | OpKind::LinkedHealSpread | OpKind::LinkedSingersReady => {
                CTX_TARGET_HELP
            }
            _ => CTX_TARGET_OTHER,
        }
    }

    /// The resolving ability's own card (`source_card`): in play, or the card that left its place; for an action's own
    /// effect (no source), the action in the Play zone. Public cards (in play when the ability started, or played).
    fn choice_source(&self) -> Option<ChoiceCard> {
        let f = &self.frame;
        if !f.active {
            return None;
        }
        let s = f.source;
        if s != EMPTY && (s as usize) < MAX_SLOTS {
            if self.live_src(s) {
                let p = &self.slots[s as usize];
                return Some(ChoiceCard { card: Some(p.card), zone: CZ_PLAY, owner: p.owner, slot: s });
            }
            return self.departed_rec(s).map(|(card, _)| ChoiceCard { card: Some(card), zone: CZ_OTHER, owner: f.controller & 1, slot: EMPTY });
        }
        if s == EMPTY && self.limbo_n > 0 {
            let l = self.limbo[0];
            return Some(ChoiceCard { card: Some(l.card), zone: CZ_OTHER, owner: l.owner & 1, slot: EMPTY });
        }
        None
    }
}

/// Which bucket a look/reveal stage is (the module's table).
fn choice_stage_bucket(stage: u8) -> u8 {
    match stage {
        LK_TAKE | RV_TAKE | RV_TOP_CHOICE | RV_SEARCH => CTX_DECK_TAKE,
        LK_REST | RV_ORDER | RV_PART_INK | RV_PART_TOP | ZS_ORDER => CTX_DECK_ORDER,
        RV_INK_TAKE => CTX_INK_PICK,
        UI_PICK => CTX_UNDER_PICK,
        RV_PLAYER | RV_HAND_PLAYER | ZC_PLAYER | ZT_PLAYER | PD_CHOICE => CTX_PLAYER,
        HEAL_AMT | MD_AMT => CTX_AMOUNT,
        UP_PAY => CTX_UNLESS_PAY,
        RV_NAME | ACT_REVEAL => CTX_NAME,
        PR_CHOICE => CTX_PLAY_OPTION,
        ACT_DISCARD | DFD_CHOICE | DP_CHOICE | DOB_CHOICE | RF_DISCARD | OD_CHOICE => CTX_HAND_DISCARD,
        RV_NP_HAND | ZH_BOTTOM => CTX_HAND_OTHER,
        RV_HAND_CHOICE => CTX_OPP_HAND,
        ZT_PICK | ZC_CARD | RC_CHOICE => CTX_ZONE_CARD,
        MV_CHAR | MM_CHAR | MG_OTHER => CTX_MOVE_CHAR,
        MV_LOC | MM_LOC | MG_LOC => CTX_MOVE_LOC,
        ACT_BANISH => CTX_COST_BANISH,
        CR_TARGET | DPAY_TARGET | MD_TO | DG_CHOICE | BB_CHOICE | FAM_PICK | FAM_DEST => CTX_TARGET_HARM,
        LHS_PICK => CTX_TARGET_HELP,
        ZSU_TARGET | UD_TARGET | PU_ORDER | ZCR_CHOICE | PC_CHOICE | PCH_PICK | RV_NP_CHAR => CTX_TARGET_OTHER,
        _ => CTX_OPTION,
    }
}

/// One decision's shared readings while its answers are described.
struct ChoiceCx<'a> {
    g: &'a Game,
    viewer: u8,
    seen: Seen,
    /// The resolving ability's own card (`Game::choice_source`).
    source: Option<ChoiceCard>,
    /// `PR_CHOICE`'s options, listed on first use (`pr_options` plays each candidate on a copy).
    options: Option<Vec<PlayOpt>>,
}

impl ChoiceCx<'_> {
    // ---- the cards
    fn slot(&self, s: u8) -> Option<ChoiceCard> {
        let g = self.g;
        ((s as usize) < MAX_SLOTS && g.occupied[s as usize]).then(|| {
            let p = &g.slots[s as usize];
            ChoiceCard { card: Some(p.card), zone: CZ_PLAY, owner: p.owner & 1, slot: s }
        })
    }

    fn state(&self, s: u8) -> Option<PermState> {
        let g = self.g;
        ((s as usize) < MAX_SLOTS && g.occupied[s as usize]).then(|| {
            let (_, ready, _, damage, at, _) = g.encode_perm(s);
            PermState { slot: s, owner: g.slots[s as usize].owner & 1, damage, willpower: g.willpower_of(s), exerted: !ready, at_location: at }
        })
    }

    fn hand(&self, p: u8, i: usize) -> Option<ChoiceCard> {
        let p = p & 1;
        let pl = &self.g.players[p as usize];
        (i < pl.hand_len as usize).then(|| {
            let visible = p == self.viewer || self.seen.hand[p as usize];
            ChoiceCard { card: visible.then_some(pl.hand[i]), zone: CZ_HAND, owner: p, slot: EMPTY }
        })
    }

    /// Deck position `i`, counted from the top.
    fn deck(&self, p: u8, i: usize) -> Option<ChoiceCard> {
        let p = p & 1;
        let g = self.g;
        (i < g.dk_len(p)).then(|| {
            let visible = self.seen.deck[p as usize] || i < self.seen.top[p as usize] || (i == 0 && g.public_deck_top(p).is_some());
            ChoiceCard { card: visible.then(|| g.dk_at(p, i)), zone: CZ_DECK, owner: p, slot: EMPTY }
        })
    }

    /// Deck position `i` (from the top) of a card being played from there (a play instruction's card waiting for its
    /// singers or its alternate Shift cost): its player announced and revealed it (4.3.2.1), so it is public.
    fn played_from_deck(&self, p: u8, i: usize) -> Option<ChoiceCard> {
        let g = self.g;
        self.deck(p, i).map(|c| ChoiceCard { card: Some(g.dk_at(p & 1, i)), ..c })
    }

    fn discard(&self, p: u8, i: usize) -> Option<ChoiceCard> {
        let p = p & 1;
        let pl = &self.g.players[p as usize];
        (i < pl.discard_len as usize).then(|| ChoiceCard { card: Some(pl.discard[i]), zone: CZ_DISCARD, owner: p, slot: EMPTY })
    }

    fn ink(&self, p: u8, i: usize) -> Option<ChoiceCard> {
        let p = p & 1;
        let pl = &self.g.players[p as usize];
        (i < pl.ink_len as usize).then(|| ChoiceCard { card: self.seen.ink[p as usize].then_some(pl.ink[i]), zone: CZ_INKWELL, owner: p, slot: EMPTY })
    }

    /// Card `i` of the pile under the permanent in slot `s`: faceup cards are public, facedown ones hidden from
    /// everyone (5.1.1.10).
    fn under(&self, s: u8, i: usize) -> Option<ChoiceCard> {
        let g = self.g;
        if (s as usize) >= MAX_SLOTS || !g.occupied[s as usize] {
            return None;
        }
        let p = &g.slots[s as usize];
        (i < p.under_len as usize).then(|| {
            let down = p.under_down & (1u64 << i) != 0;
            ChoiceCard { card: (!down).then_some(p.under[i]), zone: CZ_UNDER, owner: p.owner & 1, slot: EMPTY }
        })
    }

    /// A card held aside by the engine's own look instructions (`Frame::revealed`), public.
    fn revealed(&self, i: usize) -> Option<ChoiceCard> {
        let f = &self.g.frame;
        (i < f.revealed_len as usize).then(|| ChoiceCard { card: Some(f.revealed[i]), zone: CZ_OTHER, owner: f.revealed_owner & 1, slot: EMPTY })
    }

    /// A card a `PlayRule` move or a pending alternate Shift cost plays (`play_rule_card`'s zones: 0 hand, 1 discard,
    /// 2 under the permission's item, 3 the top of the deck).
    fn play_card(&self, p: u8, zone: u8, index: u8, perm: u8) -> Option<ChoiceCard> {
        let g = self.g;
        match zone {
            0 => self.hand(p, index as usize),
            1 => self.discard(p, index as usize),
            3 => self.deck(p, index as usize),
            _ => {
                let (src, _) = g.under_origin(perm & 0x3F)?;
                self.under(src, index as usize)
            }
        }
    }

    /// One of `p`'s own cards (every zone: their decklist, which they know) with the name `name`: the lowest card id.
    fn named(&self, p: u8, name: u16) -> Option<ChoiceCard> {
        let g = self.g;
        let pl = &g.players[(p & 1) as usize];
        let mut best: Option<u16> = None;
        let mut take = |c: u16| {
            if best.map_or(true, |b| c < b) && g.has_card_name(c, name) {
                best = Some(c);
            }
        };
        for &c in pl.deck[..pl.deck_len as usize].iter().chain(&pl.hand[..pl.hand_len as usize])
            .chain(&pl.discard[..pl.discard_len as usize]).chain(&pl.ink[..pl.ink_len as usize])
        {
            take(c);
        }
        for s in 0..MAX_SLOTS {
            if g.occupied[s] && g.slots[s].owner == p & 1 {
                let perm = &g.slots[s];
                take(perm.card);
                for &c in &perm.under[..perm.under_len as usize] {
                    take(c);
                }
            }
        }
        best.map(|c| ChoiceCard { card: Some(c), zone: CZ_OTHER, owner: p & 1, slot: EMPTY })
    }

    /// The first card of `p`'s hand with the printed name `name` (`reveal_pair_names`).
    fn hand_named(&self, p: u8, name: u16) -> Option<ChoiceCard> {
        let pl = &self.g.players[(p & 1) as usize];
        let i = (0..pl.hand_len as usize).find(|&i| self.g.printed_names(pl.hand[i]).contains(&name))?;
        self.hand(p, i)
    }

    /// The card a main-phase move uses (`MoveCode`'s source): for the move a payment pays for.
    fn move_card(&self, m: Move) -> Option<ChoiceCard> {
        let g = self.g;
        let a = g.active & 1;
        match m {
            Move::Ink(h) | Move::Play { hand: h, .. } => self.hand(a, h as usize),
            Move::InkDiscard(i) => self.discard(a, i as usize),
            Move::Quest(s) | Move::Boost(s) => self.slot(s),
            Move::Challenge { attacker: s, .. } | Move::Relocate { character: s, .. } | Move::Activate { slot: s, .. } => self.slot(s),
            Move::PlayRule { zone, index, perm, .. } => self.play_card(a, zone, index, perm),
            _ => None,
        }
    }

    /// The first card a `How` acts on (a Shift's base, the first Duo base, the first singer), and the Duo's second.
    fn how_slots(how: How) -> (u8, u8) {
        match how {
            How::Shift { onto, .. } => (onto, EMPTY),
            How::Duo { a, b } => (a, b),
            How::Sing { a, .. } => (a, EMPTY),
            _ => (EMPTY, EMPTY),
        }
    }

    // ---- a main-phase move: the cards MoveCode v1 leaves out, and the state of the permanent it acts on
    fn main_move(&self, m: Move) -> ChoiceTarget {
        let mut t = ChoiceTarget::default();
        match m {
            Move::Play { how, .. } => {
                let (a, b) = Self::how_slots(how);
                t.aux = self.slot(b);
                t.state = self.state(a);
            }
            Move::Challenge { defender, .. } => t.state = self.state(defender),
            Move::Relocate { location, .. } => t.state = self.state(location),
            Move::PlayRule { zone, index, how, perm, .. } => {
                let (a, b) = Self::how_slots(how);
                t.about = self.play_card(self.g.active & 1, zone, index, perm);
                t.aux = self.slot(a);
                t.pick = self.slot(b);
                t.state = self.state(a);
            }
            _ => {}
        }
        t
    }

    // ---- an answer of a Choose/Decline decision
    fn answer(&mut self, ctx: u8, m: Move) -> ChoiceTarget {
        let g = self.g;
        let k = match m {
            Move::Choose(k) => Some(k),
            Move::Decline => None,
            _ => return ChoiceTarget::default(),
        };
        let mut t = ChoiceTarget { about: self.source, ..Default::default() };
        let f = g.frame;
        match g.pending {
            Pending::YesNo => {
                if let Some(k) = k {
                    t.num = if ctx == CTX_PAY { k.saturating_sub(1) } else { k };
                }
            }
            Pending::Branch => {
                if let Some(k) = k {
                    t.num = k;
                }
                if ctx == CTX_OR_BANISH {
                    t.state = self.source.and_then(|c| self.state(c.slot));
                }
            }
            Pending::Bag => {
                t.about = None;
                if let Some(k) = k {
                    if let Some(item) = (k < g.bag_len).then(|| g.bag[k as usize]) {
                        t.pick = self.bag_card(&item);
                        t.state = t.pick.and_then(|c| self.state(c.slot));
                        // The event's card while that card is still in play (public; `EvFacts::subj_seq` tells it from
                        // a later card in its slot, 7.1.6): "whenever you play a character" names it.
                        let s = item.ctx_player;
                        if item.ability == 181 && (s as usize) < MAX_SLOTS && g.occupied[s as usize]
                            && item.ev.subj_seq != u16::MAX && g.slots[s as usize].seq == item.ev.subj_seq
                        {
                            t.aux = self.slot(s);
                        }
                    }
                }
            }
            Pending::Drops { mv, lo, .. } => {
                t.about = self.move_card(mv);
                if let Some(k) = k {
                    t.num = u16::from(lo) + k;
                }
                if let Move::Play { how, .. } | Move::PlayRule { how, .. } = mv {
                    t.aux = self.slot(Self::how_slots(how).0);
                }
            }
            Pending::MoveDiscount { character, location } => {
                t.about = self.slot(character);
                t.aux = self.slot(location);
                t.state = self.state(character);
                if let Some(k) = k {
                    t.num = k & 0xff;
                    if k & MOVE_DISC != 0 {
                        t.flags |= CF_DISCOUNT;
                    }
                }
            }
            Pending::Slots { filt, .. } => {
                if let Some(k) = k {
                    let s = if f.pick_sel != 0 {
                        Some(k as u8)
                    } else {
                        g.matching_raw(filt).into_iter().filter(|s| f.multi == 0 || !g.sel_has(*s)).nth(k as usize)
                    };
                    if let Some(s) = s {
                        self.pick_slot(&mut t, s);
                    }
                }
            }
            Pending::Hand { player, .. } => {
                if let Some(k) = k {
                    t.pick = self.hand(player, k as usize);
                }
            }
            Pending::Discard { player, .. } => {
                if let Some(k) = k {
                    t.pick = self.discard(player, k as usize);
                }
            }
            Pending::Reveal { .. } | Pending::TopCard => {
                if let Some(k) = k {
                    t.pick = self.revealed(k as usize);
                }
            }
            Pending::ReadyCap => {
                t.about = None;
                if let Some(k) = k {
                    self.pick_slot(&mut t, k as u8);
                }
            }
            Pending::Singers => {
                let p = g.active & 1;
                let (zone, index) = (g.trail.sing_zone, g.trail.sing_hand);
                t.about = match zone {
                    0 | 1 => self.hand(p, index as usize),
                    2 => self.discard(p, index as usize),
                    _ => self.played_from_deck(p, index as usize),
                };
                let chosen = g.trail.sing_chosen;
                let total: u16 = g.together_singers(p).iter().filter(|s| chosen & (1u64 << **s) != 0).map(|s| g.sing_value(*s) as u16).sum();
                t.num = (g.trail.sing_need as u16).saturating_sub(total);
                if let Some(k) = k {
                    self.pick_slot(&mut t, k as u8);
                }
            }
            Pending::Replacement { slot } => {
                t.about = self.slot(slot);
                t.state = self.state(slot);
                if let Some(k) = k {
                    t.num = k;
                }
            }
            Pending::ShiftCost { zone, index, how, perm, left, .. } => {
                let p = g.active & 1;
                t.about = if zone == 3 { self.played_from_deck(p, index as usize) } else { self.play_card(p, zone, index, perm) };
                let (a, _) = Self::how_slots(how);
                t.aux = self.slot(a);
                t.num = u16::from(left);
                if let Some(k) = k {
                    t.pick = self.discard(p, k as usize);
                }
            }
            Pending::DuoAt { slot, .. } => {
                t.about = self.slot(slot);
                if let Some(k) = k {
                    if k == u16::from(EMPTY) {
                        t.num = 1;
                    } else {
                        self.pick_slot(&mut t, k as u8);
                    }
                }
            }
            Pending::Look => self.look(&mut t, k),
            Pending::None => {}
        }
        t
    }

    /// `k` picks the permanent in slot `s`.
    fn pick_slot(&self, t: &mut ChoiceTarget, s: u8) {
        t.pick = self.slot(s);
        t.state = self.state(s);
    }

    /// The decision concerns the permanent in slot `s` (`about`; the ability's card moves to `aux` unless `aux` is set).
    fn concerns(&self, t: &mut ChoiceTarget, s: u8) {
        let c = self.slot(s);
        if c.is_some() {
            if t.aux.is_none() {
                t.aux = t.about;
            }
            t.about = c;
            if t.state.is_none() {
                t.state = self.state(s);
            }
        }
    }

    /// A bag row's card: the card whose ability it is, in play while it is still that card, or as it left play.
    fn bag_card(&self, item: &BagItem) -> Option<ChoiceCard> {
        let g = self.g;
        let owner = item.controller & 1;
        let other = |card: u16| (card != u16::MAX && (card as usize) < g.db.cards.len())
            .then_some(ChoiceCard { card: Some(card), zone: CZ_OTHER, owner, slot: EMPTY });
        match item.ability {
            253..=255 => {
                if item.slot != EMPTY && self.slot(item.slot).is_some_and(|c| c.card == Some(item.ctx_card)) {
                    self.slot(item.slot)
                } else {
                    other(item.ctx_card)
                }
            }
            _ => {
                let s = item.slot;
                if s != EMPTY && (s as usize) < MAX_SLOTS && g.occupied[s as usize]
                    && (item.src_seq == u16::MAX || g.slots[s as usize].seq == item.src_seq)
                {
                    return self.slot(s);
                }
                if item.src_card != u16::MAX {
                    return other(item.src_card);
                }
                if s != EMPTY && (s as usize) < MAX_SLOTS && item.src_seq != u16::MAX {
                    return g.departed_of(s, item.src_seq).and_then(|(card, _)| other(card));
                }
                None
            }
        }
    }

    /// The option `k` of a play instruction (`pr_options`, listed once per decision).
    fn play_option(&mut self, k: usize) -> Option<PlayOpt> {
        if self.options.is_none() {
            let g = self.g;
            let spec = g.db.lab.ops.get(g.frame.ip as usize).and_then(|op| g.rv_spec(op.ext)).unwrap_or_default();
            self.options = Some(g.pr_options(&spec, g.frame.lk_player));
        }
        self.options.as_ref().and_then(|o| o.get(k).copied())
    }

    fn look(&mut self, t: &mut ChoiceTarget, k: Option<u16>) {
        let g = self.g;
        let f = g.frame;
        let p = f.lk_player & 1;
        let spec = g.db.lab.ops.get(f.ip as usize).and_then(|op| g.rv_spec(op.ext));
        let ki = k.map(|k| (k & 0xff) as usize);
        match f.lk_stage {
            // ---- permanents
            CR_TARGET | DPAY_TARGET => {
                if let Some(k) = k {
                    self.pick_slot(t, (k & 0xff) as u8);
                    t.num = k >> 8;
                }
            }
            LHS_PICK => {
                if let Some(k) = k {
                    self.pick_slot(t, (k & 0xff) as u8);
                    t.num = k >> 8;
                }
            }
            ACT_BANISH => {
                if let Some(k) = k {
                    self.pick_slot(t, (k & 0xff) as u8);
                }
            }
            MV_CHAR | MM_CHAR | MG_OTHER | ZSU_TARGET | PU_ORDER | UD_TARGET | ZCR_CHOICE | DG_CHOICE | BB_CHOICE
            | PC_CHOICE | PCH_PICK | FAM_PICK | FAM_DEST | RV_NP_CHAR => {
                if let Some(k) = k {
                    self.pick_slot(t, k as u8);
                }
            }
            MV_LOC => {
                if let Some(k) = k {
                    self.pick_slot(t, k as u8);
                }
                self.concerns_keep_state(t, f.lk_target);
            }
            MM_LOC => {
                if let Some(k) = k {
                    self.pick_slot(t, k as u8);
                }
                // The character chosen last (`lab_move_many` keeps its choices in `sel`, emptied as it starts).
                if f.sel_len > 0 {
                    t.aux = self.slot(f.sel[f.sel_len as usize - 1]);
                }
            }
            MG_LOC => {
                if let Some(k) = k {
                    self.pick_slot(t, k as u8);
                }
                // The other character moving with him (`lab_move_group` keeps it in `lk_step`; EMPTY for none).
                t.aux = self.slot(f.lk_step);
            }
            MD_TO => {
                if let Some(k) = k {
                    self.pick_slot(t, k as u8);
                }
                self.concerns_keep_state(t, f.lk_target);
            }
            MD_AMT => {
                if let Some(k) = k {
                    t.num = k;
                }
                t.aux = self.slot(f.lk_step);
                self.concerns(t, f.lk_target);
            }
            HEAL_AMT => {
                if let Some(k) = k {
                    t.num = k;
                }
                self.concerns(t, f.lk_target);
            }
            CR_BOTTOM => {
                if let Some(k) = k {
                    t.num = k;
                }
                self.concerns(t, f.lk_target);
            }
            PR_SINGER_MOVE => {
                if let Some(k) = k {
                    t.num = k;
                }
                t.aux = self.slot(f.lk_target);
                self.concerns(t, f.lk_offset);
            }
            UI_PICK => {
                if let Some(k) = k {
                    let (s, i) = ((k / UI_STRIDE) as u8, (k % UI_STRIDE) as usize);
                    t.pick = self.under(s, i);
                    t.aux = self.slot(s);
                }
            }
            // ---- hands
            ACT_DISCARD | RF_DISCARD | ZH_BOTTOM | OD_CHOICE | RV_HAND_CHOICE => {
                if let Some(i) = ki {
                    t.pick = self.hand(p, i);
                }
            }
            DFD_CHOICE | DP_CHOICE | DOB_CHOICE | RV_NP_HAND => {
                if let Some(i) = ki {
                    t.pick = self.hand(f.controller, i);
                }
                if f.lk_stage == RV_NP_HAND {
                    t.aux = self.slot(f.lk_target);
                }
            }
            ACT_REVEAL => {
                if let Some(k) = k {
                    t.pick = self.hand_named(p, k);
                }
            }
            RV_NAME => {
                if let Some(k) = k {
                    t.pick = self.named(f.controller, k);
                }
            }
            // ---- other zones
            ZT_PICK => {
                if let (Some(i), Some(spec)) = (ki, spec) {
                    t.pick = if spec.zc_zone == 1 { self.hand(p, i) } else { self.discard(p, i) };
                }
            }
            ZC_CARD => {
                if let (Some(i), Some(spec)) = (ki, spec) {
                    t.pick = match spec.zc_zone {
                        1 => self.hand(p, i),
                        2 => self.discard(p, i),
                        3 => self.ink(p, i),
                        _ => self.deck(p, i),
                    };
                }
            }
            RC_CHOICE => {
                if let Some(i) = ki {
                    t.pick = self.discard(p, i);
                }
            }
            RV_INK_TAKE => {
                if let Some(i) = ki {
                    t.pick = self.ink(p, i);
                }
            }
            // ---- decks
            LK_TAKE | RV_ORDER | RV_PART_INK | RV_PART_TOP | ZS_ORDER => {
                if let Some(i) = ki {
                    t.pick = self.deck(p, i);
                }
            }
            RV_SEARCH => {
                if let Some(i) = ki {
                    t.pick = self.deck(f.controller, i);
                }
            }
            RV_TAKE => {
                if let Some(k) = k {
                    t.pick = self.deck(p, (k & 0xff) as usize);
                    t.flags = Self::pick_flags(k);
                }
            }
            RV_TOP_CHOICE => {
                if let Some(k) = k {
                    t.pick = self.deck(p, 0);
                    t.flags = Self::pick_flags(k);
                }
            }
            LK_REST => {
                let rest = if f.lk_flags & LKF_REST_BOTTOM != 0 { 0 } else { spec.map_or(0, |s| s.rest) };
                if rest == 2 {
                    // The top card stays on top (0) or goes to the bottom (1).
                    if let Some(k) = k {
                        t.num = k;
                    }
                    t.aux = t.about;
                    t.about = self.deck(p, 0);
                } else if let Some(i) = ki {
                    t.pick = self.deck(p, i);
                }
            }
            RV_PLACE => {
                if let Some(k) = k {
                    t.num = k;
                }
                t.aux = t.about;
                t.about = self.deck(p, 0);
            }
            PR_CHOICE => {
                if let Some(k) = k {
                    if let Some(o) = self.play_option(k as usize) {
                        t.pick = match o.zone {
                            1 => self.hand(p, o.index as usize),
                            2 => self.discard(p, o.index as usize),
                            _ => self.deck(p, o.index as usize),
                        };
                        let (a, _) = Self::how_slots(o.how);
                        t.aux = self.slot(a);
                        t.state = self.state(a);
                        t.num = if o.drops == 255 { 0 } else { u16::from(o.drops) };
                        if matches!(o.how, How::Cast { exerted: true }) {
                            t.flags |= CF_PICK_EXERTED;
                        }
                    }
                }
            }
            // ---- players, options, numbers
            RV_PLAYER | RV_HAND_PLAYER | ZC_PLAYER | ZT_PLAYER => {
                if let Some(k) = k {
                    t.player = Some((k & 1) as u8);
                }
            }
            PD_CHOICE => {
                if let Some(k) = k {
                    t.player = Some(((k >> 1) & 1) as u8);
                    t.num = k & 1;
                }
            }
            UP_PAY | RV_INK_LOOK | CO_CHOICE | DROP_REPL | PT_REVEAL => {
                if let Some(k) = k {
                    t.num = k;
                }
            }
            _ => {
                if let Some(k) = k {
                    t.num = k;
                }
            }
        }
    }

    /// `concerns`, keeping the picked permanent's state.
    fn concerns_keep_state(&self, t: &mut ChoiceTarget, s: u8) {
        let state = t.state;
        self.concerns(t, s);
        if state.is_some() {
            t.state = state;
        }
    }

    fn pick_flags(k: u16) -> u8 {
        let mut fl = 0u8;
        if k & PICK_EXERTED != 0 {
            fl |= CF_PICK_EXERTED;
        }
        if k & PICK_BOTTOM != 0 {
            fl |= CF_PICK_BOTTOM;
        }
        fl
    }
}
