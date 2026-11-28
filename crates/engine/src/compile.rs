//! Turns Lorcana ability text into the effect IR.
//!
//! A card is implemented only when every non-reminder ability compiles. Keyword
//! abilities are handled by the rules engine directly. Song reminder lines are
//! ignored because singing is a core rule, not card text.

use crate::card::{CardSpec, Interner};
use crate::effect::*;

pub fn compile_raw(
    full_name: &str,
    name: &str,
    names: &[String],
    set_code: &str,
    cost: u8,
    inkable: bool,
    inks: u8,
    ctype_s: &str,
    strength: i8,
    willpower: i8,
    lore: i8,
    move_cost: u8,
    subtypes: &[String],
    abilities: &[RawAbility],
    effects: &[String],
    max_copies: u8,
    text: &str,
    names_i: &Interner,
    classes: &Interner,
) -> CardSpec {
    let ctype = match ctype_s {
        "Character" => CType::Character,
        "Item" => CType::Item,
        "Location" => CType::Location,
        _ => CType::Action,
    };
    let mut spec = CardSpec::blank(full_name, name, ctype, cost);
    spec.names = names.to_vec();
    spec.set_code = set_code.to_string();
    spec.inkable = inkable;
    spec.inks = inks;
    spec.strength = strength;
    spec.willpower = willpower;
    spec.lore = lore;
    spec.move_cost = move_cost;
    spec.classes = subtypes.to_vec();
    spec.max_copies = if max_copies == 0 { 0 } else { max_copies };
    spec.text = text.to_string();
    spec.is_song = subtypes.iter().any(|s| s.eq_ignore_ascii_case("song"));
    spec.kw = keywords_from(abilities, classes);

    let ctx = Ctx { names: names_i, classes };
    let mut fail: Option<String> = None;
    let mut compiled: Vec<AbilitySpec> = Vec::new();

    if ctype == CType::Action {
        for effect in effects {
            match parse_body(effect, Trigger::Spell, Cost::None, &ctx) {
                Ok(Parsed::Abilities(abs)) => compiled.extend(abs),
                Ok(Parsed::Statics(..)) => {}
                Err(reason) => {
                    fail = Some(format!("{effect} :: {reason}"));
                    break;
                }
            }
        }
    }

    if fail.is_none() {
        for ability in abilities {
            if ability.kind == "keyword" {
                continue;
            }
            let body = ability.effect.trim();
            if body.is_empty() || is_song_reminder(body) {
                continue;
            }
            let cost = parse_cost(&ability.costs);
            let trigger_guess = match ability.kind.as_str() {
                "activated" => Trigger::Activated,
                "static" => Trigger::Spell, // reinterpreted inside parse
                _ => Trigger::OnPlay,
            };
            let parsed = if ability.kind == "static" {
                parse_static_or_body(body, &ctx)
            } else if ability.kind == "activated" {
                parse_body(body, Trigger::Activated, cost, &ctx)
            } else {
                parse_triggered(body, &ctx)
            };
            match parsed {
                Ok(out) => match out {
                    Parsed::Abilities(abs) => compiled.extend(abs),
                    Parsed::Statics(fx, exerted, may) => {
                        spec.statics.extend(fx);
                        spec.enters_exerted |= exerted;
                        spec.may_enter_exerted |= may;
                    }
                },
                Err(reason) => {
                    fail = Some(format!("{body} :: {reason}"));
                    break;
                }
            }
            let _ = trigger_guess;
        }
    }

    if let Some(reason) = fail {
        spec.implemented = false;
        spec.fail = reason;
        spec.abilities.clear();
        spec.statics.clear();
    } else {
        spec.implemented = true;
        spec.abilities = compiled;
        if spec.kw.flags & KW_BODYGUARD != 0 {
            spec.may_enter_exerted = true;
        }
        if spec.kw.flags & KW_VOICELESS != 0 {
            spec.statics.push(StaticFx::Voiceless);
        }
    }
    spec
}

#[derive(Clone, Debug)]
pub struct RawAbility {
    pub kind: String,
    pub effect: String,
    pub costs: Vec<String>,
    pub keyword: String,
    pub keyword_number: Option<i64>,
}

struct Ctx<'a> {
    names: &'a Interner,
    classes: &'a Interner,
}

enum Parsed {
    Abilities(Vec<AbilitySpec>),
    Statics(Vec<StaticFx>, bool, bool),
}

fn keywords_from(abilities: &[RawAbility], classes: &Interner) -> Keywords {
    let mut kw = Keywords::default();
    for a in abilities {
        if a.kind != "keyword" {
            continue;
        }
        let n = a.keyword_number.unwrap_or(0).max(0) as u8;
        let ni = a.keyword_number.unwrap_or(0) as i8;
        match a.keyword.as_str() {
            "Bodyguard" => kw.flags |= KW_BODYGUARD,
            "Evasive" => kw.flags |= KW_EVASIVE,
            "Reckless" => kw.flags |= KW_RECKLESS,
            "Rush" => kw.flags |= KW_RUSH,
            "Ward" => kw.flags |= KW_WARD,
            "Support" => kw.flags |= KW_SUPPORT,
            "Vanish" => kw.flags |= KW_VANISH,
            "Alert" => kw.flags |= KW_ALERT,
            "Adventurous" => kw.flags |= KW_ADVENTUROUS,
            "Challenger" => kw.challenger = kw.challenger.saturating_add(ni.max(0)),
            "Resist" => kw.resist = kw.resist.saturating_add(ni.max(0)),
            "Singer" => kw.singer = ni.max(kw.singer),
            "Sing Together" => kw.sing_together = ni.max(0),
            "Boost" => kw.boost = ni.max(0),
            other => apply_shift(other, n, classes, &mut kw),
        }
    }
    kw
}

fn apply_shift(keyword: &str, cost: u8, classes: &Interner, kw: &mut Keywords) {
    let k = keyword.to_ascii_lowercase();
    if k == "shift" {
        kw.shift = ShiftKind::Name;
        kw.shift_cost = cost;
    } else if k == "universal shift" {
        kw.shift = ShiftKind::Universal;
        kw.shift_cost = cost;
    } else if k == "duo shift" {
        kw.shift = ShiftKind::Duo;
        kw.shift_cost = cost;
    } else if k == "combo shift" {
        kw.shift = ShiftKind::Combo;
        kw.shift_cost = cost;
    } else if k == "potato shift" {
        kw.shift = ShiftKind::Potato;
        kw.shift_cost = cost;
    } else if k == "temporary shift" {
        kw.shift = ShiftKind::Temporary;
        kw.shift_cost = cost;
    } else if let Some(rest) = k.strip_prefix("temporary ") {
        if let Some(class_name) = rest.strip_suffix(" shift") {
            kw.shift = ShiftKind::TemporaryClass;
            kw.shift_cost = cost;
            kw.shift_class = classes.id(class_name);
        }
    } else if let Some(class_name) = k.strip_suffix(" shift") {
        kw.shift = ShiftKind::Class;
        kw.shift_cost = cost;
        kw.shift_class = classes.id(class_name);
    }
}

fn is_song_reminder(text: &str) -> bool {
    let n = norm(text);
    n.contains("sing this song")
}

fn parse_cost(costs: &[String]) -> Cost {
    let mut exert = false;
    let mut banish = false;
    let mut ink = 0u8;
    for c in costs {
        let n = norm(c);
        if n.contains("exert") {
            exert = true;
        }
        if n.contains("banish") {
            banish = true;
        }
        if n.contains("ink") {
            if let Some((v, _)) = eat_n(n.trim()) {
                ink = v;
            } else if let Some(v) = n.split_whitespace().find_map(|w| w.parse::<u8>().ok()) {
                ink = v;
            }
        }
    }
    match (banish, exert, ink) {
        (true, _, i) if i > 0 => Cost::BanishSelfInk(i),
        (true, _, _) => Cost::BanishSelf,
        (_, true, i) if i > 0 => Cost::ExertInk(i),
        (_, true, _) => Cost::Exert,
        (_, _, i) if i > 0 => Cost::Ink(i),
        _ => Cost::None,
    }
}

