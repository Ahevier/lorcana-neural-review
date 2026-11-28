// Perfect memory: what each player knows about the hidden cards (unit knowledge_v1; the design is
// docs/KNOWLEDGE.md). Pasted into game.rs with `include!`, as lab_exec.rs and lab_reveal.rs are, so
// it is part of the one `impl Game` and shares its private fields.
//
// The record (`Game::know`) is kept as the cards move. The helpers that take a card out of a deck,
// hand or inkwell are told how it is seen (`Out`) and say who knows which card it is (`Kn`); the
// helpers that put a card into one are given that `Kn`. The look and reveal code says who looked at
// which cards (`know_look`, `know_zone_exact`, `know_learn_at`).
//
// Nothing here is a rule. No rule reads `Game::know`; it draws nothing from the engine's RNG; it is
// no part of `summary`, `fingerprint`, `loop_parts`, `position_rest` or `key_players` (it is a field
// of `Game`, not of `Player` or `Perm`, and `Game` derives no `Hash`). Switched off (`Know::on`),
// every hook returns at once.
//
// The three principles (docs/KNOWLEDGE.md):
// 1. Knowledge comes only from what the player observed. Every grant is a call at the site that
//    shows or moves the card; a path with no call forgets.
// 2. A fact never follows a card through a choice the viewer didn't see: the cards of a look are
//    floated for the viewers who don't see them before any of them moves (`know_look`), and a card
//    taken from a hand or an inkwell unseen floats every fact on that zone (`know_hand_out`). Nor
//    does an index tell which copy of a card left or was shown: a player may rearrange their hand at
//    any time (7.3.2), so hand and inkwell facts keep indices only so a re-deal can keep each known
//    card where it is (the careful-opponent rule, `KnowData::copy_left`, `know_learn_at`).
// 3. A fact that doesn't match the real cards is dropped and counted (`know_check`, `Know::errors`).

/// Zones a remembered card can be in, as a mask (`Game::know_floats`): its owner's deck, hand and
/// inkwell, the facedown cards under its owner's permanents (any of them: `KNOW_UNDER`), and the
/// facedown cards left in its owner's Play zone out of play (`Player::play_rest`: `KNOW_REST`).
pub const KNOW_DECK: u8 = 1;
pub const KNOW_HAND: u8 = 2;
pub const KNOW_INK: u8 = 4;
pub const KNOW_UNDER: u8 = 8;
pub const KNOW_REST: u8 = 16;
const KNOW_ZONES: u8 = KNOW_DECK | KNOW_HAND | KNOW_INK | KNOW_UNDER | KNOW_REST;
/// The zones of `KNOW_ZONES`, in the order of `know_zk` (the re-deal's and the check's per-zone
/// counts).
const KNOW_ZONE_LIST: [u8; 5] = [KNOW_DECK, KNOW_HAND, KNOW_INK, KNOW_UNDER, KNOW_REST];
/// Gone where no row can follow it: held by the engine's own (non-lab) look, or a facedown card of
/// a pile that left play by a path no site annotated (`know_pile_clear`). A row that may name such a
/// card is dropped (knowing less).
const KNOW_GONE: u8 = 0x80;
const NO_CARD: u16 = u16::MAX;

/// The index of a zone in `KnowData::pos` (deck, hand and inkwell facts).
const fn know_zi(zone: u8) -> usize {
    match zone {
        KNOW_DECK => 0,
        KNOW_HAND => 1,
        _ => 2,
    }
}

/// The index of a zone in `KNOW_ZONE_LIST`.
const fn know_zk(zone: u8) -> usize {
    match zone {
        KNOW_DECK => 0,
        KNOW_HAND => 1,
        KNOW_INK => 2,
        KNOW_UNDER => 3,
        _ => 4,
    }
}

/// Which viewers know which card is moving (bit v: viewer v). Every removal from a deck, hand or
/// inkwell returns one and every insertion takes one, so a card is remembered at its destination
/// only by the viewers who could follow it there.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) struct Kn(u8);

impl Kn {
    pub(crate) const NONE: Kn = Kn(0);
    pub(crate) const BOTH: Kn = Kn(3);

    pub(crate) const fn only(viewer: u8) -> Kn {
        Kn(1 << (viewer & 1))
    }

    pub(crate) const fn or(self, other: Kn) -> Kn {
        Kn(self.0 | other.0)
    }

    const fn has(self, viewer: u8) -> bool {
        self.0 & (1 << (viewer & 1)) != 0
    }
}

/// How a card leaving a deck, hand or inkwell is seen; every caller of a removal helper chooses
/// one, and nothing chooses it from the card's identity. `seen`: the viewers who see which card it
/// is as it leaves, and from where (a viewer who already knew the card at that deck position
/// follows it anyway). `to`: for the other viewers, the zones (KNOW_*) it may be going to; every
/// hidden zone when the site doesn't know.
#[derive(Clone, Copy, Debug)]
pub(crate) struct Out {
    seen: Kn,
    to: u8,
}

impl Out {
    /// Seen by everyone: it goes to a public zone (the discard, play), or it is revealed.
    pub(crate) const PUBLIC: Out = Out { seen: Kn::BOTH, to: 0 };

    /// Seen by `seen` only; the others know only that it went to one of the zones `to`.
    pub(crate) const fn seen_by(seen: Kn, to: u8) -> Out {
        Out { seen, to }
    }

    /// Seen by nobody (beyond the viewers who knew the card where it was).
    pub(crate) const fn unseen(to: u8) -> Out {
        Out { seen: Kn::NONE, to }
    }
}

/// A float: a viewer knows `card` is one of `owner`'s hidden cards, in one of the zones of `mask`,
/// at a position it doesn't know (a shuffle loses a card's place, not the fact that it is in that
/// deck). Facts, with positions, are `KnowData::pos`. Each row and each fact names a different
/// physical copy.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct KnowRow {
    viewer: u8,
    owner: u8,
    card: u16,
    mask: u8,
}

/// A fact on a facedown card under a permanent (`KnowData::pile`): `viewer` knows the card at
/// `index` of the pile under the permanent in `slot` is `card` (its owner is that permanent's).
/// Only facedown cards have them: a faceup card under a card is public (5.1.1.9).
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct PileFact {
    viewer: u8,
    slot: u8,
    index: u8,
    card: u16,
}

/// A fact on a facedown card of a player's Play zone out of play (`Player::play_rest`,
/// `KnowData::rest`): `viewer` knows `owner`'s `play_rest[index]` is `card`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct RestFact {
    viewer: u8,
    owner: u8,
    index: u8,
    card: u16,
}

#[derive(Clone, Debug)]
struct KnowData {
    /// Facts: `pos[z][viewer][owner][i]` is the card `viewer` knows is at index `i` of `owner`'s
    /// deck (z 0, bottom card first, as `Player::deck`), hand (z 1; never the viewer's own) or
    /// inkwell (z 2), NO_CARD for none. A fact moves with every insertion and removal below it.
    pos: [[[[u16; MAX_ZONE]; 2]; 2]; 3],
    rows: Vec<KnowRow>,
    /// Facts on facedown cards under permanents. Few (most games have none), so a list: a pile's
    /// places move with every card taken out below them, every merge (a Shift onto the stack, a Duo
    /// or Combo Shift's second base) and the pile's departure (`Game::know_under_out`,
    /// `know_pile_*`).
    pile: Vec<PileFact>,
    /// Facts on facedown `play_rest` cards. Those cards never leave the Play zone (they are out of
    /// play for good), so a fact stays as long as the game.
    rest: Vec<RestFact>,
}

/// Each player's knowledge of the hidden cards (`Game::know`). Shared between copies of a game
/// until one of them changes it, so cloning a `Game` copies none of it.
#[derive(Clone, Debug)]
pub(crate) struct Know {
    /// Tracking on. Game constructors switch it on; `redeal_known`'s copy has it off and empty.
    pub(crate) on: bool,
    /// Facts and floats the real cards contradicted, dropped (principle 3). Tests require 0.
    pub(crate) errors: u32,
    /// Set while several cards go onto or off the top of a deck together (`know_together`): no card
    /// in between is a top a player sees, so no faceup top is granted.
    quiet: bool,
    /// Bit `s`: the pile under slot `s` was taken care of by the site moving its cards (its
    /// facedown cards' facts went with them: `know_stack_out`, `know_pile_move`,
    /// `know_pile_to_rest`), so emptying it forgets nothing more (`know_pile_clear`).
    piles_done: u64,
    data: Option<Arc<KnowData>>,
    /// The card database's cards with a `public_deck_top` rule (Roz - Always Watching), sorted;
    /// looked up once per game (`know_top_cards_of`).
    top_cards: Option<Arc<Vec<u16>>>,
}

impl Know {
    pub(crate) fn new() -> Know {
        Know { on: true, errors: 0, quiet: false, piles_done: 0, data: None, top_cards: None }
    }

    pub(crate) fn off() -> Know {
        Know { on: false, errors: 0, quiet: false, piles_done: 0, data: None, top_cards: None }
    }
}

/// The cards of a database with a `public_deck_top` rule: computed once per database. The cache
/// holds a `Weak` to each database, which keeps its allocation from being reused, so an entry can
/// never answer for another database.
fn know_top_cards_of(db: &Arc<CardDb>) -> Arc<Vec<u16>> {
    type Entry = (std::sync::Weak<CardDb>, Arc<Vec<u16>>);
    static CACHE: std::sync::Mutex<Vec<Entry>> = std::sync::Mutex::new(Vec::new());
    let mut cache = CACHE.lock().unwrap_or_else(|e| e.into_inner());
    cache.retain(|(w, _)| w.strong_count() > 0);
    let me = Arc::downgrade(db);
    if let Some((_, cards)) = cache.iter().find(|(w, _)| w.ptr_eq(&me)) {
        return cards.clone();
    }
    let cards: Vec<u16> = (0..db.cards.len())
        .filter(|&c| {
            let ix = db.cards[c].lab_ix;
            ix != u16::MAX
                && db.lab.cards.get(ix as usize).is_some_and(|lc| {
                    (0..lc.n_statics).any(|k| {
                        let st = &db.lab.statics[lc.statics as usize + k as usize];
                        st.kind == 8 && st.rule == RULE_PUBLIC_DECK_TOP
                    })
                })
        })
        .map(|c| c as u16)
        .collect();
    let cards = Arc::new(cards);
    cache.push((me, cards.clone()));
    cards
}

fn know_key(r: &KnowRow) -> (u32, u8) {
    (r.mask.count_ones(), r.mask)
}

impl KnowData {
    fn new() -> KnowData {
        KnowData { pos: [[[[NO_CARD; MAX_ZONE]; 2]; 2]; 3], rows: Vec::new(), pile: Vec::new(), rest: Vec::new() }
    }

