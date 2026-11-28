//! Card definitions. The database is immutable and shared via `Arc`; a game
//! state only stores card indices.

use std::collections::HashMap;
use std::sync::Arc;

use serde::Deserialize;

use crate::compile::{self, RawAbility, rebase_control};
use crate::effect::*;

pub const MAX_ABILITIES: usize = 4;
pub const MAX_STATICS: usize = 4;
pub const MAX_NAMES: usize = 3;
pub const MAX_CLASSES: usize = 6;

#[derive(Clone, Copy, Debug)]
pub struct Ability {
    pub trigger: Trigger,
    pub cost: Cost,
    pub ip: u16,
    pub len: u16,
    pub once: bool,
}

impl Default for Ability {
    fn default() -> Self {
        Self {
            trigger: Trigger::Spell,
            cost: Cost::None,
            ip: 0,
            len: 0,
            once: false,
        }
    }
}

#[derive(Clone, Debug)]
pub struct CardDef {
    pub id: u32,
    pub name: u16,
    pub name_ids: [u16; MAX_NAMES],
    pub name_len: u8,
    pub full_name: String,
    pub set_code: String,
    pub cost: u8,
    pub inkable: bool,
    pub inks: u8,
    pub ctype: CType,
    pub strength: i8,
    pub willpower: i8,
    pub lore: i8,
    pub move_cost: u8,
    pub classes: [u16; MAX_CLASSES],
    pub class_len: u8,
    pub kw: Keywords,
    pub abilities: [Ability; MAX_ABILITIES],
    pub ability_len: u8,
    pub statics: [StaticFx; MAX_STATICS],
    pub static_len: u8,
    pub enters_exerted: bool,
    pub may_enter_exerted: bool,
    /// Non-optional entry rule. The play action stays a normal play; the character still enters exerted.
    pub forced_exerted: bool,
    pub is_song: bool,
    pub max_copies: u8,
    pub implemented: bool,
    pub fail: String,
    /// Index into `CardDb::lab.cards`, or `u16::MAX` when this card has no lab program.
    pub lab_ix: u16,
}

impl CardDef {
    pub fn has_class(&self, id: u16) -> bool {
        self.classes[..self.class_len as usize].contains(&id)
    }

    pub fn has_name(&self, id: u16) -> bool {
        self.name == id || self.name_ids[..self.name_len as usize].contains(&id)
    }

    pub fn kind_matches(&self, kind: Kind) -> bool {
        match kind {
            Kind::Any => true,
            Kind::Character => self.ctype == CType::Character,
            Kind::Item => self.ctype == CType::Item,
            Kind::Action => self.ctype == CType::Action && !self.is_song,
            Kind::Song => self.is_song || (self.ctype == CType::Action && self.is_song),
            Kind::Location => self.ctype == CType::Location,
        }
    }
}

#[derive(Clone, Debug)]
pub struct CardSpec {
    pub full_name: String,
    pub name: String,
    pub names: Vec<String>,
    pub set_code: String,
    pub cost: u8,
    pub inkable: bool,
    pub inks: u8,
    pub ctype: CType,
    pub strength: i8,
    pub willpower: i8,
    pub lore: i8,
    pub move_cost: u8,
    pub classes: Vec<String>,
    pub kw: Keywords,
    pub abilities: Vec<AbilitySpec>,
    pub statics: Vec<StaticFx>,
    pub enters_exerted: bool,
    pub may_enter_exerted: bool,
    pub is_song: bool,
    pub max_copies: u8,
    pub implemented: bool,
    pub text: String,
    pub fail: String,
    pub source_id: u32,
}

impl CardSpec {
    pub fn blank(full_name: &str, name: &str, ctype: CType, cost: u8) -> Self {
        Self {
            full_name: full_name.to_string(),
            name: name.to_string(),
            names: vec![name.to_string()],
            set_code: "T".into(),
            cost,
            inkable: true,
            inks: INK_AMBER,
            ctype,
            strength: 1,
            willpower: 1,
            lore: 1,
            move_cost: 1,
            classes: Vec::new(),
            kw: Keywords::default(),
            abilities: Vec::new(),
            statics: Vec::new(),
            enters_exerted: false,
            may_enter_exerted: false,
            is_song: false,
            max_copies: 4,
            implemented: true,
            text: String::new(),
            fail: String::new(),
            source_id: 0,
        }
    }

