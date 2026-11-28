//! CardNet's observation (crate::cardnet::obs, docs/CARDNET.md 2, contract v3: picks in order with roles, pending keywords,
//! remembered facedown cards).
//!
//! * One test per row of the information checklist (`row_*`, in the checklist's order): two positions that differ in
//!   that fact give observations that differ where the checklist says; where the two positions differ in that fact
//!   alone, the observations differ nowhere else (`diff` names every scalar, entity field, zone and list that differs).
//! * Thresholds card conditions read (Alex, Nov 23: four songs in the discard against five, 2 or more other characters,
//!   2 or more cards put into the discard this turn).
//! * Hidden information: positions that differ only in what the mover can't know (where its unseen cards are, the
//!   opponent's unknown hand cards, any deck's unknown order) give identical observations, on random Core games and by
//!   hand; a known top card and the turn's inks, which the mover saw, do change them.
//! * The pending abilities' index into the card token table, determinism, every card a token-table row, the champion's
//!   numbers bit for bit, the moves' codes, numbers and entities.
//! * `speed` (ignored): observations per second next to `Encoder::position`'s on the same positions.

use std::collections::BTreeSet;
use std::sync::OnceLock;
use std::time::Instant;

use lorcana_engine::choice::{CTX_AMOUNT, CTX_BAG, CTX_DECK_ORDER, CTX_MAY, CTX_PLAYER, CTX_TARGET_HARM, CTX_TARGET_HELP, CTX_TARGET_OTHER};
use lorcana_engine::*;
use lorcana_planner::az::{move_codes, move_dim, move_features, parity_codes, perm_slots, CTX, EXTRAS, KINDS, MOVES_V4, MOVES_V5};
use lorcana_planner::cardnet::model::{CardNet, CardNetConfig, CardNetEval};
use lorcana_planner::cardnet::obs::*;
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::cardnet::{
    keyword_index, move_nums, CardIx, Entity, Obs, Pick, ENTITY_DYN_NAMES, KEYWORDS, KZ_ALL, KZ_DECK, KZ_HAND, KZ_INK, KZ_PLAY_REST,
    KZ_UNDER, NO_ABILITY, NO_CARD, NO_ENTITY, NO_KEYWORD, NO_POSITION, PICK_ROLES, ZONE_NAMES,
};
use lorcana_planner::encode::{evidence_names, Encoder, SCALAR_NAMES as V4_SCALARS};
use lorcana_planner::schema::schema_id;
use serde_json::Value;

const CORE_POOL: &str = include_str!("../../../data/core_pool.txt");
const V4_JSON: &str = include_str!("../data/encoder-v4.json");
const V4_BIN: &[u8] = include_bytes!("../data/encoder-v4.bin");
/// The filler of the hand-made positions' decks: a vanilla character no test reads.
const FILL: &str = "Big Nose - Lovesick Poet";
/// `LabEffect::trigger` codes by name (crates/engine/src/lab.rs `TR_*`, as `LabCatalog::push_effect` reads them).
const TRIGGERS: [&str; 6] = ["played", "action", "activate", "leaves", "played_or_leaves", "event"];
/// `LabStatic::kind` codes by name (crates/engine/src/lab.rs `push_static`), 0 for none.
const STATICS: [&str; 21] = ["", "continuous", "payment_modifier", "entry", "cannot_ready_hand_at_least", "ink_permission",
                             "underdog_discount", "shift_discount", "rule_modifier", "play_rule", "move_payment",
                             "banish_replacement", "ink_entry", "ink_drop_replacement", "shift_mode", "shift_option",
                             "challenge_damage_stat", "first_damage_prevention", "action_tax", "target_requirement",
                             "named_ability_loss"];

fn enc() -> &'static Encoder {
    static E: OnceLock<Encoder> = OnceLock::new();
    E.get_or_init(Encoder::v4)
}

fn tokens() -> &'static CardTokens {
    static T: OnceLock<CardTokens> = OnceLock::new();
    T.get_or_init(CardTokens::builtin)
}

fn ob() -> &'static Observer<'static> {
    static O: OnceLock<Observer<'static>> = OnceLock::new();
    O.get_or_init(|| Observer::new(enc(), tokens()))
}

fn observe(g: &Game, me: u8) -> Obs {
    ob().observe(g, me)
}

/// A CardNet of the design's sizes on the built-in card token table, its output layers and biases drawn nonzero (a
/// fresh network's value is exactly 0), with its inference tables: to see whether two observations reach the network
/// as different inputs.
fn probe_net() -> &'static (CardNet, CardNetEval) {
    static P: OnceLock<(CardNet, CardNetEval)> = OnceLock::new();
    P.get_or_init(|| {
        let mut net = CardNet::init(CardNetConfig::new(N_SCALARS, tokens().vocabulary.len(), false, 3), tokens()).expect("a network");
        let mut r = Rng::new(9);
        for name in ["wv", "bv", "wp", "bp", "b1", "b2", "be", "bknown", "bpend", "bpick", "ba", "bc"] {
            for x in net.array_mut(name) {
                *x = ((r.next_u64() >> 11) as f64 / (1u64 << 53) as f64 * 0.4 - 0.2) as f32;
            }
        }
        let eval = net.evaluator(tokens()).expect("the tables");
        (net, eval)
    })
}

/// The probe network's value of `o`, seat `me`'s observation of `g`, with `g`'s moves.
fn net_value(g: &Game, me: u8, o: &Obs) -> f32 {
    let moves: Vec<_> = ob().moves(g, me, false).into_iter().map(|(_, _, m)| m).collect();
    probe_net().1.evaluate(o, &moves).0
}

fn card(name: &str) -> u16 {
    db().get(name).unwrap_or_else(|| panic!("no card {name}"))
}

fn ix(name: &str) -> CardIx {
    ob().card_ix(card(name))
}

fn si(name: &str) -> usize {
    SCALAR_NAMES.iter().position(|n| *n == name).unwrap_or_else(|| panic!("no scalar {name}"))
}

fn sc(o: &Obs, name: &str) -> f32 {
    o.scalars[si(name)]
}

fn zone<'o>(o: &'o Obs, name: &str) -> &'o [CardIx] {
    &o.zones[ZONE_NAMES.iter().position(|n| *n == name).unwrap_or_else(|| panic!("no zone {name}"))]
}

fn dv(e: &Entity, name: &str) -> f32 {
    e.dyn_[ENTITY_DYN_NAMES.iter().position(|n| *n == name).unwrap_or_else(|| panic!("no entity number {name}"))]
}

/// `known`'s entries as (card, mine, zones, position).
fn known(o: &Obs) -> Vec<(CardIx, bool, u8, u8)> {
    o.known.iter().map(|k| (k.card, k.mine, k.zones, k.position)).collect()
}

/// Where two observations differ: each scalar by name; `entities` when there are not as many, else each entity's
/// field (`e{i}.card`, `e{i}.at`, `e{i}.mine`, `e{i}.under_cards`, `e{i}.{ENTITY_DYN_NAMES}`); each zone (`zone
/// {name}`); `known`, `pending`, `resolving`, `picked`.
fn diff(a: &Obs, b: &Obs) -> BTreeSet<String> {
    let mut d = BTreeSet::new();
    for (i, n) in SCALAR_NAMES.iter().enumerate() {
        if a.scalars[i].to_bits() != b.scalars[i].to_bits() {
            d.insert(n.to_string());
        }
    }
    if a.entities.len() != b.entities.len() {
        d.insert("entities".to_string());
    } else {
        for (i, (x, y)) in a.entities.iter().zip(&b.entities).enumerate() {
            if x.card != y.card {
                d.insert(format!("e{i}.card"));
            }
            if x.at != y.at {
                d.insert(format!("e{i}.at"));
            }
            if x.mine != y.mine {
                d.insert(format!("e{i}.mine"));
            }
            if x.under != y.under {
                d.insert(format!("e{i}.under_cards"));
            }
            for (k, n) in ENTITY_DYN_NAMES.iter().enumerate() {
                if x.dyn_[k].to_bits() != y.dyn_[k].to_bits() {
                    d.insert(format!("e{i}.{n}"));
                }
            }
        }
    }
    for (z, n) in ZONE_NAMES.iter().enumerate() {
        if a.zones[z] != b.zones[z] {
            d.insert(format!("zone {n}"));
        }
    }
    for (name, same) in [("known", a.known == b.known), ("pending", a.pending == b.pending), ("resolving", a.resolving == b.resolving),
                         ("picked", a.picked == b.picked)] {
        if !same {
            d.insert(name.to_string());
        }
    }
    d
}

fn set(items: &[&str]) -> BTreeSet<String> {
    items.iter().map(|s| s.to_string()).collect()
}

/// Seat 0's main phase on turn 1, decks of 30 `FILL`, these hands, nothing in play, no ink.
fn table(hands: [&[u16]; 2]) -> Game {
    let deck = vec![card(FILL); 30];
    table_with([&deck, &deck], hands)
}

fn table_with(decks: [&[u16]; 2], hands: [&[u16]; 2]) -> Game {
    let mut g = Game::from_setup(db(), decks, hands, 0);
    g.test_main(0);
    g
}

/// Answers every decision with its first move until the active player may make a free move again.
fn settle(g: &mut Game) {
    for _ in 0..200 {
        if g.is_settled() {
            return;
        }
        let m = g.legal().as_slice()[0];
        g.apply(m);
    }
    panic!("the position didn't settle");
}

fn find(g: &Game, f: impl Fn(&Move) -> bool) -> Move {
    *g.legal().as_slice().iter().find(|m| f(m)).unwrap_or_else(|| panic!("no such move among {:?}", g.legal().as_slice()))
}

fn cast(hand: u8) -> impl Fn(&Move) -> bool {
    move |m| matches!(m, Move::Play { hand: h, how: How::Cast { exerted: false } } if *h == hand)
}

fn core_pool() -> Vec<u16> {
    let db = db();
    let mut out: Vec<u16> = CORE_POOL
        .lines()
        .map(str::trim)
        .filter(|l| !l.is_empty())
        .filter_map(|name| db.get(name))
        .filter(|&id| db.cards[id as usize].implemented && db.cards[id as usize].inks != 0)
        .collect();
    out.sort_unstable();
    out.dedup();
    out
}

/// Two inks, 60 cards from four copies of each pool card of those inks (as tests/encode_evidence2.rs).
fn random_deck(pool: &[u16], rng: &mut Rng) -> Vec<u16> {
    let db = db();
    loop {
        let a = rng.gen_index(6) as u8;
        let mut b = rng.gen_index(5) as u8;
        if b >= a {
            b += 1;
        }
        let colors = (1u8 << a) | (1u8 << b);
        let cards: Vec<u16> = pool.iter().copied().filter(|&c| db.cards[c as usize].inks & !colors == 0).collect();
        if cards.len() < 15 {
            continue;
        }
        let mut copies: Vec<u16> = cards.iter().flat_map(|&c| std::iter::repeat(c).take(4)).collect();
        rng.shuffle(&mut copies);
        copies.truncate(60);
        return copies;
    }
}

/// Random Core games (both opening kinds, random legal moves): `f(game, game number, step)` at every position with two
/// or more legal moves.
fn each_decision(games: u64, seed: u64, steps: usize, f: impl FnMut(&Game, u64, usize)) {
    let pool = core_pool();
    each_decision_with(games, seed, steps, |rng| random_deck(&pool, rng), f);
}

/// Cards that put cards facedown under permanents (Boost, put-under, take-under), move stacks into hidden zones, leave
/// a pile in a Play zone out of play (Temporary Shift), make a deck's top card faceup (so a Boosted top card is known),
/// a Support character and a card that moves damage between chosen characters, with a few plain characters (as
/// crates/engine/tests/knowledge_observed.rs's facedown pool).
const FACEDOWN_POOL: &[&str] = &[
    "Pete - Ghost of Christmas Future", "Simba - King in the Making", "Alice - Well-Read Whisper", "Bambi - Ethereal Fawn",
    "Kanga - Peaceful Gatherer", "Megara - Secret Keeper", "Scar - Eerily Prepared", "Ursula - Whisper of Vanessa",
    "Wreck-It Ralph - Raging Wrecker", "Kristoff - Mining the Ruins", "Blessed Bagpipes", "Duckworth - Ghost Butler",
    "Emily Quackfaster - Level-Headed Librarian", "Lonely Grave", "Mickey Mouse - Bob Cratchit", "Morty Fieldmouse - Tiny Tim",
    "Recovered Page", "Scrooge McDuck - Reformed Ebenezer", "Minnie Mouse - Mrs. Cratchit",
    "Graveyard of Christmas Future - Lonely Resting Place", "Roo - Little Helper", "Roz - Always Watching", "Kevin - Flightless Bird",
    "The Family Scattered", "Mother Knows Best", "Come Out and Fight!", "Visiting Christmas Past", "Meilin Lee - Superficially Obedient",
    "Meilin Lee - Popular Red Panda", "Agustin Madrigal - Exceptionally Kind", "Mim's Malice", "Olaf - Friendly Snowman",
    "Pepita - Sweet Kitty",
];

/// 60 cards from `names`, at most four copies of a card.
fn pool_deck(names: &[&str], rng: &mut Rng) -> Vec<u16> {
    let ids: Vec<u16> = names.iter().map(|n| card(n)).collect();
    let mut deck: Vec<u16> = Vec::with_capacity(60);
    while deck.len() < 60 {
        let c = ids[rng.gen_index(ids.len())];
        if deck.iter().filter(|x| **x == c).count() < 4 {
            deck.push(c);
        }
    }
    deck
}

/// `each_decision` with decks drawn by `deck`.
fn each_decision_with(games: u64, seed: u64, steps: usize, deck: impl Fn(&mut Rng) -> Vec<u16>, mut f: impl FnMut(&Game, u64, usize)) {
    for k in 0..games {
        let mut rng = Rng::new(seed + k);
        let (a, b) = (deck(&mut rng), deck(&mut rng));
        let opening = if k % 2 == 0 { Opening::Keep } else { Opening::Mulligan };
        let mut g = Game::begin(db(), &a, &b, seed + k, opening);
        for step in 0..steps {
            if g.outcome() != Outcome::Ongoing {
                break;
            }
            let legal = g.legal();
            if legal.len > 1 {
                f(&g, k, step);
            }
            g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
        }
    }
}

