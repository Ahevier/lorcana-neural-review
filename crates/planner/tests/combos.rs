//! Combination positions (src/scenarios/combos.rs, docs/CARDNET.md 9.7 interface 4), on a stub of mechanisms.json and
//! split.json in the interfaces' field names (tests/data/combos/, five real cards) until the real files land:
//!
//! * the loader reads the stub's shapes and ignores fields it doesn't know;
//! * every kind builds for the stub combinations, and every attempt is counted (built, unsupported or failed);
//! * every position is legal, and X and Y are legal on both sides (the same moves), sharing none;
//! * each pair differs in its kind's fact only;
//! * the same (combination, cards, kind, seed) gives the same scenario; another seed another sample;
//! * unsupported uses, properties and kinds are reported with their reasons, never silently dropped;
//! * the harness runs on combination scenarios and reports per kind, property and combination.

use std::path::PathBuf;

use lorcana_engine::{db, Game, Move, Outcome, Rng};
use lorcana_planner::cardnet::tokens::CardTokens;
use lorcana_planner::scenarios::combos::{self, CardNames, ComboConfig, ComboError, Kind, Mechanisms, Split};
use lorcana_planner::scenarios::harness::{self, Decision, Pilot, RefConfig};
use lorcana_planner::scenarios::{legal, Catalog, Scenario};
use serde_json::Value;

const MECHANISMS: &str = include_str!("data/combos/mechanisms.json");
const SPLIT: &str = include_str!("data/combos/split.json");
const SEED: u64 = 20_261_124;

fn catalog() -> Catalog {
    Catalog::new(db(), &CardTokens::builtin())
}

fn names() -> CardNames {
    CardNames::new(&CardTokens::builtin())
}

fn stub() -> (Mechanisms, Split) {
    let n = names();
    (Mechanisms::parse(MECHANISMS, &n).expect("the stub mechanisms"), Split::parse(SPLIT, &n).expect("the stub split"))
}

fn generate(cat: &Catalog, per_kind: usize, seed: u64) -> (Vec<Scenario>, combos::ComboReport) {
    let (m, s) = stub();
    combos::generate(cat, &m, &s, &ComboConfig { per_kind, seed, ..ComboConfig::default() })
}

#[test]
fn the_stub_files_load_tolerantly() {
    let (m, s) = stub();
    assert_eq!(m.format, "lorcana-mechanisms/1");
    assert_eq!(m.abilities.len(), 6);
    assert!(m.unresolved.is_empty(), "{:?}", m.unresolved);
    // an en dash in a name, and a token table id, resolve to the engine's names
    assert_eq!(m.of_card("Tinker Bell - Giant Fairy").count(), 2);
    assert_eq!(m.of_card("Malicious, Mean, and Scary").count(), 1);
    let tb: Vec<_> = m.of_card("Tinker Bell - Giant Fairy").collect();
    assert_eq!((tb[0].ability, tb[0].use_.as_str()), (Some(0), "shift"));
    assert_eq!(tb[1].unrecognised, vec!["listen.victim_type".to_string()]);
    let jetsam = m.of_card("Jetsam - Opportunistic Eel").next().unwrap();
    assert_eq!(jetsam.reads.len(), 1);
    assert_eq!((jetsam.reads[0].prop.as_str(), jetsam.reads[0].via.as_str(), jetsam.reads[0].quant.as_str()), ("damaged", "selector", "chosen"));

    assert_eq!(s.format, "lorcana-combo-split/1");
    assert_eq!(s.combinations.len(), 4);
    assert!(s.unresolved.is_empty(), "{:?}", s.unresolved);
    assert_eq!(s.sets(), vec!["final", "reported", "train", "validation"]);
    assert_eq!(s.excluded_cards, vec!["Shere Khan - Fearsome Tiger".to_string(), "To Wither a Flower".to_string()]);
    // the four ways the stub gives a combination's cards
    for c in &s.combinations {
        assert!(!c.card_pairs().is_empty(), "{}: no cards", c.key);
        for (w, r) in c.card_pairs() {
            assert!(!w.card.contains('>') && !r.card.contains('>'), "{}: a mechanism key read as a card", c.key);
        }
    }
    let by = |k: &str| s.combinations.iter().find(|c| c.key.contains(k)).unwrap();
    assert_eq!(by("damage.chosen.selector@next").writer_cards.len(), 2);
    assert_eq!(by("damage.chosen.selector@next").writer_cards[1].refs, vec!["0".to_string()]);
    assert_eq!(by("damage.chosen.selector@next").writer.fields.get("verb").map(String::as_str), Some("damage"));
    assert_eq!(by("banish.chosen.selector@next").reader_cards[0].card, "Shere Khan - Fearsome Tiger");
    assert_eq!(by("damage.every.selector@now").reader_cards.len(), 1);
    assert_eq!(by("damage.chosen>").pairs.len(), 1);

    // a flat abilities list and a card map read the same as the nested list; a broken file is an error
    let flat = r#"{"abilities": [{"card": "Jetsam - Opportunistic Eel", "ability": 0, "use": "cast", "extra": [1, 2],
                   "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "damage", "via": "selector", "new_field": true}]}]}"#;
    let mapped = r#"{"cards": {"card:2266": [{"use": "cast", "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "damage", "via": "selector"}]}]}}"#;
    for text in [flat, mapped] {
        let f = Mechanisms::parse(text, &names()).expect("a tolerant read");
        let a = f.of_card("Jetsam - Opportunistic Eel").next().expect("Jetsam");
        assert_eq!((a.ability, a.use_.as_str(), a.reads.clone()), (Some(0), "cast", jetsam.reads.clone()), "{text}");
    }
    assert!(Mechanisms::parse("{\"cards\": ", &names()).is_err());
    assert!(Mechanisms::parse("{\"nothing\": 1}", &names()).is_err());
    let unknown = Mechanisms::parse(r#"{"cards": [{"card": "No Such Card - Anywhere", "abilities": []}]}"#, &names()).unwrap();
    assert_eq!(unknown.unresolved, vec!["No Such Card - Anywhere".to_string()]);
}

/// mechanisms.json and split.json as planner/mechanisms.py and planner/combo_split.py lay them out (cards with `label`,
/// abilities by `index`, `unrecognized`, keyword abilities under `keywords`; combinations as a map with `writers` /
/// `readers` naming ability refs, `pairs` "all" or index pairs, `sets.reported` an example name -> keys), with extras.
const EXPORTER_MECHANISMS: &str = r#"{"format": "lorcana-mechanisms/1", "made_by": "planner/mechanisms.py", "graph_sha256": "x",
 "vocab": {"side": ["own", "opponent", "any", "self"]}, "canon": {"damage": ["damage", "chosen"]}, "coverage": {"cards": 4},
 "cards": [
  {"id": "card:2266", "label": "Jetsam - Opportunistic Eel", "type": "Character", "cost": 7, "inks": ["Emerald"],
   "abilities": [{"index": 0, "kind": "effect", "use": "cast",
     "writes": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "damage", "use": "cast", "path": "op:damage"}],
     "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "damage", "via": "selector", "path": "op:damage.selector"},
               {"prop": "damaged", "side": "opponent", "type": "Character", "quant": "exists", "verb": "damage", "via": "condition", "negated": true}],
     "unrecognized": []}], "keywords": []},
  {"id": "card:193", "label": "Tinker Bell - Giant Fairy", "type": "Character", "cost": 6,
   "abilities": [{"index": 0, "kind": "effect", "use": "cast", "writes": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "every", "verb": "damage"}], "reads": [], "unrecognized": []},
                 {"index": 1, "kind": "effect", "use": "trigger:banish_in_challenge", "writes": [], "reads": [], "unrecognized": ["listen.victim_type"]}],
   "keywords": [{"keyword": "Shift", "value": 4, "use": "shift", "writes": [{"prop": "under", "side": "self", "type": "Character", "quant": "self", "verb": "put_under", "path": "kw:Shift"}], "reads": [], "unrecognized": []}]},
  {"id": "card:x1", "label": "Kristoff - Mining the Ruins", "type": "Character", "cost": 3,
   "abilities": [{"index": 0, "kind": "effect", "use": "quest", "writes": [{"prop": "ink", "side": "own", "type": "player", "quant": "none", "verb": "ink"}],
                  "reads": [{"prop": "under", "side": "self", "type": "Character", "quant": "exists", "verb": "ink", "via": "condition"}], "unrecognized": []}],
   "keywords": [{"keyword": "Boost", "value": 1, "use": "activate", "writes": [{"prop": "under", "side": "self", "type": "Character", "quant": "self", "verb": "put_under"}], "reads": [], "unrecognized": []}]},
  {"id": "card:x2", "label": "Malicious, Mean, and Scary", "type": "Action", "cost": 3,
   "abilities": [{"index": 0, "kind": "effect", "use": "sing", "writes": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "every", "verb": "damage"}], "reads": [], "unrecognized": []}], "keywords": []}
 ]}"#;