    pub fn character(full_name: &str, cost: u8, strength: i8, willpower: i8, lore: i8) -> Self {
        let mut s = Self::blank(full_name, full_name, CType::Character, cost);
        s.strength = strength;
        s.willpower = willpower;
        s.lore = lore;
        s
    }

    pub fn action(full_name: &str, cost: u8) -> Self {
        let mut s = Self::blank(full_name, full_name, CType::Action, cost);
        s.strength = 0;
        s.willpower = 0;
        s.lore = 0;
        s
    }

    pub fn item(full_name: &str, cost: u8) -> Self {
        let mut s = Self::blank(full_name, full_name, CType::Item, cost);
        s.strength = 0;
        s.willpower = 0;
        s.lore = 0;
        s
    }

    pub fn location(full_name: &str, cost: u8, move_cost: u8, willpower: i8, lore: i8) -> Self {
        let mut s = Self::blank(full_name, full_name, CType::Location, cost);
        s.move_cost = move_cost;
        s.willpower = willpower;
        s.lore = lore;
        s.strength = 0;
        s
    }
}

#[derive(Clone, Debug)]
pub struct Interner {
    values: Vec<String>,
    map: HashMap<String, u16>,
}

impl Interner {
    pub fn new() -> Self {
        let mut map = HashMap::new();
        map.insert(String::new(), 0);
        Self {
            values: vec![String::new()],
            map,
        }
    }

    pub fn intern(&mut self, raw: &str) -> u16 {
        let key = normalize_key(raw);
        if let Some(id) = self.map.get(&key) {
            return *id;
        }
        let id = self.values.len() as u16;
        self.map.insert(key.clone(), id);
        self.values.push(key);
        id
    }

    pub fn id(&self, raw: &str) -> u16 {
        let key = normalize_key(raw);
        self.map.get(&key).copied().unwrap_or(0)
    }

    pub fn get(&self, raw: &str) -> Option<u16> {
        let key = normalize_key(raw);
        self.map.get(&key).copied().filter(|id| *id != 0)
    }

    pub fn lookup(&self, id: u16) -> &str {
        self.values.get(id as usize).map(|s| s.as_str()).unwrap_or("")
    }

    pub fn iter(&self) -> impl Iterator<Item = (&str, u16)> {
        self.values.iter().enumerate().filter_map(|(i, s)| {
            if i == 0 {
                None
            } else {
                Some((s.as_str(), i as u16))
            }
        })
    }
}

impl Default for Interner {
    fn default() -> Self {
        Self::new()
    }
}

pub fn normalize_key(raw: &str) -> String {
    raw.split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase()
}

#[derive(Clone, Debug)]
pub struct CardDb {
    pub cards: Vec<CardDef>,
    pub program: Vec<Instr>,
    pub names: Interner,
    pub classes: Interner,
    pub lab: crate::lab::LabCatalog,
    by_full: HashMap<String, u16>,
    /// A one-instruction Support program, for Support granted by card text or effects.
    pub support_ip: u16,
}

impl CardDb {
    pub fn load_default() -> Self {
        // Baked in at compile time so a shipped binary does not need the repo tree.
        Self::from_json(include_str!("../../../data/cards.json"))
    }

    pub fn load_path(path: &std::path::Path) -> Self {
        let text = std::fs::read_to_string(path)
            .unwrap_or_else(|err| panic!("reading {}: {err}", path.display()));
        Self::from_json(&text)
    }

    pub fn from_json(text: &str) -> Self {
        let file: RawFile = serde_json::from_str(text).expect("cards.json");
        let mut names = Interner::new();
        let mut classes = Interner::new();
        for card in &file.cards {
            names.intern(&card.name);
            for n in &card.names {
                names.intern(n);
            }
            for s in &card.subtypes {
                classes.intern(s);
            }
        }
        let mut specs = Vec::with_capacity(file.cards.len());
        for card in &file.cards {
            let inks = ink_mask(&card.colors);
            let abilities: Vec<RawAbility> = card
                .abilities
                .iter()
                .map(|a| RawAbility {
                    kind: a.t.clone(),
                    effect: a.e.clone(),
                    costs: a.c.clone(),
                    keyword: a.k.clone(),
                    keyword_number: a.num,
                })
                .collect();
            let mut spec = compile::compile_raw(
                &card.full_name,
                &card.name,
                &card.names,
                &card.set_code,
                card.cost,
                card.inkable,
                inks,
                &card.ctype,
                card.strength.unwrap_or(0),
                card.willpower.unwrap_or(0),
                card.lore.unwrap_or(0),
                card.move_cost.unwrap_or(0),
                &card.subtypes,
                &abilities,
                &card.effects,
                card.max_copies,
                &card.text,
                &names,
                &classes,
            );
            spec.source_id = card.id;
            specs.push(spec);
        }
        let lab = crate::lab::LabCatalog::parse(
            include_str!("../../../data/executable.min.json"),
            &mut names,
            &mut classes,
        );
        Self::build(specs, names, classes, lab)
    }