/// The ability of `pending` (the engine's reading) checked against the card token table: its program is that card's own
/// effect at that index, and the token bag there is that effect's (its trigger). A Temporary Shift's delayed return
/// (no program) is its card's Temporary Shift static, a `shift_mode` static of the Temporary variant, and a Shift
/// keyword's ability. False for an ability with no index.
fn check_ability(p: &CardnetPending, what: &str) -> bool {
    if let (Some(c), None, Some(a)) = (p.card, p.effect, p.ability) {
        let db = db();
        let lc = &db.lab.cards[db.cards[c as usize].lab_ix as usize];
        assert!(a >= lc.n_effects && a < lc.n_effects + lc.n_statics, "{what}: ability {a} of no program is no static of the card");
        let row = ob().card_ix(c) as usize;
        let bag = &tokens().abilities[row][a as usize];
        let has = |tok: &str| bag.iter().any(|&t| tokens().vocabulary[t as usize] == tok);
        assert!(has("static=shift_mode") && has("temporary=true"), "{what}: {} ability {a} is no Temporary Shift", tokens().labels[row]);
        assert_eq!(p.keyword, Some("Shift"), "{what}: a Temporary Shift's return is a Shift keyword's ability");
        return true;
    }
    let (Some(c), Some(e), Some(a)) = (p.card, p.effect, p.ability) else { return false };
    let db = db();
    let lc = &db.lab.cards[db.cards[c as usize].lab_ix as usize];
    assert_eq!(e, lc.effects + u16::from(a), "{what}: the ability index isn't the card's own effect");
    let row = ob().card_ix(c) as usize;
    let want = format!("trigger={}", TRIGGERS[db.lab.effects[e as usize].trigger as usize]);
    let bag = &tokens().abilities[row][a as usize];
    assert!(bag.iter().any(|&t| tokens().vocabulary[t as usize] == want), "{what}: {} ability {a} has no {want}", tokens().labels[row]);
    true
}

// ------------------------------------------------------------------------------------------- the checklist's rows

/// Lore, turn, who started, whose turn, step: scalars.
#[test]
fn row_lore_turn_starter_whose_turn_step() {
    let base = table([&[], &[]]);
    let o = observe(&base, 0);
    assert_eq!(sc(&o, "step:main"), 1.0);
    assert_eq!(sc(&o, "went_first"), 1.0);
    assert_eq!(sc(&o, "turn_ended"), 0.0);

    let mut g = base.clone();
    g.test_lore(0, 5);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["lore_me", "lore_diff"]), "lore");
    let mut g = base.clone();
    g.test_lore(1, 7);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["lore_opp", "lore_diff"]), "the opponent's lore");

    // Whose turn: seat 1's main phase instead (also whose inks are left this turn).
    let mut g = base.clone();
    g.test_main(1);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["turn_ended", "rules_me:inks_left", "rules_opp:inks_left"]), "whose turn");

    // Who started.
    let deck = vec![card(FILL); 30];
    let g = table_with([&deck, &deck], [&[], &[]]);
    let mut h = Game::from_setup(db(), [&deck, &deck], [&[], &[]], 1);
    h.test_main(0);
    assert_eq!(diff(&observe(&g, 0), &observe(&h, 0)), set(&["went_first"]), "who started");

    // The turn: two turns later.
    let mut g = base.clone();
    for _ in 0..2 {
        g.apply(Move::EndTurn);
        settle(&mut g);
    }
    assert_eq!(g.to_move(), 0);
    let d = diff(&o, &observe(&g, 0));
    assert!(d.contains("turn"), "{d:?}");

    // The step: the opening's mulligan decision, then the main phase.
    let hand = vec![card(FILL); 7];
    let mut g = Game::from_setup_opening(db(), [&deck, &deck], [&hand, &hand], 0, Opening::Mulligan);
    let o1 = observe(&g, 0);
    assert_eq!((sc(&o1, "step:mulligan"), sc(&o1, "step:main")), (1.0, 0.0));
    g.apply(Move::Mulligan(0));
    g.apply(Move::Mulligan(0));
    settle(&mut g);
    let o2 = observe(&g, 0);
    assert_eq!((sc(&o2, "step:mulligan"), sc(&o2, "step:main")), (0.0, 1.0));
    assert!(diff(&o1, &o2).is_superset(&set(&["step:mulligan", "step:main"])));
}

/// Inkwell size, ready ink, ink drops banked: scalars.
#[test]
fn row_inkwell_ready_ink_and_drops() {
    let meeko = card("Meeko - Lucky Raccoon");
    let mut a = table([&[], &[]]);
    a.test_ink(0, 3);
    let mut b = table([&[], &[]]);
    b.test_ink(0, 4);
    // One more card in the inkwell, which seat 0 never saw (a test's ink): it is among its unseen cards.
    assert_eq!(diff(&observe(&a, 0), &observe(&b, 0)), set(&["ink_me", "ready_ink_me", "zone:unseen_me", "zone unseen_me"]), "inkwell size");
    let mut c = table([&[], &[]]);
    c.test_ink(1, 2);
    assert_eq!(diff(&observe(&table([&[], &[]]), 0), &observe(&c, 0)),
               set(&["ink_opp", "ready_ink_opp", "zone:unseen_opp", "zone unseen_opp"]), "the opponent's inkwell");

    // Ready ink: Meeko cast for 1 against Meeko put in play by a test, both with 3 ink.
    let mut cast_it = table([&[meeko], &[]]);
    cast_it.test_ink(0, 3);
    cast_it.apply(find(&cast_it, cast(0)));
    settle(&mut cast_it);
    let mut placed = table([&[], &[]]);
    placed.test_ink(0, 3);
    placed.test_spawn(0, meeko, false, true).unwrap();
    let d = diff(&observe(&placed, 0), &observe(&cast_it, 0));
    assert!(d.contains("ready_ink_me"), "{d:?}");
    assert!(d.is_subset(&set(&["ready_ink_me", "turn_me:played_character"])), "{d:?}");

    // Drops.
    let mut g = a.clone();
    g.test_drops(0, 2);
    assert_eq!(diff(&observe(&a, 0), &observe(&g, 0)), set(&["ev:drops_me"]));
    let mut g = a.clone();
    g.test_drops(1, 1);
    assert_eq!(diff(&observe(&a, 0), &observe(&g, 0)), set(&["ev:drops_opp"]));
}

/// Hand, deck, discard, inkwell and facedown-under sizes, both players: scalars.
#[test]
fn row_sizes_both_players() {
    let base = table([&[], &[]]);
    let o = observe(&base, 0);
    let pepita = card("Pepita - Sweet Kitty");
    // An opponent's hand card seat 0 doesn't know: only the size and the opponent's unseen cards.
    let mut g = base.clone();
    g.test_hand(1, pepita);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["hand_opp", "zone:unseen_opp", "zone unseen_opp"]));
    let mut g = base.clone();
    g.test_discard(1, pepita);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["discard_opp", "zone:discard_opp", "zone discard_opp"]));
    let mut g = base.clone();
    g.test_discard(0, pepita);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["discard_me", "zone:discard_me", "zone discard_me"]));
    // Deck sizes: one card fewer in each deck.
    let deck = vec![card(FILL); 30];
    let short = vec![card(FILL); 29];
    let g = table_with([&short, &deck], [&[], &[]]);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["deck_me", "zone:unseen_me", "zone unseen_me"]));
    let g = table_with([&deck, &short], [&[], &[]]);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["deck_opp", "zone:unseen_opp", "zone unseen_opp"]));
    // Facedown cards under a permanent, either side: the count, not the card (it stays among its owner's unseen cards).
    for (owner, name) in [(0u8, "facedown_me"), (1, "facedown_opp")] {
        let mut a = base.clone();
        let s = a.test_spawn(owner, card("Meeko - Lucky Raccoon"), false, false).unwrap();
        let mut b = a.clone();
        b.test_put_under(s, 2);
        let (oa, obb) = (observe(&a, 0), observe(&b, 0));
        let deck = if owner == 0 { "deck_me" } else { "deck_opp" };
        assert_eq!(diff(&oa, &obb), set(&["e0.under", "e0.under_facedown", deck, name]), "{name}");
        assert_eq!(sc(&obb, name), 0.2);
    }
}

/// Mulligan counts: scalars (the engine's bookkeeping); and the first turn's history still holds the opening's draws.
#[test]
fn row_mulligan_counts() {
    let deck = vec![card(FILL); 30];
    let hand = vec![card(FILL); 7];
    let first_main = |m0: u8, m1: u8| -> Game {
        let mut g = Game::from_setup_opening(db(), [&deck, &deck], [&hand, &hand], 0, Opening::Mulligan);
        g.apply(Move::Mulligan(m0));
        g.apply(Move::Mulligan(m1));
        settle(&mut g);
        assert_eq!(g.to_move(), 0);
        g
    };
    let (keep, two) = (observe(&first_main(0, 0), 0), first_main(0, 0b11));
    let o2 = observe(&two, 0);
    assert_eq!(diff(&keep, &o2), set(&["mulligan_opp", "turn_opp:drew"]));
    assert_eq!((sc(&o2, "mulligan_opp"), sc(&o2, "mulligan_me")), (0.4, 0.0));
    assert_eq!(sc(&observe(&two, 1), "mulligan_me"), 0.4, "the seat that put two back");
    assert_eq!((sc(&keep, "turn_opp:drew"), sc(&o2, "turn_opp:drew")), ((7.0f64 / 5.0) as f32, (9.0f64 / 5.0) as f32));
    // The count alone: the same position with the bookkeeping forgotten.
    let mut bare = two.clone();
    bare.test_clear_cardnet_book();
    assert_eq!(diff(&o2, &observe(&bare, 0)), set(&["mulligan_opp"]));
    // Seat 0's own mulligan: its count, and the cards it put back, which it remembers in its deck (`known` floats).
    let own = observe(&first_main(0b111, 0), 0);
    assert_eq!(sc(&own, "mulligan_me"), 0.6);
    assert_eq!(known(&own).iter().filter(|k| k.1 && k.2 == KZ_DECK && k.3 == NO_POSITION).count(), 3, "{:?}", known(&own));
}

/// Every card's full text (the card reader): each card in the observation is its row of the card token table; and
/// which permanent carries which card (entities): two characters with the same stats and the same champion vector
/// differ only in the entity's card.
#[test]
fn row_every_card_and_which_permanent_carries_it() {
    let (meeko, olaf, pepita) = (card("Meeko - Lucky Raccoon"), card("Olaf - Friendly Snowman"), card("Pepita - Sweet Kitty"));
    let mut a = table([&[], &[]]);
    a.test_spawn(0, meeko, false, false).unwrap();
    a.test_spawn(1, pepita, false, false).unwrap();
    let mut b = table([&[], &[]]);
    b.test_spawn(0, olaf, false, false).unwrap();
    b.test_spawn(1, pepita, false, false).unwrap();
    let (oa, obb) = (observe(&a, 0), observe(&b, 0));
    assert_eq!(diff(&oa, &obb), set(&["e0.card"]));
    assert_eq!((oa.entities[0].card, oa.entities[0].mine), (ix("Meeko - Lucky Raccoon"), true));
    assert_eq!((obb.entities[0].card, obb.entities[0].mine), (ix("Olaf - Friendly Snowman"), true));
    assert_eq!((oa.entities[1].card, oa.entities[1].mine), (ix("Pepita - Sweet Kitty"), false));
    // The champion's position can't tell them apart: the same stats and the same card vector.
    let (mut xa, mut xb) = (vec![0f32; enc().dim()], vec![0f32; enc().dim()]);
    enc().position(&a, 0, &mut xa);
    enc().position(&b, 0, &mut xb);
    assert_eq!(xa, xb, "the champion's encoder tells Meeko from Olaf (the test needs a pair it can't)");

    // The card's whole text is its token-table row: Prince Phillip's "banish all opposing damaged characters".
    let phillip = card("Prince Phillip - Vanquisher of Foes");
    let mut g = table([&[], &[]]);
    g.test_spawn(1, phillip, false, false).unwrap();
    let o = observe(&g, 0);
    let i = o.entities[0].card as usize;
    assert_eq!(tokens().labels[i], "Prince Phillip - Vanquisher of Foes");
    let toks: Vec<&str> = tokens().abilities[i].iter().flatten().map(|&t| tokens().vocabulary[t as usize].as_str()).collect();
    assert!(toks.contains(&"op:batch_banish.selector.state=damaged"), "{toks:?}");
    // Every catalog card has its row: every encoder row, and every card of the Core pool (the engine's database also
    // holds cards outside the pinned catalog, which no Core game deals: those are NO_CARD).
    assert_eq!(ob().coverage().1, 0, "encoder rows without a token row");
    let reached: BTreeSet<CardIx> = (0..db().cards.len()).map(|c| ob().card_ix(c as u16)).filter(|&r| r != NO_CARD).collect();
    assert_eq!(reached.len(), tokens().len(), "token rows no engine card reaches");
    for &c in &core_pool() {
        let r = ob().card_ix(c) as usize;
        assert!(r < tokens().len());
        assert_eq!(tokens().labels[r], db().cards[c as usize].full_name);
    }
}

/// A pending ability's `ability` is its index in the card token table's `abilities`: for every Core card, the table
/// holds its program's effects in order, then its statics, as the engine's catalog does (the same trigger and static
/// kind at every index).
#[test]
fn the_ability_index_is_the_token_tables() {
    let db = db();
    let (mut effects, mut statics) = (0usize, 0usize);
    for &c in &core_pool() {
        let def = &db.cards[c as usize];
        assert!(def.lab_ix != u16::MAX, "{} has no program", def.full_name);
        let lc = &db.lab.cards[def.lab_ix as usize];
        let row = ob().card_ix(c) as usize;
        let bags = &tokens().abilities[row];
        assert_eq!(bags.len(), usize::from(lc.n_effects) + usize::from(lc.n_statics), "{}", def.full_name);
        let has = |a: usize, tok: &str| bags[a].iter().any(|&t| tokens().vocabulary[t as usize] == tok);
        for k in 0..usize::from(lc.n_effects) {
            let e = &db.lab.effects[lc.effects as usize + k];
            assert!(has(k, &format!("trigger={}", TRIGGERS[e.trigger as usize])), "{} ability {k}", def.full_name);
            effects += 1;
        }
        for j in 0..usize::from(lc.n_statics) {
            let st = &db.lab.statics[lc.statics as usize + j];
            let name = STATICS[st.kind as usize];
            assert!(has(usize::from(lc.n_effects) + j, &format!("static={name}")), "{} static {j} ({name})", def.full_name);
            statics += 1;
        }
    }
    assert!(effects > 800 && statics > 250, "{effects} effects, {statics} statics");
}