    /// The card `v` knows is facedown at `i` of the pile under `slot` (NO_CARD for none).
    fn pile_fact(&self, v: u8, slot: u8, i: usize) -> u16 {
        self.pile.iter().find(|f| f.viewer == v && f.slot == slot && usize::from(f.index) == i).map_or(NO_CARD, |f| f.card)
    }

    /// `v` knows `card` is facedown at `i` of the pile under `slot` (NO_CARD: it knows nothing there).
    fn set_pile_fact(&mut self, v: u8, slot: u8, i: usize, card: u16) {
        self.pile.retain(|f| !(f.viewer == v && f.slot == slot && usize::from(f.index) == i));
        if card != NO_CARD && i < MAX_UNDER {
            self.pile.push(PileFact { viewer: v, slot, index: i as u8, card });
        }
    }

    /// A card left index `i` of the pile under `slot`: the facts there go (how many), and the facts
    /// above it move down one.
    fn take_pile(&mut self, slot: u8, i: usize) -> u32 {
        let before = self.pile.len();
        self.pile.retain(|f| !(f.slot == slot && usize::from(f.index) == i));
        let gone = (before - self.pile.len()) as u32;
        for f in self.pile.iter_mut() {
            if f.slot == slot && usize::from(f.index) > i {
                f.index -= 1;
            }
        }
        gone
    }

    /// `by` cards went in at index `from` of the pile under `slot`: the facts at `from` and above
    /// move up.
    fn shift_pile(&mut self, slot: u8, from: usize, by: usize) {
        for f in self.pile.iter_mut() {
            if f.slot == slot && usize::from(f.index) >= from {
                f.index = (usize::from(f.index) + by).min(u8::MAX as usize) as u8;
            }
        }
    }

    /// The pile under `src` went under `dest` from index `offset`: its facts go with it.
    fn move_pile(&mut self, src: u8, dest: u8, offset: usize) {
        for f in self.pile.iter_mut() {
            if f.slot == src {
                f.slot = dest;
                f.index = (usize::from(f.index) + offset).min(u8::MAX as usize) as u8;
            }
        }
    }

    /// The card `v` knows is facedown at `owner`'s `play_rest[i]` (NO_CARD for none).
    fn rest_fact(&self, v: u8, owner: u8, i: usize) -> u16 {
        self.rest.iter().find(|f| f.viewer == v && f.owner == owner && usize::from(f.index) == i).map_or(NO_CARD, |f| f.card)
    }

    fn set_rest_fact(&mut self, v: u8, owner: u8, i: usize, card: u16) {
        self.rest.retain(|f| !(f.viewer == v && f.owner == owner && usize::from(f.index) == i));
        if card != NO_CARD && i < MAX_ZONE {
            self.rest.push(RestFact { viewer: v, owner, index: i as u8, card });
        }
    }

    fn fact(&self, zone: u8, v: u8, p: u8, i: usize) -> u16 {
        if i < MAX_ZONE {
            self.pos[know_zi(zone)][v as usize][p as usize][i]
        } else {
            NO_CARD
        }
    }

    fn set_fact(&mut self, zone: u8, v: u8, p: u8, i: usize, card: u16) {
        if i < MAX_ZONE {
            self.pos[know_zi(zone)][v as usize][p as usize][i] = card;
        }
    }

    /// The facts at index `i` of `p`'s zone leave (returned, one per viewer); the facts above it
    /// move down one.
    fn take(&mut self, zone: u8, p: u8, i: usize) -> [u16; 2] {
        let mut out = [NO_CARD; 2];
        if i >= MAX_ZONE {
            return out;
        }
        for (v, slot) in out.iter_mut().enumerate() {
            let d = &mut self.pos[know_zi(zone)][v][p as usize];
            *slot = d[i];
            d.copy_within(i + 1.., i);
            d[MAX_ZONE - 1] = NO_CARD;
        }
        out
    }

    /// A card is inserted at index `i` of `p`'s zone: the facts at `i` and above move up one; `i`
    /// has none yet.
    fn put(&mut self, zone: u8, p: u8, i: usize) {
        if i >= MAX_ZONE {
            return;
        }
        for v in 0..2 {
            let d = &mut self.pos[know_zi(zone)][v][p as usize];
            d.copy_within(i..MAX_ZONE - 1, i + 1);
            d[i] = NO_CARD;
        }
    }

    /// `v` sees a copy of `card` of `p`'s leave `zone`, or finds one where it had no fact. Of `v`'s
    /// floats that may be that copy, the most constrained one is removed, and the others that may be
    /// in `zone` widen by its zones: whichever copy it really was, the rows left still name distinct
    /// copies that are where they say (soundness argument in docs/KNOWLEDGE.md). Facts name other
    /// copies (at other positions) and are untouched. False when no float may name it.
    fn consume(&mut self, v: u8, p: u8, card: u16, zone: u8) -> bool {
        let cand = |r: &KnowRow| r.viewer == v && r.owner == p && r.card == card && r.mask & zone != 0;
        let mut best: Option<usize> = None;
        for (i, r) in self.rows.iter().enumerate() {
            if cand(r) && best.map_or(true, |b| know_key(r) < know_key(&self.rows[b])) {
                best = Some(i);
            }
        }
        let Some(b) = best else { return false };
        let gone = self.rows.swap_remove(b);
        for r in self.rows.iter_mut() {
            if cand(r) {
                r.mask |= gone.mask;
            }
        }
        true
    }

    /// `v` saw a copy of `card` leave `p`'s hand or inkwell (`zone`) from an index where `v` had no
    /// fact. A player may rearrange their hand at any time (7.3.2), and a careful opponent does, so
    /// the index never tells which copy it was (the careful-opponent rule): if `v` knows copies of
    /// that card elsewhere in the zone, it knows one fewer (the fact on the lowest of their indices
    /// goes), whichever copy really left; otherwise one of its floats that may be that copy goes
    /// (`consume`). Sound either way: a float that named the copy that left takes the copy whose fact
    /// went.
    fn copy_left(&mut self, zone: u8, v: u8, p: u8, card: u16) {
        let d = &mut self.pos[know_zi(zone)][v as usize][p as usize];
        if let Some(j) = d.iter().position(|f| *f == card) {
            d[j] = NO_CARD;
        } else {
            self.consume(v, p, card, zone);
        }
    }

    /// A card of `p`'s that `v` couldn't follow left `zone` for one of the zones `to`: every float of
    /// `v`'s that may be in `zone` may now be in `to` as well. An owner always sees what enters their
    /// own hand, so their floats never name it. A card gone where no row can follow (`KNOW_GONE`)
    /// takes every float that might be it.
    fn widen(&mut self, v: u8, p: u8, zone: u8, to: u8) {
        let to = if v == p { to & !KNOW_HAND } else { to };
        if to & KNOW_GONE != 0 {
            self.rows.retain(|r| !(r.viewer == v && r.owner == p && r.mask & zone != 0));
        } else if to & !zone != 0 {
            for r in self.rows.iter_mut() {
                if r.viewer == v && r.owner == p && r.mask & zone != 0 {
                    r.mask |= to;
                }
            }
        }
    }

    /// `v`'s facts at indices `lo..hi` of `p`'s `zone` become floats over `zone` and `mask`.
    fn float_pos(&mut self, v: u8, p: u8, zone: u8, lo: usize, hi: usize, mask: u8) {
        let mask = if v == p { mask & !KNOW_HAND } else { mask } | zone;
        for i in lo..hi.min(MAX_ZONE) {
            let f = self.pos[know_zi(zone)][v as usize][p as usize][i];
            if f != NO_CARD {
                self.pos[know_zi(zone)][v as usize][p as usize][i] = NO_CARD;
                self.rows.push(KnowRow { viewer: v, owner: p, card: f, mask });
            }
        }
    }

    fn push(&mut self, v: u8, p: u8, card: u16, mask: u8) {
        self.rows.push(KnowRow { viewer: v, owner: p, card, mask });
    }

    fn rows_of(&self, v: u8, p: u8) -> impl Iterator<Item = &KnowRow> + '_ {
        self.rows.iter().filter(move |r| r.viewer == v && r.owner == p)
    }
}

/// An unknown position of a re-deal (`Game::redeal_known`), in canonical order.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum KnowPos {
    /// Hand index.
    Hand(u8),
    /// Bottom-first deck index.
    Deck(u8),
    /// Inkwell index.
    Ink(u8),
    /// A facedown card under the permanent in a slot: (slot, index in its pile).
    Under(u8, u8),
    /// A facedown card of `Player::play_rest`.
    Rest(u8),
}

impl KnowPos {
    fn zone(self) -> u8 {
        match self {
            KnowPos::Hand(_) => KNOW_HAND,
            KnowPos::Deck(_) => KNOW_DECK,
            KnowPos::Ink(_) => KNOW_INK,
            KnowPos::Under(..) => KNOW_UNDER,
            KnowPos::Rest(_) => KNOW_REST,
        }
    }
}

/// The number of zone masks (`KNOW_ZONES` + 1): a float's mask indexes `need` arrays.
const KNOW_MASKS: usize = 32;

/// Hall's condition for floats with the zone masks counted in `need` (index: mask & KNOW_ZONES)
/// over zones with `cap` free positions (`KNOW_ZONE_LIST` order): every set of zones has room for
/// the floats that can go only there.
fn know_hall_ok(need: &[usize; KNOW_MASKS], cap: [usize; 5]) -> bool {
    know_hall_tight(need, cap).is_none()
}

/// The first set of zones (`know_hall_ok`'s test) with less room than the floats that can go only
/// there want, if any. Only sets within the union of the floats' zones need checking: for any other
/// set, its part in the union wants as much and has no more room.
fn know_hall_tight(need: &[usize; KNOW_MASKS], cap: [usize; 5]) -> Option<usize> {
    let union = (1..KNOW_MASKS).filter(|&m| need[m] > 0).fold(0usize, |u, m| u | m);
    // The union's nonempty subsets, in increasing order.
    let mut subsets: Vec<usize> = Vec::new();
    let mut t = union;
    while t != 0 {
        subsets.push(t);
        t = (t - 1) & union;
    }
    subsets.reverse();
    subsets.into_iter().find(|&s| {
        let room: usize = (0..5).filter(|z| s & (1 << z) != 0).map(|z| cap[z]).sum();
        let mut want = 0usize;
        let mut m = s;
        while m != 0 {
            want += need[m];
            m = (m - 1) & s;
        }
        want > room
    })
}

impl Game {
    fn kd(&mut self) -> &mut KnowData {
        Arc::make_mut(self.know.data.get_or_insert_with(|| Arc::new(KnowData::new())))
    }