    pub fn from_specs(specs: Vec<CardSpec>) -> Arc<Self> {
        let mut names = Interner::new();
        let mut classes = Interner::new();
        for spec in &specs {
            names.intern(&spec.name);
            for n in &spec.names {
                names.intern(n);
            }
            for c in &spec.classes {
                classes.intern(c);
            }
        }
        Arc::new(Self::build(specs, names, classes, crate::lab::LabCatalog::empty()))
    }

    fn build(specs: Vec<CardSpec>, names: Interner, classes: Interner, lab: crate::lab::LabCatalog) -> Self {
        let mut program = Vec::new();
        let mut cards = Vec::with_capacity(specs.len());
        let mut by_full = HashMap::new();
        for spec in specs {
            let mut abilities = [Ability::default(); MAX_ABILITIES];
            let mut ability_len = 0u8;
            if spec.implemented {
                for ability in &spec.abilities {
                    if ability_len as usize >= MAX_ABILITIES {
                        break;
                    }
                    let start = program.len() as u16;
                    let mut ops = ability.ops.clone();
                    rebase_control(&mut ops, start);
                    program.extend(ops);
                    let end = program.len() as u16;
                    abilities[ability_len as usize] = Ability {
                        trigger: ability.trigger,
                        cost: ability.cost,
                        ip: start,
                        len: end.saturating_sub(start),
                        once: ability.once,
                    };
                    ability_len += 1;
                }
            }
            // The Support keyword stands on its own: a card keeps it even when another of its
            // abilities doesn't compile here (Judy Hopps - Day Camp Instructor had lost it), and
            // cards run by the lab catalog keep only this native ability.
            if spec.kw.flags & KW_SUPPORT != 0 && (ability_len as usize) < MAX_ABILITIES {
                let start = program.len() as u16;
                program.push(Instr::Support);
                abilities[ability_len as usize] = Ability {
                    trigger: Trigger::OnQuest,
                    cost: Cost::None,
                    ip: start,
                    len: 1,
                    once: false,
                };
                ability_len += 1;
            }
            let mut statics = [StaticFx::Voiceless; MAX_STATICS];
            let mut static_len = 0u8;
            for fx in spec.statics.iter().take(MAX_STATICS) {
                statics[static_len as usize] = *fx;
                static_len += 1;
            }
            let name = names.id(&spec.name);
            let mut name_ids = [0u16; MAX_NAMES];
            let mut name_len = 0u8;
            for n in spec.names.iter().take(MAX_NAMES) {
                name_ids[name_len as usize] = names.id(n);
                name_len += 1;
            }
            if name_len == 0 {
                name_ids[0] = name;
                name_len = 1;
            }
            let mut class_ids = [0u16; MAX_CLASSES];
            let mut class_len = 0u8;
            for c in spec.classes.iter().take(MAX_CLASSES) {
                class_ids[class_len as usize] = classes.id(c);
                class_len += 1;
            }
            let idx = cards.len() as u16;
            by_full.insert(spec.full_name.to_lowercase(), idx);
            cards.push(CardDef {
                id: spec.source_id,
                name,
                name_ids,
                name_len,
                full_name: spec.full_name,
                set_code: spec.set_code,
                cost: spec.cost,
                inkable: spec.inkable,
                inks: spec.inks,
                ctype: spec.ctype,
                strength: spec.strength,
                willpower: spec.willpower,
                lore: spec.lore,
                move_cost: spec.move_cost,
                classes: class_ids,
                class_len,
                kw: spec.kw,
                abilities,
                ability_len,
                statics,
                static_len,
                enters_exerted: spec.enters_exerted,
                may_enter_exerted: spec.may_enter_exerted || spec.kw.flags & KW_BODYGUARD != 0,
                forced_exerted: false,
                is_song: spec.is_song,
                max_copies: spec.max_copies,
                implemented: spec.implemented,
                fail: spec.fail,
                lab_ix: u16::MAX,
            });
        }
        if !lab.cards.is_empty() {
            for card in &mut cards {
                if let Some(ix) = lab.by_label.get(&card.full_name.to_lowercase()) {
                    card.lab_ix = *ix;
                    // Our catalog's spelling: "Let It Go", not "Let it Go".
                    card.full_name = lab.labels[*ix as usize].clone();
                    card.implemented = true;
                    card.fail.clear();
                    let lab_card = &lab.cards[*ix as usize];
                    for s in 0..lab_card.n_statics {
                        let st = lab.statics[lab_card.statics as usize + s as usize];
                        if st.kind == 3 && st.exerted != 0 {
                            if st.optional != 0 {
                                card.may_enter_exerted = true;
                            } else {
                                // The referee still lists a normal play. Entry rules exert the character after it is played.
                                card.forced_exerted = true;
                                card.enters_exerted = false;
                            }
                        }
                        // shift_rules.py `variant_shift_actions`: a `shift_mode` static is the card's
                        // Shift (the catalog compiles its Shift keyword into it), with its own cost,
                        // bases and drops to remove (Baymax - Amped Up's printed "Shift: Remove 2 ink
                        // drops" otherwise reads as Shift 0).
                        if st.kind == 14 && st.shift != ShiftKind::None && !card.kw.shift_variant {
                            card.kw.shift = st.shift;
                            card.kw.shift_cost = st.amount.max(0) as u8;
                            card.kw.shift_class = st.class_id;
                            card.kw.shift_drops = st.drops;
                            card.kw.shift_variant = true;
                        }
                    }
                    let mut kept = [Ability::default(); MAX_ABILITIES];
                    let mut n = 0u8;
                    for i in 0..card.ability_len {
                        let ab = card.abilities[i as usize];
                        let is_support = ab.trigger == Trigger::OnQuest
                            && ab.len == 1
                            && program.get(ab.ip as usize) == Some(&Instr::Support);
                        if is_support {
                            kept[n as usize] = ab;
                            n += 1;
                        }
                    }
                    card.abilities = kept;
                    card.ability_len = n;
                    card.static_len = 0;
                }
            }
        }
        let support_ip = program.len() as u16;
        program.push(Instr::Support);
        Self {
            support_ip,
            cards,
            program,
            names,
            classes,
            lab,
            by_full,
        }
    }