const EXPORTER_SPLIT: &str = r#"{"format": "lorcana-combo-split/1", "made_by": "planner/combo_split.py", "seed": 20261124,
 "rules": {"set_size": [3, 6]}, "counts": {"combinations": 3},
 "sets": {"train": ["damage.every>damaged:opponent>damage.chosen.selector@next"],
          "validation": ["damage.every>damaged:opponent>damage.chosen.selector@now"], "final": [],
          "reported": {"An Example -> Kristoff": ["put_under.chosen>under:self>ink.exists.condition@next"]}},
 "excluded_cards": ["Kristoff - Mining the Ruins"], "emptied_train": [], "part_coverage": {"k": {"verb": 3}}, "summary": [{"set": "validation"}],
 "combinations": {
  "damage.every>damaged:opponent>damage.chosen.selector@next": {"key": "damage.every>damaged:opponent>damage.chosen.selector@next",
    "writer": {"verb": "damage", "quant": "every"}, "prop": "damaged", "side": "opponent", "reader": {"verb": "damage", "quant": "chosen", "via": "selector"},
    "timing": "next", "writers": [{"card": "Malicious, Mean, and Scary", "abilities": [0]}, {"card": "Tinker Bell - Giant Fairy", "abilities": [0]}],
    "readers": [{"card": "Jetsam - Opportunistic Eel", "abilities": [0]}], "pairs": "all"},
  "damage.every>damaged:opponent>damage.chosen.selector@now": {"key": "damage.every>damaged:opponent>damage.chosen.selector@now",
    "writer": {"verb": "damage", "quant": "every"}, "prop": "damaged", "side": "opponent", "reader": {"verb": "damage", "quant": "chosen", "via": "selector"},
    "timing": "now", "writers": [{"card": "Malicious, Mean, and Scary", "abilities": [0]}, {"card": "Tinker Bell - Giant Fairy", "abilities": [0]}],
    "readers": [{"card": "Jetsam - Opportunistic Eel", "abilities": [0]}], "pairs": [[1, 0]]},
  "put_under.chosen>under:self>ink.exists.condition@next": {"key": "put_under.chosen>under:self>ink.exists.condition@next",
    "writer": {"verb": "put_under", "quant": "chosen"}, "prop": "under", "side": "self", "reader": {"verb": "ink", "quant": "exists", "via": "condition"},
    "timing": "next", "writers": [{"card": "Tinker Bell - Giant Fairy", "abilities": ["kw:Shift"]}],
    "readers": [{"card": "Kristoff - Mining the Ruins", "abilities": [0]}], "pairs": "all"}
 }}"#;