/// Current strength, willpower, lore, damage, ready, dry: entity numbers.
#[test]
fn row_current_stats() {
    let meeko = card("Meeko - Lucky Raccoon");
    let mut base = table([&[], &[]]);
    let s = base.test_spawn(0, meeko, false, false).unwrap();
    let o = observe(&base, 0);
    let e = &o.entities[0];
    assert_eq!((dv(e, "strength"), dv(e, "willpower"), dv(e, "lore"), dv(e, "will_left")), (0.1, 0.3, 0.2, 0.3));
    assert_eq!((dv(e, "ready"), dv(e, "dry"), dv(e, "type_character"), dv(e, "side_me")), (1.0, 1.0, 1.0, 1.0));

    let mut g = base.clone();
    g.test_damage(s, 2);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.damage", "e0.will_left", "will_left_me"]), "damage");
    assert_eq!(dv(&observe(&g, 0).entities[0], "damage"), 0.2);

    let mut g = table([&[], &[]]);
    g.test_spawn(0, meeko, true, false).unwrap();
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.ready", "ready_me", "exerted_me"]), "exerted");

    let mut g = table([&[], &[]]);
    g.test_spawn(0, meeko, false, true).unwrap();
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.dry", "drying_me"]), "drying");

    let mut g = base.clone();
    g.test_native_buff(0, s, Stat::Strength, 2, Dur::ThisTurn);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.strength", "strength_me"]), "strength");
    assert_eq!(dv(&observe(&g, 0).entities[0], "strength"), 0.3);

    let mut g = base.clone();
    g.test_native_buff(0, s, Stat::Lore, 1, Dur::ThisTurn);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.lore", "quest_me", "race_me"]), "lore");
}

/// Keywords in force, granted ones included, and the Challenger, Resist and Singer values: entity numbers.
#[test]
fn row_keywords_in_force() {
    let meeko = card("Meeko - Lucky Raccoon");
    let mut base = table([&[], &[]]);
    let s = base.test_spawn(0, meeko, false, false).unwrap();
    let o = observe(&base, 0);
    for (grant, want) in [
        (KwGrant::Evasive, "e0.kw_evasive"),
        (KwGrant::Ward, "e0.kw_ward"),
        (KwGrant::Bodyguard, "e0.kw_bodyguard"),
        (KwGrant::Rush, "e0.kw_rush"),
        (KwGrant::Support, "e0.kw_support"),
        (KwGrant::Reckless, "e0.kw_reckless"),
        (KwGrant::Alert, "e0.kw_alert"),
        (KwGrant::Challenger(2), "e0.challenger"),
        (KwGrant::Resist(1), "e0.resist"),
        (KwGrant::Singer(5), "e0.singer"),
    ] {
        let mut g = base.clone();
        g.test_native_grant(0, s, grant, Dur::ThisTurn);
        assert_eq!(diff(&o, &observe(&g, 0)), set(&[want]), "{grant:?}");
    }
    let mut g = base.clone();
    g.test_native_grant(0, s, KwGrant::Challenger(2), Dur::ThisTurn);
    assert_eq!(dv(&observe(&g, 0).entities[0], "challenger"), 0.4);
    // A printed keyword: Fergus - King of DunBroch's Bodyguard.
    let mut g = table([&[], &[]]);
    g.test_spawn(0, card("Fergus - King of DunBroch"), false, false).unwrap();
    assert_eq!(dv(&observe(&g, 0).entities[0], "kw_bodyguard"), 1.0);
}

/// Restrictions and timed statuses: the 13 status bits.
#[test]
fn row_status_bits() {
    let meeko = card("Meeko - Lucky Raccoon");
    let mut base = table([&[], &[]]);
    let s = base.test_spawn(0, meeko, false, false).unwrap();
    let o = observe(&base, 0);
    let turn = base.encode_turn();
    for (restrict, want) in [
        (RESTRICT_QUEST, "e0.st_cant_quest"),
        (RESTRICT_CHALLENGE, "e0.st_cant_challenge"),
        (RESTRICT_BE_CHALLENGED, "e0.st_cant_be_challenged"),
        (RESTRICT_READY, "e0.st_cant_ready"),
        (RESTRICT_MOVE, "e0.st_cant_move"),
    ] {
        let mut g = base.clone();
        g.add_referee_effect(Some(s), restrict, 0, 0, 0, 0, true, 0, turn + 2, UNTIL_END, None);
        assert_eq!(diff(&o, &observe(&g, 0)), set(&[want]), "restriction {restrict}");
    }
    let mut g = base.clone();
    assert!(g.set_loaded_barrier(s, turn + 2));
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.st_barrier"]), "barrier");
    // Boost used: Kristoff - Mining the Ruins boosted for real (its card goes facedown under it, from the deck).
    let kristoff = card("Kristoff - Mining the Ruins");
    let mut a = table([&[], &[]]);
    a.test_ink(0, 2);
    let k = a.test_spawn(0, kristoff, false, false).unwrap();
    let before = observe(&a, 0);
    let mut b = a.clone();
    b.apply(find(&b, |m| *m == Move::Boost(k)));
    settle(&mut b);
    let after = observe(&b, 0);
    let d = diff(&before, &after);
    for want in ["e0.st_boosted", "e0.under", "e0.under_facedown", "turn_me:boosted", "turn_me:under_put", "deck_me", "facedown_me"] {
        assert!(d.contains(want), "{want} not in {d:?}");
    }
    assert!(!d.contains("zone unseen_me"), "the boosted card is still one of seat 0's unseen cards: {d:?}");
}

/// Public cards under a permanent (a Shift's base) and the facedown count: the entity's `under` and numbers.
#[test]
fn row_cards_under() {
    let meeko = card("Meeko - Lucky Raccoon");
    let mut base = table([&[], &[]]);
    let s = base.test_spawn(0, meeko, false, false).unwrap();
    let o = observe(&base, 0);
    let mut g = base.clone();
    g.test_put_under(s, 2);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.under", "e0.under_facedown", "deck_me", "facedown_me"]));
    let e = &observe(&g, 0).entities[0];
    assert_eq!((dv(e, "under"), dv(e, "under_facedown"), e.under.len()), (0.4, 0.4, 0), "facedown cards are only counted");
    // A card shifted on top (a test's Shift: no cost, the card from nowhere): its base is a public card under it.
    let mut g = base.clone();
    g.test_shift_onto(0, card("Olaf - Friendly Snowman"), s);
    let o2 = observe(&g, 0);
    assert_eq!(diff(&o, &o2), set(&["e0.card", "e0.under", "e0.under_cards", "turn_me:played_character", "turn_me:shifted"]));
    let e = &o2.entities[0];
    assert_eq!((e.card, e.under.clone(), dv(e, "under"), dv(e, "under_facedown")), (ix("Olaf - Friendly Snowman"), vec![ix("Meeko - Lucky Raccoon")], 0.2, 0.0));
    assert_eq!(sc(&o2, "facedown_me"), 0.0);
}

/// Which particular location a character is at, with that copy's state: the entity's `at` is the location's index.
#[test]
fn row_location_a_character_is_at() {
    let (agrabah, fat_cat, meeko) =
        (card("Agrabah - Marketplace"), card("Fat Cat's Club - Seedy Headquarters"), card("Meeko - Lucky Raccoon"));
    let mut base = table([&[], &[]]);
    base.test_ink(0, 3);
    let l1 = base.test_spawn(0, agrabah, false, false).unwrap();
    let l2 = base.test_spawn(0, fat_cat, false, false).unwrap();
    let m = base.test_spawn(0, meeko, false, false).unwrap();
    let to = |loc: u8| {
        let mut g = base.clone();
        g.apply(find(&g, |mv| *mv == Move::Relocate { character: m, location: loc }));
        settle(&mut g);
        g
    };
    let (at1, at2) = (to(l1), to(l2));
    let (o0, o1, o2) = (observe(&base, 0), observe(&at1, 0), observe(&at2, 0));
    assert_eq!((o1.entities[0].card, o1.entities[1].card), (ix("Agrabah - Marketplace"), ix("Fat Cat's Club - Seedy Headquarters")));
    assert_eq!((o1.entities[2].at, o2.entities[2].at, o0.entities[2].at), (0, 1, NO_ENTITY));
    assert!(o1.entities[..2].iter().all(|e| e.at == NO_ENTITY));
    assert_eq!(dv(&o1.entities[2], "at_location"), 1.0);
    assert_eq!(diff(&o1, &o2), set(&["e2.at"]), "which location");
    let d = diff(&o0, &o1);
    for want in ["e2.at", "e2.at_location", "ev:at_loc_me", "ready_ink_me", "turn_me:moved"] {
        assert!(d.contains(want), "{want} not in {d:?}");
    }
    // Two copies of one location: the link names the particular copy, whose own damage the network reads through it.
    let mut twin = table([&[], &[]]);
    twin.test_ink(0, 3);
    let c1 = twin.test_spawn(0, agrabah, false, false).unwrap();
    let c2 = twin.test_spawn(0, agrabah, false, false).unwrap();
    let m = twin.test_spawn(0, meeko, false, false).unwrap();
    twin.test_damage(c2, 3);
    let go = |loc: u8| {
        let mut g = twin.clone();
        g.apply(find(&g, |mv| *mv == Move::Relocate { character: m, location: loc }));
        settle(&mut g);
        observe(&g, 0)
    };
    let (x, y) = (go(c1), go(c2));
    assert_eq!((x.entities[2].at, y.entities[2].at), (0, 1));
    assert_eq!((dv(&x.entities[0], "damage"), dv(&x.entities[1], "damage")), (0.0, 0.3));
    assert_eq!(diff(&x, &y), set(&["e2.at"]), "the same card, another copy");
}

/// Items and locations one by one, ready or exerted, damage, willpower left: entities.
#[test]
fn row_items_and_locations() {
    let (lantern, tundratown) = (card("Lantern"), card("Zootopia - Tundratown"));
    let mut base = table([&[], &[]]);
    base.test_spawn(0, lantern, false, false).unwrap();
    let loc = base.test_spawn(0, tundratown, false, false).unwrap();
    let o = observe(&base, 0);
    let (item, place) = (&o.entities[0], &o.entities[1]);
    assert_eq!((item.card, dv(item, "type_item"), dv(item, "ready")), (ix("Lantern"), 1.0, 1.0));
    assert_eq!((place.card, dv(place, "type_location"), dv(place, "willpower"), dv(place, "lore")), (ix("Zootopia - Tundratown"), 1.0, 0.5, 0.2));
    let mut g = table([&[], &[]]);
    g.test_spawn(0, lantern, true, false).unwrap();
    g.test_spawn(0, tundratown, false, false).unwrap();
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e0.ready", "ev:items_ready_me", "ev:items_exerted_me"]), "an exerted item");
    let mut g = base.clone();
    g.test_damage(loc, 2);
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["e1.damage", "e1.will_left", "ev:loc_left_me"]), "a damaged location");
    assert_eq!(dv(&observe(&g, 0).entities[1], "will_left"), 0.3);
}

/// The printed cost of each permanent (singing, Shift): entity numbers.
#[test]
fn row_printed_cost() {
    let mut g = table([&[], &[]]);
    g.test_spawn(0, card("Meeko - Lucky Raccoon"), false, false).unwrap();
    g.test_spawn(0, card("Captain Hook - Concerned Captain"), false, false).unwrap();
    let o = observe(&g, 0);
    assert_eq!((dv(&o.entities[0], "cost"), dv(&o.entities[1], "cost")), (0.1, 0.8));
}

/// Threats by the rules (could be banished if exerted; a free kill): entity numbers and the evidence scalars.
#[test]
fn row_threats_by_the_rules() {
    let (meeko, aurora) = (card("Meeko - Lucky Raccoon"), card("Aurora - Regal Princess"));
    // Meeko (1/3) against Aurora (2/2): with 2 damage, Aurora's challenge would banish Meeko and Aurora survives.
    let mut base = table([&[], &[]]);
    let s = base.test_spawn(0, meeko, false, false).unwrap();
    base.test_spawn(1, aurora, false, false).unwrap();
    let o = observe(&base, 0);
    assert_eq!((dv(&o.entities[0], "threatened"), dv(&o.entities[0], "free_kill")), (0.0, 0.0));
    let mut g = base.clone();
    g.test_damage(s, 2);
    let o2 = observe(&g, 0);
    assert_eq!(diff(&o, &o2), set(&["e0.damage", "e0.will_left", "e0.threatened", "e0.free_kill", "will_left_me"]));
    assert_eq!((dv(&o2.entities[0], "threatened"), dv(&o2.entities[0], "free_kill")), (0.25, 0.25));
    // Exerted, the threat counts in the scalars too (the champion's and the evidence block's).
    let mut g = table([&[], &[]]);
    let s = g.test_spawn(0, meeko, true, false).unwrap();
    g.test_spawn(1, aurora, false, false).unwrap();
    g.test_damage(s, 2);
    let o3 = observe(&g, 0);
    assert_eq!((sc(&o3, "ev:their_kills"), sc(&o3, "ev:their_free_kills")), (0.2, 0.2));
    assert_eq!(sc(&o3, "their_free_kills"), 0.2);
    // The opponent's view of the same character.
    let o4 = observe(&g, 1);
    assert_eq!((o4.entities[1].mine, dv(&o4.entities[1], "threatened")), (false, 0.25));
}