    /// The real card at index `i` of `p`'s zone, if there is one.
    fn know_real(&self, zone: u8, p: u8, i: usize) -> Option<u16> {
        let pl = &self.players[p as usize];
        match zone {
            KNOW_DECK => (i < pl.deck_len as usize).then(|| pl.deck[i]),
            KNOW_HAND => (i < pl.hand_len as usize).then(|| pl.hand[i]),
            _ => (i < pl.ink_len as usize).then(|| pl.ink[i]),
        }
    }

    fn know_len(&self, zone: u8, p: u8) -> usize {
        let pl = &self.players[p as usize];
        match zone {
            KNOW_DECK => pl.deck_len as usize,
            KNOW_HAND => pl.hand_len as usize,
            _ => pl.ink_len as usize,
        }
    }

    /// Before the card at bottom-first index `i` of `p`'s deck leaves it (the caller removes it):
    /// who knows which card it is, and every viewer's record updated. A viewer with a fact on that
    /// position knows it; so does one in `out.seen`, who may have known it only as a float; for any
    /// other viewer every float that may be in the deck may now be where it went (`out.to`).
    fn know_deck_out(&mut self, p: u8, i: usize, out: Out) -> Kn {
        if !self.know.on {
            return Kn::NONE;
        }
        self.know_public_top(p);
        let card = self.players[p as usize].deck[i];
        let mut bad = 0;
        let mut kn = 0u8;
        let kd = self.kd();
        let facts = kd.take(KNOW_DECK, p, i);
        for v in 0..2u8 {
            let f = facts[v as usize];
            if f == card {
                kn |= 1 << v;
                continue;
            }
            if f != NO_CARD {
                bad += 1;
            }
            if out.seen.has(v) {
                kd.consume(v, p, card, KNOW_DECK);
                kn |= 1 << v;
            } else {
                kd.widen(v, p, KNOW_DECK, out.to);
            }
        }
        self.know.errors += bad;
        Kn(kn)
    }

    /// Before `card` is inserted at bottom-first index `i` of `p`'s deck (the caller inserts it): the
    /// facts at and above `i` move up, and the viewers in `kn` know it is there.
    fn know_deck_in(&mut self, p: u8, i: usize, card: u16, kn: Kn) {
        if !self.know.on {
            return;
        }
        // A faceup top card (Roz) was seen before it is covered.
        self.know_public_top(p);
        let kd = self.kd();
        kd.put(KNOW_DECK, p, i);
        for v in 0..2u8 {
            if kn.has(v) {
                kd.set_fact(KNOW_DECK, v, p, i, card);
            }
        }
    }

    /// Before the card at index `i` of `p`'s hand leaves it (the caller takes it out). Its owner sees
    /// it. The other player sees it in `out.seen`: a fact on that index goes with it; without one, the
    /// index tells nothing (the careful-opponent rule, `copy_left`): one known copy of that card
    /// fewer, or else one float for it. Otherwise it doesn't know which card left, so every fact it
    /// had on that hand becomes a float that may now be in `out.to` too. Who knows which card it is.
    fn know_hand_out(&mut self, p: u8, i: usize, card: u16, out: Out) -> Kn {
        if !self.know.on {
            return Kn::NONE;
        }
        let v = 1 - (p & 1);
        let mut bad = 0;
        let kd = self.kd();
        if out.seen.has(v) {
            let f = kd.fact(KNOW_HAND, v, p, i);
            if f != card {
                if f != NO_CARD {
                    bad += 1;
                }
                kd.copy_left(KNOW_HAND, v, p, card);
            }
        } else {
            kd.float_pos(v, p, KNOW_HAND, 0, MAX_ZONE, KNOW_HAND | out.to);
            kd.widen(v, p, KNOW_HAND, out.to);
        }
        kd.take(KNOW_HAND, p, i);
        self.know.errors += bad;
        out.seen.or(Kn::only(p))
    }

    /// `card` enters `p`'s hand at index `i` (the end); the opponent remembers it there when in `kn`.
    /// The owner sees every card that enters their hand: if they didn't know which card it was as it
    /// left its zone, they do now (one of their floats that may name it goes).
    fn know_hand_in(&mut self, p: u8, i: usize, card: u16, kn: Kn) {
        if !self.know.on {
            return;
        }
        let v = 1 - (p & 1);
        let kd = self.kd();
        if !kn.has(p) {
            kd.consume(p, p, card, KNOW_ZONES);
        }
        kd.put(KNOW_HAND, p, i);
        if kn.has(v) {
            kd.set_fact(KNOW_HAND, v, p, i, card);
        }
    }

    /// Before the card at index `i` of `p`'s inkwell leaves it (the caller takes it out): viewers in
    /// `out.seen` see which card it is (a fact on that index goes with it; without one, as for a hand,
    /// `copy_left`), the others lose track of every card they knew in that inkwell. Who knows which
    /// card it is.
    fn know_ink_out(&mut self, p: u8, i: usize, card: u16, out: Out) -> Kn {
        if !self.know.on {
            return Kn::NONE;
        }
        let mut bad = 0;
        let kd = self.kd();
        for v in 0..2u8 {
            if out.seen.has(v) {
                let f = kd.fact(KNOW_INK, v, p, i);
                if f != card {
                    if f != NO_CARD {
                        bad += 1;
                    }
                    kd.copy_left(KNOW_INK, v, p, card);
                }
            } else {
                kd.float_pos(v, p, KNOW_INK, 0, MAX_ZONE, KNOW_INK | out.to);
                kd.widen(v, p, KNOW_INK, out.to);
            }
        }
        kd.take(KNOW_INK, p, i);
        self.know.errors += bad;
        out.seen
    }

    /// `card` enters `p`'s inkwell at index `i` (the end); the viewers in `kn` remember it there.
    fn know_ink_in(&mut self, p: u8, i: usize, card: u16, kn: Kn) {
        if !self.know.on {
            return;
        }
        let kd = self.kd();
        kd.put(KNOW_INK, p, i);
        for v in 0..2u8 {
            if kn.has(v) {
                kd.set_fact(KNOW_INK, v, p, i, card);
            }
        }
    }

    /// A facedown card `card` was just put at `index` of the pile under `slot` (`push_under`): the
    /// viewers in `kn` know it is there. Nobody may look at a facedown card, not even its owner
    /// (5.1.1.10, 8.4.2), so only whoever knew the card as it went under remembers it: both for a
    /// card from a public zone (Roo - Little Helper, Mickey Mouse - Bob Cratchit), whoever knew a
    /// deck's top card for Boost, nobody for a top card nobody saw.
    fn know_under_in(&mut self, slot: u8, index: usize, card: u16, kn: Kn) {
        if !self.know.on || kn == Kn::NONE {
            return;
        }
        let kd = self.kd();
        for v in 0..2u8 {
            if kn.has(v) {
                kd.set_pile_fact(v, slot, index, card);
            }
        }
    }

    /// Before the facedown card at `index` of the pile under `slot` leaves it (the caller takes it
    /// out, or the pile goes with its stack): who knows which card it is, and every viewer's record
    /// updated, as `know_deck_out` does for a deck. A viewer with a fact on that place follows it
    /// (everyone sees which card of the pile moves); a viewer in `out.seen` sees which card it is (a
    /// float of its that may be that copy goes, `consume`); any other viewer's floats that may be
    /// under a permanent may now be where it went (`out.to`). The fact on the place goes; the
    /// places of the pile don't move here (`know_pile_take` moves them for a card taken out).
    fn know_under_out(&mut self, slot: u8, index: usize, out: Out) -> Kn {
        if !self.know.on {
            return Kn::NONE;
        }
        let s = slot as usize;
        if s >= MAX_SLOTS || !self.occupied[s] || index >= self.slots[s].under_len as usize {
            return Kn::NONE;
        }
        let p = self.slots[s].owner & 1;
        let card = self.slots[s].under[index];
        let mut bad = 0;
        let mut kn = 0u8;
        let kd = self.kd();
        for v in 0..2u8 {
            let f = kd.pile_fact(v, slot, index);
            if f != NO_CARD {
                kd.set_pile_fact(v, slot, index, NO_CARD);
            }
            if f == card {
                kn |= 1 << v;
                continue;
            }
            if f != NO_CARD {
                bad += 1;
            }
            if out.seen.has(v) {
                kd.consume(v, p, card, KNOW_UNDER);
                kn |= 1 << v;
            } else {
                kd.widen(v, p, KNOW_UNDER, out.to);
            }
        }
        self.know.errors += bad;
        Kn(kn)
    }

    /// The card at `index` of the pile under `slot` was taken out (`lift_under`): the facts above it
    /// move down one. A fact left on its place (a site that didn't say who saw it go) is forgotten.
    fn know_pile_take(&mut self, slot: u8, index: usize) {
        if !self.know.on || !self.know.data.as_ref().is_some_and(|d| d.pile.iter().any(|f| f.slot == slot)) {
            return;
        }
        self.kd().take_pile(slot, index);
    }

    /// `by` cards went in at the start of the pile under `slot`, before its cards (a Shift onto the
    /// stack: the covered card goes first in the pile, 8.10.1): the facts on the pile move up.
    fn know_pile_shift(&mut self, slot: u8, by: usize) {
        if !self.know.on || !self.know.data.as_ref().is_some_and(|d| d.pile.iter().any(|f| f.slot == slot)) {
            return;
        }
        self.kd().shift_pile(slot, 0, by);
    }

    /// The pile under `src` went under `dest` from index `offset` (a Duo or Combo Shift's second base,
    /// `absorb_stack`): the facts on it go with it, in plain sight (8.10.8.3: "Stack the two cards
    /// under the Duo Shift card"). Nothing of `src`'s pile is left to forget.
    fn know_pile_move(&mut self, src: u8, dest: u8, offset: usize) {
        if !self.know.on {
            return;
        }
        self.know.piles_done |= 1u64 << src;
        if self.know.data.as_ref().is_some_and(|d| d.pile.iter().any(|f| f.slot == src)) {
            self.kd().move_pile(src, dest, offset);
        }
    }

    /// Before the stack in `slot` leaves play (the caller moves its cards, then `vacate`): its cards
    /// as `stack_faces` lists them (the top card, then the pile), each with who knows it where it
    /// goes. The top card and the faceup cards under it are public (5.1.1.9); each facedown card goes
    /// through `know_under_out` with `out`. `deck`: they go into a deck, where the stack's player may
    /// order them (7.2.3.1: facedown cards "can be combined and freely ordered"; only the faceup
    /// cards' order "must be known by all players", 7.2.3), and a careful player orders them out of
    /// sight, as they may rearrange a hand: the other player keeps a facedown card it knew only as a
    /// float over that deck. The pile is taken care of (`know_pile_clear`).
    fn know_stack_out(&mut self, slot: u8, out: Out, deck: bool) -> Vec<(u16, bool, Kn)> {
        let faces = self.stack_faces(slot);
        let owner = self.slots[slot as usize].owner & 1;
        let mut res = Vec::with_capacity(faces.len());
        for (j, &(card, down)) in faces.iter().enumerate() {
            let mut kn = if down && j > 0 { self.know_under_out(slot, j - 1, out) } else { Kn::BOTH };
            if down && deck && kn.has(1 - owner) {
                kn = Kn(kn.0 & !(1 << (1 - owner)));
                self.know_float_in(owner, card, Kn::only(1 - owner), KNOW_DECK);
            }
            res.push((card, down, kn));
        }
        if self.know.on {
            self.know.piles_done |= 1u64 << slot;
        }
        res
    }