#[test]
fn the_exporters_layout_reads_and_builds() {
    let n = names();
    let m = Mechanisms::parse(EXPORTER_MECHANISMS, &n).expect("the exporter's mechanisms layout");
    assert!(m.unresolved.is_empty(), "{:?}", m.unresolved);
    let tb: Vec<_> = m.of_card("Tinker Bell - Giant Fairy").collect();
    assert_eq!(tb.len(), 3, "two abilities and the Shift keyword");
    assert_eq!((tb[1].ability, tb[1].use_.as_str()), (Some(1), "trigger:banish_in_challenge"));
    assert_eq!(tb[1].unrecognised, vec!["listen.victim_type".to_string()]);
    assert_eq!((tb[2].keyword.as_deref(), tb[2].ability, tb[2].ref_name().as_deref()), (Some("Shift"), None, Some("kw:Shift")));
    let jetsam = m.of_card("Jetsam - Opportunistic Eel").next().unwrap();
    assert_eq!(jetsam.reads[1].flags, vec!["negated".to_string()]);
    let s = Split::parse(EXPORTER_SPLIT, &n).expect("the exporter's split layout");
    assert!(s.unresolved.is_empty(), "{:?}", s.unresolved);
    assert_eq!(s.combinations.len(), 3);
    let set_of = |k: &str| s.combinations.iter().find(|c| c.key == k).unwrap().set.clone();
    assert_eq!(set_of("damage.every>damaged:opponent>damage.chosen.selector@next"), "train");
    assert_eq!(set_of("damage.every>damaged:opponent>damage.chosen.selector@now"), "validation");
    assert_eq!(set_of("put_under.chosen>under:self>ink.exists.condition@next"), "reported");
    let now = s.combinations.iter().find(|c| c.key.ends_with("@now")).unwrap();
    assert_eq!(now.writer_cards[1].refs, vec!["0".to_string()]);
    assert_eq!(now.card_pairs().len(), 1, "an index pair");
    assert_eq!(now.card_pairs()[0].0.card, "Tinker Bell - Giant Fairy");
    let next = s.combinations.iter().find(|c| c.key.ends_with("selector@next")).unwrap();
    assert_eq!(next.card_pairs().len(), 2, "pairs: all");
    let under = s.combinations.iter().find(|c| c.prop == "under").unwrap();
    assert_eq!(under.writer_cards[0].refs, vec!["kw:Shift".to_string()]);

    // the uses mechanisms.json writes
    assert_eq!(combos::UseKind::parse("trigger:challenges"), Ok(combos::UseKind::Challenge));
    assert_eq!(combos::UseKind::parse("trigger:quested"), Ok(combos::UseKind::Quest));
    assert_eq!(combos::UseKind::parse("trigger:banished"), Err(ComboError::Unsupported("use trigger:banished".into())));
    assert_eq!(combos::UseKind::parse("trigger:played"), Err(ComboError::Unsupported("use trigger:played".into())));

    let cat = catalog();
    let (scs, report) = combos::generate(&cat, &m, &s, &ComboConfig { per_kind: 2, seed: SEED, ..ComboConfig::default() });
    assert_eq!(report.total.attempted, 3 * 4 * 2);
    assert_eq!(report.total.attempted, report.total.built + report.total.unsupported + report.total.failed + report.total.excluded);
    // the damage combinations build every kind
    for k in Kind::ALL {
        assert!(scs.iter().any(|s| s.recipe == k.name() && s.combo.as_ref().unwrap().prop == "damaged"), "kind {}: {:?}", k.name(), report.lines());
    }
    // the side `self` combination: help puts the card under Kristoff itself; its other kinds are unsupported, each
    // for its reason
    let selfish: Vec<&Scenario> = scs.iter().filter(|s| s.combo.as_ref().unwrap().side == "self").collect();
    assert!(!selfish.is_empty() && selfish.iter().all(|s| s.recipe == "help" && s.held_out), "{:?}", report.lines());
    for sc in &selfish {
        let kristoff = (0..40u8).find(|&sl| sc.a.slot_owner(sl) == Some(sc.me) && sc.a.encode_perm(sl).0 == cat.by_name("Kristoff - Mining the Ruins").unwrap().id).unwrap();
        assert_eq!((sc.a.encode_under(kristoff).0, sc.b.encode_under(kristoff).0), (1, 0), "{}", sc.id);
        assert_eq!(sc.x, vec![Move::Quest(kristoff)]);
    }
    for why in ["prepare: the reader reads its own state (side self)", "waste: property under has no worthless kind",
                "lethal: the reader's use is a quest (questing for the win uses it too)"] {
        assert!(report.unsupported.contains_key(why), "{why}: {:?}", report.unsupported);
    }
}