/// Own hand, by card: a zone.
#[test]
fn row_own_hand() {
    let (meeko, pepita) = (card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let (a, b) = (table([&[meeko], &[]]), table([&[pepita], &[]]));
    let (oa, obb) = (observe(&a, 0), observe(&b, 0));
    assert_eq!(diff(&oa, &obb), set(&["zone hand_me"]));
    assert_eq!(zone(&oa, "hand_me"), &[ix("Meeko - Lucky Raccoon")]);
    // The opponent's hand is not seat 0's: the same two positions seen by seat 1 differ only in seat 1's unseen cards.
    assert_eq!(diff(&observe(&a, 1), &observe(&b, 1)), set(&["zone unseen_opp"]));
}

/// Own discard, by card: a zone. Four songs against five: the zone, its size and the songs-in-discard count.
#[test]
fn row_own_discard() {
    let (meeko, pepita) = (card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let (mut a, mut b) = (table([&[], &[]]), table([&[], &[]]));
    a.test_discard(0, meeko);
    b.test_discard(0, pepita);
    assert_eq!(diff(&observe(&a, 0), &observe(&b, 0)), set(&["zone discard_me"]));

    let songs = ["Mother Knows Best", "Be Our Guest", "Another Tale to Spin", "Akood et Emuti", "One Jump Ahead"];
    let mut four = table([&[], &[]]);
    for s in &songs[..4] {
        four.test_discard(0, card(s));
    }
    let mut five = four.clone();
    five.test_discard(0, card(songs[4]));
    let (o4, o5) = (observe(&four, 0), observe(&five, 0));
    assert_eq!(diff(&o4, &o5), set(&["discard_me", "zone:discard_me", "discard_songs_me", "zone discard_me"]));
    assert_eq!((sc(&o4, "discard_songs_me"), sc(&o5, "discard_songs_me")), (0.4, 0.5));
    // A non-song fifth card: the same size, not the song count.
    let mut other = four.clone();
    other.test_discard(0, meeko);
    assert_eq!(diff(&o5, &observe(&other, 0)), set(&["discard_songs_me", "zone discard_me"]));
}

/// The opponent's discard, by card: a zone.
#[test]
fn row_opponents_discard() {
    let (mut a, mut b) = (table([&[], &[]]), table([&[], &[]]));
    a.test_discard(1, card("Meeko - Lucky Raccoon"));
    b.test_discard(1, card("Pepita - Sweet Kitty"));
    assert_eq!(diff(&observe(&a, 0), &observe(&b, 0)), set(&["zone discard_opp"]));
    assert_eq!(zone(&observe(&a, 0), "discard_opp"), &[ix("Meeko - Lucky Raccoon")]);
}

/// Own unseen cards (a zone): what seat 0's decklist holds that it can't place. Its deck's order changes nothing.
#[test]
fn row_own_unseen_cards() {
    let (fill, meeko, pepita) = (card(FILL), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let deck = vec![fill; 30];
    let mut with_meeko = vec![fill; 29];
    with_meeko.push(meeko);
    let mut with_pepita = vec![fill; 29];
    with_pepita.push(pepita);
    let (a, b) = (table_with([&with_meeko, &deck], [&[], &[]]), table_with([&with_pepita, &deck], [&[], &[]]));
    let oa = observe(&a, 0);
    assert_eq!(diff(&oa, &observe(&b, 0)), set(&["zone unseen_me"]));
    assert_eq!(zone(&oa, "unseen_me").iter().filter(|&&c| c == ix("Meeko - Lucky Raccoon")).count(), 1);
    // Meeko on top instead of at the bottom.
    let mut top = with_meeko.clone();
    top.rotate_right(1);
    assert_eq!(top[0], meeko);
    assert!(diff(&oa, &observe(&table_with([&top, &deck], [&[], &[]]), 0)).is_empty(), "the deck's order shows");
}

/// The opponent's unseen cards (open decklist): a zone. Their deck's composition shows; which of their cards is in
/// their hand and which in their deck doesn't.
#[test]
fn row_opponents_unseen_cards() {
    let (fill, meeko, pepita) = (card(FILL), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let deck = vec![fill; 30];
    let mut with_meeko = vec![fill; 29];
    with_meeko.push(meeko);
    let mut with_pepita = vec![fill; 29];
    with_pepita.push(pepita);
    let a = table_with([&deck, &with_meeko], [&[], &[]]);
    let b = table_with([&deck, &with_pepita], [&[], &[]]);
    assert_eq!(diff(&observe(&a, 0), &observe(&b, 0)), set(&["zone unseen_opp"]));
    // Pepita in their hand and Meeko in their deck, or the other way round: seat 0 can't tell.
    let mut d1 = vec![fill; 29];
    d1.push(meeko);
    let mut d2 = vec![fill; 29];
    d2.push(pepita);
    let h1 = table_with([&deck, &d1], [&[], &[pepita]]);
    let h2 = table_with([&deck, &d2], [&[], &[meeko]]);
    assert!(diff(&observe(&h1, 0), &observe(&h2, 0)).is_empty(), "the opponent's unknown hand shows");
    // Seat 1 knows its own hand.
    assert!(diff(&observe(&h1, 1), &observe(&h2, 1)).contains("zone hand_me"));
}

/// The opponent's hand cards the player knows: `known`. Mother Knows Best returns the opponent's Pepita to their hand
/// (public to hidden): seat 0 remembers it there, through the opponent's draw, until it is played.
#[test]
fn row_known_opponent_hand_after_a_bounce() {
    let (mkb, pepita) = (card("Mother Knows Best"), card("Pepita - Sweet Kitty"));
    let mut g = table([&[mkb], &[]]);
    g.test_ink(0, 3);
    g.test_ink(1, 6);
    let s = g.test_spawn(1, pepita, false, false).unwrap();
    assert!(observe(&g, 0).known.is_empty());
    g.apply(find(&g, cast(0)));
    g.apply(Move::Choose(s as u16));
    settle(&mut g);
    let o = observe(&g, 0);
    assert_eq!(known(&o), vec![(ix("Pepita - Sweet Kitty"), false, KZ_HAND, NO_POSITION)]);
    assert!(!zone(&o, "unseen_opp").contains(&ix("Pepita - Sweet Kitty")), "Pepita is known, not unseen");
    // The same position, but seat 0 remembers nothing: only the known cards and the opponent's unseen cards differ.
    let mut forgot = g.clone();
    forgot.set_know_tracking(false);
    assert_eq!(diff(&o, &observe(&forgot, 0)), set(&["known", "zone unseen_opp", "zone:unseen_opp"]));
    assert!(zone(&observe(&forgot, 0), "unseen_opp").contains(&ix("Pepita - Sweet Kitty")));

    // Seat 1 draws an unknown card: Pepita is still known.
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!((g.to_move(), g.hand_len(1)), (1, 2));
    assert_eq!(known(&observe(&g, 0)), vec![(ix("Pepita - Sweet Kitty"), false, KZ_HAND, NO_POSITION)]);
    // Seat 1 plays it: gone from what seat 0 knows of the hand, now in play.
    let i = (0..g.hand_len(1)).find(|&i| g.hand_card(1, i) == pepita).unwrap();
    g.apply(find(&g, cast(i)));
    settle(&mut g);
    let o = observe(&g, 0);
    assert!(o.known.iter().all(|k| k.card != ix("Pepita - Sweet Kitty")));
    assert_eq!(o.entities.iter().filter(|e| e.card == ix("Pepita - Sweet Kitty") && !e.mine).count(), 1);
}

/// Known deck positions (looked at and put back), both decks: `known`, with the position. Cinderella - Homespun
/// Dressmaker looks at seat 0's top card and keeps it on top; Bruno Madrigal - Seeing the Future looks at the
/// opponent's. Without the look the same two decks give the same observation (unknown order); with it they differ.
#[test]
fn row_known_deck_positions() {
    let (fill, meeko, pepita, cinderella) =
        (card(FILL), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"), card("Cinderella - Homespun Dressmaker"));
    let deck_with = |top: u16, next: u16| {
        let mut d = vec![top, next];
        d.extend(vec![fill; 28]);
        d
    };
    let other = vec![fill; 30];
    // Keep the looked-at card on top (or put it on the bottom); the decision is the ability resolving.
    let look = |top: u16, next: u16, bottom: bool| -> (Game, Obs) {
        let deck = deck_with(top, next);
        let mut g = table_with([&deck, &other], [&[cinderella], &[]]);
        g.test_ink(0, 2);
        g.apply(find(&g, cast(0)));
        let mut during = None;
        for _ in 0..10 {
            if g.is_settled() {
                break;
            }
            let o = observe(&g, 0);
            if o.resolving.is_some() && during.is_none() {
                during = Some(o);
            }
            // Put on the top (`Choose(0)`) or the bottom (`Choose(1)`) where the card goes; any other decision: its first.
            let legal = g.legal();
            let m = if g.choice_context() == CTX_DECK_ORDER { Move::Choose(u16::from(bottom)) } else { legal.as_slice()[0] };
            g.apply(m);
        }
        (g, during.expect("Cinderella's look is a decision"))
    };
    let unlooked = |top: u16, next: u16| {
        let deck = deck_with(top, next);
        observe(&table_with([&deck, &other], [&[cinderella], &[]]), 0)
    };
    assert!(diff(&unlooked(meeko, pepita), &unlooked(pepita, meeko)).is_empty(), "an unknown top card shows");
    let ((a, during), (b, _)) = (look(meeko, pepita, false), look(pepita, meeko, false));
    let (oa, obb) = (observe(&a, 0), observe(&b, 0));
    assert_eq!(known(&oa), vec![(ix("Meeko - Lucky Raccoon"), true, KZ_DECK, 0)], "the top card is known, at position 0");
    assert_eq!(known(&obb), vec![(ix("Pepita - Sweet Kitty"), true, KZ_DECK, 0)]);
    assert_eq!(diff(&oa, &obb), set(&["known", "zone unseen_me"]), "a known top card shows");
    // While choosing, the look is the ability resolving: Cinderella's first ability, from her entity.
    let r = during.resolving.clone().unwrap();
    assert_eq!((r.card, r.ability, r.mine, r.source), (ix("Cinderella - Homespun Dressmaker"), 0, true, 0));
    // Put on the bottom: known there.
    let (c, _) = look(meeko, pepita, true);
    let n = c.deck_len(0);
    assert_eq!(known(&observe(&c, 0)), vec![(ix("Meeko - Lucky Raccoon"), true, KZ_DECK, n - 1)]);
    // The opponent's deck: Bruno Madrigal - Seeing the Future looks at their top card (chosen player) and keeps it.
    let bruno = card("Bruno Madrigal - Seeing the Future");
    let bruno_look = |top: u16, next: u16| -> Obs {
        let deck = deck_with(top, next);
        let mut g = table_with([&other, &deck], [&[bruno], &[]]);
        g.test_ink(0, 6);
        g.apply(find(&g, cast(0)));
        for _ in 0..10 {
            if g.is_settled() {
                break;
            }
            let legal = g.legal();
            let t = g.choice_targets(0, legal.as_slice());
            // Yes to the "may", the opponent as the chosen player, the card kept on top.
            let m = match g.choice_context() {
                CTX_MAY => Move::Choose(1),
                CTX_PLAYER => legal.as_slice()[(0..legal.len).find(|&k| t[k].player == Some(1)).expect("the opponent can be chosen")],
                CTX_DECK_ORDER => Move::Choose(0),
                _ => legal.as_slice()[0],
            };
            g.apply(m);
        }
        observe(&g, 0)
    };
    let (x, y) = (bruno_look(meeko, pepita), bruno_look(pepita, meeko));
    assert_eq!(known(&x), vec![(ix("Meeko - Lucky Raccoon"), false, KZ_DECK, 0)], "the opponent's top card is known");
    assert_eq!(diff(&x, &y), set(&["known", "zone unseen_opp"]));
}

/// Own and opponent's turn-action inks (revealed, 4.2.1.1): `known`. Which card the opponent inked shows; seat 0's own
/// ink is known too.
#[test]
fn row_turn_action_inks() {
    let (meeko, pepita) = (card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    // The opponent's turn: they ink Meeko or Pepita from a hand holding both.
    let opp_ink = |h: u8| {
        let mut g = table([&[], &[meeko, pepita]]);
        g.test_main(1);
        g.apply(Move::Ink(h));
        settle(&mut g);
        observe(&g, 0)
    };
    let before = observe(&{
        let mut g = table([&[], &[meeko, pepita]]);
        g.test_main(1);
        g
    }, 0);
    assert!(before.known.is_empty());
    let (a, b) = (opp_ink(0), opp_ink(1));
    assert_eq!(known(&a), vec![(ix("Meeko - Lucky Raccoon"), false, KZ_INK, NO_POSITION)]);
    assert_eq!(known(&b), vec![(ix("Pepita - Sweet Kitty"), false, KZ_INK, NO_POSITION)]);
    assert_eq!(diff(&a, &b), set(&["known", "zone unseen_opp"]), "the opponent's revealed ink shows");
    // Seat 0's own: inking Meeko or Pepita.
    let own_ink = |h: u8| {
        let mut g = table([&[meeko, pepita], &[]]);
        g.apply(Move::Ink(h));
        settle(&mut g);
        observe(&g, 0)
    };
    let (x, y) = (own_ink(0), own_ink(1));
    assert_eq!(known(&x), vec![(ix("Meeko - Lucky Raccoon"), true, KZ_INK, NO_POSITION)]);
    assert_eq!(diff(&x, &y), set(&["zone hand_me", "known"]));
    assert!(!zone(&x, "unseen_me").contains(&ix("Meeko - Lucky Raccoon")), "a known inkwell card is not unseen");
    // One Jump Ahead puts the top card into the inkwell facedown: nobody saw it, so which card it was changes nothing.
    let (fill, oja) = (card(FILL), card("One Jump Ahead"));
    let ramp = |top: u16, next: u16| {
        let mut deck = vec![top, next];
        deck.extend(vec![fill; 28]);
        let other = vec![fill; 30];
        let mut g = table_with([&deck, &other], [&[oja], &[]]);
        g.test_ink(0, 2);
        g.apply(find(&g, cast(0)));
        settle(&mut g);
        assert_eq!(g.ink_total(0), 3);
        g
    };
    let (r1, r2) = (ramp(meeko, pepita), ramp(pepita, meeko));
    assert_ne!(r1.cardnet_inkwell(0), r2.cardnet_inkwell(0), "the test needs different cards ramped");
    assert!(diff(&observe(&r1, 0), &observe(&r2, 0)).is_empty(), "the ramped card shows");
    assert!(diff(&observe(&r1, 1), &observe(&r2, 1)).is_empty(), "the ramped card shows to the opponent");
}

/// Remembered cards whose hidden zone (or place) is uncertain: `known` floats. The cards seat 0 put back in its
/// mulligan are in its deck, at places it no longer knows (the deck was shuffled); random games hold floats over
/// several zones (counted in `hidden_information_changes_nothing`).
#[test]
fn row_remembered_floats() {
    let deck = vec![card(FILL); 30];
    let mut hand = vec![card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty")];
    hand.extend(vec![card(FILL); 5]);
    let mut g = Game::from_setup_opening(db(), [&deck, &deck], [&hand, &hand], 0, Opening::Mulligan);
    g.apply(Move::Mulligan(0b11));
    g.apply(Move::Mulligan(0));
    settle(&mut g);
    let o = observe(&g, 0);
    let mut want = vec![(ix("Meeko - Lucky Raccoon"), true, KZ_DECK, NO_POSITION), (ix("Pepita - Sweet Kitty"), true, KZ_DECK, NO_POSITION)];
    want.sort_unstable();
    assert_eq!(known(&o), want);
    let mut forgot = g.clone();
    forgot.set_know_tracking(false);
    assert_eq!(diff(&o, &observe(&forgot, 0)), set(&["known", "zone unseen_me", "zone:unseen_me"]));
    // The opponent saw only that two cards went back.
    assert!(observe(&g, 1).known.is_empty());
}

/// Remembered facedown cards (gap 3 of the outside review; docs/KNOWLEDGE.md): `known`, with the permanent a facedown
/// card is under, or `KZ_PLAY_REST`.
/// (1) Cinderella - Homespun Dressmaker looks at seat 0's top card (Meeko or Pepita) and keeps it on top; Pete - Ghost
///     of Christmas Future Boosts it, facedown under him (8.4.2). Seat 0 saw it: its observation holds it under Pete's
///     entity, so the two games differ for seat 0; seat 1 never saw it, and its two observations are identical.
/// (2) Roo - Little Helper hops under Pete: both seats saw Roo in play and know it there; a seat that forgot (tracking
///     off) differs only in `known` and its pool.
/// (3) A Temporary Shift leaves Kevin - Flightless Bird (on top in plain sight, then put under her by Scrooge McDuck -
///     Reformed Ebenezer) facedown in seat 0's Play zone out of play (8.10.8.5): both know it there (`KZ_PLAY_REST`).
#[test]
fn row_remembered_facedown_cards() {
    let (fill, meeko, pepita, cinderella, pete) =
        (card(FILL), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"), card("Cinderella - Homespun Dressmaker"),
         card("Pete - Ghost of Christmas Future"));
    let other = vec![fill; 30];
    let boosted = |top: u16, next: u16| -> (Game, u8) {
        let mut deck = vec![top, next];
        deck.extend(vec![fill; 28]);
        let mut g = table_with([&deck, &other], [&[cinderella], &[]]);
        g.test_ink(0, 3);
        let s = g.test_spawn(0, pete, false, false).unwrap();
        g.apply(find(&g, cast(0)));
        for _ in 0..10 {
            if g.is_settled() {
                break;
            }
            let m = if g.choice_context() == CTX_DECK_ORDER { Move::Choose(0) } else { g.legal().as_slice()[0] };
            g.apply(m);
        }
        g.apply(Move::Boost(s));
        settle(&mut g);
        (g, s)
    };
    let ((a, s), (b, _)) = (boosted(meeko, pepita), boosted(pepita, meeko));
    let pete_e = ob().entity_index(&a, 0)[s as usize];
    let (oa, ob0) = (observe(&a, 0), observe(&b, 0));
    assert!(oa.known.iter().any(|k| (k.card, k.mine, k.zones, k.position, k.entity) == (ix("Meeko - Lucky Raccoon"), true, KZ_UNDER, NO_POSITION, pete_e)),
            "seat 0 remembers Meeko under Pete: {:?}", oa.known);
    assert!(ob0.known.iter().any(|k| k.card == ix("Pepita - Sweet Kitty") && k.entity == pete_e));
    assert_eq!(diff(&oa, &ob0), set(&["known", "zone unseen_me"]), "a known facedown card changes the observation");
    assert!(!zone(&oa, "unseen_me").contains(&ix("Meeko - Lucky Raccoon")) || zone(&oa, "unseen_me").len() == zone(&ob0, "unseen_me").len());
    assert!(diff(&observe(&a, 1), &observe(&b, 1)).is_empty(), "seat 1 never saw it: a facedown card it never saw changes nothing");
    assert!(observe(&a, 1).known.iter().all(|k| k.entity == NO_ENTITY));
    assert!((net_value(&a, 0, &oa) - net_value(&b, 0, &ob0)).abs() > 1e-6, "the network reads which card is under Pete");

    // (2) Roo hops under Pete.
    let roo = card("Roo - Little Helper");
    let mut g = table([&[], &[]]);
    let r = g.test_spawn(0, roo, false, false).unwrap();
    let p = g.test_spawn(0, pete, false, false).unwrap();
    let hop = find(&g, |m| matches!(m, Move::Activate { slot, .. } if *slot == r));
    g.apply(hop);
    g.apply(Move::Choose(p as u16));
    settle(&mut g);
    for v in 0..2u8 {
        let o = observe(&g, v);
        let e = ob().entity_index(&g, v)[p as usize];
        assert_eq!(known(&o), vec![(ix("Roo - Little Helper"), v == 0, KZ_UNDER, NO_POSITION)], "seat {v} saw Roo go under Pete");
        assert_eq!(o.known[0].entity, e);
        assert!(!zone(&o, if v == 0 { "unseen_me" } else { "unseen_opp" }).contains(&ix("Roo - Little Helper")), "Roo is known, not unseen");
        let mut forgot = g.clone();
        forgot.set_know_tracking(false);
        let pool = if v == 0 { "unseen_me" } else { "unseen_opp" };
        assert_eq!(diff(&o, &observe(&forgot, v)), set(&["known", &format!("zone {pool}"), &format!("zone:{pool}")]));
        assert!(zone(&observe(&forgot, v), pool).contains(&ix("Roo - Little Helper")));
    }

    // (3) A pile left in the Play zone out of play (known issue A48's scenario).
    let (obedient, popular, scrooge, past, kevin) = (card("Meilin Lee - Superficially Obedient"), card("Meilin Lee - Popular Red Panda"),
        card("Scrooge McDuck - Reformed Ebenezer"), card("Visiting Christmas Past"), card("Kevin - Flightless Bird"));
    let mut g = table([&[popular, scrooge, past], &[]]);
    g.test_ink(0, 3 + 6 + 3);
    let o = g.test_spawn(0, obedient, false, false).unwrap();
    g.apply(find(&g, |m| matches!(m, Move::Play { how: How::Shift { onto, .. }, .. } if *onto == o)));
    settle(&mut g);
    let k = g.test_spawn(0, kevin, false, false).unwrap();
    g.apply(Move::Quest(k));
    settle(&mut g);
    let si = (0..g.hand_len(0)).find(|&i| g.hand_card(0, i) == scrooge).unwrap();
    g.apply(find(&g, cast(si)));
    for _ in 0..10 {
        if g.is_settled() {
            break;
        }
        let m = if g.legal().as_slice().contains(&Move::Choose(1)) && g.choice_context() == CTX_MAY { Move::Choose(1) } else { g.legal().as_slice()[0] };
        g.apply(m);
    }
    let pi = (0..g.hand_len(0)).find(|&i| g.hand_card(0, i) == past).unwrap();
    g.apply(find(&g, cast(pi)));
    let first = *g.legal().as_slice().iter().find(|m| matches!(m, Move::Choose(_))).unwrap();
    g.apply(first);
    g.apply(Move::Decline);
    settle(&mut g);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.test_play_rest(0), vec![(kevin, true)], "Kevin stays facedown in seat 0's Play zone");
    for v in 0..2u8 {
        let o = observe(&g, v);
        assert!(known(&o).contains(&(ix("Kevin - Flightless Bird"), v == 0, KZ_PLAY_REST, NO_POSITION)), "seat {v}: {:?}", o.known);
    }
}

/// This turn's events per side: scalars. A real sequence, and the "2 or more cards put into your discard this turn"
/// threshold (Kida - Discovering the Unknown, Escape Plan) by itself.
#[test]
fn row_this_turns_events() {
    let (mkb, pepita, meeko) = (card("Mother Knows Best"), card("Pepita - Sweet Kitty"), card("Meeko - Lucky Raccoon"));
    let mut g = table([&[mkb, meeko], &[]]);
    g.test_ink(0, 5);
    let s = g.test_spawn(1, pepita, false, false).unwrap();
    let o0 = observe(&g, 0);
    g.apply(find(&g, cast(0)));
    g.apply(Move::Choose(s as u16));
    settle(&mut g);
    g.apply(Move::Ink(0));
    settle(&mut g);
    let o = observe(&g, 0);
    let per5 = |n: f64| (n / 5.0) as f32;
    for (name, n) in [("turn_me:played_action", 1.0), ("turn_me:played_song", 1.0), ("turn_me:discard_entered", 1.0),
                      ("turn_me:inked", 1.0), ("turn_opp:left_play_not_banished", 1.0), ("turn_me:played_character", 0.0),
                      ("turn_opp:banished", 0.0)] {
        assert_eq!(sc(&o, name), per5(n), "{name}");
    }
    let d = diff(&o0, &o);
    for want in ["turn_me:played_action", "turn_me:played_song", "turn_me:discard_entered", "turn_me:inked",
                 "turn_opp:left_play_not_banished"] {
        assert!(d.contains(want), "{want} not in {d:?}");
    }
    // The seat-1 view of the same events: the sides swap.
    let o1 = observe(&g, 1);
    assert_eq!((sc(&o1, "turn_opp:played_song"), sc(&o1, "turn_me:left_play_not_banished")), (per5(1.0), per5(1.0)));

    // Quest, then a challenge that banishes: quested, exerted, challenged, damaged, banished per side.
    let mut g = table([&[], &[]]);
    let q = g.test_spawn(0, meeko, false, false).unwrap();
    let a = g.test_spawn(0, card("Aurora - Regal Princess"), false, false).unwrap();
    let d = g.test_spawn(1, pepita, true, false).unwrap();
    g.test_damage(d, 1);
    g.apply(Move::Quest(q));
    settle(&mut g);
    g.apply(Move::Challenge { attacker: a, defender: d });
    settle(&mut g);
    let o = observe(&g, 0);
    for (name, n) in [("turn_me:quested", 1.0), ("turn_me:exerted", 2.0), ("turn_me:challenged", 1.0), ("turn_opp:banished", 1.0),
                      ("turn_opp:damaged", 1.0), ("turn_me:damaged", 1.0), ("turn_opp:discard_entered", 1.0)] {
        assert_eq!(sc(&o, name), per5(n), "{name}");
    }

    // The discard threshold alone: one card put into the discard this turn against two.
    let mut one = table([&[], &[]]);
    assert!(one.load_history_event("discard_entered", 0, None, Some(meeko)));
    let mut two = one.clone();
    assert!(two.load_history_event("discard_entered", 0, None, Some(pepita)));
    let (o1, o2) = (observe(&one, 0), observe(&two, 0));
    assert_eq!(diff(&o1, &o2), set(&["turn_me:discard_entered"]));
    assert_eq!((sc(&o1, "turn_me:discard_entered"), sc(&o2, "turn_me:discard_entered")), (0.2, 0.4));
}

/// The previous turn's events per side: scalars (the engine's bookkeeping). Seat 0's Mother Knows Best on seat 1's
/// Pepita, seen on seat 1's turn from both seats; the counts alone, against the same position with the bookkeeping
/// forgotten.
#[test]
fn row_last_turns_events() {
    let (mkb, pepita) = (card("Mother Knows Best"), card("Pepita - Sweet Kitty"));
    let mut g = table([&[mkb], &[]]);
    g.test_ink(0, 3);
    let s = g.test_spawn(1, pepita, false, false).unwrap();
    g.apply(find(&g, cast(0)));
    g.apply(Move::Choose(s as u16));
    settle(&mut g);
    let this_turn = observe(&g, 0);
    g.apply(Move::EndTurn);
    settle(&mut g);
    assert_eq!(g.to_move(), 1);
    let (o0, o1) = (observe(&g, 0), observe(&g, 1));
    let per5 = |n: f64| (n / 5.0) as f32;
    for (name, n) in [("last_me:played_action", 1.0), ("last_me:played_song", 1.0), ("last_me:discard_entered", 1.0),
                      ("last_opp:left_play_not_banished", 1.0), ("turn_me:played_action", 0.0)] {
        assert_eq!(sc(&o0, name), per5(n), "seat 0: {name}");
    }
    for (name, n) in [("last_opp:played_action", 1.0), ("last_me:left_play_not_banished", 1.0), ("turn_me:drew", 1.0)] {
        assert_eq!(sc(&o1, name), per5(n), "seat 1: {name}");
    }
    // Last turn's counts are the ended turn's counts.
    let block = |o: &Obs, prefix: &str| -> Vec<f32> {
        SCALAR_NAMES.iter().enumerate().filter(|(_, n)| n.starts_with(prefix)).map(|(i, _)| o.scalars[i]).collect()
    };
    assert_eq!(block(&o0, "last_me:"), block(&this_turn, "turn_me:"));
    assert_eq!(block(&o0, "last_opp:"), block(&this_turn, "turn_opp:"));
    let mut bare = g.clone();
    bare.test_clear_cardnet_book();
    let want: BTreeSet<String> =
        SCALAR_NAMES.iter().enumerate().filter(|(i, n)| n.starts_with("last_") && o0.scalars[*i] != 0.0).map(|(_, n)| n.to_string()).collect();
    assert!(want.contains("last_me:played_action"));
    assert_eq!(diff(&o0, &observe(&bare, 0)), want, "the previous turn's counts alone");
}

/// Each history kind counts its rows, for the side the row names (`lorcana_engine::CARDNET_HIST_NAMES`): one row
/// recorded by the position loader at a time (nothing triggers from it), the observation differs in that count alone.
#[test]
fn every_history_kind_counts_its_rows() {
    let (meeko, lantern, tundratown, arrows, mkb) =
        (card("Meeko - Lucky Raccoon"), card("Lantern"), card("Zootopia - Tundratown"), card("Three Arrows"), card("Mother Knows Best"));
    let mut base = table([&[], &[]]);
    let s = base.test_spawn(0, meeko, false, false).unwrap();
    let t = base.test_spawn(1, meeko, false, false).unwrap();
    let o = observe(&base, 0);
    let cases: Vec<(&str, u8, Option<u8>, Option<u16>, Vec<&str>)> = vec![
        ("played", 0, None, Some(meeko), vec!["turn_me:played_character"]),
        ("played", 0, None, Some(lantern), vec!["turn_me:played_item"]),
        ("played", 0, None, Some(tundratown), vec!["turn_me:played_location"]),
        ("played", 0, None, Some(arrows), vec!["turn_me:played_action"]),
        ("played", 1, None, Some(mkb), vec!["turn_opp:played_action", "turn_opp:played_song"]),
        ("quested", 0, Some(s), None, vec!["turn_me:quested"]),
        ("challenges", 1, Some(t), None, vec!["turn_opp:challenged"]),
        ("banished", 1, None, Some(meeko), vec!["turn_opp:banished"]),
        ("discard_entered", 0, None, Some(meeko), vec!["turn_me:discard_entered"]),
        ("draw", 1, None, None, vec!["turn_opp:drew"]),
        ("inkwell_entered", 0, None, None, vec!["turn_me:inked"]),
        ("healed", 0, Some(s), None, vec!["turn_me:healed"]),
        ("damage_dealt", 1, Some(t), None, vec!["turn_opp:damaged"]),
        ("moved", 0, Some(s), None, vec!["turn_me:moved"]),
        ("sung", 0, Some(s), None, vec!["turn_me:sang"]),
        ("sung", 0, None, Some(mkb), vec![]),
        ("boost_used", 0, Some(s), None, vec!["turn_me:boosted"]),
        ("exerted", 1, Some(t), None, vec!["turn_opp:exerted"]),
        ("readied", 0, Some(s), None, vec!["turn_me:readied"]),
        ("leaves", 1, None, Some(meeko), vec!["turn_opp:left_play_not_banished"]),
        ("under_put", 0, Some(s), None, vec!["turn_me:under_put"]),
        ("discarded", 0, None, Some(meeko), vec!["turn_me:discarded"]),
        ("discard_left", 1, None, Some(meeko), vec!["turn_opp:discard_left"]),
        ("chosen", 0, Some(t), None, vec![]),
    ];
    for (event, player, slot, c, want) in cases {
        let mut g = base.clone();
        assert!(g.load_history_event(event, player, slot, c), "{event}");
        assert_eq!(diff(&o, &observe(&g, 0)), set(&want), "{event} by seat {player}");
        // From the other seat the sides swap.
        let swapped: Vec<String> = want.iter().map(|w| w.replace("turn_me:", "turn_x:").replace("turn_opp:", "turn_me:").replace("turn_x:", "turn_opp:")).collect();
        let swapped: Vec<&str> = swapped.iter().map(String::as_str).collect();
        assert_eq!(diff(&observe(&base, 1), &observe(&g, 1)), set(&swapped), "{event} by seat {player}, seen by the other");
    }
    // A card banished leaves play too: "left play otherwise than banished" doesn't count it.
    let mut g = base.clone();
    assert!(g.load_history_event("leaves", 1, None, Some(meeko)) && g.load_history_event("banished", 1, None, Some(meeko)));
    assert_eq!(diff(&o, &observe(&g, 0)), set(&["turn_opp:banished"]));
}

/// "2 or more other characters" (a count card conditions read): two characters against three.
#[test]
fn threshold_other_characters_in_play() {
    let meeko = card("Meeko - Lucky Raccoon");
    let mut two = table([&[], &[]]);
    two.test_spawn(0, meeko, false, false).unwrap();
    two.test_spawn(0, meeko, false, false).unwrap();
    let mut three = two.clone();
    three.test_spawn(0, meeko, false, false).unwrap();
    let (o2, o3) = (observe(&two, 0), observe(&three, 0));
    let d = diff(&o2, &o3);
    for want in ["chars_me", "entities", "ready_me", "quest_me"] {
        assert!(d.contains(want), "{want} not in {d:?}");
    }
    assert_eq!((o2.entities.len(), o3.entities.len()), (2, 3));
    assert_eq!((sc(&o2, "chars_me"), sc(&o3, "chars_me")), (0.2, 0.3));
}

/// Pending cost changes and play permissions: scalars. "Your next character costs 2 less" from two Lanterns (in a
/// position that differs from the other in that alone), Akood et Emuti's own 2 less, Remember Me's permission to play
/// from the discard, Keep the Ancient Ways' restriction on the opponent.
#[test]
fn row_pending_cost_changes_and_permissions() {
    let lantern = card("Lantern");
    // Two exerted Lanterns, used or not (this turn's history cleared in both: only the discounts differ).
    let mut used = table([&[], &[]]);
    let l1 = used.test_spawn(0, lantern, false, false).unwrap();
    let l2 = used.test_spawn(0, lantern, false, false).unwrap();
    for l in [l1, l2] {
        used.apply(find(&used, |m| matches!(m, Move::Activate { slot, .. } if *slot == l)));
        settle(&mut used);
    }
    used.test_clear_history();
    let mut unused = table([&[], &[]]);
    unused.test_spawn(0, lantern, true, false).unwrap();
    unused.test_spawn(0, lantern, true, false).unwrap();
    unused.test_clear_history();
    let (ou, on) = (observe(&used, 0), observe(&unused, 0));
    assert_eq!(diff(&on, &ou), set(&["rules_me:next_character"]));
    assert_eq!(sc(&ou, "rules_me:next_character"), 0.4, "2 less for the next character");
    assert_eq!(sc(&ou, "rules_me:next_action") + sc(&ou, "rules_me:next_item") + sc(&ou, "rules_me:next_location"), 0.0);
    assert_eq!(sc(&observe(&used, 1), "rules_opp:next_character"), 0.4, "the opponent sees it too");

    // Akood et Emuti: "You pay 2 ⬡ less for the next character you play this turn. Draw a card."
    let mut g = table([&[card("Akood et Emuti")], &[]]);
    g.test_ink(0, 3);
    g.apply(find(&g, cast(0)));
    settle(&mut g);
    let o = observe(&g, 0);
    assert_eq!((sc(&o, "rules_me:next_character"), sc(&o, "rules_me:next_action"), sc(&o, "rules_me:next_item")), (0.4, 0.0, 0.0));
    // Spent by the next character played.
    let i = (0..g.hand_len(0)).find(|&i| db().cards[g.hand_card(0, i) as usize].ctype == CType::Character).unwrap();
    g.test_ink(0, 3);
    g.apply(find(&g, cast(i)));
    settle(&mut g);
    assert_eq!(sc(&observe(&g, 0), "rules_me:next_character"), 0.0);

    // Remember Me's "you may play characters from your discard" this turn (the position loader's permission).
    let remember = card("Remember Me");
    let base = table([&[], &[]]);
    let mut g = base.clone();
    assert!((0..4u8).any(|a| g.load_play_permission(0, remember, a, None, &[])), "no permission ability on Remember Me");
    assert_eq!(diff(&observe(&base, 0), &observe(&g, 0)), set(&["rules_me:play_from_discard"]));

    // Keep the Ancient Ways: "Opponents can't play actions or items until the start of your next turn."
    let mut g = table([&[card("Keep the Ancient Ways")], &[]]);
    g.test_ink(0, 2);
    g.apply(find(&g, cast(0)));
    settle(&mut g);
    let o = observe(&g, 0);
    assert_eq!((sc(&o, "rules_opp:play_forbidden"), sc(&o, "rules_me:play_forbidden")), (1.0, 0.0));
    assert_eq!(sc(&observe(&g, 1), "rules_me:play_forbidden"), 1.0);
}

/// Abilities waiting to resolve (`pending`): the source copy, which ability, the controller, the event's card. Coconut
/// Basket's "Whenever you play a character, you may remove up to 2 damage from chosen character": when seat 0 plays
/// Meeko, the Basket's ability names the Basket's entity and Meeko (card and entity). On random games: one pending
/// entry per ability in the bag, the bag decisions' cards, and every ability index checked against the token table.
#[test]
fn row_pending_abilities() {
    let (basket, meeko, pepita) = (card("Coconut Basket"), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let mut g = table([&[meeko], &[]]);
    g.test_ink(0, 1);
    let b = g.test_spawn(0, basket, false, false).unwrap();
    let p = g.test_spawn(0, pepita, false, false).unwrap();
    g.test_damage(p, 2);
    g.apply(find(&g, cast(0)));
    let mut seen = None;
    for _ in 0..10 {
        if g.is_settled() {
            break;
        }
        let o = observe(&g, 0);
        if let Some(r) = o.resolving.clone().or_else(|| o.pending.first().cloned()) {
            seen.get_or_insert((r, ob().entity_index(&g, 0), o.entities.clone()));
        }
        let legal = g.legal();
        let m = legal.as_slice().iter().copied().find(|m| *m == Move::Choose(1)).unwrap_or(legal.as_slice()[0]);
        g.apply(m);
    }
    let (r, index, ents) = seen.expect("Coconut Basket's ability is a decision");
    assert_eq!((r.card, r.ability, r.mine), (ix("Coconut Basket"), 0, true));
    assert_eq!(r.source, index[b as usize], "the source is the Basket's entity");
    assert_eq!(r.subject, ix("Meeko - Lucky Raccoon"), "the event's card: the character played");
    assert_eq!(ents[r.subject_entity as usize].card, ix("Meeko - Lucky Raccoon"), "and its entity");
    assert_ne!(r.subject_entity, index[p as usize], "Meeko, not Pepita");

    // Random games.
    let (mut bag_decisions, mut whole, mut waiting, mut mapped, mut unmapped, mut subjects) = (0usize, 0usize, 0usize, 0usize, 0usize, 0usize);
    let mut keywords = [0usize; KEYWORDS.len()];
    each_decision(400, 41_000, 300, |g, k, step| {
        let me = g.to_move();
        let o = observe(g, me);
        let n = g.encode_bag_len() as usize;
        assert_eq!(o.pending.len(), n, "game {k} step {step}: one pending entry per ability waiting");
        assert_eq!((sc(&o, "ev:bag") * 5.0).round() as usize, n);
        waiting += usize::from(n > 0);
        let mut engine = Vec::new();
        g.cardnet_bag(|p| engine.push(p));
        let index = ob().entity_index(g, me);
        for (p, x) in engine.iter().zip(&o.pending) {
            if check_ability(p, &format!("game {k} step {step}")) {
                mapped += 1;
                assert_eq!(x.ability, p.ability.unwrap());
            } else {
                unmapped += 1;
                assert_eq!(x.ability, NO_ABILITY);
            }
            assert_eq!(x.mine, p.controller == me);
            assert_eq!(x.keyword, p.keyword.map_or(NO_KEYWORD, keyword_index), "game {k} step {step}: the keyword");
            assert!(p.keyword.is_none() || x.keyword != NO_KEYWORD, "game {k} step {step}: keyword {:?} isn't one of KEYWORDS", p.keyword);
            if x.keyword != NO_KEYWORD {
                keywords[x.keyword as usize] += 1;
            }
            subjects += usize::from(x.subject != NO_CARD);
            if x.source != NO_ENTITY {
                assert_eq!(o.entities[x.source as usize].card, x.card, "game {k} step {step}: the source entity holds the card");
            }
            assert_eq!(x.source, p.source.map_or(NO_ENTITY, |s| index[s as usize]));
            assert_eq!(x.subject_entity, p.subject_slot.map_or(NO_ENTITY, |s| index[s as usize]));
            assert_eq!(x.subject, p.subject.map_or(NO_CARD, |c| ob().card_ix(c)));
        }
        if g.choice_context() != CTX_BAG {
            return;
        }
        bag_decisions += 1;
        let legal = g.legal();
        let targets = g.choice_targets(me, legal.as_slice());
        let mut picks: Vec<CardIx> = targets.iter().filter_map(|t| t.pick.and_then(|p| p.card)).map(|c| ob().card_ix(c)).collect();
        picks.sort_unstable();
        // The decision offers the mover's waiting abilities; `pending` holds every one waiting.
        let mut rest: Vec<CardIx> = o.pending.iter().map(|p| p.card).collect();
        for p in &picks {
            let i = rest.iter().position(|c| c == p).unwrap_or_else(|| panic!("game {k} step {step}: a bag decision's card isn't pending"));
            rest.remove(i);
        }
        if picks.len() == n {
            whole += 1;
            assert!(rest.is_empty(), "game {k} step {step}: pending isn't the bag decision's cards");
        }
    });
    eprintln!("{bag_decisions} bag decisions ({whole} naming every waiting ability), {waiting} decisions with abilities \
               waiting; {mapped} pending abilities mapped to the token table, {unmapped} not; {subjects} with an event card; \
               keyword abilities waiting: {:?}", KEYWORDS.iter().zip(keywords).filter(|(_, n)| *n > 0).collect::<Vec<_>>());
    assert!(bag_decisions > 30 && whole > 20 && waiting > 100 && mapped > 100 && subjects > 50,
            "coverage: {bag_decisions} bag decisions, {whole} whole, {waiting} waiting, {mapped} mapped, {subjects} subjects");
}

/// The decision being made: the ability resolving and its source copy (`resolving`), what it has picked so far
/// (`picked`). Three Arrows: "Deal 2 damage to chosen character. Then, you may deal 1 damage to another chosen
/// character." On random games every resolving ability's index is checked against the token table.
#[test]
fn row_the_decision_its_ability_source_and_picks() {
    let (arrows, meeko, pepita) = (card("Three Arrows"), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let mut g = table([&[arrows], &[]]);
    g.test_ink(0, 3);
    let first = g.test_spawn(1, meeko, false, false).unwrap();
    g.test_spawn(1, pepita, false, false).unwrap();
    let main = observe(&g, 0);
    assert_eq!(sc(&main, "ctx:none"), 1.0);
    assert!(main.resolving.is_none() && main.picked.is_empty());
    g.apply(find(&g, cast(0)));
    let o = observe(&g, 0);
    assert_eq!(sc(&o, "ctx:target_harm"), 1.0, "the first target");
    let r = o.resolving.clone().expect("Three Arrows resolves");
    assert_eq!((r.card, r.ability, r.mine, r.source), (ix("Three Arrows"), 0, true, NO_ENTITY), "an action's own effect");
    assert!(o.picked.is_empty());
    g.apply(Move::Choose(first as u16));
    // Answer "may" with yes, then reach the second target.
    let mut seen_pick = false;
    for _ in 0..6 {
        if g.is_settled() {
            break;
        }
        let o = observe(&g, 0);
        if sc(&o, "ctx:target_harm") == 1.0 {
            assert_eq!(o.picked, vec![Pick { order: 0, role: CTX_TARGET_HARM, card: ix("Meeko - Lucky Raccoon"), entity: 0 }],
                       "the second target: the first pick, Meeko's entity, a harmful target");
            assert_eq!(o.resolving.as_ref().map(|r| r.card), Some(ix("Three Arrows")));
            seen_pick = true;
        }
        let legal = g.legal();
        let m = legal.as_slice().iter().copied().find(|m| *m == Move::Choose(1)).unwrap_or(legal.as_slice()[0]);
        g.apply(m);
    }
    assert!(seen_pick, "no second target decision");

    let (mut resolving, mut mapped, mut picked, mut several, mut support) = (0usize, 0usize, 0usize, 0usize, 0usize);
    each_decision(200, 48_000, 300, |g, k, step| {
        let me = g.to_move();
        let o = observe(g, me);
        match (o.resolving.as_ref(), g.cardnet_resolving()) {
            (Some(r), Some(p)) => {
                resolving += 1;
                if check_ability(&p, &format!("game {k} step {step}")) {
                    mapped += 1;
                    assert_eq!(r.ability, p.ability.unwrap());
                } else {
                    assert_eq!(r.ability, NO_ABILITY);
                }
                assert_eq!(r.keyword, p.keyword.map_or(NO_KEYWORD, keyword_index));
                support += usize::from(KEYWORDS.get(r.keyword as usize) == Some(&"Support"));
                if r.source != NO_ENTITY {
                    assert_eq!(o.entities[r.source as usize].card, r.card);
                }
            }
            (None, None) => assert!(o.picked.is_empty()),
            _ => panic!("game {k} step {step}: resolving disagrees with the engine"),
        }
        // The picks: in order (0, 1, ...), each with a decision bucket, the bookkeeping holding every one.
        assert_eq!(g.test_cardnet_unlogged_picks(), 0, "game {k} step {step}: a pick the bookkeeping missed");
        for (i, p) in o.picked.iter().enumerate() {
            picked += 1;
            assert_eq!(usize::from(p.order), i, "game {k} step {step}: the picks' order");
            assert!(usize::from(p.role) < PICK_ROLES);
            if p.entity != NO_ENTITY {
                assert_eq!(o.entities[p.entity as usize].card, p.card);
            }
        }
        several += usize::from(o.picked.len() > 1);
        if o.resolving.is_some() {
            assert_ne!(g.choice_context(), CTX_BAG, "game {k} step {step}: a bag choice resolves no ability");
        }
    });
    eprintln!("{resolving} decisions with an ability resolving, {mapped} mapped to the token table, {support} resolving Support, \
               {picked} picks, {several} decisions with two or more");
    assert!(resolving > 1_000 && mapped > 500 && picked > 50 && several > 5,
            "coverage: {resolving} resolving, {mapped} mapped, {picked} picks, {several} with several");
}

/// What the decision has picked, in order, with each pick's role (gap 1 of the outside review). Mim's Malice: "Move up to
/// 3 damage from chosen character to chosen opposing character." Seat 1 has Pepita and Meeko, 2 damage each. Moving from
/// Pepita to Meeko and from Meeko to Pepita reach the same decision (how much to move, `CTX_AMOUNT`) with the same two
/// characters picked: as a set of (card, entity), contract v2's reading, the two observations were identical; in order
/// with roles (the origin a `target_other` decision, the destination a `target_harm` one) they differ in `picked` alone,
/// and they reach the network as different inputs.
#[test]
fn picks_keep_their_order_and_roles() {
    let (malice, meeko, pepita) = (card("Mim's Malice"), card("Meeko - Lucky Raccoon"), card("Pepita - Sweet Kitty"));
    let at_amount = |from_pepita: bool| -> (Game, Obs, u8, u8) {
        let mut g = table([&[malice], &[]]);
        g.test_ink(0, 2);
        let m = g.test_spawn(1, meeko, false, false).unwrap();
        let p = g.test_spawn(1, pepita, false, false).unwrap();
        g.test_damage(m, 2);
        g.test_damage(p, 2);
        g.apply(find(&g, cast(0)));
        let (from, to) = if from_pepita { (p, m) } else { (m, p) };
        assert_eq!(g.choice_context(), CTX_TARGET_OTHER, "the origin");
        let o = observe(&g, 0);
        assert!(o.picked.is_empty());
        g.apply(Move::Choose(from as u16));
        assert_eq!(g.choice_context(), CTX_TARGET_HARM, "the destination");
        let o = observe(&g, 0);
        assert_eq!(o.picked.len(), 1, "the origin is picked");
        g.apply(Move::Choose(to as u16));
        assert_eq!(g.choice_context(), CTX_AMOUNT, "how much");
        let o = observe(&g, 0);
        (g, o, m, p)
    };
    let ((ga, a, m, p), (gb, b, _, _)) = (at_amount(true), at_amount(false));
    let index = ob().entity_index(&ga, 0);
    let (em, ep) = (index[m as usize], index[p as usize]);
    assert_eq!(a.picked, vec![Pick { order: 0, role: CTX_TARGET_OTHER, card: ix("Pepita - Sweet Kitty"), entity: ep },
                              Pick { order: 1, role: CTX_TARGET_HARM, card: ix("Meeko - Lucky Raccoon"), entity: em }], "from Pepita to Meeko");
    assert_eq!(b.picked, vec![Pick { order: 0, role: CTX_TARGET_OTHER, card: ix("Meeko - Lucky Raccoon"), entity: em },
                              Pick { order: 1, role: CTX_TARGET_HARM, card: ix("Pepita - Sweet Kitty"), entity: ep }], "from Meeko to Pepita");
    assert_eq!(diff(&a, &b), set(&["picked"]), "the decisions differ in which pick came first, nothing else");
    let as_set = |o: &Obs| {
        let mut v: Vec<(CardIx, u16)> = o.picked.iter().map(|x| (x.card, x.entity)).collect();
        v.sort_unstable();
        v
    };
    assert_eq!(as_set(&a), as_set(&b), "as a set (contract v2) they were the same");
    let (va, vb) = (net_value(&ga, 0, &a), net_value(&gb, 0, &b));
    assert!((va - vb).abs() > 1e-6, "the network reads the two decisions alike: {va} {vb}");
    // The picks are public: the other seat sees them too.
    assert_eq!(observe(&ga, 1).picked.iter().map(|x| (x.order, x.role, x.card)).collect::<Vec<_>>(),
               a.picked.iter().map(|x| (x.order, x.role, x.card)).collect::<Vec<_>>());
}

/// A waiting keyword ability names its keyword (gap 2 of the outside review). Agustin Madrigal - Exceptionally Kind
/// (Support) quests beside Aurelian Gyrosensor ("Whenever one of your characters quests, you may look at the top card of
/// your deck…"): both abilities wait in the bag. Support has no ability of its own in the card token table
/// (`NO_ABILITY`) and names Support (`KEYWORDS`); the Gyrosensor's ability is its first, no keyword. Support resolving
/// names it too. The network reads Support's header token (`kw=Support`): the value differs from the same observation
/// without the keyword.
#[test]
fn pending_keyword_abilities_name_their_keyword() {
    let (agustin, gyro, meeko) = (card("Agustin Madrigal - Exceptionally Kind"), card("Aurelian Gyrosensor"), card("Meeko - Lucky Raccoon"));
    let mut g = table([&[], &[]]);
    let a = g.test_spawn(0, agustin, false, false).unwrap();
    g.test_spawn(0, gyro, false, false).unwrap();
    g.test_spawn(0, meeko, false, false).unwrap();
    g.apply(Move::Quest(a));
    assert_eq!(g.choice_context(), CTX_BAG, "both abilities wait");
    let o = observe(&g, 0);
    let index = ob().entity_index(&g, 0);
    let support = keyword_index("Support");
    assert_eq!(KEYWORDS[support as usize], "Support");
    let sup = o.pending.iter().find(|x| x.keyword == support).expect("Support waits").clone();
    assert_eq!((sup.card, sup.ability, sup.mine, sup.source), (ix("Agustin Madrigal - Exceptionally Kind"), NO_ABILITY, true, index[a as usize]));
    let other = o.pending.iter().find(|x| x.keyword == NO_KEYWORD).expect("the Gyrosensor's ability waits");
    assert_eq!((other.card, other.ability), (ix("Aurelian Gyrosensor"), 0));
    let mut blank = o.clone();
    for x in blank.pending.iter_mut() {
        x.keyword = NO_KEYWORD;
    }
    assert!((net_value(&g, 0, &o) - net_value(&g, 0, &blank)).abs() > 1e-6, "the network reads Support's keyword");
    // Support resolves first: its decision ("another chosen character", a helpful target) names it.
    let legal = g.legal();
    let targets = g.choice_targets(0, legal.as_slice());
    let k = (0..legal.len).find(|&k| targets[k].pick.and_then(|x| x.card) == Some(agustin)).expect("Support's row in the bag");
    g.apply(legal.as_slice()[k]);
    for _ in 0..3 {
        if g.choice_context() == CTX_MAY {
            g.apply(Move::Choose(1));
        }
    }
    assert_eq!(g.choice_context(), CTX_TARGET_HELP, "Support's target");
    let r = observe(&g, 0).resolving.expect("Support resolves");
    assert_eq!((r.card, r.ability, r.keyword, r.source), (ix("Agustin Madrigal - Exceptionally Kind"), NO_ABILITY, support, index[a as usize]));
}

/// Each move's cards, the copies it acts with and on, its numbers: `moves` gives the AZ search's codes (version 4, or 5
/// with the preview), `move_obs`'s numbers against the move features of the same codes, and the actor and target as
/// entities.
#[test]
fn row_each_moves_cards_actor_target_and_numbers() {
    let d = enc().card_dim();
    let check = |c: &lorcana_planner::az::MoveCode| {
        for preview in [false, true] {
            let version = if preview { MOVES_V5 } else { MOVES_V4 };
            let mut full = vec![0f32; move_dim(d, version)];
            move_features(c, enc(), version, &mut full);
            let m = ob().move_obs(c, preview);
            assert_eq!(m.kind, c.kind);
            assert_eq!((m.actor, m.target), (NO_ENTITY, NO_ENTITY));
            let rows = [c.src, c.dst, c.pick, c.about, c.aux];
            for (k, &r) in rows.iter().enumerate() {
                let want = if r < 0 { NO_CARD } else { tokens().index_of_id(enc().row_id(r as usize)).unwrap() };
                assert_eq!(m.cards[k], want);
            }
            let b = KINDS + 2 * d;
            let mut want: Vec<f32> = full[b..b + EXTRAS].to_vec();
            want.extend_from_slice(&full[b + EXTRAS..b + EXTRAS + CTX]);
            want.extend_from_slice(&full[b + EXTRAS + CTX + 3 * d..]);
            assert_eq!(m.nums.len(), move_nums(preview));
            assert_eq!(m.nums.len(), want.len());
            assert!(m.nums.iter().zip(&want).all(|(x, y)| x.to_bits() == y.to_bits()), "{c:?} preview {preview}");
        }
    };
    for c in parity_codes(1024, enc().card_rows()) {
        check(&c);
    }

    // By hand: Meeko quests, Aurora challenges Pepita.
    let (meeko, aurora, pepita) = (card("Meeko - Lucky Raccoon"), card("Aurora - Regal Princess"), card("Pepita - Sweet Kitty"));
    let mut g = table([&[], &[]]);
    let q = g.test_spawn(0, meeko, false, false).unwrap();
    let a = g.test_spawn(0, aurora, false, false).unwrap();
    let p = g.test_spawn(1, pepita, true, false).unwrap();
    let ms = ob().moves(&g, 0, false);
    let get = |m: Move| ms.iter().find(|x| x.0 == m).unwrap_or_else(|| panic!("no {m:?}")).2.clone();
    let quest = get(Move::Quest(q));
    assert_eq!((quest.actor, quest.target, quest.cards[0]), (0, NO_ENTITY, ix("Meeko - Lucky Raccoon")));
    let fight = get(Move::Challenge { attacker: a, defender: p });
    assert_eq!((fight.actor, fight.target), (1, 2), "Aurora's entity on Pepita's");
    assert_eq!(get(Move::EndTurn).actor, NO_ENTITY);

    // Random games: the codes are the search's, every move's numbers are `move_obs`'s, the actor and target the
    // entities of `perm_slots`.
    let (mut real, mut actors, mut targets) = (0usize, 0usize, 0usize);
    each_decision(12, 42_000, 200, |g, k, step| {
        let me = g.to_move();
        let legal = g.legal();
        for preview in [false, true] {
            let version = if preview { MOVES_V5 } else { MOVES_V4 };
            let mut codes = Vec::new();
            move_codes(g, me, enc(), legal.as_slice(), version, &mut codes);
            let ms = ob().moves(g, me, preview);
            assert_eq!(ms.len(), legal.len);
            let index = ob().entity_index(g, me);
            let o = observe(g, me);
            for (i, (m, c, x)) in ms.iter().enumerate() {
                assert_eq!(*m, legal.as_slice()[i]);
                assert_eq!(*c, codes[i], "game {k} step {step}: another code than the search's");
                let plain = ob().move_obs(c, preview);
                assert_eq!((&x.cards, &x.nums, x.kind), (&plain.cards, &plain.nums, plain.kind));
                let (sa, st) = perm_slots(*m, &g.choice_target(me, *m));
                assert_eq!(x.actor, sa.map_or(NO_ENTITY, |s| index[s as usize]));
                assert_eq!(x.target, st.map_or(NO_ENTITY, |s| index[s as usize]));
                if x.actor != NO_ENTITY {
                    actors += 1;
                    assert_eq!(o.entities[x.actor as usize].card, ob().card_ix(g.card_in(sa.unwrap()).unwrap()));
                }
                targets += usize::from(x.target != NO_ENTITY);
                if !preview {
                    check(c);
                    real += 1;
                }
            }
        }
    });
    assert!(real > 5_000 && actors > 1_000 && targets > 500, "coverage: {real} codes, {actors} actors, {targets} targets");
}

// ------------------------------------------------------------------------------------------- the whole observation

/// Nothing the mover can't know changes its observation: on random Core games, at every other decision, for both
/// seats, a copy that re-deals everything the seat can't see (keeping what it knows, `redeal_known_tracked`) and twins
/// whose unseen cards are permuted (within each zone, and across hand, deck, inkwell and facedown cards where the
/// result still fits what the seat knows) give exactly the observation of the game. (What the seat does know changes
/// it: `row_known_deck_positions`, `row_turn_action_inks`, `row_known_opponent_hand_after_a_bounce`.)
#[test]
fn hidden_information_changes_nothing() {
    let c = invariance(80, 43_000, 400, None);
    assert!(c.views > 5_000 && c.within > 2_000 && c.across > 1_000, "coverage: {c:?}");
    assert!(c.moved * 10 > (c.within + c.across) * 9, "most twins move cards: {c:?}");
    assert!(c.known_hand > 50 && c.known_ink > 1_000 && c.floats > 100 && c.multi > 10 && c.facedown > 10, "coverage: {c:?}");
}

/// `hidden_information_changes_nothing` with decks built around facedown cards (`FACEDOWN_POOL`): facedown cards
/// nobody saw (Boost's unknown top card, 8.4.2) change nothing, while facedown cards the seat knows (a public card put
/// facedown, a known top card Boosted, a pile left in a Play zone out of play) are in its observation and stay where
/// they are in every re-dealt copy and twin.
#[test]
fn hidden_information_changes_nothing_with_facedown_cards() {
    let c = invariance(60, 47_000, 400, Some(FACEDOWN_POOL));
    assert!(c.views > 3_000 && c.within > 1_000 && c.across > 500, "coverage: {c:?}");
    // A pile left in a Play zone out of play is rare in random games (it takes a Temporary card whose first card under it
    // is facedown): `row_remembered_facedown_cards` (3) checks that one by hand.
    assert!(c.facedown > 500 && c.unknown_facedown > 300 && c.known_under > 300, "coverage: {c:?}");
}

/// What `invariance` exercised.
#[derive(Debug, Default)]
struct Invariance {
    views: usize,
    within: usize,
    across: usize,
    moved: usize,
    known_deck: usize,
    known_hand: usize,
    known_ink: usize,
    floats: usize,
    multi: usize,
    facedown: usize,
    /// Views with a facedown card the seat doesn't know, one it knows under a permanent, one it knows in a Play zone
    /// out of play, and any facedown card in a Play zone out of play.
    unknown_facedown: usize,
    known_under: usize,
    known_rest: usize,
    rest_cards: usize,
}

/// The invariance checks of `hidden_information_changes_nothing` on random games, decks from the Core pool (`None`)
/// or from a list of cards.
fn invariance(games: u64, base: u64, steps: usize, names: Option<&[&str]>) -> Invariance {
    let mut c = Invariance::default();
    let mut rng = Rng::new(7);
    let pool = core_pool();
    let deck = |r: &mut Rng| match names {
        Some(n) => pool_deck(n, r),
        None => random_deck(&pool, r),
    };
    each_decision_with(games, base, steps, deck, |g, k, step| {
        if step % 2 != 0 {
            return;
        }
        for v in 0..2u8 {
            let o = observe(g, v);
            c.views += 1;
            c.known_deck += usize::from(o.known.iter().any(|k| k.position != NO_POSITION));
            c.known_hand += usize::from(o.known.iter().any(|k| !k.mine && k.zones == KZ_HAND));
            c.known_ink += usize::from(o.known.iter().any(|k| k.zones == KZ_INK));
            c.floats += usize::from(o.known.iter().any(|k| k.zones != KZ_INK && k.position == NO_POSITION && k.zones != KZ_HAND));
            c.multi += usize::from(o.known.iter().any(|k| k.zones.count_ones() > 1));
            c.facedown += usize::from(o.entities.iter().any(|e| dv(e, "under_facedown") > 0.0));
            let under_known = o.known.iter().filter(|k| k.entity != NO_ENTITY).count();
            let under_all: usize = (0..2u8).map(|p| g.test_hidden_cards(p)[3].len()).sum();
            c.unknown_facedown += usize::from(under_all > under_known);
            c.known_under += usize::from(under_known > 0);
            c.known_rest += usize::from(o.known.iter().any(|k| k.zones == KZ_PLAY_REST));
            c.rest_cards += usize::from((0..2u8).any(|p| !g.test_hidden_cards(p)[4].is_empty()));
            // Every facedown card the seat knows under a permanent is that permanent's real card there.
            for kc in o.known.iter().filter(|k| k.entity != NO_ENTITY) {
                assert_eq!(o.entities[kc.entity as usize].mine, kc.mine, "game {k} step {step} seat {v}: under one of its owner's permanents");
            }
            let seed = rng.next_u64();
            let copy = g.redeal_known_tracked(v, &mut Rng::new(seed));
            let d = diff(&o, &observe(&copy, v));
            assert!(d.is_empty(), "game {k} step {step} seat {v}: the re-dealt copy's observation differs: {d:?}");
            for cross in [false, true] {
                let mut twin = g.clone();
                if twin.test_permute_unknown(v, &mut Rng::new(seed ^ 0x9e37_79b9), cross) {
                    if cross {
                        c.across += 1;
                    } else {
                        c.within += 1;
                    }
                    c.moved += usize::from(twin.test_hidden_key() != g.test_hidden_key());
                    let d = diff(&o, &observe(&twin, v));
                    assert!(d.is_empty(), "game {k} step {step} seat {v} (across zones: {cross}): a twin's observation differs: {d:?}");
                }
            }
        }
    });
    eprintln!("{c:?}");
    c
}

/// The same game gives the same observation (twice, and on a clone); every card is a row of the token table (none
/// missing in Core games); the zones and `known` are sorted; every entity index points at an entity; the scalars are
/// finite.
#[test]
fn deterministic_with_valid_card_rows() {
    let rows = tokens().len();
    let mut obs = Observer::empty();
    let mut n = 0usize;
    each_decision(30, 44_000, 300, |g, k, step| {
        for v in 0..2u8 {
            let a = observe(g, v);
            ob().observe_into(g, v, &mut obs);
            assert_eq!(a, obs, "game {k} step {step}: observe_into differs");
            assert_eq!(a, observe(&g.clone(), v), "game {k} step {step}: a clone's observation differs");
            assert_eq!(a.scalars.len(), N_SCALARS);
            assert!(a.scalars.iter().all(|x| x.is_finite()));
            let ne = a.entities.len() as u16;
            let ent = |e: u16| e == NO_ENTITY || e < ne;
            for e in &a.entities {
                assert!((e.card as usize) < rows, "game {k}: an entity's card is no row");
                assert!(ent(e.at));
                if e.at != NO_ENTITY {
                    assert_eq!(dv(&a.entities[e.at as usize], "type_location"), 1.0, "game {k}: `at` points at a location");
                }
                assert!(e.under.iter().all(|&c| (c as usize) < rows));
            }
            for (z, cards) in a.zones.iter().enumerate() {
                assert!(cards.iter().all(|&c| (c as usize) < rows), "game {k}: zone {} holds a card that is no row", ZONE_NAMES[z]);
                assert!(cards.windows(2).all(|w| w[0] <= w[1]), "zone {} unsorted", ZONE_NAMES[z]);
                assert_eq!(a.scalars[SC_ZONES + z], (cards.len() as f64 / 10.0) as f32);
            }
            assert!(a.known.iter().all(|x| (x.card as usize) < rows && x.zones != 0 && x.zones & !KZ_ALL == 0));
            assert!(a.known.iter().all(|x| x.entity == NO_ENTITY || x.zones == KZ_UNDER), "an entity is a fact under a permanent's");
            assert!(a.known.iter().all(|x| x.entity == NO_ENTITY || (ent(x.entity) && a.entities[x.entity as usize].mine == x.mine)),
                    "a known facedown card is under one of its owner's permanents");
            assert!(a.known.windows(2).all(|w| (w[0].mine, w[0].card, w[0].zones, w[0].position) <= (w[1].mine, w[1].card, w[1].zones, w[1].position)));
            assert!(a.known.iter().all(|x| (x.position == NO_POSITION) || x.zones == KZ_DECK), "a position is a deck fact's");
            for p in a.pending.iter().chain(a.resolving.iter()) {
                assert!(p.card == NO_CARD || (p.card as usize) < rows);
                assert!(p.subject == NO_CARD || (p.subject as usize) < rows);
                assert!(ent(p.source) && ent(p.subject_entity));
                assert!(p.ability == NO_ABILITY || (p.ability as usize) < tokens().abilities[p.card as usize].len());
            }
            assert!(a.picked.iter().all(|p| (p.card as usize) < rows && ent(p.entity) && usize::from(p.role) < PICK_ROLES));
            assert!(a.picked.iter().enumerate().all(|(i, p)| usize::from(p.order) == i), "picks in order");
            n += 1;
        }
    });
    assert!(n > 5_000, "{n} views");
}

/// The champion's 58 scalars and the board evidence block's 15 are `Encoder::position`'s, bit for bit; each
/// character's threat numbers are `Game::exposures_if_exerted` for it alone; each entity's numbers are the move
/// features' (version 4) reading of the same permanent.
#[test]
fn the_champions_numbers_bit_for_bit() {
    // v4's header with the deck-aware blocks and the board evidence block (as tests/encode_evidence.rs builds it).
    let mut h: Value = serde_json::from_str(V4_JSON).unwrap();
    let card_names: Vec<String> = h["card_names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    let mut names: Vec<String> = h["names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    for p in ["library_me", "discard_opp"] {
        names.extend(card_names.iter().map(|n| format!("{p}:{n}")));
    }
    names.extend(evidence_names(card_names.len()));
    h["dim"] = Value::from(names.len());
    h["schema_id"] = Value::from(schema_id(names.len(), &names));
    h["names"] = Value::from(names);
    let ev = Encoder::from_parts(&h.to_string(), V4_BIN, db()).unwrap();
    let at = ev.names().iter().position(|n| n == "ev:drops_me").unwrap();
    let mut x = vec![0f32; ev.dim()];
    let mut entities = 0usize;
    each_decision(30, 45_000, 300, |g, k, step| {
        for v in 0..2u8 {
            ev.position(g, v, &mut x);
            let o = observe(g, v);
            let same = |a: &[f32], b: &[f32]| a.iter().zip(b).all(|(p, q)| p.to_bits() == q.to_bits());
            assert!(same(&o.scalars[..V4_SCALARS.len()], &x[..V4_SCALARS.len()]), "game {k} step {step}: the 58 scalars differ");
            assert!(same(&o.scalars[SC_EV..SC_TURN], &x[at..at + 15]), "game {k} step {step}: the evidence scalars differ");
            let mut board = [0u8; MAX_SLOTS];
            let mut slots = Vec::new();
            for owner in [v, 1 - v] {
                let n = g.encode_board(owner, &mut board);
                slots.extend_from_slice(&board[..n]);
            }
            assert_eq!(slots.len(), o.entities.len());
            for (e, &s) in o.entities.iter().zip(&slots) {
                entities += 1;
                let mut res = Vec::new();
                g.exposures_if_exerted(&[s], &mut res);
                assert_eq!((dv(e, "threatened"), dv(e, "free_kill")), ((res[0].0 as f64 / 4.0) as f32, (res[0].1 as f64 / 4.0) as f32));
                let mut pf = vec![0f32; lorcana_planner::az::PERM_FEATS];
                lorcana_planner::az::perm_feats(&lorcana_planner::az::perm_code(g, s), &mut pf);
                let want = [("strength", pf[1]), ("willpower", pf[2]), ("damage", pf[3]), ("will_left", pf[4]), ("ready", pf[6]),
                            ("dry", pf[7]), ("at_location", pf[8]), ("under", pf[9]), ("challenger", pf[17]), ("resist", pf[18]),
                            ("singer", pf[19])];
                for (name, w) in want {
                    assert_eq!(dv(e, name), w, "game {k}: entity {name}");
                }
                for i in 0..7 {
                    assert_eq!(e.dyn_[D_KEYWORDS + i], pf[10 + i], "game {k}: keyword {i}");
                }
                for i in 0..ENCODE_STATUS_BITS as usize {
                    assert_eq!(e.dyn_[D_STATUS + i], pf[20 + i], "game {k}: status bit {i}");
                }
            }
        }
    });
    assert!(entities > 20_000, "{entities} entities");
}

/// `Game::cardnet_exposures` (the observation's) gives exactly `Game::exposures_if_exerted`'s numbers: every character
/// of random Core games at every decision, all at once and one by one, and a handful of non-characters and empty slots.
#[test]
fn cardnet_exposures_are_exposures_if_exerted() {
    let (mut chars, mut nonzero) = (0usize, 0usize);
    each_decision(60, 47_000, 300, |g, k, step| {
        let mut slots: Vec<u8> = (0..MAX_SLOTS as u8).filter(|&s| g.slot_owner(s).is_some()).collect();
        slots.extend([MAX_SLOTS as u8 - 1, 255]);
        let (mut a, mut b) = (Vec::new(), Vec::new());
        g.exposures_if_exerted(&slots, &mut a);
        g.cardnet_exposures(&slots, &mut b);
        assert_eq!(a, b, "game {k} step {step}: slots {slots:?}");
        for &s in &slots {
            g.cardnet_exposures(&[s], &mut b);
            g.exposures_if_exerted(&[s], &mut a);
            assert_eq!(a, b, "game {k} step {step}: slot {s}");
        }
        chars += slots.len();
        nonzero += usize::from(slots.iter().any(|&s| {
            g.exposures_if_exerted(&[s], &mut a);
            a[0].0 > 0
        }));
    });
    assert!(chars > 20_000 && nonzero > 1_000, "coverage: {chars} slots, {nonzero} positions with a threat");
}

/// Speed: observations per second over real positions (every decision of games stepped with random legal moves from
/// a task file, `CARDNET_TASKS`, else from random Core decks), next to `Encoder::position`'s (v4's 732 inputs and the
/// champion's deck-aware 1,000) on the same positions, and the moves (`Observer::moves`, version 4) next to the
/// search's `move_codes`. `cargo test --profile planner -p lorcana-planner --test cardnet_obs speed -- --ignored
/// --nocapture`.
#[test]
#[ignore]
fn speed() {
    let want = 4_000usize;
    let mut positions: Vec<(Game, u8)> = Vec::new();
    let source = match std::env::var("CARDNET_TASKS") {
        Ok(path) => {
            let tasks = lorcana_planner::tasks::read_tasks(std::path::Path::new(&path), &db()).unwrap();
            let mut rng = Rng::new(99);
            'tasks: for t in &tasks {
                let mut g = t.setup.deal(db(), &t.decks, t.seed);
                for _ in 0..400 {
                    if g.outcome() != Outcome::Ongoing {
                        break;
                    }
                    let legal = g.legal();
                    if legal.len > 1 {
                        positions.push((g.clone(), g.to_move()));
                        if positions.len() >= want {
                            break 'tasks;
                        }
                    }
                    g.apply(legal.as_slice()[rng.gen_index(legal.len)]);
                }
            }
            format!("{} ({} tasks)", path, tasks.len())
        }
        Err(_) => {
            each_decision(200, 46_000, 400, |g, _, _| {
                if positions.len() < want {
                    positions.push((g.clone(), g.to_move()));
                }
            });
            "random Core decks".to_string()
        }
    };
    let mut h: Value = serde_json::from_str(V4_JSON).unwrap();
    let card_names: Vec<String> = h["card_names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    let mut names: Vec<String> = h["names"].as_array().unwrap().iter().map(|v| v.as_str().unwrap().to_string()).collect();
    for p in ["library_me", "discard_opp"] {
        names.extend(card_names.iter().map(|n| format!("{p}:{n}")));
    }
    h["dim"] = Value::from(names.len());
    h["schema_id"] = Value::from(schema_id(names.len(), &names));
    h["names"] = Value::from(names);
    let champion = Encoder::from_parts(&h.to_string(), V4_BIN, db()).unwrap();
    assert_eq!(champion.dim(), 1000);
    let reps = 5;
    let time = |f: &mut dyn FnMut(&Game, u8)| -> f64 {
        let mut best = f64::MAX;
        for _ in 0..reps {
            let t = Instant::now();
            for (g, me) in &positions {
                f(g, *me);
            }
            best = best.min(t.elapsed().as_secs_f64());
        }
        best / positions.len() as f64 * 1e6
    };
    let mut obs = Observer::empty();
    let t_obs = time(&mut |g, me| ob().observe_into(g, me, &mut obs));
    let mut x = vec![0f32; enc().dim()];
    let t_v4 = time(&mut |g, me| enc().position(g, me, &mut x));
    let mut y = vec![0f32; champion.dim()];
    let t_champ = time(&mut |g, me| champion.position(g, me, &mut y));
    let legal: Vec<Vec<Move>> = positions.iter().map(|(g, _)| g.legal().as_slice().to_vec()).collect();
    let mut i = 0usize;
    let mut codes = Vec::new();
    let t_codes = time(&mut |g, me| {
        move_codes(g, me, enc(), &legal[i % legal.len()], MOVES_V4, &mut codes);
        i += 1;
    });
    let mut j = 0usize;
    let mut out = Vec::new();
    let t_moves = time(&mut |g, me| {
        ob().moves_of(g, me, &legal[j % legal.len()], false, &mut out);
        j += 1;
    });
    let (ents, cards, kn) = positions.iter().fold((0usize, 0usize, 0usize), |(e, c, k), (g, me)| {
        let o = observe(g, *me);
        (e + o.entities.len(), c + o.zones.iter().map(Vec::len).sum::<usize>(), k + o.known.len())
    });
    let n = positions.len() as f64;
    eprintln!("speed on {} positions from {source} (fastest of {reps} passes):", positions.len());
    eprintln!("  observe_into          {t_obs:8.2} us/call  {:9.0} obs/s  ({:.1} entities, {:.1} zone cards, {:.1} known per obs)",
              1e6 / t_obs, ents as f64 / n, cards as f64 / n, kn as f64 / n);
    eprintln!("  position v4 (732)     {t_v4:8.2} us/call  {:9.0} /s", 1e6 / t_v4);
    eprintln!("  position champ (1000) {t_champ:8.2} us/call  {:9.0} /s", 1e6 / t_champ);
    eprintln!("  ratio observe / champion position: {:.2}", t_obs / t_champ);
    eprintln!("  moves_of (v4)         {t_moves:8.2} us/call; move_codes (v4) {t_codes:8.2} us/call");
}