    pub fn get(&self, full_name: &str) -> Option<u16> {
        self.by_full.get(&full_name.to_lowercase()).copied()
    }

    pub fn require(&self, full_name: &str) -> u16 {
        self.get(full_name)
            .unwrap_or_else(|| panic!("unknown card {full_name}"))
    }
}

#[derive(Clone, Debug)]
pub struct Coverage {
    pub unique_cards: usize,
    pub implemented: usize,
    pub unimplemented: usize,
    pub by_set_implemented: Vec<(String, usize, usize)>,
}

/// Restrictions and modifiers the lab program attaches to one card.
#[derive(Clone, Copy, Debug, Default)]
pub struct CardRules {
    /// The `no_*` flags cover restrictions with no condition; conditional ones are in `conditional_restrict`.
    pub no_challenge: bool,
    pub no_quest: bool,
    pub no_be_challenged: bool,
    pub no_sing: bool,
    pub no_ready: bool,
    /// Hand size at which the character cannot ready. Zero means no such rule.
    pub cannot_ready_if_hand: u8,
    pub forced_exerted: bool,
    pub optional_exerted: bool,
    pub shift_discount: u8,
    /// Unconditional discount to this card's own play cost.
    pub self_discount: u8,
    pub banish_to_ink: bool,
    /// Restriction bits (LAB_NO_*) that apply only while a condition holds.
    pub conditional_restrict: u16,
    /// "You can't play this character unless …": playable only while the condition holds.
    pub play_unless: bool,
}