#[test]
fn every_kind_builds_for_the_stub_combinations() {
    let cat = catalog();
    let (scs, report) = generate(&cat, 3, SEED);
    for k in Kind::ALL {
        let built = scs.iter().filter(|s| s.recipe == k.name()).count();
        assert!(built >= 2, "kind {} built {built}: {:?}", k.name(), report.lines());
        assert_eq!(report.by_kind[k.name()].built, built);
    }
    // every attempt is counted: 4 combinations x 4 kinds x 3 attempts
    assert_eq!(report.combinations, 4);
    assert_eq!(report.total.attempted, 48);
    for t in report.by_kind.values().chain(report.by_property.values()).chain(report.by_combination.values()).chain(report.by_set.values()).chain([&report.total]) {
        assert_eq!(t.attempted, t.built + t.unsupported + t.failed + t.excluded, "{t:?}");
    }
    assert_eq!(report.total.built, scs.len());
    assert_eq!(report.unsupported.values().sum::<usize>(), report.total.unsupported);
    assert_eq!(report.failed.values().sum::<usize>(), report.total.failed);
    // every combination builds something, every set too
    for (k, t) in &report.by_combination {
        assert!(t.built > 0, "{k}: {t:?}");
    }
    assert_eq!(report.by_set.keys().cloned().collect::<Vec<_>>(), vec!["final", "reported", "train", "validation"]);
    // the stub's every use: shift and sing (writers), cast and quest (readers)
    let uses: std::collections::BTreeSet<String> = scs
        .iter()
        .flat_map(|s| {
            let t = s.combo.as_ref().unwrap();
            [t.writer_use.split(' ').next().unwrap_or("").to_string(), t.reader_use.split(' ').next().unwrap_or("").to_string()]
        })
        .filter(|u| !u.is_empty())
        .collect();
    for u in ["shift", "sing", "cast", "quest"] {
        assert!(uses.contains(u), "no scenario uses {u}: {uses:?}");
    }
    // a subset of the kinds, and one set
    let (m, s) = stub();
    let (only, rep) = combos::generate(&cat, &m, &s, &ComboConfig { kinds: vec![Kind::Waste], per_kind: 1, seed: SEED, set: Some("train".into()), max_combinations: 0 });
    assert_eq!(rep.combinations, 1);
    assert!(only.iter().all(|s| s.recipe == "waste" && s.combo.as_ref().unwrap().set == "train"));
}

#[test]
fn combination_positions_are_legal_with_x_and_y_on_both_sides() {
    let cat = catalog();
    let (scs, _) = generate(&cat, 3, SEED);
    assert!(!scs.is_empty());
    for sc in &scs {
        let t = sc.combo.as_ref().expect("a combination tag");
        assert_eq!(sc.family_name(), t.key);
        assert_eq!(sc.recipe, t.kind);
        assert!(sc.cards.iter().any(|(role, c)| role == "combination" && c == &t.key), "{}", sc.id);
        assert!(sc.cards.iter().any(|(role, c)| role == "reader" && c == &t.reader_card), "{}", sc.id);
        assert!(!t.writer.is_empty() && !t.reader.is_empty() && t.prop == "damaged" && t.side == "opponent", "{t:?}");
        let j = sc.to_json();
        assert_eq!(j["family"], Value::String(t.key.clone()));
        assert_eq!(j["combo"]["kind"], Value::String(t.kind.clone()));
        assert_eq!(sc.held_out, t.set == "reported", "{}", sc.id);
        assert!(!sc.x.is_empty() && !sc.y.is_empty(), "{}", sc.id);
        assert!(!sc.x.iter().any(|m| sc.y.contains(m)), "{}: X and Y share a move", sc.id);
        for k in 0..2 {
            let g = sc.side(k);
            let tag = format!("{} side {k}", sc.id);
            assert_eq!(g.outcome(), Outcome::Ongoing, "{tag}");
            assert_eq!(g.to_move(), sc.me, "{tag}");
            assert!(g.is_settled(), "{tag}: not at a free main-phase decision");
            g.audit().unwrap_or_else(|e| panic!("{tag}: engine audit: {e}"));
            let mut c = g.clone();
            assert_eq!(c.know_audit(), 0, "{tag}: {:?}", c.know_problems());
            let ok = legal(g);
            assert!(ok.len() >= 2, "{tag}: a single move");
            for m in sc.x.iter().chain(&sc.y) {
                assert!(ok.contains(m), "{tag}: {} is not legal", g.describe(*m));
            }
            // the pilot's view: a knowledge re-deal offers the same moves
            let copy = g.redeal_known(sc.me, &mut Rng::new(11 + k as u64));
            assert_eq!(legal(&copy), ok, "{tag}: the re-dealt copy offers other moves");
        }
    }
}

/// The players' fields of `summary` whose values differ between the positions (lore, ink, hand, deck, discard,
/// inkwell, board...), as (player, field).
fn differing(a: &Game, b: &Game) -> Vec<(usize, String)> {
    let (sa, sb) = (a.summary(), b.summary());
    assert_eq!(sa["turn"], sb["turn"]);
    assert_eq!(sa["active"], sb["active"]);
    let mut v = Vec::new();
    for p in 0..2usize {
        for (k, x) in sa["players"][p].as_object().expect("a player") {
            if &sb["players"][p][k] != x {
                v.push((p, k.clone()));
            }
        }
    }
    v
}

fn one_entry_swapped(a: &Value, b: &Value) -> bool {
    let (mut x, mut y): (Vec<String>, Vec<String>) =
        (a.as_array().unwrap().iter().map(|v| v.to_string()).collect(), b.as_array().unwrap().iter().map(|v| v.to_string()).collect());
    if x.len() != y.len() {
        return false;
    }
    x.sort();
    y.sort();
    let mut rest = y.clone();
    let mut only_x = 0;
    for e in &x {
        match rest.iter().position(|f| f == e) {
            Some(i) => {
                rest.remove(i);
            }
            None => only_x += 1,
        }
    }
    only_x == 1 && rest.len() == 1
}