fn parse_triggered(text: &str, ctx: &Ctx) -> Result<Parsed, String> {
    let n = norm(text);
    let duals: &[(&str, Trigger, Trigger)] = &[
        (
            "when you play this character and whenever he quests,",
            Trigger::OnPlay,
            Trigger::OnQuest,
        ),
        (
            "when you play this character and whenever she quests,",
            Trigger::OnPlay,
            Trigger::OnQuest,
        ),
        (
            "when you play this character and whenever they quests,",
            Trigger::OnPlay,
            Trigger::OnQuest,
        ),
        (
            "when you play this character and when he leaves play,",
            Trigger::OnPlay,
            Trigger::OnLeave,
        ),
        (
            "when you play this character and when she leaves play,",
            Trigger::OnPlay,
            Trigger::OnLeave,
        ),
        (
            "when you play this character and when this character leaves play,",
            Trigger::OnPlay,
            Trigger::OnLeave,
        ),
    ];
    for (prefix, a, b) in duals {
        if let Some(rest) = strip_prefix(&n, prefix) {
            let ops = parse_ops(rest, ctx)?;
            return Ok(Parsed::Abilities(vec![
                AbilitySpec::new(*a, Cost::None, ops.clone()),
                AbilitySpec::new(*b, Cost::None, ops),
            ]));
        }
    }
    let singles: &[(&str, Trigger)] = &[
        ("when you play this character,", Trigger::OnPlay),
        ("when you play this item,", Trigger::OnPlay),
        ("when you play this location,", Trigger::OnPlay),
        ("whenever this character quests,", Trigger::OnQuest),
        (
            "when this character is banished in a challenge,",
            Trigger::OnBanishInChallenge,
        ),
        (
            "when this character is challenged and banished,",
            Trigger::OnChallengedAndBanished,
        ),
        ("when this character is banished,", Trigger::OnBanish),
        (
            "whenever one of your other characters is banished in a challenge,",
            Trigger::OnYourOtherBanishedInChallenge,
        ),
        (
            "during your turn, whenever this character banishes another character in a challenge,",
            Trigger::OnBanishOther,
        ),
        ("at the start of your turn,", Trigger::StartTurn),
        ("at the end of your turn,", Trigger::EndTurn),
        ("whenever this character sings a song,", Trigger::OnSing),
        ("whenever you play a song,", Trigger::OnPlaySong),
        ("whenever you play an action,", Trigger::OnPlay),
        ("whenever you play a character,", Trigger::OnPlayCharacter),
        ("whenever you play an item,", Trigger::OnPlayItem),
        ("whenever this character challenges another character,", Trigger::OnChallenge),
        ("whenever this character challenges,", Trigger::OnChallenge),
        ("whenever this character is challenged,", Trigger::OnChallenged),
        ("whenever one of your characters quests,", Trigger::OnAllyQuest),
        ("when this character quests,", Trigger::OnQuest),
        ("at the end of your turn,", Trigger::EndTurn),
        ("when this character leaves play,", Trigger::OnLeave),
        ("when this location is banished,", Trigger::OnBanish),
    ];
    for (prefix, trigger) in singles {
        if let Some(rest) = strip_prefix(&n, prefix) {
            let ops = parse_ops(rest, ctx)?;
            return Ok(Parsed::Abilities(vec![AbilitySpec::new(
                *trigger,
                Cost::None,
                ops,
            )]));
        }
    }
    if let Some((trigger, rest, once)) = classify_trigger(&n) {
        let ops = parse_ops(rest, ctx)?;
        let mut spec = AbilitySpec::new(trigger, Cost::None, ops);
        if once {
            spec.once = true;
        }
        return Ok(Parsed::Abilities(vec![spec]));
    }
    Err("unrecognized trigger".into())
}

fn classify_trigger(text: &str) -> Option<(Trigger, &str, bool)> {
    let mut once = false;
    let mut text = text.trim();
    if let Some(rest) = text.strip_prefix("once during your turn,") {
        once = true;
        text = rest.trim();
    } else if let Some(rest) = text.strip_prefix("once during your turn ") {
        once = true;
        text = rest.trim();
    }
    if let Some(rest) = text.strip_prefix("during your turn,") {
        text = rest.trim();
    }
    let table: &[(&str, Trigger)] = &[
        ("whenever you play a song,", Trigger::OnPlaySong),
        ("whenever you play a character,", Trigger::OnPlayCharacter),
        ("whenever you play an item,", Trigger::OnPlayItem),
        ("whenever you play a location,", Trigger::OnPlayCharacter),
        ("whenever this character sings a song,", Trigger::OnSing),
        ("whenever this character sings a song with sing together,", Trigger::OnSing),
        ("whenever this character challenges another character,", Trigger::OnChallenge),
        ("whenever this character challenges,", Trigger::OnChallenge),
        ("whenever he challenges another character,", Trigger::OnChallenge),
        ("whenever this character is challenged,", Trigger::OnChallenged),
        ("whenever one of your characters quests,", Trigger::OnAllyQuest),
        ("whenever one of your other characters quests,", Trigger::OnAllyQuest),
        ("when this character quests,", Trigger::OnQuest),
        ("at the end of your turn,", Trigger::EndTurn),
        ("at the start of your turn,", Trigger::StartTurn),
        ("when you play this character,", Trigger::OnPlay),
        ("when you play this item,", Trigger::OnPlay),
    ];
    for (prefix, trigger) in table {
        if let Some(rest) = text.strip_prefix(prefix) {
            return Some((*trigger, rest.trim(), once));
        }
    }
    None
}

fn parse_body(text: &str, trigger: Trigger, cost: Cost, ctx: &Ctx) -> Result<Parsed, String> {
    let n = norm(text);
    if is_song_reminder(&n) {
        return Ok(Parsed::Abilities(vec![]));
    }
    let ops = parse_ops(&n, ctx)?;
    Ok(Parsed::Abilities(vec![AbilitySpec::new(trigger, cost, ops)]))
}

fn parse_static_or_body(text: &str, ctx: &Ctx) -> Result<Parsed, String> {
    let n = norm(text);
    if is_song_reminder(&n) {
        return Ok(Parsed::Statics(vec![], false, false));
    }
    if let Some(parsed) = parse_static(&n, ctx) {
        return Ok(parsed);
    }
    // A few "static" lines are really triggered sentences the data mis-filed.
    if let Ok(p) = parse_triggered(&n, ctx) {
        return Ok(p);
    }
    Err("unrecognized static".into())
}

fn parse_ops(text: &str, ctx: &Ctx) -> Result<Vec<Instr>, String> {
    let text = text.trim().trim_end_matches('.').trim();
    if text.is_empty() {
        return Ok(vec![]);
    }
    let mut ops = Vec::new();
    // Whole-text specials before splitting.
    if let Some(special) = parse_whole(text, ctx) {
        return Ok(special);
    }
    let optional = text.starts_with("you may ");
    let body = if optional { &text["you may ".len()..] } else { text };
    let parts = split_clauses(body);
    let mut inner = Vec::new();
    for part in parts {
        let part = part.trim().trim_end_matches('.').trim();
        if part.is_empty() {
            continue;
        }
        if let Some(c) = parse_clause(part, ctx) {
            inner.extend(c);
        } else {
            return Err(format!("clause: {part}"));
        }
    }
    if inner.is_empty() {
        return Err("empty effect".into());
    }
    if optional {
        // Optional { else } then inner. else jumps past inner.
        // ip layout is patched by the caller relative to program, so we emit a
        // placeholder and patch inside AbilitySpec later. Here we use a local
        // encoding: Optional else_ip is the length to skip, and the loader
        // rebases it. See `rebase_optional`.
        ops.push(Instr::Optional { else_ip: inner.len() as u16 });
        ops.extend(inner);
        Ok(ops)
    } else {
        Ok(inner)
    }
}