    /// Before every card of the pile under `slot` is taken out (`take_all_under`; the permanent stays):
    /// who knows each, in pile order, each facedown card through `know_under_out` with `out`, a
    /// faceup one public. The pile is taken care of (`know_pile_clear`).
    fn know_pile_out(&mut self, slot: u8, out: Out) -> Vec<Kn> {
        let faces = self.under_entries(slot);
        let res = faces.iter().enumerate().map(|(i, &(_, down))| if down { self.know_under_out(slot, i, out) } else { Kn::BOTH }).collect();
        if self.know.on {
            self.know.piles_done |= 1u64 << slot;
        }
        res
    }

    /// The pile under `slot` stays in its owner's Play zone, at `play_rest` from index `first`, as
    /// its stack's slot empties (a Temporary card returned alone from the top while the first card
    /// under it is facedown, 8.10.8.5; the caller moves the cards, then `vacate`). The cards don't
    /// move at the table: the facts on its facedown cards go with them, and a viewer who didn't know
    /// one of them may now find one of its floats that may be under a permanent among the Play
    /// zone's facedown cards.
    fn know_pile_to_rest(&mut self, slot: u8, owner: u8, first: usize) {
        if !self.know.on {
            return;
        }
        self.know.piles_done |= 1u64 << slot;
        let perm = self.slots[slot as usize];
        let p = perm.owner & 1;
        let mut bad = 0;
        let kd = self.kd();
        for i in 0..(perm.under_len as usize).min(64) {
            if perm.under_down & (1u64 << i) == 0 {
                continue;
            }
            for v in 0..2u8 {
                let f = kd.pile_fact(v, slot, i);
                if f != NO_CARD {
                    kd.set_pile_fact(v, slot, i, NO_CARD);
                }
                if f == perm.under[i] {
                    kd.set_rest_fact(v, owner & 1, first + i, f);
                    continue;
                }
                if f != NO_CARD {
                    bad += 1;
                }
                kd.widen(v, p, KNOW_UNDER, KNOW_REST);
            }
        }
        self.know.errors += bad;
    }

    /// The pile under `slot` is emptied (its stack leaves play: `vacate`; its cards are taken:
    /// `take_all_under`). A site that moved its cards took their facts along (`piles_done`); on any
    /// other path its facedown cards are forgotten: nobody follows them, and every float that may be
    /// one of them is dropped (principle 1: a path no site annotated knows less, never more). The
    /// facts on the pile go.
    fn know_pile_clear(&mut self, slot: u8) {
        if !self.know.on {
            return;
        }
        let bit = 1u64 << slot;
        if self.know.piles_done & bit == 0 && (slot as usize) < MAX_SLOTS && self.occupied[slot as usize] {
            let perm = self.slots[slot as usize];
            for i in 0..(perm.under_len as usize).min(64) {
                if perm.under_down & (1u64 << i) != 0 {
                    self.know_under_out(slot, i, Out::unseen(KNOW_GONE));
                }
            }
        }
        self.know.piles_done &= !bit;
        if self.know.data.as_ref().is_some_and(|d| d.pile.iter().any(|f| f.slot == slot)) {
            self.kd().pile.retain(|f| f.slot != slot);
        }
    }

    /// `card`, known to the viewers in `kn`, went into `p`'s hidden zones `mask` at a place nobody
    /// knows (Come Out and Fight!'s random order): a float for each of them.
    fn know_float_in(&mut self, p: u8, card: u16, kn: Kn, mask: u8) {
        if !self.know.on || kn == Kn::NONE {
            return;
        }
        let kd = self.kd();
        for v in 0..2u8 {
            if kn.has(v) {
                let m = if v == p { mask & !KNOW_HAND } else { mask };
                if m != 0 {
                    kd.push(v, p, card, m);
                }
            }
        }
    }

    /// `p`'s deck was shuffled (the caller shuffled it): every fact on it becomes a float over the
    /// deck for its viewer, and a faceup top card is seen again.
    fn know_shuffle(&mut self, p: u8) {
        if !self.know.on {
            return;
        }
        let kd = self.kd();
        for v in 0..2u8 {
            kd.float_pos(v, p, KNOW_DECK, 0, MAX_ZONE, KNOW_DECK);
        }
        self.know_public_top(p);
    }

    /// Several cards go onto or off the top of `p`'s deck together (`f`): a stack put on top, cards
    /// put on the top together, the top 2 cards into the inkwell (7.5.2). A faceup top card (Roz) is
    /// seen once, before they move; none of the cards in between is a top a player sees, so no faceup
    /// top is granted while they move (the next grant, after the move, sees the final top).
    fn know_together<R>(&mut self, p: u8, f: impl FnOnce(&mut Self) -> R) -> R {
        self.know_public_top(p);
        let was = std::mem::replace(&mut self.know.quiet, true);
        let r = f(self);
        self.know.quiet = was;
        r
    }