#[test]
fn each_pair_differs_in_its_kinds_fact() {
    let cat = catalog();
    let (scs, _) = generate(&cat, 3, SEED);
    for sc in &scs {
        let (a, b) = (&sc.a, &sc.b);
        let tag = sc.id.as_str();
        let diff = differing(a, b);
        let field = |g: &Game, p: usize, k: &str| g.summary()["players"][p][k].clone();
        match sc.recipe.as_str() {
            // the opponent's damaged characters: only their board differs, with damage counters in A alone
            "help" => {
                assert_eq!(diff, vec![(1, "board".to_string())], "{tag}");
                assert!(field(a, 1, "board").to_string().contains("dmg1") && !field(b, 1, "board").to_string().contains("dmg1"), "{tag}");
            }
            // worthwhile damaged characters in A, a worthless damaged one in B: only their board differs
            "waste" => {
                assert_eq!(diff, vec![(1, "board".to_string())], "{tag}");
                assert!(field(a, 1, "board").to_string().contains("dmg1") && field(b, 1, "board").to_string().contains("dmg1"), "{tag}");
            }
            // the reader in hand (or in play since this turn) in A, a vanilla card in its place in B
            "prepare" => {
                assert_eq!(diff.len(), 1, "{tag}: {diff:?}");
                let (p, k) = &diff[0];
                assert!(*p == 0 && (k == "hand" || k == "board"), "{tag}: {diff:?}");
                assert!(one_entry_swapped(&field(a, 0, k), &field(b, 0, k)), "{tag}: more than one card differs");
            }
            // the mover's lore: one quest short of 20 in B
            "lethal" => {
                assert_eq!(diff, vec![(0, "lore".to_string())], "{tag}");
                assert!(a.lore(sc.me) < b.lore(sc.me), "{tag}");
            }
            other => panic!("{tag}: kind {other}"),
        }
        // the hidden zones are the same but where the fact moves a card
        for p in 0..2u8 {
            if !diff.iter().any(|(q, k)| *q == p as usize && k == "hand") {
                assert_eq!(a.test_hidden_cards(p), b.test_hidden_cards(p), "{tag}: seat {p}'s hidden cards differ");
            }
        }
        assert_eq!(a.know_view(sc.me), b.know_view(sc.me), "{tag}: the mover's knowledge differs");
    }
}

#[test]
fn the_same_combination_cards_kind_and_seed_give_the_same_scenario() {
    let cat = catalog();
    let (one, r1) = generate(&cat, 2, SEED);
    let (two, r2) = generate(&cat, 2, SEED);
    assert_eq!(one.len(), two.len());
    assert_eq!(r1.to_json(), r2.to_json());
    for (x, y) in one.iter().zip(&two) {
        assert_eq!(x.to_json(), y.to_json(), "{}", x.id);
        for k in 0..2 {
            assert_eq!(x.side(k).summary(), y.side(k).summary(), "{} side {k}", x.id);
            assert_eq!(x.side(k).fingerprint(), y.side(k).fingerprint(), "{} side {k}", x.id);
        }
    }
    // one scenario rebuilt from its own (combination, cards, kind, seed)
    let (m, s) = stub();
    for sc in &one {
        let t = sc.combo.as_ref().unwrap();
        let c = s.combinations.iter().find(|c| c.key == t.key).unwrap();
        let (w, r) = c.card_pairs().into_iter().find(|(w, r)| w.card == t.writer_card && r.card == t.reader_card).unwrap();
        let again = combos::build_combo(&cat, &m, &s, c, &w, &r, Kind::parse(&t.kind).unwrap(), t.seed).expect("the same scenario");
        assert_eq!(again.to_json(), sc.to_json(), "{}", sc.id);
        assert_eq!(again.a.fingerprint(), sc.a.fingerprint());
        assert_eq!(again.b.fingerprint(), sc.b.fingerprint());
    }
    // another seed, another sample
    let (other, _) = generate(&cat, 2, SEED + 1);
    let ids = |v: &[Scenario]| v.iter().map(|s| s.to_json().to_string()).collect::<Vec<_>>();
    assert_ne!(ids(&one), ids(&other));
}

/// A stub of unsupported cases, with real cards: a property this generator can't set up (banished: Marching Off to
/// Battle reads it), a reader used by another trigger (Buzz Lightyear - On the Way: whenever its player plays a
/// character), and an activated ability whose cost banishes its card (Potion of Malice).
const UNSUPPORTED_MECHANISMS: &str = r#"{"format": "lorcana-mechanisms/1", "cards": [
  {"card": "Shere Khan - Fearsome Tiger", "abilities": [{"ability": 0, "use": "quest",
     "writes": [{"prop": "banished", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "banish"}], "reads": []}]},
  {"card": "Marching Off to Battle", "abilities": [{"ability": 0, "use": "cast", "writes": [],
     "reads": [{"prop": "banished", "side": "any", "type": "Character", "quant": "count", "verb": "draw", "via": "condition"}]}]},
  {"card": "Malicious, Mean, and Scary", "abilities": [{"ability": 0, "use": "sing",
     "writes": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "every", "verb": "damage"}], "reads": []}]},
  {"card": "Buzz Lightyear - On the Way", "abilities": [{"ability": 1, "use": "played_character", "writes": [],
     "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "chosen", "verb": "damage", "via": "selector"}]}]},
  {"card": "Potion of Malice", "abilities": [{"ability": 1, "use": "activate", "writes": [],
     "reads": [{"prop": "damaged", "side": "opponent", "type": "Character", "quant": "every", "verb": "apply", "via": "selector"}]}]}
]}"#;

const UNSUPPORTED_SPLIT: &str = r#"{"format": "lorcana-combo-split/1", "combinations": [
  {"key": "banish>banished>draw@now", "writer": "banish.chosen", "reader": "draw.count.condition", "prop": "banished", "side": "any",
   "timing": "now", "writer_cards": ["Shere Khan - Fearsome Tiger"], "reader_cards": ["Marching Off to Battle"], "set": "train"},
  {"key": "damage.every>damaged>played_trigger@next", "writer": "damage.every", "reader": "damage.chosen.selector", "prop": "damaged",
   "side": "opponent", "timing": "next", "writer_cards": ["Malicious, Mean, and Scary"], "reader_cards": ["Buzz Lightyear - On the Way"], "set": "train"},
  {"key": "damage.every>damaged>banish_cost@now", "writer": "damage.every", "reader": "apply.every.selector", "prop": "damaged",
   "side": "opponent", "timing": "now", "writer_cards": ["Malicious, Mean, and Scary"], "reader_cards": ["Potion of Malice"], "set": "train"},
  {"key": "damage.every>lore>anything@now", "writer": "damage.every", "reader": "anything", "prop": "lore", "side": "own",
   "timing": "now", "writer_cards": ["Malicious, Mean, and Scary"], "reader_cards": ["Potion of Malice"], "set": "train"}
]}"#;