fn parse_whole(text: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    if text == "each player discards their hand and draws 7 cards"
        || text.starts_with("each player discards their hand and draws ")
    {
        let n = eat_n(text.trim_start_matches("each player discards their hand and draws "))
            .map(|(n, _)| n)
            .unwrap_or(7);
        return Some(vec![Instr::DiscardHandDraw(n)]);
    }
    if let Some(rest) = text.strip_prefix("banish her or ") {
        return banish_self_or(rest, ctx);
    }
    if let Some(rest) = text.strip_prefix("banish him or ") {
        return banish_self_or(rest, ctx);
    }
    if text.starts_with("exert up to ") && text.contains("they can't ready") {
        let (n, rest) = eat_n(text.strip_prefix("exert up to ")?)?;
        if rest.starts_with("chosen characters") || rest.starts_with("chosen character") {
            return Some(vec![
                Instr::ExertUpTo(n, Filt::chars()),
                Instr::MarkCantReady,
            ]);
        }
    }
    if text.starts_with("ready chosen character") && text.contains("can't quest") {
        return Some(vec![
            Instr::ReadyChosen(Filt::chars()),
            Instr::MarkCantQuest,
        ]);
    }
    if text.starts_with("ready this character") && text.contains("can't quest") {
        return Some(vec![Instr::ReadyChosen(self_filt()), Instr::MarkCantQuest]);
    }
    if text.starts_with("draw a card then choose and discard")
        || text.starts_with("draw 1 card then choose and discard")
    {
        return Some(vec![
            Instr::Draw(Who::Controller, 1),
            Instr::DiscardChosen(Who::Controller, 1),
        ]);
    }
    if let Some(rest) = text.strip_prefix("look at the top ") {
        return parse_look(rest, ctx);
    }
    if text.starts_with("deal ") && text.contains(" to chosen character of yours to deal ") {
        let (n, _) = eat_n(text.strip_prefix("deal ")?)?;
        return Some(vec![Instr::DamageYoursThenOther { n }]);
    }
    let _ = ctx;
    None
}

fn banish_self_or(rest: &str, _ctx: &Ctx) -> Option<Vec<Instr>> {
    if rest.starts_with("return another chosen character of yours") {
        Some(vec![Instr::BanishSelfOrBounceAnother])
    } else {
        None
    }
}

fn parse_look(rest: &str, _ctx: &Ctx) -> Option<Vec<Instr>> {
    let (n, rest) = eat_n(rest)?;
    if !rest.starts_with("cards of your deck") && !rest.starts_with("card of your deck") {
        // "cards of your deck" after norm of "cards of your deck"
        if !rest.contains("of your deck") {
            return None;
        }
    }
    if rest.contains("put one into your hand") || rest.contains("put 1 into your hand") {
        return Some(vec![Instr::LookPickHand { n }]);
    }
    if rest.contains("put them back on the top") || rest.contains("back on the top of your deck") {
        return Some(vec![Instr::ChooseTop { n }]);
    }
    if rest.contains("you may reveal") {
        let kind = if rest.contains("character") {
            Kind::Character
        } else if rest.contains("item") {
            Kind::Item
        } else if rest.contains("song") {
            Kind::Song
        } else if rest.contains("action") {
            Kind::Action
        } else {
            Kind::Any
        };
        return Some(vec![Instr::LookReveal { n, kind }]);
    }
    None
}

fn split_clauses(body: &str) -> Vec<String> {
    let body = body.replace(" and then ", " then ");
    let mut parts = Vec::new();
    for sentence in body.split(". ") {
        for chunk in sentence.split(" then ") {
            let c = chunk.trim().trim_end_matches('.').trim();
            if !c.is_empty() {
                parts.push(c.to_string());
            }
        }
    }
    parts
}

fn parse_clause(part: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    let p = part.trim();
    if let Some(ops) = extra_clause(p, ctx) {
        return Some(ops);
    }
    if let Some(rest) = p.strip_prefix("if ") {
        return parse_if(rest, ctx);
    }
    if p.starts_with("draw ") {
        let rest = p.strip_prefix("draw ").unwrap();
        let (n, rest) = if rest.starts_with("cards") || rest.starts_with("card") {
            (1, rest)
        } else {
            eat_n(rest)?
        };
        if rest.starts_with("cards") || rest.starts_with("card") || rest.is_empty() {
            return Some(vec![Instr::Draw(Who::Controller, n)]);
        }
    }
    if let Some(rest) = p.strip_prefix("gain ") {
        let (n, rest) = eat_n(rest)?;
        if rest.starts_with("lore") {
            return Some(vec![Instr::GainLore(Who::Controller, n as i8)]);
        }
    }
    if let Some(rest) = p.strip_prefix("each opponent loses ") {
        let (n, rest) = eat_n(rest)?;
        if rest.starts_with("lore") {
            return Some(vec![Instr::GainLore(Who::Opponent, -(n as i8))]);
        }
    }
    if p.starts_with("deal ") {
        return parse_deal(p);
    }
    if p.starts_with("banish ") {
        return parse_banish(p, ctx);
    }
    if p.starts_with("exert ") {
        return parse_exert(p);
    }
    if p.starts_with("ready ") {
        return parse_ready(p);
    }
    if p.starts_with("remove up to ") {
        return parse_heal(p, ctx);
    }
    if p.starts_with("this character gets +") || p.starts_with("this character gets -") {
        let negative = p.contains("gets -");
        let rest = if negative {
            p.split("gets -").nth(1)?
        } else {
            p.split("gets +").nth(1)?
        };
        let (n, rest) = eat_n(rest.trim())?;
        let (stat, dur) = stat_dur(rest)?;
        let amt = if negative { -(n as i8) } else { n as i8 };
        return Some(vec![Instr::BuffChosen(stat, amt, dur, self_filt())]);
    }
    if p.starts_with("chosen ") || p.starts_with("another chosen ") {
        return parse_chosen_buff(p, ctx);
    }
    if p.starts_with("banish chosen location") {
        let mut f = Filt::chars();
        f.types = TYPE_LOC;
        return Some(vec![Instr::BanishChosen(f)]);
    }
    if p.starts_with("play a character with cost ") && p.contains("for free") {
        let (n, _) = eat_n(p.strip_prefix("play a character with cost ")?)?;
        return Some(vec![Instr::PlayFree { max_cost: n }]);
    }
    if p.starts_with("give chosen character ") {
        return parse_chosen_buff(&format!("chosen character {}", p.strip_prefix("give chosen character ").unwrap_or(p)), ctx);
    }
    if p.starts_with("return ") {
        return parse_return(p, ctx);
    }
    if p.starts_with("put chosen character into") && p.contains("inkwell") {
        let exerted = p.contains("exerted");
        return Some(vec![Instr::InkwellChosen(Filt::chars(), exerted)]);
    }
    if p.starts_with("put the top card of your deck into your inkwell") {
        let exerted = p.contains("exerted");
        return Some(vec![Instr::TopInkwell { exerted }]);
    }
    if p.starts_with("put this card into your inkwell") || p.starts_with("you may put this card into your inkwell")
    {
        let exerted = p.contains("exerted");
        return Some(vec![Instr::InkwellSelf(exerted)]);
    }
    if p.starts_with("put any card from your hand into your inkwell") {
        return Some(vec![Instr::InkHandAny]);
    }
    if p.starts_with("you pay ") && p.contains("less for the next") {
        return parse_next_discount(p);
    }
    if p.starts_with("each opponent chooses and discards") {
        let n = if p.contains(" a card") || p.contains(" 1 card") {
            1
        } else {
            eat_n(p.split("discards").nth(1).unwrap_or("").trim())
                .map(|(n, _)| n)
                .unwrap_or(1)
        };
        return Some(vec![Instr::DiscardChosen(Who::Opponent, n)]);
    }
    if p.starts_with("choose and discard") {
        return Some(vec![Instr::DiscardChosen(Who::Controller, 1)]);
    }
    if p.starts_with("they can't ready") || p.starts_with("it can't ready") {
        return Some(vec![Instr::MarkCantReady]);
    }
    if p.contains("can't quest for the rest of this turn") {
        return Some(vec![Instr::MarkCantQuest]);
    }
    if p.contains("can't quest during their next turn") {
        return Some(vec![Instr::MarkCantQuestNext]);
    }
    if p.contains("can't ready at the start of their next turn") && p.starts_with("chosen") {
        return Some(vec![
            Instr::ExertChosen(parse_simple_filt(p, ctx).unwrap_or(Filt::chars())),
            Instr::MarkCantReady,
        ]);
    }
    if let Some(rest) = p.strip_prefix("you may play a character with cost ") {
        let (n, rest) = eat_n(rest)?;
        if rest.contains("for free") {
            return Some(vec![Instr::PlayFree { max_cost: n }]);
        }
    }
    None
}