impl CardDb {
    pub fn card_rules(&self, idx: u16) -> CardRules {
        let Some(card) = self.cards.get(idx as usize) else {
            return CardRules::default();
        };
        let mut rules = CardRules {
            forced_exerted: card.forced_exerted,
            optional_exerted: card.may_enter_exerted,
            ..CardRules::default()
        };
        if card.lab_ix == u16::MAX {
            return rules;
        }
        let lab_card = &self.lab.cards[card.lab_ix as usize];
        for i in 0..lab_card.n_statics {
            let st = self.lab.statics[lab_card.statics as usize + i as usize];
            if st.cond != 0 {
                rules.conditional_restrict |= st.restrict;
            } else {
                rules.no_challenge |= st.restrict & crate::lab::LAB_NO_CHALLENGE != 0;
                rules.no_quest |= st.restrict & crate::lab::LAB_NO_QUEST != 0;
                rules.no_be_challenged |= st.restrict & crate::lab::LAB_NO_BE_CHALLENGED != 0;
                rules.no_sing |= st.restrict & crate::lab::LAB_NO_SING != 0;
                rules.no_ready |= st.restrict & crate::lab::LAB_NO_READY != 0;
            }
            if st.kind == 4 {
                rules.cannot_ready_if_hand = st.amount.max(0) as u8;
            }
            if st.kind == 7 {
                rules.shift_discount = rules.shift_discount.saturating_add(st.amount.max(0) as u8);
            }
            if st.kind == 2 && st.scope == 0 && st.cond == 0 {
                rules.self_discount = rules.self_discount.saturating_add(st.amount.max(0) as u8);
            }
            if st.kind == 11 && st.zone == 3 {
                rules.banish_to_ink = true;
            }
            if st.kind == 8 && st.rule == crate::lab::RULE_PLAY_UNLESS {
                rules.play_unless = true;
            }
        }
        rules
    }
}

pub fn coverage(db: &CardDb) -> Coverage {
    let mut sets: HashMap<String, (usize, usize)> = HashMap::new();
    let mut implemented = 0;
    for card in &db.cards {
        let entry = sets.entry(card.set_code.clone()).or_insert((0, 0));
        entry.0 += 1;
        if card.implemented {
            implemented += 1;
            entry.1 += 1;
        }
    }
    let mut by_set_implemented: Vec<_> = sets
        .into_iter()
        .map(|(set, (total, ok))| (set, ok, total))
        .collect();
    by_set_implemented.sort_by(|a, b| {
        a.0.parse::<u32>()
            .unwrap_or(999)
            .cmp(&b.0.parse::<u32>().unwrap_or(999))
    });
    Coverage {
        unique_cards: db.cards.len(),
        implemented,
        unimplemented: db.cards.len() - implemented,
        by_set_implemented,
    }
}

pub fn ink_name(mask: u8) -> String {
    let mut parts = Vec::new();
    if mask & INK_AMBER != 0 {
        parts.push("Amber");
    }
    if mask & INK_AMETHYST != 0 {
        parts.push("Amethyst");
    }
    if mask & INK_EMERALD != 0 {
        parts.push("Emerald");
    }
    if mask & INK_RUBY != 0 {
        parts.push("Ruby");
    }
    if mask & INK_SAPPHIRE != 0 {
        parts.push("Sapphire");
    }
    if mask & INK_STEEL != 0 {
        parts.push("Steel");
    }
    parts.join("/")
}

fn ink_mask(colors: &[String]) -> u8 {
    let mut mask = 0u8;
    for color in colors {
        mask |= match color.to_ascii_lowercase().as_str() {
            "amber" => INK_AMBER,
            "amethyst" => INK_AMETHYST,
            "emerald" => INK_EMERALD,
            "ruby" => INK_RUBY,
            "sapphire" => INK_SAPPHIRE,
            "steel" => INK_STEEL,
            _ => 0,
        };
    }
    mask
}

#[derive(Deserialize)]
struct RawFile {
    cards: Vec<RawCard>,
}

#[derive(Deserialize)]
struct RawCard {
    id: u32,
    name: String,
    names: Vec<String>,
    full_name: String,
    #[serde(rename = "set")]
    set_code: String,
    cost: u8,
    inkable: bool,
    colors: Vec<String>,
    #[serde(rename = "type")]
    ctype: String,
    strength: Option<i8>,
    willpower: Option<i8>,
    lore: Option<i8>,
    move_cost: Option<u8>,
    #[serde(default)]
    subtypes: Vec<String>,
    #[serde(default)]
    abilities: Vec<RawAb>,
    #[serde(default)]
    effects: Vec<String>,
    max_copies: u8,
    #[serde(default)]
    text: String,
}

#[derive(Deserialize)]
struct RawAb {
    t: String,
    #[serde(default)]
    e: String,
    #[serde(default)]
    c: Vec<String>,
    #[serde(default)]
    k: String,
    num: Option<i64>,
}