#[test]
fn unsupported_cases_are_reported_never_silent() {
    let cat = catalog();
    let n = names();
    let m = Mechanisms::parse(UNSUPPORTED_MECHANISMS, &n).unwrap();
    let s = Split::parse(UNSUPPORTED_SPLIT, &n).unwrap();
    assert!(m.unresolved.is_empty() && s.unresolved.is_empty());
    let (scs, report) = combos::generate(&cat, &m, &s, &ComboConfig { per_kind: 2, seed: SEED, ..ComboConfig::default() });
    assert!(scs.is_empty(), "built {:?}", scs.iter().map(|s| &s.id).collect::<Vec<_>>());
    assert_eq!(report.total.attempted, 4 * 4 * 2);
    assert_eq!(report.total.built, 0);
    assert_eq!(report.total.attempted, report.total.unsupported + report.total.failed + report.total.excluded);
    let count = |r: &str| report.unsupported.get(r).copied().unwrap_or(0);
    // a property: every kind of both combinations reading it
    assert_eq!(count("property banished"), 8, "{:?}", report.unsupported);
    assert_eq!(count("property lore"), 8, "{:?}", report.unsupported);
    assert_eq!(report.by_property["banished"].unsupported, 8);
    assert_eq!(report.by_property["lore"].unsupported, 8);
    // a use: every kind needs the reader's use
    assert_eq!(count("reader use played_character"), 8, "{:?}", report.unsupported);
    assert_eq!(report.by_combination["damage.every>damaged>played_trigger@next"].unsupported, 8);
    // an activated ability's cost
    assert_eq!(count("activate: a cost of kind extra"), 8, "{:?}", report.unsupported);
    // the examples name the cards
    assert!(report.examples["property banished"].iter().any(|e| e.contains("Marching Off to Battle")));
    // the same through build_combo, one at a time
    let c = &s.combinations[1];
    let (w, r) = c.card_pairs()[0].clone();
    match combos::build_combo(&cat, &m, &s, c, &w, &r, Kind::Help, 1) {
        Err(ComboError::Unsupported(why)) => assert_eq!(why, "reader use played_character"),
        other => panic!("{:?}", other.map(|s| s.id)),
    }
    // a kind this generator can't build for a use: lethal for a reader used by questing (the stub's Shere Khan)
    let (sm, ss) = stub();
    let c = ss.combinations.iter().find(|c| c.key.contains("banish.chosen.selector@next")).unwrap();
    let (w, r) = c.card_pairs()[0].clone();
    match combos::build_combo(&cat, &sm, &ss, c, &w, &r, Kind::Lethal, 1) {
        Err(e @ ComboError::Unsupported(_)) => assert!(e.reason().starts_with("lethal:"), "{e:?}"),
        other => panic!("{:?}", other.map(|s| s.id)),
    }
    // the report's JSON carries the reasons
    let j = report.to_json();
    assert_eq!(j["unsupported_reasons"]["property lore"], 8);
    assert_eq!(j["by_kind"]["help"]["attempted"], 8);
}

#[test]
fn derive_links_every_writer_to_every_reader() {
    let (m, _) = stub();
    let s = Split::derive(&m);
    assert!(!s.combinations.is_empty());
    assert!(s.combinations.iter().all(|c| c.set == "all" && c.prop == "damaged" && c.side == "opponent"));
    // Malicious (damage every) reaches Jetsam's chosen damage, at both timings
    for timing in ["now", "next"] {
        let c = s.combinations.iter().find(|c| c.key == format!("damage.every>damaged.opponent>damage.chosen.selector@{timing}")).expect(timing);
        assert!(c.writer_cards.iter().any(|w| w.card == "Malicious, Mean, and Scary"));
        assert!(c.reader_cards.iter().any(|r| r.card == "Jetsam - Opportunistic Eel"));
    }
}

/// A pilot that isn't a network: always the first move of the list, one-hot.
struct First;

impl Pilot for First {
    fn name(&self) -> String {
        "first".into()
    }

    fn decide(&mut self, _g: &Game, _me: u8, legal: &[Move], _seed: u64) -> Decision {
        let mut policy = vec![0f32; legal.len()];
        policy[0] = 1.0;
        Decision { chosen: 0, value: 0.0, policy }
    }

    fn stochastic(&self) -> bool {
        false
    }
}

fn champion_files() -> Option<(PathBuf, PathBuf)> {
    let lab = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../");
    let net = std::env::var("SCENARIO_NET").map(PathBuf::from).unwrap_or(lab.join("planner/runs/az-loop-v4-20261122/b3/loop/nets/net-008.json"));
    let enc = std::env::var("SCENARIO_ENCODER").map(PathBuf::from).unwrap_or(lab.join("planner/runs/az-scale-20261120/encoder/encoder.json"));
    (net.exists() && enc.exists()).then_some((net, enc))
}