fn parse_if(rest: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    // "you have 2 or more other characters in play, EFFECT"
    let (cond, effect) = if let Some(e) = rest.strip_prefix("you have ") {
        if let Some((n, more)) = eat_n(e) {
            if more.starts_with("or more other characters in play") {
                let effect = after_comma(more)?;
                (Cond::OtherCharsAtLeast(n), effect)
            } else if more.starts_with("or more cards in your hand") {
                // usually a static; handled elsewhere
                return None;
            } else if more.starts_with("or more cards in your inkwell") {
                return None;
            } else {
                return None;
            }
        } else {
            return None;
        }
    } else if rest.starts_with("an opponent has more cards in their hand than you") {
        let effect = after_comma(rest)?;
        (Cond::OpponentHasMoreCards, effect)
    } else {
        return None;
    };
    let inner = parse_ops(effect, ctx).ok().filter(|ops| !ops.is_empty())?;
    // Encode as If with skip = inner len, rebased later the same way as Optional.
    // We don't have If rebase. Emit If with else_ip = inner.len and rebase both.
    let mut ops = vec![Instr::If {
        cond,
        else_ip: inner.len() as u16,
    }];
    ops.extend(inner);
    Some(ops)
}

fn after_comma(s: &str) -> Option<&str> {
    s.split_once(',').map(|(_, r)| r.trim()).filter(|r| !r.is_empty())
}

fn parse_deal(p: &str) -> Option<Vec<Instr>> {
    let (n, rest) = eat_n(p.strip_prefix("deal ")?)?;
    if rest.starts_with("damage to each opposing character") {
        return Some(vec![Instr::DealEach(n, Filt::opposing_chars())]);
    }
    if rest.starts_with("damage to chosen damaged character") {
        let mut f = Filt::chars();
        f.flags |= F_DAMAGED;
        return Some(vec![Instr::DealChosen(n, f)]);
    }
    if rest.starts_with("damage to chosen character or location") {
        let mut f = Filt::chars();
        f.types = TYPE_CHAR | TYPE_LOC;
        return Some(vec![Instr::DealChosen(n, f)]);
    }
    if rest.starts_with("damage to chosen character") || rest.starts_with("damage to chosen opposing character")
    {
        let mut f = Filt::chars();
        if rest.contains("opposing") {
            f.side = SIDE_OPP;
        }
        return Some(vec![Instr::DealChosen(n, f)]);
    }
    None
}

fn parse_banish(p: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    if p.starts_with("banish all characters") {
        return Some(vec![Instr::BanishEach(Filt::chars())]);
    }
    if p.starts_with("banish all locations") {
        let mut f = Filt::chars();
        f.types = TYPE_LOC;
        return Some(vec![Instr::BanishEach(f)]);
    }
    if p.starts_with("banish chosen location") {
        let mut f = Filt::chars();
        f.types = TYPE_LOC;
        return Some(vec![Instr::BanishChosen(f)]);
    }
    if p.starts_with("banish all opposing characters") {
        return Some(vec![Instr::BanishEach(Filt::opposing_chars())]);
    }
    if p.starts_with("banish chosen item") || p.starts_with("banish chosen opposing item") {
        let mut f = Filt::chars();
        f.types = TYPE_ITEM;
        f.side = if p.contains("opposing") { SIDE_OPP } else { SIDE_ANY };
        return Some(vec![Instr::BanishChosen(f)]);
    }
    if let Some(rest) = p.strip_prefix("banish chosen opposing character with ") {
        return banish_with(rest);
    }
    if let Some(rest) = p.strip_prefix("banish chosen character with ") {
        return banish_with(rest);
    }
    if p.starts_with("banish chosen character") || p.starts_with("banish chosen opposing character") {
        let mut f = Filt::chars();
        if p.contains("opposing") {
            f.side = SIDE_OPP;
        }
        if let Some(class) = class_in(p, ctx) {
            f.class_id = class;
        }
        return Some(vec![Instr::BanishChosen(f)]);
    }
    None
}

fn banish_with(rest: &str) -> Option<Vec<Instr>> {
    let (n, rest) = eat_n(rest)?;
    let mut f = Filt::opposing_chars();
    if rest.starts_with("or less") || rest.contains("willpower") && rest.contains("or less") {
        f.max_cost = 255;
        // willpower <= n is not max_cost. Use min_str negative sentinel: store as max via max_cost
        // only when the word is cost. For willpower, skip unless we add a field.
        if rest.starts_with("strength") || rest.contains("strength") {
            // strength N or more handled below
        }
    }
    if rest.contains("or less") && (rest.contains("cost") || rest.starts_with("or less")) {
        // "N or less" with no noun often means cost in Lorcana ("cost N or less" already eaten?)
        // Text "with 2 or less" is ambiguous. Treat "cost" explicitly and "willpower" as unsupported.
        if rest.contains("willpower") {
            return None;
        }
        f.max_cost = n;
        return Some(vec![Instr::BanishChosen(f)]);
    }
    if rest.contains("or more") && rest.contains("strength") {
        f.min_str = n as i8;
        return Some(vec![Instr::BanishChosen(f)]);
    }
    if rest.contains("cost") && rest.contains("or less") {
        f.max_cost = n;
        return Some(vec![Instr::BanishChosen(f)]);
    }
    None
}

fn parse_exert(p: &str) -> Option<Vec<Instr>> {
    if let Some(rest) = p.strip_prefix("exert up to ") {
        let (n, rest) = eat_n(rest)?;
        if rest.starts_with("chosen characters") || rest.starts_with("chosen character") {
            return Some(vec![Instr::ExertUpTo(n, Filt::chars())]);
        }
        if rest.starts_with("chosen opposing") {
            return Some(vec![Instr::ExertUpTo(n, Filt::opposing_chars())]);
        }
    }
    if p.starts_with("exert chosen opposing character") {
        let mut ops = vec![Instr::ExertChosen(Filt::opposing_chars())];
        if p.contains("can't ready") {
            ops.push(Instr::MarkCantReady);
        }
        return Some(ops);
    }
    if p.starts_with("exert chosen character") {
        return Some(vec![Instr::ExertChosen(Filt::chars())]);
    }
    None
}