    /// Which players control a card that may make the other player's top card faceup (bit q: player
    /// q; Roz - Always Watching, a `public_deck_top` rule): a quick test before `public_deck_top`,
    /// which reads conditions.
    fn know_top_rule_owners(&mut self) -> u8 {
        if self.know.top_cards.is_none() {
            self.know.top_cards = Some(know_top_cards_of(&self.db));
        }
        let cards = self.know.top_cards.as_deref().map_or(&[][..], |c| &c[..]);
        if cards.is_empty() {
            return 0;
        }
        let mut owners = 0u8;
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && cards.contains(&self.slots[s].card) {
                owners |= 1 << (self.slots[s].owner & 1);
            }
        }
        owners
    }

    /// Whether a look at `p`'s deck is under way, a block of cards just put on it is being ordered
    /// (`ZS_ORDER`), or its top cards are being put under characters one pick at a time
    /// (`PU_ORDER`, Scrooge McDuck - Reformed Ebenezer): the engine moves those cards one at a time,
    /// but at the table they are in a player's hands or move together, so the card at the engine's
    /// top isn't the faceup top a player sees until the look, the ordering or the placing is over.
    fn know_in_look(&self, p: u8) -> bool {
        self.frame.lk_player == p
            && matches!(
                self.frame.lk_stage,
                LK_TAKE
                    | LK_REST
                    | RV_TOP_CHOICE
                    | RV_TAKE
                    | RV_ORDER
                    | RV_PLACE
                    | RV_PART_INK
                    | RV_PART_TOP
                    | RV_SEARCH
                    | PR_CHOICE
                    | ZS_ORDER
                    | PU_ORDER
            )
    }

    /// A faceup top card (`public_deck_top`, Roz - Always Watching: "Each opponent plays with the
    /// top card of their deck faceup") is known to both players whenever it is read or moved: called
    /// before every change to `p`'s deck and after every move. Not while a look at that deck, or the
    /// ordering of cards put on it, is under way (`know_in_look`), nor while cards go on or off it
    /// together (`know_together`): granting the engine's top then would let a player learn a card that
    /// was never the faceup top, or follow a looked-at card through the private choices (principle
    /// 2). The look itself floated what they knew there (`know_look`), and the top is seen again
    /// once the move is over.
    fn know_public_top(&mut self, p: u8) {
        if !self.know.on
            || self.know.quiet
            || self.players[p as usize].deck_len == 0
            || self.know_in_look(p)
            || self.know_top_rule_owners() & (1 << (1 - (p & 1))) == 0
        {
            return;
        }
        self.know_public_top_checked(p);
    }

    /// `know_public_top` once a rule card of the other player's is known to be in play.
    fn know_public_top_checked(&mut self, p: u8) {
        if self.know.quiet || self.players[p as usize].deck_len == 0 || self.know_in_look(p) || self.public_deck_top(p).is_none() {
            return;
        }
        let top = self.players[p as usize].deck_len as usize - 1;
        for v in 0..2u8 {
            self.know_learn_at(v, p, KNOW_DECK, top);
        }
    }

    /// The bottom-first index of `p`'s faceup top card, if a player sees one now: none while a look at
    /// that deck or an ordering onto it is under way (`know_in_look`). A re-deal keeps it in place for
    /// every viewer.
    fn know_top_index(&self, p: u8) -> Option<usize> {
        if self.know_in_look(p) {
            return None;
        }
        self.public_deck_top(p).map(|_| self.players[p as usize].deck_len as usize - 1)
    }

    /// The faceup top card of `player`'s deck as the players see it (`public_deck_top`), except while
    /// a look at that deck or an ordering onto it is under way, when the engine's top card is in a
    /// player's hands (tests).
    pub fn know_visible_top(&self, player: u8) -> Option<u16> {
        let p = player & 1;
        self.know_top_index(p).map(|t| self.players[p as usize].deck[t])
    }

    /// Both decks' faceup top cards, after a move (`apply`): one look at the board for both.
    fn know_public_tops(&mut self) {
        if !self.know.on {
            return;
        }
        let owners = self.know_top_rule_owners();
        for p in 0..2u8 {
            if owners & (1 << (1 - p)) != 0 {
                self.know_public_top_checked(p);
            }
        }
    }

    /// `v` sees the card at index `i` of `p`'s deck, hand or inkwell (`zone`) where it is. A float
    /// may name that very copy (`consume` keeps the rest sound). In a hand or an inkwell the index
    /// tells nothing (the careful-opponent rule): a copy seen there may be a copy `v` already knows at
    /// another index, so `v` learns it only if it knows no copy of that card in the zone. Nothing
    /// for an owner's own hand.
    fn know_learn_at(&mut self, v: u8, p: u8, zone: u8, i: usize) {
        if !self.know.on || (zone == KNOW_HAND && v == p) {
            return;
        }
        let Some(card) = self.know_real(zone, p, i) else { return };
        let kd = self.kd();
        let f = kd.fact(zone, v, p, i);
        if f == card {
            return;
        }
        let mut bad = 0;
        if f != NO_CARD {
            bad += 1;
            kd.set_fact(zone, v, p, i, NO_CARD);
        }
        let known_elsewhere = zone != KNOW_DECK && (0..MAX_ZONE).any(|j| kd.fact(zone, v, p, j) == card);
        if !known_elsewhere {
            kd.consume(v, p, card, zone);
            kd.set_fact(zone, v, p, i, card);
        }
        self.know.errors += bad;
    }

    /// A look at `count` cards of `p`'s deck, starting `from` cards below the top (the window), before
    /// any of them moves: the viewers in `see` learn every card of it; every other viewer's facts on
    /// it become floats over the deck and `to`, the other zones the effect may send them to
    /// (principle 2: what such a viewer knew there must not follow a card through the choice).
    fn know_look(&mut self, p: u8, from: usize, count: usize, see: Kn, to: u8) {
        if !self.know.on {
            return;
        }
        self.know_public_top(p);
        let n = self.players[p as usize].deck_len as usize;
        let hi = n.saturating_sub(from);
        let lo = n.saturating_sub(from.saturating_add(count));
        for v in 0..2u8 {
            if see.has(v) {
                for i in lo..hi {
                    self.know_learn_at(v, p, KNOW_DECK, i);
                }
            } else {
                self.kd().float_pos(v, p, KNOW_DECK, lo, hi, KNOW_DECK | to);
            }
        }
    }

    /// A search: the viewers in `see` look at the whole of `p`'s deck, the others' facts on it float
    /// over the deck and `to`. A viewer who has seen every card of the deck knows no other card of
    /// theirs is in it: their floats lose the deck.
    fn know_look_all(&mut self, p: u8, see: Kn, to: u8) {
        if !self.know.on {
            return;
        }
        let n = self.players[p as usize].deck_len as usize;
        self.know_look(p, 0, n, see, to);
        let mut bad = 0;
        let kd = self.kd();
        for v in 0..2u8 {
            if !see.has(v) {
                continue;
            }
            for r in kd.rows.iter_mut() {
                if r.viewer == v && r.owner == p && r.mask & KNOW_DECK != 0 {
                    r.mask &= !KNOW_DECK;
                    if r.mask == 0 {
                        bad += 1;
                    }
                }
            }
            kd.rows.retain(|r| r.mask != 0);
        }
        self.know.errors += bad;
    }

    /// `v` sees the whole of `p`'s hand or inkwell (`zone`), in order: a fact on every position. A
    /// float may name one of the copies learned at a position `v` had no fact on; of each card's
    /// floats that may be in that zone, those beyond the copies newly learned name copies elsewhere
    /// (every copy in the zone is a fact now).
    fn know_zone_exact(&mut self, v: u8, p: u8, zone: u8) {
        if !self.know.on || (zone == KNOW_HAND && v == p) {
            return;
        }
        let len = self.know_len(zone, p);
        let real: Vec<u16> = (0..len).filter_map(|i| self.know_real(zone, p, i)).collect();
        let mut bad = 0;
        let kd = self.kd();
        // Copies learned at positions without a fact, per card.
        let mut newly: Vec<u16> = Vec::new();
        for (i, &c) in real.iter().enumerate() {
            let f = kd.fact(zone, v, p, i);
            if f == c {
                continue;
            }
            if f != NO_CARD {
                bad += 1;
            }
            newly.push(c);
            kd.set_fact(zone, v, p, i, c);
        }
        for i in len..MAX_ZONE {
            if kd.fact(zone, v, p, i) != NO_CARD {
                bad += 1;
                kd.set_fact(zone, v, p, i, NO_CARD);
            }
        }
        let mut ids: Vec<u16> = kd.rows_of(v, p).filter(|r| r.mask & zone != 0).map(|r| r.card).collect();
        ids.sort_unstable();
        ids.dedup();
        for x in ids {
            let k = newly.iter().filter(|c| **c == x).count();
            let mut n = 0usize;
            let mut union = 0u8;
            let mut masks: Vec<u8> = Vec::new();
            kd.rows.retain(|row| {
                if row.viewer == v && row.owner == p && row.card == x && row.mask & zone != 0 {
                    n += 1;
                    union |= row.mask;
                    masks.push(row.mask);
                    false
                } else {
                    true
                }
            });
            if k == 0 {
                // None of those copies was in the zone: each is in its other zones.
                for m in masks {
                    if m & !zone != 0 {
                        kd.push(v, p, x, m & !zone);
                    } else {
                        bad += 1;
                    }
                }
            } else if n > k {
                let rest = union & !zone;
                for _ in k..n {
                    if rest != 0 {
                        kd.push(v, p, x, rest);
                    } else {
                        bad += 1;
                    }
                }
            }
        }
        self.know.errors += bad;
    }

    /// Forget everything about `p`'s hidden cards (a test helper rewrote them).
    fn know_forget(&mut self, p: u8) {
        if self.know.data.is_none() {
            return;
        }
        let owners: Vec<u8> = (0..MAX_SLOTS).map(|s| if self.occupied[s] { self.slots[s].owner & 1 } else { 2 }).collect();
        let kd = self.kd();
        for z in 0..3 {
            for v in 0..2 {
                kd.pos[z][v][p as usize] = [NO_CARD; MAX_ZONE];
            }
        }
        kd.rows.retain(|r| r.owner != p);
        kd.pile.retain(|f| owners.get(f.slot as usize).is_some_and(|&o| o != p && o != 2));
        kd.rest.retain(|f| f.owner != p);
    }

    /// `p`'s facedown cards with their places: under `p`'s permanents (slot by slot, in pile order),
    /// then in `p`'s Play zone out of play (`play_rest`).
    fn know_facedown(&self, p: u8) -> impl Iterator<Item = (KnowPos, u16)> + '_ {
        let under = (0..MAX_SLOTS).filter(move |&s| self.occupied[s] && self.slots[s].owner & 1 == p).flat_map(move |s| {
            let perm = &self.slots[s];
            (0..(perm.under_len as usize).min(64))
                .filter(move |&i| perm.under_down & (1u64 << i) != 0)
                .map(move |i| (KnowPos::Under(s as u8, i as u8), perm.under[i]))
        });
        let pl = &self.players[p as usize];
        let rest = (0..(pl.play_rest_len as usize).min(64))
            .filter(move |&i| pl.play_rest_down & (1u64 << i) != 0)
            .map(move |i| (KnowPos::Rest(i as u8), pl.play_rest[i]));
        under.chain(rest)
    }

    /// Whether `v` has a fact on the facedown place `at` of `p`'s (`know_facedown`).
    fn know_pos_known(&self, kd: &KnowData, v: u8, p: u8, at: KnowPos) -> bool {
        match at {
            KnowPos::Under(s, i) => kd.pile_fact(v, s, usize::from(i)) != NO_CARD,
            KnowPos::Rest(i) => kd.rest_fact(v, p, usize::from(i)) != NO_CARD,
            _ => false,
        }
    }

    /// `p`'s deck and hand were replaced from outside (`set_zone_cards`, the lockstep harness copying
    /// the other engine's order after a random step): their facts become floats, as after a shuffle,
    /// and what no longer fits the cards is forgotten (not counted: the cards themselves were changed,
    /// not followed).
    fn know_reconcile(&mut self, p: u8) {
        if self.know.data.is_none() {
            return;
        }
        let mut kd = (**self.know.data.as_ref().expect("checked")).clone();
        for v in 0..2u8 {
            kd.float_pos(v, p, KNOW_DECK, 0, MAX_ZONE, KNOW_DECK);
            kd.float_pos(v, p, KNOW_HAND, 0, MAX_ZONE, KNOW_HAND);
            self.know_check(&mut kd, v, p);
        }
        self.know.data = Some(Arc::new(kd));
    }

    /// Check `v`'s knowledge of `p`'s cards against the real cards (principle 3): a fact must be the
    /// card at its position (an owner has none on their own hand); the floats of each card must name
    /// distinct real copies, each at a position `v` has no fact on, in one of the float's zones
    /// (Hall's condition, per card: for every set of zones, no more floats can be only there than
    /// copies are). What fails is dropped and counted. The owner's own hand is never a zone of their
    /// floats.
    fn know_check(&self, kd: &mut KnowData, v: u8, p: u8) -> u32 {
        let mut bad = 0u32;
        for zone in [KNOW_DECK, KNOW_HAND, KNOW_INK] {
            for i in 0..MAX_ZONE {
                let f = kd.fact(zone, v, p, i);
                if f != NO_CARD && ((zone == KNOW_HAND && v == p) || self.know_real(zone, p, i) != Some(f)) {
                    kd.set_fact(zone, v, p, i, NO_CARD);
                    bad += 1;
                }
            }
        }
        // A fact on a pile must be the facedown card at its place under one of `p`'s permanents; one on
        // an empty slot names no card (checked once, with either owner).
        let before = kd.pile.len();
        kd.pile.retain(|f| {
            if f.viewer != v {
                return true;
            }
            let s = f.slot as usize;
            if s >= MAX_SLOTS || !self.occupied[s] {
                return false;
            }
            let perm = &self.slots[s];
            if perm.owner & 1 != p {
                return true;
            }
            let i = usize::from(f.index);
            i < (perm.under_len as usize).min(64) && perm.under_down & (1u64 << i) != 0 && perm.under[i] == f.card
        });
        bad += (before - kd.pile.len()) as u32;
        // A fact on `p`'s Play zone out of play must be the facedown card at its place.
        let pl = &self.players[p as usize];
        let before = kd.rest.len();
        kd.rest.retain(|f| {
            if f.viewer != v || f.owner != p {
                return true;
            }
            let i = usize::from(f.index);
            i < (pl.play_rest_len as usize).min(64) && pl.play_rest_down & (1u64 << i) != 0 && pl.play_rest[i] == f.card
        });
        bad += (before - kd.rest.len()) as u32;
        // A mask outside the zones never names a copy.
        let before = kd.rows.len();
        kd.rows.retain(|r| !(r.viewer == v && r.owner == p && (r.mask == 0 || r.mask & !KNOW_ZONES != 0)));
        bad += (before - kd.rows.len()) as u32;
        let mut ids: Vec<u16> = kd.rows_of(v, p).map(|r| r.card).collect();
        ids.sort_unstable();
        ids.dedup();
        for x in ids {
            // The copies of `x` at places `v` has no fact on, per zone (only the zones its floats name matter).
            let union = kd.rows_of(v, p).filter(|r| r.card == x).fold(0u8, |u, r| u | r.mask);
            let mut cap = [0usize; 5];
            for (k, zone) in [KNOW_DECK, KNOW_HAND, KNOW_INK].into_iter().enumerate() {
                if (zone == KNOW_HAND && v == p) || union & zone == 0 {
                    continue;
                }
                cap[k] = (0..self.know_len(zone, p)).filter(|&i| kd.fact(zone, v, p, i) == NO_CARD && self.know_real(zone, p, i) == Some(x)).count();
            }
            if union & (KNOW_UNDER | KNOW_REST) != 0 {
                for (at, c) in self.know_facedown(p) {
                    if c == x && !self.know_pos_known(kd, v, p, at) {
                        cap[know_zk(at.zone())] += 1;
                    }
                }
            }
            loop {
                let mut need = [0usize; KNOW_MASKS];
                for r in kd.rows_of(v, p).filter(|r| r.card == x) {
                    need[(r.mask & KNOW_ZONES) as usize] += 1;
                }
                // The first set of zones (in order) with too little room, if any.
                let Some(s) = know_hall_tight(&need, cap) else { break };
                // Drop the most constrained float that can only be there.
                let pick = kd
                    .rows
                    .iter()
                    .enumerate()
                    .filter(|(_, r)| r.viewer == v && r.owner == p && r.card == x && (r.mask & KNOW_ZONES) as usize & !s == 0)
                    .min_by_key(|(_, r)| know_key(r))
                    .map(|(i, _)| i);
                match pick {
                    Some(i) => {
                        kd.rows.swap_remove(i);
                        bad += 1;
                    }
                    None => break,
                }
            }
        }
        bad
    }

    /// Check every fact and float against the real cards (principle 3); what doesn't match is
    /// dropped and counted in `know_errors`. Returns how many were dropped now. Never panics.
    pub fn know_audit(&mut self) -> u32 {
        let Some(data) = self.know.data.as_ref() else { return 0 };
        let mut kd = (**data).clone();
        let mut bad = 0;
        for v in 0..2u8 {
            for p in 0..2u8 {
                bad += self.know_check(&mut kd, v, p);
            }
        }
        if bad > 0 {
            self.know.data = Some(Arc::new(kd));
            self.know.errors += bad;
        }
        bad
    }

    /// What `know_audit` would drop now, described (diagnostics: tests, the lockstep audit). Changes
    /// nothing.
    pub fn know_problems(&self) -> Vec<String> {
        let Some(data) = self.know.data.as_ref() else { return Vec::new() };
        let mut out = Vec::new();
        for v in 0..2u8 {
            for p in 0..2u8 {
                let mut kd = (**data).clone();
                if self.know_check(&mut kd, v, p) == 0 {
                    continue;
                }
                for (zone, name) in [(KNOW_DECK, "deck"), (KNOW_HAND, "hand"), (KNOW_INK, "inkwell")] {
                    for i in 0..MAX_ZONE {
                        let (was, now) = (data.fact(zone, v, p, i), kd.fact(zone, v, p, i));
                        if was != now {
                            out.push(format!("viewer {v} owner {p}: {name} fact {was} at index {i}, real {:?}", self.know_real(zone, p, i)));
                        }
                    }
                }
                for f in data.pile.iter().filter(|f| f.viewer == v && !kd.pile.contains(f)) {
                    let real = self.occupied.get(f.slot as usize).copied().unwrap_or(false).then(|| self.under_entries(f.slot));
                    out.push(format!("viewer {v}: pile fact {} at slot {} index {}, pile {real:?}", f.card, f.slot, f.index));
                }
                for f in data.rest.iter().filter(|f| f.viewer == v && f.owner == p && !kd.rest.contains(f)) {
                    out.push(format!("viewer {v} owner {p}: play_rest fact {} at index {}, real {:?}", f.card, f.index, self.test_play_rest(p).get(usize::from(f.index))));
                }
                let mut left = kd.rows.clone();
                for r in data.rows_of(v, p) {
                    if let Some(k) = left.iter().position(|x| x == r) {
                        left.swap_remove(k);
                    } else {
                        out.push(format!("viewer {v} owner {p}: float card {} mask {:#b} dropped", r.card, r.mask));
                    }
                }
            }
        }
        out
    }

    /// A copy of the game in which every card `viewer` doesn't know is re-dealt (determinization
    /// for a search), and every card it knows stays where it is (docs/KNOWLEDGE.md, "The re-deal"):
    /// 1. `viewer`'s knowledge is checked against the real cards (`know_check`; a faceup top card is
    ///    learned first); what fails is dropped and counted in the copy's `know_errors`.
    /// 2. For each player in turn, the positions unknown to `viewer`, in canonical order: the
    ///    opponent's hand indices without a fact, deck indices without a fact (bottom up; a faceup top
    ///    card counts as known), inkwell indices without a fact, facedown cards under a permanent
    ///    (slot by slot, in pile order), facedown `play_rest` cards.
    /// 3. The pool is the real cards at those positions (under the open-decklist assumption, exactly
    ///    what `viewer` can deduce).
    /// 4. Floats first, the most constrained first (fewest allowed positions, then card id): each to
    ///    a random unassigned position in its zones, never one that would leave a later float no room.
    /// 5. The rest of the pool, sorted by card id and shuffled with `rng`, fills the other positions.
    /// 6. Every card `viewer` knows stays at its real position, a hand card with its discard trip
    ///    (`hand_ser`); a dealt hand card has none. So a move naming a hand or inkwell index names the
    ///    same card in the copy as in the game wherever `viewer` knows that card. `viewer`'s own hand
    ///    is never touched.
    /// 7. The lockstep hints are dropped, the copy's RNG is reseeded from `rng`, the slots past the
    ///    length of each hand, deck and inkwell are zeroed (`know_zero_stale`), and the copy's
    ///    tracking is off and empty.
    /// The copy doesn't depend on where `viewer`'s unknown cards really are: games that differ only
    /// by a permutation of them give the same copy for the same `rng`.
    pub fn redeal_known(&self, viewer: u8, rng: &mut Rng) -> Game {
        let (mut d, _, errors) = self.know_redeal(viewer, rng);
        d.know = Know { errors, ..Know::off() };
        d
    }

    /// `redeal_known`'s copy (the same deal, from the same draws of `rng`), with its tracking on and carrying what
    /// `viewer` knows, so a search played on it keeps that knowledge up to date as its moves reveal, draw or play
    /// cards (the planner's known-hand evidence, crates/planner encode.rs). The copy's record holds exactly:
    /// - `viewer`'s facts and floats on both players' hidden cards, as checked against the real cards (step 1 of
    ///   `redeal_known`). They hold in the copy: every card `viewer` knows stays where it is, and every float's card is
    ///   dealt into one of its zones.
    /// - the other player's facts on `viewer`'s hand: cards `viewer` holds, which that player saw arrive there or be
    ///   shown (a public card put into the hand, a draw of a deck card that player had seen where it lay, a hand
    ///   reveal). Which of them that player knows follows from what `viewer` watched, never from a card `viewer`
    ///   didn't see. The other player's floats, and its facts on any other zone (its own deck, `viewer`'s deck or
    ///   inkwell, where a private look may have shown it cards `viewer` never saw), are not carried: knowing less.
    /// Its `know_errors` count everything dropped, as `redeal_known`'s do. Nothing about the deal differs from
    /// `redeal_known`'s, and no rule reads the record, so a game played on either copy is the same game.
    pub fn redeal_known_tracked(&self, viewer: u8, rng: &mut Rng) -> Game {
        let v = viewer & 1;
        let o = 1 - v;
        let (mut d, mut kd, mut errors) = self.know_redeal(viewer, rng);
        for (z, zone) in kd.pos.iter_mut().enumerate() {
            for (p, facts) in zone[o as usize].iter_mut().enumerate() {
                if !(z == know_zi(KNOW_HAND) && p == v as usize) {
                    *facts = [NO_CARD; MAX_ZONE];
                }
            }
        }
        kd.rows.retain(|r| r.viewer == v);
        // The other player's facts on facedown cards are its own memory, as its floats are.
        kd.pile.retain(|f| f.viewer == v);
        kd.rest.retain(|f| f.viewer == v);
        // `viewer`'s hand is the same in the copy as in the game.
        errors += self.know_check(&mut kd, o, v);
        d.know = Know { on: true, errors, quiet: false, piles_done: 0, data: Some(Arc::new(kd)), top_cards: self.know.top_cards.clone() };
        d
    }

    /// `redeal_known`'s steps 1-7 but the last line: (the re-dealt copy, `viewer`'s checked knowledge in the game's
    /// record (the other player's rows and facts are there unchecked), the facts and floats dropped).
    fn know_redeal(&self, viewer: u8, rng: &mut Rng) -> (Game, KnowData, u32) {
        let v = viewer & 1;
        let mut kd = self.know.data.as_deref().cloned().unwrap_or_else(KnowData::new);
        let mut errors = 0u32;
        for p in 0..2u8 {
            // A faceup top card is seen (as `know_public_top` records it after every move).
            if let Some(t) = self.know_top_index(p) {
                let card = self.players[p as usize].deck[t];
                if kd.fact(KNOW_DECK, v, p, t) != card {
                    kd.consume(v, p, card, KNOW_DECK);
                    kd.set_fact(KNOW_DECK, v, p, t, card);
                }
            }
            errors += self.know_check(&mut kd, v, p);
        }
        let mut d = self.clone();
        d.random_hint = None;
        d.shuffle_hint = None;
        for p in 0..2u8 {
            errors += d.know_redeal_side(&kd, v, p, rng);
        }
        d.know_zero_stale();
        d.rng = Rng::new(rng.next_u64());
        (d, kd, errors)
    }

    /// Zero the slots past the length of each hand, deck and inkwell, in a re-dealt copy: they hold
    /// the real cards that last left those places (a drawn card stays in the deck's array), which
    /// no rule reads and the copy's player may not know. The piles' and `play_rest`'s stale slots
    /// are kept: the loop key (`loop_parts`, rule 6.1.10) hashes them, and a copy must refuse the
    /// free moves the game refuses.
    fn know_zero_stale(&mut self) {
        for pl in self.players.iter_mut() {
            let (h, d, k) = (pl.hand_len as usize, pl.deck_len as usize, pl.ink_len as usize);
            pl.hand[h..].fill(0);
            pl.hand_ser[h..].fill(0);
            pl.deck[d..].fill(0);
            pl.ink[k..].fill(0);
        }
    }

    /// Re-deal `p`'s cards that `v` doesn't know, in this copy (`redeal_known`). Returns the floats
    /// that couldn't be placed (none once `know_check` has passed).
    fn know_redeal_side(&mut self, kd: &KnowData, v: u8, p: u8, rng: &mut Rng) -> u32 {
        let pu = p as usize;
        let pl = self.players[pu];
        let top = self.know_top_index(p);
        let mut pos: Vec<KnowPos> = Vec::new();
        let mut pool: Vec<u16> = Vec::new();
        if v != p {
            for i in 0..pl.hand_len as usize {
                if kd.fact(KNOW_HAND, v, p, i) == NO_CARD {
                    pos.push(KnowPos::Hand(i as u8));
                    pool.push(pl.hand[i]);
                }
            }
        }
        for i in 0..pl.deck_len as usize {
            if kd.fact(KNOW_DECK, v, p, i) == NO_CARD && Some(i) != top {
                pos.push(KnowPos::Deck(i as u8));
                pool.push(pl.deck[i]);
            }
        }
        for i in 0..pl.ink_len as usize {
            if kd.fact(KNOW_INK, v, p, i) == NO_CARD {
                pos.push(KnowPos::Ink(i as u8));
                pool.push(pl.ink[i]);
            }
        }
        // Facedown cards under `p`'s permanents and in `p`'s Play zone out of play, but those `v` knows.
        for (at, card) in self.know_facedown(p) {
            if !self.know_pos_known(kd, v, p, at) {
                pos.push(at);
                pool.push(card);
            }
        }
        pool.sort_unstable();
        // Floats: every row. An owner's floats never name their own hand.
        let zones = if v != p { KNOW_ZONES } else { KNOW_ZONES & !KNOW_HAND };
        let mut floats: Vec<(u16, u8)> = kd.rows_of(v, p).map(|r| (r.card, r.mask & zones)).collect();
        let mut free: [Vec<usize>; 5] = Default::default();
        for (k, at) in pos.iter().enumerate() {
            free[know_zk(at.zone())].push(k);
        }
        let allowed = |m: u8| -> usize { KNOW_ZONE_LIST.iter().filter(|z| m & **z != 0).map(|z| free[know_zk(*z)].len()).sum() };
        floats.sort_by_key(|&(c, m)| (allowed(m), c, m));
        let mut need = [0usize; KNOW_MASKS];
        for &(_, m) in &floats {
            need[(m & KNOW_ZONES) as usize] += 1;
        }
        let mut assigned: Vec<u16> = vec![NO_CARD; pos.len()];
        let mut bad = 0u32;
        for &(card, mask) in &floats {
            need[(mask & KNOW_ZONES) as usize] -= 1;
            let Ok(at) = pool.binary_search(&card) else {
                bad += 1;
                continue;
            };
            let mut choices: Vec<usize> = Vec::new();
            for z in KNOW_ZONE_LIST {
                if mask & z == 0 || free[know_zk(z)].is_empty() {
                    continue;
                }
                let mut cap = [free[0].len(), free[1].len(), free[2].len(), free[3].len(), free[4].len()];
                cap[know_zk(z)] -= 1;
                if know_hall_ok(&need, cap) {
                    choices.extend(free[know_zk(z)].iter().copied());
                }
            }
            if choices.is_empty() {
                bad += 1;
                continue;
            }
            choices.sort_unstable();
            let k = choices[rng.gen_index(choices.len())];
            let z = know_zk(pos[k].zone());
            free[z].retain(|x| *x != k);
            assigned[k] = card;
            pool.remove(at);
        }
        rng.shuffle(&mut pool);
        let mut dealt = pool.into_iter();
        for a in assigned.iter_mut() {
            if *a == NO_CARD {
                *a = dealt.next().unwrap_or(0);
            }
        }
        // Write the dealt cards; every known card keeps its real position (and a hand card its trip).
        for (k, at) in pos.iter().enumerate() {
            let c = assigned[k];
            match *at {
                KnowPos::Hand(h) => {
                    self.players[pu].hand[h as usize] = c;
                    self.players[pu].hand_ser[h as usize] = 0;
                }
                KnowPos::Deck(i) => self.players[pu].deck[i as usize] = c,
                KnowPos::Ink(h) => self.players[pu].ink[h as usize] = c,
                KnowPos::Under(s, i) => self.slots[s as usize].under[i as usize] = c,
                KnowPos::Rest(i) => self.players[pu].play_rest[i as usize] = c,
            }
        }
        bad
    }

    /// Whether this game records what each player knows (`Know::on`).
    pub fn know_tracking(&self) -> bool {
        self.know.on
    }

    /// Switch knowledge tracking on or off; either way the record starts empty (a record kept
    /// while off would be stale). A search copy that doesn't need it saves its cost.
    pub fn set_know_tracking(&mut self, on: bool) {
        self.know = if on { Know::new() } else { Know::off() };
    }

    /// Facts and floats the real cards contradicted and that were dropped (principle 3; zero in
    /// every test). A `redeal_known` copy carries the count its re-deal found.
    pub fn know_errors(&self) -> u32 {
        self.know.errors
    }

    /// The card `viewer` knows is `from_top` cards below the top of `owner`'s deck, if any.
    pub fn know_deck_fact(&self, viewer: u8, owner: u8, from_top: u8) -> Option<u16> {
        let n = self.players[(owner & 1) as usize].deck_len as usize;
        let i = n.checked_sub(1 + from_top as usize)?;
        let f = self.know.data.as_ref()?.fact(KNOW_DECK, viewer & 1, owner & 1, i);
        (f != NO_CARD).then_some(f)
    }

    /// The card `viewer` knows is at index `index` of `owner`'s hand, if any.
    pub fn know_hand_fact(&self, viewer: u8, owner: u8, index: u8) -> Option<u16> {
        let f = self.know.data.as_ref()?.fact(KNOW_HAND, viewer & 1, owner & 1, index as usize);
        (f != NO_CARD && index < self.players[(owner & 1) as usize].hand_len).then_some(f)
    }

    /// The card `viewer` knows is at index `index` of `owner`'s inkwell, if any.
    pub fn know_ink_fact(&self, viewer: u8, owner: u8, index: u8) -> Option<u16> {
        let f = self.know.data.as_ref()?.fact(KNOW_INK, viewer & 1, owner & 1, index as usize);
        (f != NO_CARD && index < self.players[(owner & 1) as usize].ink_len).then_some(f)
    }

    /// The cards `viewer` knows are in `owner`'s hand (a multiset, sorted).
    pub fn know_hand_facts(&self, viewer: u8, owner: u8) -> Vec<u16> {
        let mut out: Vec<u16> = (0..self.hand_len(owner & 1)).filter_map(|i| self.know_hand_fact(viewer, owner, i)).collect();
        out.sort_unstable();
        out
    }

    /// The cards `viewer` knows are in `owner`'s inkwell (a multiset, sorted).
    pub fn know_ink_facts(&self, viewer: u8, owner: u8) -> Vec<u16> {
        let mut out: Vec<u16> = (0..self.ink_total(owner & 1)).filter_map(|i| self.know_ink_fact(viewer, owner, i)).collect();
        out.sort_unstable();
        out
    }

    /// `viewer`'s floats about `owner`'s cards: (card, zones), sorted. Facts have positions:
    /// `know_deck_fact`, `know_hand_fact`, `know_ink_fact`.
    pub fn know_floats(&self, viewer: u8, owner: u8) -> Vec<(u16, u8)> {
        let Some(kd) = self.know.data.as_ref() else { return Vec::new() };
        let mut out: Vec<(u16, u8)> = kd.rows_of(viewer & 1, owner & 1).map(|r| (r.card, r.mask)).collect();
        out.sort_unstable();
        out
    }

    /// The same as `know_floats`: every row of the record is a float.
    pub fn know_rows(&self, viewer: u8, owner: u8) -> Vec<(u16, u8)> {
        self.know_floats(viewer, owner)
    }

    /// The card `viewer` knows is facedown at `index` of the pile under the permanent in `slot`, if
    /// any.
    pub fn know_under_fact(&self, viewer: u8, slot: u8, index: u8) -> Option<u16> {
        let s = slot as usize;
        if s >= MAX_SLOTS || !self.occupied[s] || index >= self.slots[s].under_len {
            return None;
        }
        let f = self.know.data.as_ref()?.pile_fact(viewer & 1, slot, usize::from(index));
        (f != NO_CARD).then_some(f)
    }

    /// The card `viewer` knows is facedown at `index` of `owner`'s Play zone out of play
    /// (`play_rest`), if any.
    pub fn know_rest_fact(&self, viewer: u8, owner: u8, index: u8) -> Option<u16> {
        let f = self.know.data.as_ref()?.rest_fact(viewer & 1, owner & 1, usize::from(index));
        (f != NO_CARD && index < self.players[(owner & 1) as usize].play_rest_len).then_some(f)
    }

    /// The facedown cards `viewer` knows under `owner`'s permanents: (slot, index in its pile, card),
    /// sorted.
    pub fn know_under_facts(&self, viewer: u8, owner: u8) -> Vec<(u8, u8, u16)> {
        let Some(kd) = self.know.data.as_ref() else { return Vec::new() };
        let mut out: Vec<(u8, u8, u16)> = kd
            .pile
            .iter()
            .filter(|f| f.viewer == viewer & 1 && (f.slot as usize) < MAX_SLOTS && self.occupied[f.slot as usize] && self.slots[f.slot as usize].owner & 1 == owner & 1)
            .map(|f| (f.slot, f.index, f.card))
            .collect();
        out.sort_unstable();
        out
    }

    /// The facedown cards `viewer` knows in `owner`'s Play zone out of play: (index, card), sorted.
    pub fn know_rest_facts(&self, viewer: u8, owner: u8) -> Vec<(u8, u16)> {
        let Some(kd) = self.know.data.as_ref() else { return Vec::new() };
        let mut out: Vec<(u8, u16)> = kd.rest.iter().filter(|f| f.viewer == viewer & 1 && f.owner == owner & 1).map(|f| (f.index, f.card)).collect();
        out.sort_unstable();
        out
    }

    /// Everything `viewer` knows, in one canonical text (tests compare two of them).
    pub fn know_view(&self, viewer: u8) -> String {
        let mut out = String::new();
        for p in 0..2u8 {
            let deck: Vec<Option<u16>> = (0..self.deck_len(p)).map(|t| self.know_deck_fact(viewer, p, t)).collect();
            let hand: Vec<Option<u16>> = (0..self.hand_len(p)).map(|i| self.know_hand_fact(viewer, p, i)).collect();
            let ink: Vec<Option<u16>> = (0..self.ink_total(p)).map(|i| self.know_ink_fact(viewer, p, i)).collect();
            out.push_str(&format!(
                "p{p} deck {deck:?} hand {hand:?} ink {ink:?} under {:?} rest {:?} floats {:?}; ",
                self.know_under_facts(viewer, p),
                self.know_rest_facts(viewer, p),
                self.know_floats(viewer, p)
            ));
        }
        out
    }

    /// Test helper: which players know the `k`-th facedown card under `player`'s permanents (in the
    /// order `test_hidden_cards` lists them), bit `v` for player `v`. Such a card was seen before it
    /// went facedown; a twin game that replaces it (`test_replace_facedown`) contradicts what those
    /// players saw, and only the others' knowledge must not depend on it.
    pub fn test_facedown_knowers(&self, player: u8, k: usize) -> u8 {
        let Some(kd) = self.know.data.as_deref() else { return 0 };
        let p = player & 1;
        let Some((at, _)) = self.know_facedown(p).filter(|(at, _)| matches!(at, KnowPos::Under(..))).nth(k) else { return 0 };
        (0..2u8).filter(|&v| self.know_pos_known(kd, v, p, at)).fold(0, |m, v| m | (1 << v))
    }

    /// Every hidden card where it is, with the discard trips of the hands, the facedown marks and
    /// the engine's RNG: two re-dealt copies are the same deal when these match (tests).
    pub fn test_hidden_key(&self) -> String {
        let mut out = format!("{:?}", self.rng);
        for (p, pl) in self.players.iter().enumerate() {
            out.push_str(&format!(
                " p{p} hand {:?} ser {:?} deck {:?} ink {:?} rest {:?}/{:b}",
                &pl.hand[..pl.hand_len as usize],
                &pl.hand_ser[..pl.hand_len as usize],
                &pl.deck[..pl.deck_len as usize],
                &pl.ink[..pl.ink_len as usize],
                &pl.play_rest[..pl.play_rest_len as usize],
                pl.play_rest_down
            ));
        }
        for s in 0..MAX_SLOTS {
            if self.occupied[s] {
                let perm = &self.slots[s];
                out.push_str(&format!(" s{s} {:?}/{:b}", &perm.under[..perm.under_len as usize], perm.under_down));
            }
        }
        out
    }

    /// Test helper: permute the cards at the positions `viewer` doesn't know (as `redeal_known` lists
    /// them), each owner's among themselves: within each zone, or with `across` across all of them
    /// (hand, deck, inkwell, facedown cards). Hand positions of cards with a discard trip (`hand_ser`)
    /// stay. Returns whether the result still fits `viewer`'s knowledge (a cross-zone permutation may
    /// not: a float may tie a card to its zone); it always does within zones.
    pub fn test_permute_unknown(&mut self, viewer: u8, rng: &mut Rng, across: bool) -> bool {
        let v = viewer & 1;
        let kd = self.know.data.as_deref().cloned().unwrap_or_else(KnowData::new);
        for p in 0..2u8 {
            let pu = p as usize;
            let pl = self.players[pu];
            let top = self.know_top_index(p);
            let mut groups: Vec<Vec<KnowPos>> = vec![Vec::new(); 5];
            if v != p {
                for i in 0..pl.hand_len as usize {
                    if kd.fact(KNOW_HAND, v, p, i) == NO_CARD && pl.hand_ser[i] == 0 {
                        groups[0].push(KnowPos::Hand(i as u8));
                    }
                }
            }
            for i in 0..pl.deck_len as usize {
                if kd.fact(KNOW_DECK, v, p, i) == NO_CARD && Some(i) != top {
                    groups[1].push(KnowPos::Deck(i as u8));
                }
            }
            for i in 0..pl.ink_len as usize {
                if kd.fact(KNOW_INK, v, p, i) == NO_CARD {
                    groups[2].push(KnowPos::Ink(i as u8));
                }
            }
            // The facedown cards `v` doesn't know: under permanents, and in the Play zone out of play.
            for (at, _) in self.know_facedown(p) {
                if !self.know_pos_known(&kd, v, p, at) {
                    groups[if matches!(at, KnowPos::Under(..)) { 3 } else { 4 }].push(at);
                }
            }
            if across {
                let all: Vec<KnowPos> = groups.concat();
                groups = vec![all];
            }
            for g in groups {
                let mut cards: Vec<u16> = g.iter().map(|at| self.know_card_at(p, *at)).collect();
                rng.shuffle(&mut cards);
                for (at, c) in g.iter().zip(cards) {
                    self.know_set_card_at(p, *at, c);
                }
            }
        }
        let mut probe = kd;
        (0..2u8).all(|p| self.know_check(&mut probe, v, p) == 0)
    }

    /// `viewer`'s knowledge in this game checked against the cards of `other` (another game with the
    /// same zone sizes, a re-dealt copy): how many facts and floats it contradicts (tests: a re-deal
    /// must fit what its viewer knows).
    pub fn know_fits(&self, other: &Game, viewer: u8) -> u32 {
        let mut kd = self.know.data.as_deref().cloned().unwrap_or_else(KnowData::new);
        (0..2u8).map(|p| other.know_check(&mut kd, viewer & 1, p)).sum()
    }

    /// The player answering the pending decision, when that answer is private: the other player
    /// doesn't see which answer was given (a look stage whose cards aren't revealed, an unrevealed
    /// card put from a hand into a deck or an inkwell, a card returned from an inkwell). Two answers
    /// that leave the same public position must then leave the other player's knowledge the same
    /// (test 4, choice independence). `None` for every other decision.
    pub fn test_private_choice(&self) -> Option<u8> {
        if self.pending != Pending::Look {
            return None;
        }
        let chooser = self.frame.lk_who & 1;
        let current = self.rv_current();
        let kind = current.map(|(op, _)| op.kind);
        let spec = current.map(|(_, spec)| spec);
        // Putting a looked-at card on the top or the bottom (`RV_PLACE`, "either") is an action the
        // other player sees, so those answers are told apart; which card goes is what is private.
        let private = match self.frame.lk_stage {
            RV_PART_INK | RV_PART_TOP | RV_SEARCH | RV_INK_TAKE | ZH_BOTTOM => true,
            LK_REST => spec.is_some_and(|s| self.frame.lk_flags & LKF_REST_BOTTOM != 0 || s.rest != 2),
            LK_TAKE => spec.is_some_and(|s| !s.reveal),
            RV_TAKE => spec.is_some_and(|s| matches!(s.dest, 3 | 4) || (s.dest == 1 && !s.reveal_take)),
            RV_ORDER => kind != Some(OpKind::RevealMany) && spec.is_some_and(|s| s.rest != 5),
            ZC_CARD => spec.is_some_and(|s| s.zc_zone == 1 && s.zc_dest != 5 && !(s.zc_dest == 2 && s.zc_faceup)),
            ZT_PICK => spec.is_some_and(|s| s.zc_zone == 1 && s.zc_dest != 5),
            _ => false,
        };
        private.then_some(chooser)
    }

    /// Test helper: the `k`-th facedown card under `player`'s permanents (in the order
    /// `test_hidden_cards` lists them) becomes `card`; returns the card it was. For twin games that
    /// differ only in a card nobody may look at (8.4.2).
    pub fn test_replace_facedown(&mut self, player: u8, k: usize, card: u16) -> Option<u16> {
        let p = player & 1;
        let mut seen = 0usize;
        for s in 0..MAX_SLOTS {
            if !self.occupied[s] || self.slots[s].owner != p {
                continue;
            }
            for i in 0..(self.slots[s].under_len as usize).min(64) {
                if self.slots[s].under_down & (1u64 << i) != 0 {
                    if seen == k {
                        return Some(std::mem::replace(&mut self.slots[s].under[i], card));
                    }
                    seen += 1;
                }
            }
        }
        None
    }

    /// A player's hidden cards (tests): hand, deck (bottom card first), inkwell, the facedown cards
    /// under their permanents (slot by slot, in pile order), their facedown `play_rest` cards.
    pub fn test_hidden_cards(&self, player: u8) -> [Vec<u16>; 5] {
        let p = player & 1;
        let pl = &self.players[p as usize];
        let mut under = Vec::new();
        for s in 0..MAX_SLOTS {
            if self.occupied[s] && self.slots[s].owner == p {
                let perm = &self.slots[s];
                for i in 0..(perm.under_len as usize).min(64) {
                    if perm.under_down & (1u64 << i) != 0 {
                        under.push(perm.under[i]);
                    }
                }
            }
        }
        let rest = (0..(pl.play_rest_len as usize).min(64)).filter(|i| pl.play_rest_down & (1u64 << i) != 0).map(|i| pl.play_rest[i]).collect();
        [pl.hand[..pl.hand_len as usize].to_vec(), pl.deck[..pl.deck_len as usize].to_vec(), pl.ink[..pl.ink_len as usize].to_vec(), under, rest]
    }

    /// The player whose hand card a pending `Choose(i)` shows without moving it, `i` being its hand
    /// index (Rapunzel - Outgoing Artist: "reveal a character card in your hand", `RV_NP_HAND`), and
    /// `None` for every other decision. Tests that pair two games whose hands differ in order answer
    /// it with a copy of the same card.
    pub fn test_hand_reveal_choice(&self) -> Option<u8> {
        (self.pending == Pending::Look && self.frame.lk_stage == RV_NP_HAND).then_some(self.frame.controller & 1)
    }

    /// Test helper: `player` rearranges their hand, as a player may at any time (7.3.2). Its cards,
    /// each with its discard trip (`hand_ser`), go into an order drawn from `rng`, and every fact on
    /// that hand moves with its card, so each viewer still knows the same cards. False, with nothing
    /// changed, for a hand of fewer than 2 cards. For twin games that differ only in a hand's order.
    pub fn test_shuffle_hand(&mut self, player: u8, rng: &mut Rng) -> bool {
        let p = (player & 1) as usize;
        let n = self.players[p].hand_len as usize;
        if n < 2 {
            return false;
        }
        let mut order: Vec<usize> = (0..n).collect();
        rng.shuffle(&mut order);
        // Index k now holds the card that was at index order[k].
        let old = self.players[p];
        for (k, &from) in order.iter().enumerate() {
            self.players[p].hand[k] = old.hand[from];
            self.players[p].hand_ser[k] = old.hand_ser[from];
        }
        if self.know.data.is_some() {
            let kd = self.kd();
            for v in 0..2 {
                let facts = kd.pos[know_zi(KNOW_HAND)][v][p];
                for (k, &from) in order.iter().enumerate() {
                    kd.pos[know_zi(KNOW_HAND)][v][p][k] = facts[from];
                }
            }
        }
        true
    }

    /// A player's hand with each card's discard trip (`Player::hand_ser`), in hand order (tests).
    pub fn test_hand_with_sers(&self, player: u8) -> Vec<(u16, u16)> {
        let pl = &self.players[(player & 1) as usize];
        (0..pl.hand_len as usize).map(|i| (pl.hand[i], pl.hand_ser[i])).collect()
    }

    fn know_card_at(&self, p: u8, at: KnowPos) -> u16 {
        let pl = &self.players[p as usize];
        match at {
            KnowPos::Hand(i) => pl.hand[i as usize],
            KnowPos::Deck(i) => pl.deck[i as usize],
            KnowPos::Ink(i) => pl.ink[i as usize],
            KnowPos::Under(s, i) => self.slots[s as usize].under[i as usize],
            KnowPos::Rest(i) => pl.play_rest[i as usize],
        }
    }

    fn know_set_card_at(&mut self, p: u8, at: KnowPos, card: u16) {
        let pl = &mut self.players[p as usize];
        match at {
            KnowPos::Hand(i) => pl.hand[i as usize] = card,
            KnowPos::Deck(i) => pl.deck[i as usize] = card,
            KnowPos::Ink(i) => pl.ink[i as usize] = card,
            KnowPos::Under(s, i) => self.slots[s as usize].under[i as usize] = card,
            KnowPos::Rest(i) => pl.play_rest[i as usize] = card,
        }
    }
}