#[test]
fn the_harness_runs_on_combination_scenarios() {
    let cat = catalog();
    let (scs, mut report) = generate(&cat, 1, SEED);
    let refs: Vec<&Scenario> = scs.iter().collect();
    let make = || -> Box<dyn Pilot> { Box::new(First) };
    let res = harness::run_all(&refs, &make, 2, 3, 2);
    assert_eq!(res.len(), scs.len());
    for (r, sc) in res.iter().zip(&scs) {
        assert_eq!(r.combo, sc.combo);
        let j = r.to_json("first");
        assert_eq!(j["family"], Value::String(sc.family_name()));
        assert_eq!(j["combo"]["key"], Value::String(sc.family_name()));
    }
    let sum = harness::summarize_combos(&res, 100, 1);
    for k in ["help", "prepare", "waste", "lethal"] {
        assert!(sum["kinds"][k]["pairs"].as_u64().unwrap() > 0, "kind {k}: {sum}");
    }
    assert!(sum["properties"]["damaged"]["pairs"].as_u64().unwrap() > 0);
    let open = scs.iter().filter(|s| !s.held_out).count();
    assert_eq!(sum["overall"]["pairs"].as_u64().unwrap() as usize, open);
    assert_eq!(sum["reported"]["pairs"].as_array().unwrap().len(), scs.len() - open);
    let combos_n: u64 = sum["combinations"].as_object().unwrap().values().map(|g| g["pairs"].as_u64().unwrap()).sum();
    assert_eq!(combos_n as usize, open);
    // the reference check, when the champion's files are here
    let Some((net_path, enc_path)) = champion_files() else {
        eprintln!("the champion's files are not on this machine: the reference part of the test is skipped");
        return;
    };
    let enc = lorcana_planner::encode::Encoder::try_load(&enc_path).expect("the champion's encoder");
    let net = lorcana_planner::az::AzNet::load(&net_path, &enc).expect("the champion's network");
    let few: Vec<Scenario> = Kind::ALL.iter().filter_map(|k| scs.iter().find(|s| s.recipe == k.name()).cloned()).collect();
    let verdicts = harness::reference_all(&few, &net, &enc, &RefConfig { sims: 16, seeds: 2, ..RefConfig::default() }, 2);
    assert_eq!(verdicts.len(), few.len());
    for v in &verdicts {
        assert!(v.d.iter().all(|d| d.is_finite()) && v.shift.is_finite(), "{}", v.reason);
    }
    report.add_verdicts(&few, &verdicts.iter().map(|v| v.keep).collect::<Vec<_>>());
    assert!(report.judged);
    let judged: usize = report.by_kind.values().map(|t| t.kept + t.dropped).sum();
    assert_eq!(judged, few.len());
    // balancing a non-lethal pair changes only the lore, the same on both sides
    for kind in ["help", "prepare", "waste"] {
        let mut sc = few.iter().find(|s| s.recipe == kind).unwrap().clone();
        let before = differing(&sc.a, &sc.b);
        let lore = harness::balance(&mut sc, &net, &enc);
        assert_eq!((sc.a.lore(sc.me), sc.b.lore(sc.me)), (lore, lore));
        let (lore, opp) = harness::balance_combo(&mut sc, &net, &enc);
        assert_eq!((sc.a.lore(sc.me), sc.b.lore(sc.me), sc.a.lore(1 - sc.me), sc.b.lore(1 - sc.me)), (lore, lore, opp, opp), "{}", sc.id);
        assert_eq!(differing(&sc.a, &sc.b), before, "{}", sc.id);
    }
    // a lethal pair: only A's mover lore moves (B stays one quest short of 20), still with no quest winning in A
    let mut sc = scs.iter().find(|s| s.recipe == "lethal").unwrap().clone();
    let lore_b = sc.b.lore(sc.me);
    let (lore_a, opp) = harness::balance_combo(&mut sc, &net, &enc);
    assert_eq!(sc.b.lore(sc.me), lore_b);
    assert_eq!((sc.a.lore(sc.me), sc.a.lore(1 - sc.me), sc.b.lore(1 - sc.me)), (lore_a, opp, opp));
    assert_eq!(differing(&sc.a, &sc.b), vec![(0, "lore".to_string())]);
    for m in legal(&sc.a).into_iter().filter(|m| matches!(m, Move::Quest(_))) {
        let mut g = sc.a.clone();
        g.apply(m);
        assert_eq!(g.outcome(), Outcome::Ongoing, "{}: a quest wins in A after balancing", sc.id);
    }
}

/// Every card a position holds: both seats' hands, discards, permanents, and hidden zones (deck, inkwell, facedown).
fn cards_in(g: &Game) -> Vec<u16> {
    let mut v = Vec::new();
    for p in 0..2u8 {
        for zone in g.test_hidden_cards(p) {
            v.extend(zone);
        }
        v.extend(g.encode_hand(p));
        v.extend(g.encode_discard(p));
    }
    v.extend((0..40u8).filter(|&sl| g.slot_owner(sl).is_some()).map(|sl| g.encode_perm(sl).0));
    v
}