fn parse_ready(p: &str) -> Option<Vec<Instr>> {
    if p.starts_with("ready your other ") {
        // "ready your other princess characters"
        return Some(vec![Instr::ReadyEach(Filt {
            flags: F_OTHER,
            ..Filt::your_chars()
        })]);
    }
    if p.starts_with("ready chosen character") {
        let mut ops = vec![Instr::ReadyChosen(Filt::chars())];
        if p.contains("can't quest") {
            ops.push(Instr::MarkCantQuest);
        }
        return Some(ops);
    }
    if p.starts_with("ready this character") {
        return Some(vec![Instr::ReadyChosen(self_filt())]);
    }
    None
}

fn parse_heal(p: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    let (n, rest) = eat_n(p.strip_prefix("remove up to ")?)?;
    if !rest.starts_with("damage") {
        return None;
    }
    if rest.contains("each of your characters") {
        return Some(vec![Instr::HealEach(n, Filt::your_chars())]);
    }
    if rest.contains("chosen character") || rest.contains("one of your characters") {
        let mut f = if rest.contains("one of your") || rest.contains("of yours") {
            Filt::your_chars()
        } else {
            Filt::chars()
        };
        if let Some(class) = class_in(rest, ctx) {
            f.class_id = class;
        }
        return Some(vec![Instr::HealChosen(n, f)]);
    }
    None
}

fn parse_chosen_buff(p: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    let (filt, rest) = leading_chosen(p, ctx)?;
    if let Some(rest) = rest.strip_prefix("gets +") {
        let (n, rest) = eat_n(rest.trim_start_matches('+').trim())?;
        let (stat, dur) = stat_dur(rest)?;
        return Some(vec![Instr::BuffChosen(stat, n as i8, dur, filt)]);
    }
    if let Some(rest) = rest.strip_prefix("gets -") {
        let (n, rest) = eat_n(rest.trim_start_matches('-').trim())?;
        let (stat, dur) = stat_dur(rest)?;
        return Some(vec![Instr::BuffChosen(stat, -(n as i8), dur, filt)]);
    }
    if let Some(rest) = rest.strip_prefix("gains ") {
        let (grant, dur) = grant_dur(rest)?;
        return Some(vec![Instr::GrantChosen(grant, dur, filt)]);
    }
    if rest.contains("can't ready at the start of their next turn") {
        return Some(vec![Instr::MarkCantReady]);
    }
    if rest.contains("can't quest during their next turn") {
        return Some(vec![Instr::MarkCantQuestNext]);
    }
    None
}

fn leading_chosen<'a>(p: &'a str, ctx: &Ctx) -> Option<(Filt, &'a str)> {
    let mut f = Filt::chars();
    let rest = if let Some(r) = p.strip_prefix("another chosen ") {
        f.flags |= F_OTHER;
        r
    } else if let Some(r) = p.strip_prefix("chosen ") {
        r
    } else {
        return None;
    };
    let rest = if let Some(r) = rest.strip_prefix("opposing ") {
        f.side = SIDE_OPP;
        r
    } else if let Some(r) = rest.strip_prefix("exerted ") {
        f.flags |= F_EXERTED;
        r
    } else if let Some(r) = rest.strip_prefix("damaged ") {
        f.flags |= F_DAMAGED;
        r
    } else {
        rest
    };
    // optional class word before "character"
    let rest = if let Some(idx) = rest.find("character") {
        let class_words = rest[..idx].trim();
        if !class_words.is_empty() && class_words != "of yours" {
            if let Some(id) = ctx.classes.get(class_words.trim()) {
                f.class_id = id;
            }
        }
        if rest[idx..].starts_with("character of yours") {
            f.side = SIDE_YOURS;
            rest[idx + "character of yours".len()..].trim()
        } else if rest[idx..].starts_with("character") {
            rest[idx + "character".len()..].trim()
        } else {
            rest
        }
    } else if let Some(r) = rest.strip_prefix("item") {
        f.types = TYPE_ITEM;
        r.trim()
    } else {
        rest
    };
    Some((f, rest))
}

fn stat_dur(rest: &str) -> Option<(Stat, Dur)> {
    let stat = if rest.starts_with("strength") {
        Stat::Strength
    } else if rest.starts_with("willpower") {
        Stat::Willpower
    } else if rest.starts_with("lore") {
        Stat::Lore
    } else {
        return None;
    };
    let dur = if rest.contains("until the start of your next turn") {
        Dur::UntilYourNextStart
    } else if rest.contains("during their next turn") {
        Dur::TheirNextTurn
    } else {
        Dur::ThisTurn
    };
    Some((stat, dur))
}

fn grant_dur(rest: &str) -> Option<(KwGrant, Dur)> {
    let dur = if rest.contains("until the start of your next turn") {
        Dur::UntilYourNextStart
    } else if rest.contains("during their next turn") {
        Dur::TheirNextTurn
    } else {
        Dur::ThisTurn
    };
    let grant = if rest.starts_with("rush") {
        KwGrant::Rush
    } else if rest.starts_with("evasive") {
        KwGrant::Evasive
    } else if rest.starts_with("ward") {
        KwGrant::Ward
    } else if rest.starts_with("bodyguard") {
        KwGrant::Bodyguard
    } else if rest.starts_with("support") {
        KwGrant::Support
    } else if rest.starts_with("reckless") {
        KwGrant::Reckless
    } else if rest.starts_with("alert") {
        KwGrant::Alert
    } else if rest.starts_with("challenger +") || rest.starts_with("challenger+") {
        let n = eat_n(rest.split('+').nth(1).unwrap_or("").trim())?.0;
        KwGrant::Challenger(n as i8)
    } else if rest.starts_with("resist +") || rest.starts_with("resist+") {
        let n = eat_n(rest.split('+').nth(1).unwrap_or("").trim())?.0;
        KwGrant::Resist(n as i8)
    } else {
        // "Chosen character gains Singer N …" is refused here (D13 item 4). When it was refused,
        // `apply_grant` kept the larger of the numbers in `singer_turn`, which `sing_value` added
        // to the character's Singer as a difference, for every duration. Now `singer_turn` holds
        // the number itself (`sing_value` takes the larger Singer; `settle_keywords` applies rule
        // 8.1.2) and `apply_grant` keeps only "this turn", stopping on a longer duration (D13 item
        // 3). No card the native compiler runs has such a grant (every Core card is run by its lab
        // program, which replaces the native abilities), so a card that has one is unimplemented
        // here rather than played wrong.
        return None;
    };
    Some((grant, dur))
}

fn parse_return(p: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    if p.starts_with("return this card to your hand") || p.starts_with("return this card to its owner's hand")
    {
        return Some(vec![Instr::BounceChosen(self_filt())]);
    }
    if p.starts_with("return a character card from your discard") {
        return Some(vec![Instr::ReturnDiscard(Kind::Character)]);
    }
    if p.starts_with("return an action card from your discard") {
        return Some(vec![Instr::ReturnDiscard(Kind::Action)]);
    }
    if p.starts_with("return a song card from your discard") {
        return Some(vec![Instr::ReturnDiscard(Kind::Song)]);
    }
    if p.starts_with("return an item card from your discard") {
        return Some(vec![Instr::ReturnDiscard(Kind::Item)]);
    }
    if p.starts_with("return chosen character") || p.starts_with("return chosen item") || p.starts_with("return chosen opposing")
    {
        let mut f = if p.contains("item or location") || p.contains("character, item, or location") || p.contains("character item or location")
        {
            Filt {
                types: TYPE_CHAR | TYPE_ITEM | TYPE_LOC,
                ..Filt::chars()
            }
        } else if p.contains("item") && !p.contains("character") {
            Filt {
                types: TYPE_ITEM,
                ..Filt::chars()
            }
        } else {
            Filt::chars()
        };
        if p.contains("opposing") {
            f.side = SIDE_OPP;
        }
        if p.contains("of yours") {
            f.side = SIDE_YOURS;
        }
        if p.contains("another") {
            f.flags |= F_OTHER;
        }
        if let Some((n, _)) = p
            .split("cost ")
            .nth(1)
            .and_then(|r| eat_n(r))
        {
            if p.contains("or less") {
                f.max_cost = n;
            }
        }
        if let Some(class) = class_in(p, ctx) {
            f.class_id = class;
        }
        if p.contains("to their") || p.contains("to its") || p.contains("to owner") || p.contains("hand") {
            return Some(vec![Instr::BounceChosen(f)]);
        }
    }
    None
}

fn parse_next_discount(p: &str) -> Option<Vec<Instr>> {
    // "you pay 1 ink less for the next character you play this turn"
    let (n, rest) = eat_n(p.strip_prefix("you pay ")?)?;
    if !rest.contains("less for the next") {
        return None;
    }
    let kind = if rest.contains("character") {
        Kind::Character
    } else if rest.contains("item") {
        Kind::Item
    } else if rest.contains("action") || rest.contains("song") {
        Kind::Action
    } else if rest.contains("location") {
        Kind::Location
    } else {
        Kind::Any
    };
    Some(vec![Instr::NextDiscount { amt: n, kind }])
}

fn extra_static(n: &str, ctx: &Ctx) -> Option<Parsed> {
    let under = n.starts_with("while there's a card under this character")
        || n.starts_with("while this character has a card under");
    if under {
        let mut fx = Vec::new();
        if n.contains("gains evasive") {
            fx.push(StaticFx::EvasiveWhileUnder);
        }
        if n.contains("gains ward") || n.contains("gains ward.") {
            fx.push(StaticFx::WardWhileUnder);
        }
        if n.contains("resist +") {
            let nmb = n.split("resist +").nth(1).and_then(|s| eat_n(s.trim()).map(|(v, _)| v)).unwrap_or(1);
            fx.push(StaticFx::ResistWhileUnder(nmb as i8));
        }
        for (word, stat) in [("strength", Stat::Strength), ("willpower", Stat::Willpower), ("lore", Stat::Lore)] {
            if let Some(idx) = n.find(word) {
                let before = &n[..idx];
                if let Some(plus) = before.rfind('+') {
                    if let Some((amt, _)) = eat_n(n[plus + 1..].trim()) {
                        fx.push(StaticFx::StatWhileUnder(stat, amt as i8));
                    }
                }
            }
        }
        if n.contains("reckless") && n.contains("gain") && n.contains("lore") {
            fx.push(StaticFx::RecklessExertForLore);
        }
        if !fx.is_empty() {
            return Some(Parsed::Statics(fx, false, false));
        }
    }
    if n.starts_with("while you have a ") && n.contains("character in play") && n.contains("this character gets +") {
        let rest = n.strip_prefix("while you have a ")?;
        let class_name = rest.split("character").next()?.trim();
        let idx = n.find("gets +")?;
        let (amt, statrest) = eat_n(n[idx + "gets +".len()..].trim())?;
        let stat = if statrest.starts_with("strength") {
            Stat::Strength
        } else if statrest.starts_with("willpower") {
            Stat::Willpower
        } else if statrest.starts_with("lore") {
            Stat::Lore
        } else {
            return None;
        };
        let _ = class_name;
        // Class gate is approximated by the bonus while that class is in play via NamedCharInPlay
        // only when the word is a specific name. Use StatAdd when we cannot see the class id,
        // and StatWhileTeamHasUnder is the wrong gate. Store as StatAdd only if class id is 0.
        let id = ctx.classes.id(class_name);
        if id != 0 {
            return Some(Parsed::Statics(vec![StaticFx::StatWhileTeamHasUnder(stat, amt as i8)], false, false));
        }
    }
    if n.starts_with("while you have a character or location in play with a card under") {
        if n.contains("gains ward") {
            return Some(Parsed::Statics(vec![StaticFx::WardWhileTeamHasUnder], false, false));
        }
        if n.contains("gets +") {
            let idx = n.find("gets +")?;
            let (amt, rest) = eat_n(n[idx + "gets +".len()..].trim())?;
            let stat = if rest.starts_with("lore") { Stat::Lore } else if rest.starts_with("strength") { Stat::Strength } else { Stat::Willpower };
            return Some(Parsed::Statics(vec![StaticFx::StatWhileTeamHasUnder(stat, amt as i8)], false, false));
        }
    }
    None
}

fn extra_clause(p: &str, ctx: &Ctx) -> Option<Vec<Instr>> {
    if let Some(rest) = p.strip_prefix("get ") {
        let (n, rest) = eat_n(rest)?;
        if rest.starts_with("ink drop") {
            return Some(vec![Instr::GainDrops(n)]);
        }
    }
    if p.starts_with("you and another chosen player each get ") || p.starts_with("you and chosen opponent each get ") {
        if let Some((_, rest)) = p.split("get ").nth(1).and_then(|s| eat_n(s)) {
            if rest.starts_with("ink drop") {
                return Some(vec![Instr::GainDrops(1), Instr::GainDrops(1)]);
            }
        }
    }
    if let Some(rest) = p.strip_prefix("put the top ") {
        if rest.contains("into your discard") || rest.contains("into your discard pile") {
            let (n, _) = if rest.starts_with("card") { (1, rest) } else { eat_n(rest)? };
            return Some(vec![Instr::Mill(n)]);
        }
    }
    if p.starts_with("put the top card of your deck into your discard") {
        return Some(vec![Instr::Mill(1)]);
    }
    if let Some(rest) = p.strip_prefix("put ") {
        if rest.contains("damage counter") && rest.contains("each opposing") {
            let (n, _) = eat_n(rest)?;
            return Some(vec![Instr::PutDamageEach(n, Filt::opposing_chars())]);
        }
        if rest.contains("damage counter") && rest.contains("chosen") {
            let (n, _) = eat_n(rest)?;
            let mut f = Filt::chars();
            if rest.contains("opposing") {
                f.side = SIDE_OPP;
            }
            return Some(vec![Instr::PutDamageChosen(n, f)]);
        }
    }
    if p.starts_with("banish this item") || p.starts_with("banish this character") {
        return Some(vec![Instr::BanishSelf]);
    }
    if p.starts_with("exert all cards in your inkwell") {
        return Some(vec![Instr::ExertAllInk]);
    }
    if p.starts_with("reveal the top card of your deck") {
        let kind = if p.contains("song") {
            Kind::Song
        } else if p.contains("character") {
            Kind::Character
        } else if p.contains("item") {
            Kind::Item
        } else if p.contains("action") {
            Kind::Action
        } else {
            Kind::Any
        };
        return Some(vec![Instr::RevealKeep { kind }]);
    }
    if p.starts_with("look at the top card of your deck") && (p.contains("top or the bottom") || p.contains("top or bottom"))
    {
        return Some(vec![Instr::LookTopRestBottom { n: 1 }]);
    }
    if p.starts_with("look at the top ") && p.contains("bottom") {
        let rest = p.strip_prefix("look at the top ").unwrap_or(p);
        let n = eat_n(rest).map(|(n, _)| n).unwrap_or(1);
        return Some(vec![Instr::LookTopRestBottom { n }]);
    }
    if p.starts_with("each opponent chooses and exerts") {
        let mut f = Filt::opposing_chars();
        f.flags |= F_READY;
        return Some(vec![Instr::ExertChosen(f)]);
    }
    if p.starts_with("each opponent chooses and discards") {
        return Some(vec![Instr::DiscardChosen(Who::Opponent, 1)]);
    }
    if p.contains("on the bottom of their player's deck") || p.contains("on the bottom of their deck") {
        if p.contains("chosen opposing character") || p.contains("chosen character") {
            let mut f = if p.contains("opposing") { Filt::opposing_chars() } else { Filt::chars() };
            if let Some((n, rest)) = p.split("cost ").nth(1).and_then(|s| eat_n(s)) {
                if rest.contains("or less") {
                    f.max_cost = n;
                }
            }
            if let Some((n, _)) = p.split("strength ").nth(1).and_then(|s| eat_n(s)) {
                if p.contains("or less") {
                    f.min_str = -1;
                    // strength filter isn't max cost. Leave unfiltered rather than wrong.
                    let _ = n;
                }
            }
            return Some(vec![Instr::BottomChosen(f)]);
        }
    }
    if p.starts_with("chosen opposing character can't challenge") {
        return Some(vec![
            Instr::GrantChosen(KwGrant::Adventurous, Dur::TheirNextTurn, Filt::opposing_chars()),
            Instr::MarkCantChallenge,
        ]);
    }
    if let Some(rest) = p.strip_prefix("if you played another character this turn,") {
        let inner = parse_clause(rest.trim(), ctx).or_else(|| extra_clause(rest.trim(), ctx))?;
        return Some(wrap_if(Cond::OtherCharsAtLeast(1), inner));
    }
    if let Some(rest) = p.strip_prefix("if you have an item in play,") {
        let inner = parse_ops(rest.trim(), ctx).ok()?;
        return Some(wrap_if(Cond::ControllerHasItem, inner));
    }
    if let Some(rest) = p.strip_prefix("if you have another ") {
        let class_name = rest.split("character").next()?.trim();
        let after = rest.split_once(',')?.1.trim();
        let inner = parse_ops(after, ctx).ok()?;
        let id = ctx.classes.id(class_name);
        return Some(wrap_if(Cond::NamedCharInPlay(id), inner));
    }
    let _ = ctx;
    None
}