#[test]
fn practice_is_train_only_and_holds_no_excluded_card() {
    let cat = catalog();
    let (m, s) = stub();
    let cfg = ComboConfig { per_kind: 3, seed: SEED, ..ComboConfig::default() };
    let (scs, report) = combos::practice(&cat, &m, &s, &cfg).expect("practice");
    assert!(!scs.is_empty());
    assert!(scs.iter().all(|sc| sc.combo.as_ref().unwrap().set == "train"));
    assert_eq!(report.by_set.keys().cloned().collect::<Vec<_>>(), vec!["train"]);
    assert!(combos::practice(&cat, &m, &s, &ComboConfig { set: Some("validation".into()), ..cfg.clone() }).is_err());
    // no excluded card anywhere in a practice position; in a held-out one only as its combination's own card
    // A52 is fixed (engine d15d9b6): Prince Charming - Protector of the Realm is no longer skipped by itself
    assert!(!s.banned().iter().any(|n| n == "Prince Charming - Protector of the Realm"));
    let banned: Vec<u16> = s.banned().iter().filter_map(|n| cat.by_name(n).map(|c| c.id)).collect();
    assert!(banned.len() >= 2);
    let (all, _) = generate(&cat, 3, SEED);
    for sc in scs.iter().chain(&all) {
        let t = sc.combo.as_ref().unwrap();
        let own: Vec<u16> = if t.set == "train" {
            Vec::new()
        } else {
            [&t.reader_card, &t.writer_card].iter().filter_map(|n| cat.by_name(n).map(|c| c.id)).collect()
        };
        for g in [&sc.a, &sc.b] {
            for c in cards_in(g) {
                assert!(!banned.contains(&c) || own.contains(&c), "{}: holds the excluded card {}", sc.id, cat.name(c));
            }
        }
    }
    // a train combination whose reader is excluded builds nothing, and says why
    let mut s2 = s.clone();
    for c in s2.combinations.iter_mut().filter(|c| c.card_pairs().iter().any(|(_, r)| r.card == "Shere Khan - Fearsome Tiger")) {
        c.set = "train".into();
    }
    let (built, rep) = combos::practice(&cat, &m, &s2, &cfg).unwrap();
    assert!(built.iter().all(|sc| sc.combo.as_ref().unwrap().reader_card != "Shere Khan - Fearsome Tiger"));
    let k = "damage.every>damaged.opponent>banish.chosen.selector@next";
    assert_eq!(rep.by_combination[k].excluded, rep.by_combination[k].attempted);
    assert!(rep.excluded.keys().any(|r| r.contains("excluded card")), "{:?}", rep.excluded);
}

const SAMPLE_MECHANISMS: &str = include_str!("data/combos/sample-mechanisms.json");
const SAMPLE_SPLIT: &str = include_str!("data/combos/sample-split.json");

#[test]
fn the_new_facts_build_on_real_records() {
    // records copied from the real mechanisms.json and split.json (tests/data/combos/sample-*.json): a keyword granted, a
    // stat changed, a count of cards in a discard, this turn's history, and cards in hand
    let cat = catalog();
    let n = names();
    let m = Mechanisms::parse(SAMPLE_MECHANISMS, &n).expect("the sample mechanisms");
    let s = Split::parse(SAMPLE_SPLIT, &n).expect("the sample split");
    assert!(m.unresolved.is_empty() && s.unresolved.is_empty(), "{:?} {:?}", m.unresolved, s.unresolved);
    let (scs, report) = combos::generate(&cat, &m, &s, &ComboConfig { kinds: vec![Kind::Help], per_kind: 3, seed: SEED, ..ComboConfig::default() });
    let by = |r: &str| -> Vec<&Scenario> { scs.iter().filter(|sc| sc.combo.as_ref().unwrap().reader_card == r).collect() };
    let readers = ["The Horseman Strikes!", "Ranger Plane", "Bouncing Ducky - Sid's Toy", "Wind-Up Frog - Sid's Toy", "Jafar - Keeper of Secrets"];
    for r in readers {
        assert!(!by(r).is_empty(), "{r} built no help pair: {:?}", report.lines());
    }
    let me = 0u8;
    let mine = |g: &Game, p: u8| -> Vec<u8> { (0..40u8).filter(|&sl| g.slot_owner(sl) == Some(p)).collect() };
    for sc in by("The Horseman Strikes!") {
        let evasive = |g: &Game| mine(g, 1).into_iter().filter(|&sl| g.test_evasive(sl)).count();
        assert!(evasive(&sc.a) > evasive(&sc.b), "{}: a keyword granted in A only", sc.id);
    }
    for sc in by("Ranger Plane") {
        let strong = |g: &Game| mine(g, me).into_iter().filter(|&sl| g.test_strength(sl) > 10).count();
        assert!(strong(&sc.a) > strong(&sc.b), "{}: a stat past its bound in A only", sc.id);
    }
    for sc in by("Bouncing Ducky - Sid's Toy") {
        assert!(sc.a.encode_discard(me).len() > sc.b.encode_discard(me).len(), "{}: cards in the discard in A only", sc.id);
    }
    for sc in by("Wind-Up Frog - Sid's Toy") {
        assert!(sc.a.scenario_history_count("banished", me) > sc.b.scenario_history_count("banished", me), "{}: this turn's history", sc.id);
        assert_eq!(sc.a.encode_discard(me), sc.b.encode_discard(me), "{}: the banished card's place, on both sides", sc.id);
    }
    for sc in by("Jafar - Keeper of Secrets") {
        assert!(sc.a.encode_hand(me).len() > sc.b.encode_hand(me).len(), "{}: cards in hand in A only", sc.id);
    }
    // and every one is legal with X and Y on both sides
    for sc in &scs {
        for k in 0..2 {
            let g = sc.side(k);
            assert!(g.outcome() == Outcome::Ongoing && g.is_settled() && g.audit().is_ok(), "{} side {k}", sc.id);
            let ok = legal(g);
            assert!(sc.x.iter().chain(&sc.y).all(|m| ok.contains(m)), "{} side {k}", sc.id);
        }
    }
}