fn wrap_if(cond: Cond, inner: Vec<Instr>) -> Vec<Instr> {
    let mut ops = vec![Instr::If {
        cond,
        else_ip: inner.len() as u16,
    }];
    ops.extend(inner);
    ops
}

fn parse_static(n: &str, ctx: &Ctx) -> Option<Parsed> {
    if let Some(parsed) = extra_static(n, ctx) {
        return Some(parsed);
    }
    if n.contains("this character can't") && n.contains("sing songs") {
        return Some(Parsed::Statics(vec![StaticFx::Voiceless], false, false));
    }
    if n == "this character can't challenge" || n.starts_with("this character can't challenge") {
        return Some(Parsed::Statics(vec![StaticFx::CantChallenge], false, false));
    }
    if n.starts_with("this character can challenge ready characters") {
        return Some(Parsed::Statics(vec![StaticFx::CanChallengeReady], false, false));
    }
    if n.starts_with("this character enters play exerted") || n.starts_with("this item enters play exerted")
    {
        return Some(Parsed::Statics(vec![], true, false));
    }
    if n.starts_with("this character may enter play exerted") {
        return Some(Parsed::Statics(vec![], false, true));
    }
    if let Some(rest) = n.strip_prefix("this character enters play with ") {
        let (d, _) = eat_n(rest)?;
        // Stored as a static-like flag via an on-play instruction. Use a static sentinel
        // by emitting an ability instead.
        return Some(Parsed::Abilities(vec![AbilitySpec::new(
            Trigger::OnPlay,
            Cost::None,
            vec![Instr::DealChosen(d, self_filt())],
        )]));
    }
    if n.starts_with("during your turn this character gains evasive")
        || n.starts_with("during your turn, this character gains evasive")
    {
        return Some(Parsed::Statics(vec![StaticFx::EvasiveOnYourTurn], false, false));
    }
    if n.starts_with("during your turn, your ") || n.starts_with("during your turn your ") {
        let rest = n.split("your ").nth(1)?;
        if rest.contains("gain evasive") {
            let class_name = rest.split("characters").next()?.trim().trim_end_matches(" gain evasive");
            let id = ctx.classes.id(class_name.trim());
            return Some(Parsed::Statics(
                vec![StaticFx::GrantClassEvasiveOnYourTurn(id)],
                false,
                false,
            ));
        }
    }
    if n.starts_with("your other characters gain ward") {
        return Some(Parsed::Statics(vec![StaticFx::GrantOthers(KwGrant::Ward)], false, false));
    }
    if n.starts_with("while you have another character in play, this character gains evasive")
        || n.starts_with("while you have another character in play this character gains evasive")
    {
        return Some(Parsed::Statics(
            vec![StaticFx::GrantWhileAnotherChar(KwGrant::Evasive)],
            false,
            false,
        ));
    }
    if n.starts_with("while this character is exerted, opposing characters can't quest")
        || n.starts_with("while this character is exerted opposing characters can't quest")
    {
        return Some(Parsed::Statics(vec![StaticFx::OppCantQuestWhileExerted], false, false));
    }
    if n.contains("you may put an additional card") && n.contains("inkwell")
        || n.contains("ink an additional card")
    {
        return Some(Parsed::Statics(vec![StaticFx::ExtraInk], false, false));
    }
    if n.starts_with("while you have an item in play, this character can't be challenged")
        || n.starts_with("while you have an item in play this character can't be challenged")
    {
        return Some(Parsed::Statics(vec![StaticFx::CantBeChallengedWhileItem], false, false));
    }
    if let Some(fx) = parse_stat_static(n, ctx) {
        return Some(Parsed::Statics(vec![fx], false, false));
    }
    if let Some(fx) = parse_discount_static(n, ctx) {
        return Some(Parsed::Statics(vec![fx], false, false));
    }
    if n.starts_with("characters get +") && n.contains("while here") {
        let (amt, rest) = eat_n(n.split('+').nth(1)?.trim())?;
        let stat = if rest.starts_with("strength") {
            Stat::Strength
        } else if rest.starts_with("willpower") {
            Stat::Willpower
        } else if rest.starts_with("lore") {
            Stat::Lore
        } else {
            return None;
        };
        return Some(Parsed::Statics(vec![StaticFx::HereStat(stat, amt as i8)], false, false));
    }
    if n.starts_with("your ") && n.contains("characters get +") {
        // "your floodborn characters get +1 strength"
        let rest = n.strip_prefix("your ")?;
        let class_name = rest.split("characters").next()?.trim();
        let (amt, statrest) = eat_n(rest.split('+').nth(1)?.trim())?;
        let stat = if statrest.starts_with("strength") {
            Stat::Strength
        } else if statrest.starts_with("lore") {
            Stat::Lore
        } else if statrest.starts_with("willpower") {
            Stat::Willpower
        } else {
            return None;
        };
        let id = ctx.classes.id(class_name);
        return Some(Parsed::Statics(
            vec![StaticFx::GrantYourClass(kw_from_stat_placeholder(stat, amt)?, id)],
            false,
            false,
        ));
    }
    None
}

/// "Your [class] characters get +N [stat]": a flat bonus to each of your characters of that class,
/// kept as `StaticFx::GrantYourClass` with a numbered keyword as the carrier of the stat, which
/// `static_stat` reads back as a stat (Challenger N as +N ¤, Resist N as +N ⛉), never as the
/// keyword. A ◊ aura is refused (D13 item 4): its carrier was `KwGrant::Singer`, the grant that
/// `apply_grant` and `sing_value` read as Singer, and the only text that reaches it, Ring of Stones
/// - Taken by the Vine's "Your Floodborn characters get +1 ◊", is run by its lab program (which
/// replaces the native statics), so the native path was dead.
fn kw_from_stat_placeholder(stat: Stat, amt: u8) -> Option<KwGrant> {
    match stat {
        Stat::Strength => Some(KwGrant::Challenger(amt as i8)),
        Stat::Willpower => Some(KwGrant::Resist(amt as i8)),
        Stat::Lore => None,
    }
}

fn parse_stat_static(n: &str, ctx: &Ctx) -> Option<StaticFx> {
    if let Some(rest) = n.strip_prefix("this character gets +") {
        return stat_static_rest(rest, ctx, true);
    }
    if n.starts_with("while this character has no damage") {
        if n.contains("resist +") || n.contains("gains resist") {
            let nmb = n.split('+').nth(1).and_then(|s| eat_n(s.trim()).map(|(v, _)| v)).unwrap_or(1);
            return Some(StaticFx::ResistWhileNoDamage(nmb as i8));
        }
        if let Some(idx) = n.find("gets +") {
            return stat_static_rest(&n[idx + "gets +".len()..], ctx, true).map(|fx| match fx {
                StaticFx::StatAdd(stat, amt) => StaticFx::StatWhileNoDamage(stat, amt),
                other => other,
            });
        }
    }
    if n.starts_with("while this character has ") && n.contains("damage") && n.contains("gets +") {
        let (d, _) = eat_n(n.strip_prefix("while this character has ")?)?;
        let idx = n.find("gets +")?;
        let fx = stat_static_rest(&n[idx + "gets +".len()..], ctx, true)?;
        if let StaticFx::StatAdd(stat, amt) = fx {
            return Some(StaticFx::StatWhileDamageAtLeast(stat, amt, d));
        }
    }
    if n.starts_with("while you have ") && n.contains("inkwell") && n.contains("gets +") {
        let (d, _) = eat_n(n.strip_prefix("while you have ")?)?;
        let idx = n.find("gets +")?;
        let fx = stat_static_rest(&n[idx + "gets +".len()..], ctx, true)?;
        if let StaticFx::StatAdd(stat, amt) = fx {
            return Some(StaticFx::StatWhileInkwell(stat, amt, d));
        }
    }
    if n.starts_with("while this character is at a location") && n.contains("gets +") {
        let idx = n.find("gets +")?;
        let fx = stat_static_rest(&n[idx + "gets +".len()..], ctx, true)?;
        if let StaticFx::StatAdd(stat, amt) = fx {
            return Some(StaticFx::StatWhileAtLocation(stat, amt));
        }
    }
    if n.starts_with("if you have ") && n.contains("or more cards in your hand") && n.contains("can't ready")
    {
        let (d, _) = eat_n(n.strip_prefix("if you have ")?)?;
        return Some(StaticFx::CantReadyIfHand(d));
    }
    None
}

fn stat_static_rest(rest: &str, ctx: &Ctx, _plus: bool) -> Option<StaticFx> {
    let (amt, rest) = eat_n(rest.trim())?;
    let stat = if rest.starts_with("strength") {
        Stat::Strength
    } else if rest.starts_with("willpower") {
        Stat::Willpower
    } else if rest.starts_with("lore") {
        Stat::Lore
    } else {
        return None;
    };
    if rest.contains("for each other ") {
        let after = rest.split("for each other ").nth(1)?;
        let class_name = after.split("character").next()?.trim();
        let id = ctx.classes.id(class_name);
        return Some(StaticFx::StatPerOtherClass(stat, amt as i8, id));
    }
    if rest.contains("for each card in your hand") {
        return Some(StaticFx::StatPerHand(stat, amt as i8));
    }
    if rest.contains("for each card under") {
        return Some(StaticFx::StatPerUnder(stat, amt as i8));
    }
    Some(StaticFx::StatAdd(stat, amt as i8))
}

fn parse_discount_static(n: &str, ctx: &Ctx) -> Option<StaticFx> {
    if n.starts_with("if you have a character named ") && n.contains("you pay ") && n.contains("less") {
        let after = n.strip_prefix("if you have a character named ")?;
        let name = after.split(" in play").next()?.trim();
        let (amt, _) = eat_n(after.split("you pay ").nth(1)?.trim())?;
        let id = ctx.names.id(name);
        return Some(StaticFx::DiscountSelfIfNamed(amt, id));
    }
    if n.starts_with("you pay ") && n.contains("less to play ") && !n.contains("this character") {
        let (amt, rest) = eat_n(n.strip_prefix("you pay ")?)?;
        if let Some(class_part) = rest.split("less to play ").nth(1) {
            let class_name = class_part.split("characters").next()?.trim();
            if class_name.is_empty() {
                return None;
            }
            return Some(StaticFx::DiscountClass(amt, ctx.classes.id(class_name)));
        }
    }
    if n.starts_with("if this is your first turn") && n.contains("you pay ") && n.contains("less") {
        let (amt, _) = eat_n(n.split("you pay ").nth(1)?.trim())?;
        return Some(StaticFx::DiscountSelfFirstTurn(amt));
    }
    None
}

fn class_in(text: &str, ctx: &Ctx) -> Option<u16> {
    // very small heuristic: a known class word appearing before "character"
    for (name, id) in ctx.classes.iter() {
        if name.len() < 3 {
            continue;
        }
        if text.contains(name) {
            return Some(id);
        }
    }
    None
}

fn parse_simple_filt(p: &str, ctx: &Ctx) -> Option<Filt> {
    leading_chosen(p, ctx).map(|(f, _)| f)
}

fn self_filt() -> Filt {
    Filt {
        flags: F_SELF,
        side: SIDE_YOURS,
        ..Filt::chars()
    }
}

pub fn norm(s: &str) -> String {
    let mut raw = String::new();
    let lower = s.to_lowercase();
    let mut depth = 0i32;
    for ch in lower.chars() {
        if ch == '(' {
            depth += 1;
            continue;
        }
        if ch == ')' {
            depth = (depth - 1).max(0);
            continue;
        }
        if depth > 0 {
            continue;
        }
        let repl = match ch {
            '⟳' => " exert ",
            '⬡' => " ink ",
            '◊' => " lore ",
            '¤' => " strength ",
            '⛉' => " willpower ",
            '—' | '–' => " ",
            ':' | ';' => " ",
            '/' => " ",
            _ => "",
        };
        if repl.is_empty() {
            raw.push(ch);
        } else if repl == " " {
            raw.push(' ');
        } else {
            raw.push_str(repl);
        }
    }
    // symbol words already in braces from some exports
    let raw = raw
        .replace("{e}", " exert ")
        .replace("{i}", " ink ")
        .replace("{l}", " lore ")
        .replace("{s}", " strength ")
        .replace("{w}", " willpower ")
        .replace('+', " + ");
    let mut out = String::new();
    let mut prev_space = true;
    for ch in raw.chars() {
        if ch.is_whitespace() {
            if !prev_space {
                out.push(' ');
                prev_space = true;
            }
        } else {
            out.push(ch);
            prev_space = false;
        }
    }
    out.trim().trim_end_matches('.').trim().to_string()
}

fn strip_prefix<'a>(text: &'a str, prefix: &str) -> Option<&'a str> {
    text.strip_prefix(prefix).map(|s| s.trim())
}

fn eat_n(s: &str) -> Option<(u8, &str)> {
    let s = s.trim();
    if let Some(rest) = s.strip_prefix("a ") {
        return Some((1, rest.trim()));
    }
    if let Some(rest) = s.strip_prefix("an ") {
        return Some((1, rest.trim()));
    }
    let mut i = 0;
    for c in s.chars() {
        if c.is_ascii_digit() {
            i += 1;
        } else {
            break;
        }
    }
    if i == 0 {
        return None;
    }
    let n: u8 = s[..i].parse().ok()?;
    Some((n, s[i..].trim()))
}

/// Fix Optional/If skip counts once the ability is placed at `start`.
pub fn rebase_control(ops: &mut [Instr], start: u16) {
    for (i, op) in ops.iter_mut().enumerate() {
        match op {
            Instr::Optional { else_ip } | Instr::If { else_ip, .. } => {
                // else_ip is a skip count measured from the next instruction.
                *else_ip = start + i as u16 + 1 + *else_ip;
            }
            _ => {}
        }
    }
}
