//! The scenario families (scenarios.rs module notes): each lists the Core cards whose compiled program matches a
//! structural pattern, finds partner cards by the same kind of rule (a stat twin without abilities, a defender, a base
//! with the Shift card's name), builds the pair with the engine and checks it there. Nothing here names a card except
//! the held-out meta line (`held_out`), which is reported only.
use lorcana_engine::{Game, Move, Rng};

use super::*;

/// The referee's turn number of every position (every player's turn counts; seat 0 went first, so 9 is seat 0's
/// fifth turn).
const TURN: u16 = 9;
const ME: u8 = 0;
const OPP: u8 = 1;
/// Cards in each seat's pool (deck and inkwell).
const POOL: usize = 40;

/// The card lists every family draws partners and fillers from, by rule only.
struct Ctx<'a> {
    cat: &'a Catalog,
    /// Vanilla characters costing 1 to 6: pools, defenders, counted characters.
    low: Vec<u16>,
    /// Vanilla characters costing 7 or more: the mover's spare hand cards, which it can't play with the ink these
    /// positions give it.
    high: Vec<u16>,
    /// Vanilla characters costing 2 to 5: the opponent's hand.
    mid: Vec<u16>,
    /// Vanilla characters costing 1 to 3: the opponent's default characters in play.
    small: Vec<u16>,
    /// Vanilla characters costing 2 to 4 with willpower 2 or more: the mover's characters that already quested.
    support: Vec<u16>,
}

impl<'a> Ctx<'a> {
    fn new(cat: &'a Catalog) -> Ctx<'a> {
        let support = cat.vanilla_characters(2, 4).into_iter().filter(|&c| cat.get(c).willpower >= 2).collect();
        Ctx { cat, low: cat.vanilla_characters(1, 6), high: cat.vanilla_characters(7, 20), mid: cat.vanilla_characters(2, 5),
              small: cat.vanilla_characters(1, 3), support }
    }

    fn card(&self, id: u16) -> &CardFacts {
        self.cat.get(id)
    }
}

fn pick(rng: &mut Rng, list: &[u16]) -> Option<u16> {
    (!list.is_empty()).then(|| list[rng.gen_index(list.len())])
}

/// `n` cards from `from` (less `exclude`), four copies of each card drawn, in a random order of cards.
fn pool(rng: &mut Rng, from: &[u16], exclude: &[u16], n: usize) -> Vec<u16> {
    let mut ids: Vec<u16> = from.iter().copied().filter(|c| !exclude.contains(c)).collect();
    rng.shuffle(&mut ids);
    let mut v = Vec::with_capacity(n);
    for id in ids {
        for _ in 0..4 {
            if v.len() < n {
                v.push(id);
            }
        }
        if v.len() >= n {
            break;
        }
    }
    v
}

/// The common position: seat 0 to move in its main phase on turn 9, 5 cards in each inkwell, the mover 8 lore to the
/// opponent's 6 with two vanilla characters in play that already quested this turn (exerted: they add no move), the
/// opponent's turn next with four vanilla characters in hand. The mover already inked this turn and has no ready ink
/// (each family sets its own), and holds one card it can't play. Pools are filled by `fix_pools`. The bin then sets the
/// mover's lore, the same on both sides, where the network judges the pair closest to even (`harness::balance`): a
/// position far from even leaves the values saturated and every comparison flat.
fn arena(ctx: &Ctx, rng: &mut Rng) -> Spec {
    let spare = pick(rng, &ctx.high).expect("a vanilla character costing 7 or more");
    let support: Vec<PermSpec> = (0..2).map(|_| PermSpec::exerted(pick(rng, &ctx.support).expect("vanilla 2-4"))).collect();
    let mut opp_hand = Vec::new();
    for _ in 0..4 {
        opp_hand.push(pick(rng, &ctx.mid).expect("vanilla characters costing 2 to 5"));
    }
    Spec {
        seats: [
            SeatSpec { lore: 8, ink: 5, ready: 0, inked: true, hand: vec![spare], board: support, ..SeatSpec::default() },
            SeatSpec { lore: 6, ink: 5, ready: 5, inked: false, hand: opp_hand, ..SeatSpec::default() },
        ],
        turn: TURN,
        first: ME,
        active: ME,
        seed: rng.next_u64(),
        history: Vec::new(),
        discount: None,
    }
}

/// Gives both positions of a pair the same pools: per seat, vanilla characters drawn once, apart from every card
/// either position lists in that seat's hand or discard (see `SeatSpec::pool`).
fn fix_pools(ctx: &Ctx, rng: &mut Rng, specs: &mut [&mut Spec]) {
    for seat in 0..2 {
        let mut exclude: Vec<u16> = Vec::new();
        for s in specs.iter() {
            exclude.extend(s.seats[seat].hand.iter().chain(&s.seats[seat].discard));
        }
        let p = pool(rng, &ctx.low, &exclude, POOL);
        for s in specs.iter_mut() {
            s.seats[seat].pool = p.clone();
        }
    }
}

fn build_pair(cat: &Catalog, a: &Spec, b: &Spec) -> Result<(Built, Built), String> {
    Ok((build(&cat.db, a)?, build(&cat.db, b)?))
}

/// What a card filter of a program reads (`<prefix>filter.*`, `<prefix>state`, `<prefix>other`), for the filters this
/// suite can build boards for.
#[derive(Clone, Debug, Default)]
struct Filter {
    character: bool,
    classes_all: Vec<String>,
    classes_any: Vec<String>,
    names: Vec<String>,
    keywords: Vec<String>,
    colors: Vec<String>,
    state: Option<String>,
}

impl Filter {
    /// Reads the filter under `prefix` (for example "condition.left."); keys in `allowed` besides the filter are
    /// read elsewhere. Anything else (stat tests, cards under, locations, costs) is not supported. A filter must take
    /// characters only, unless `any_type` (a history count without a card filter).
    fn parse(bag: &[String], prefix: &str, allowed: &[&str]) -> Result<Filter, String> {
        Self::parse_any(bag, prefix, allowed, false)
    }

    fn parse_any(bag: &[String], prefix: &str, allowed: &[&str], any_type: bool) -> Result<Filter, String> {
        let mut f = Filter::default();
        for t in bag {
            let Some(rest) = t.strip_prefix(prefix) else { continue };
            let (k, v) = rest.split_once('=').ok_or_else(|| format!("token {t}"))?;
            if let Some(fk) = k.strip_prefix("filter.") {
                match fk {
                    "type" | "any_of.type" if v == "Character" => f.character = true,
                    "classification" => f.classes_all.push(v.into()),
                    "any_of.classification" => f.classes_any.push(v.into()),
                    "names" => f.names.push(v.into()),
                    "keyword" => f.keywords.push(v.into()),
                    "color" => f.colors.push(v.into()),
                    _ => return Err(format!("filter {fk}={v}")),
                }
            } else if k == "state" {
                f.state = Some(v.into());
            } else if !allowed.contains(&k) {
                return Err(format!("{k}={v}"));
            }
        }
        if !f.character && !any_type {
            return Err("not a character filter".into());
        }
        Ok(f)
    }

    fn identity(&self) -> bool {
        !(self.classes_all.is_empty() && self.classes_any.is_empty() && self.names.is_empty() && self.keywords.is_empty() && self.colors.is_empty())
    }

    /// The card matches the filter's printed part (the state is the permanent's).
    fn matches(&self, c: &CardFacts) -> bool {
        let classes = c.header_values("class");
        let names = c.header_values("name");
        let colors = c.header_values("color");
        c.is_character()
            && self.classes_all.iter().all(|x| classes.contains(&x.as_str()))
            && (self.classes_any.is_empty() || self.classes_any.iter().any(|x| classes.contains(&x.as_str())))
            && (self.names.is_empty() || self.names.iter().any(|x| names.contains(&x.as_str())))
            && self.keywords.iter().all(|k| c.has_keyword(k))
            && (self.colors.is_empty() || self.colors.iter().any(|x| colors.contains(&x.as_str())))
    }

    /// A permanent of `card` in the state the filter asks for (`yes`) or not.
    fn perm(&self, card: u16, yes: bool) -> PermSpec {
        let mut p = PermSpec::ready(card);
        match (self.state.as_deref(), yes) {
            (Some("exerted"), true) | (Some("ready"), false) => p.exerted = true,
            (Some("damaged"), true) => p.damage = 1,
            _ => {}
        }
        p
    }

    fn describe(&self) -> String {
        let mut parts = Vec::new();
        if let Some(s) = &self.state {
            parts.push(s.clone());
        }
        parts.extend(self.classes_all.iter().cloned());
        if !self.classes_any.is_empty() {
            parts.push(self.classes_any.join("/"));
        }
        if !self.names.is_empty() {
            parts.push(format!("named {}", self.names.join("/")));
        }
        parts.extend(self.keywords.iter().map(|k| format!("with {k}")));
        parts.extend(self.colors.iter().cloned());
        parts.push("character(s)".into());
        parts.join(" ")
    }
}

/// A counted card M and what stands for it one short of the threshold: a stat twin that fails the filter's printed
/// part, or (for a filter on a state only) M itself in the other state.
fn counted_card(ctx: &Ctx, rng: &mut Rng, f: &Filter) -> Option<(u16, Option<u16>)> {
    if !f.identity() {
        let ok: Vec<u16> = ctx.low.iter().copied().filter(|&c| ctx.card(c).willpower >= 2).collect();
        return pick(rng, &ok).map(|m| (m, None));
    }
    let mut cands: Vec<u16> =
        ctx.cat.cards.iter().filter(|c| c.is_plain() && c.cost <= 6 && c.willpower >= 2 && f.matches(c)).map(|c| c.id).collect();
    rng.shuffle(&mut cands);
    for m in cands {
        if let Some(t) = ctx.cat.stat_twins(ctx.card(m)).into_iter().find(|&t| !f.matches(ctx.card(t))) {
            return Some((m, Some(t)));
        }
    }
    None
}

// ------------------------------------------------------------------ counted conditions
/// Cards whose ability is conditioned on a count (`condition.left.kind` = pr_board_count; count in the discard;
/// pr_history_count of discard_entered, quested or played this turn; compared ge or gt with `condition.right` at most
/// 4). A is one short of the count, B at it: the first count, from 1 to the threshold + 1, at which the engine shows
/// the ability behaving differently in the two positions.
///
/// * use (an on-play ability, `trigger=played`): the card C and an alternative in hand (a stat twin without abilities,
///   else the plain character of the same cost with the closest stats), ink for one of them. X = play C, Y = play the
///   alternative; X is preferred more in B (a shift: in A, C is only its body).
/// * cross (a continuous ability on a character, `static=continuous`, counting characters in play): C in play; in hand
///   a counted character M and its stat twin outside the count, ink for one. X = play M, Y = play the twin; X is
///   preferred more in A, where M crosses the threshold (a shift).
fn counted(ctx: &Ctx, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let mut out = Vec::new();
    let counts = |a: &Vec<String>| {
        matches!(tok(a, "condition.left.kind"), Some("pr_board_count" | "count" | "pr_history_count"))
            && matches!(tok(a, "condition.comparison"), Some("ge" | "gt"))
    };
    for c in &ctx.cat.cards {
        if !c.is_character() {
            continue;
        }
        if let Some(bag) = c.abilities.iter().find(|a| has_tok(a, "trigger=played") && counts(a)) {
            st.matched += 1;
            match counted_use(ctx, rng, c, bag) {
                Ok(s) => out.push(s),
                Err(e) => st.reject(&format!("counted use: {e}"), &c.label),
            }
        }
        if let Some(bag) = c.abilities.iter().find(|a| has_tok(a, "static=continuous") && tok(a, "condition.left.kind") == Some("pr_board_count") && counts(a)) {
            st.matched += 1;
            match counted_cross(ctx, rng, c, bag) {
                Ok(s) => out.push(s),
                Err(e) => st.reject(&format!("counted cross: {e}"), &c.label),
            }
        }
    }
    out
}

/// A plain character to play instead of `c`: its stat twin without abilities, else the plain character of the same
/// cost with the closest stats (strength, willpower, twice the lore). (card, role).
fn play_alternative(ctx: &Ctx, c: &CardFacts) -> Option<(u16, &'static str)> {
    if let Some(&t) = ctx.cat.stat_twins(c).first() {
        return Some((t, "stat twin"));
    }
    ctx.cat
        .cards
        .iter()
        .filter(|p| p.id != c.id && p.is_character() && p.is_plain() && p.cost == c.cost)
        .min_by_key(|p| {
            let d = (i32::from(p.strength) - i32::from(c.strength)).abs() + (i32::from(p.willpower) - i32::from(c.willpower)).abs()
                + 2 * (i32::from(p.lore) - i32::from(c.lore)).abs();
            (d, p.id)
        })
        .map(|p| (p.id, "same-cost alternative"))
}

/// The counted thing of a condition, as positions: `make(rng, k, one_short)` gives the position with k counted things,
/// one of them not counted when `one_short`.
struct Counted<'c> {
    recipe: &'static str,
    describe: Box<dyn Fn(usize) -> String + 'c>,
    make: Box<dyn FnMut(&mut Rng, usize, bool) -> Spec + 'c>,
    /// For a count of characters in play by a printed property: a counted character, and its stat twin outside it.
    counted: Option<(u16, u16)>,
    cards: Vec<(String, String)>,
}

fn counted_fact<'c>(ctx: &'c Ctx, rng: &mut Rng, bag: &[String]) -> Result<Counted<'c>, String> {
    let side = tok(bag, "condition.left.side").unwrap_or("own").to_string();
    match tok(bag, "condition.left.kind").unwrap_or_default() {
        "pr_board_count" => {
            let f = Filter::parse(bag, "condition.left.", &["kind", "side", "other"])?;
            let (m, alt) = counted_card(ctx, rng, &f).ok_or("no counted character with a twin outside the filter")?;
            let seat = if side == "opponent" { OPP } else { ME };
            let outside = |list: &[u16]| -> Vec<u16> {
                list.iter().copied().filter(|&x| (!f.identity() || !f.matches(ctx.card(x))) && ctx.card(x).willpower >= 2).collect()
            };
            let others = outside(&ctx.small);
            let o1 = pick(rng, &others).ok_or("no vanilla character outside the filter")?;
            let o2 = pick(rng, &others).ok_or("no vanilla character outside the filter")?;
            // the mover's support: outside the filter, and not in the state it counts
            let sup = outside(&ctx.support);
            let (s1, s2) = (pick(rng, &sup).ok_or("no support outside the filter")?, pick(rng, &sup).ok_or("no support outside the filter")?);
            let sup_exerted = f.state.as_deref() != Some("exerted");
            let desc = f.describe();
            let alt_desc = match alt {
                Some(t) => format!("{} (a stat twin outside the count)", ctx.cat.name(t)),
                None => format!("{} not {}", ctx.cat.name(m), f.state.clone().unwrap_or_default()),
            };
            let whose = if seat == ME { "mover's" } else { "opponent's" };
            let f2 = f.clone();
            Ok(Counted {
                recipe: "board",
                describe: Box::new(move |k| format!("counted {desc} in play on the {whose} side: {} in A (one is {alt_desc}), {k} in B", k - 1)),
                make: Box::new(move |r: &mut Rng, k: usize, short: bool| {
                    let mut s = arena(ctx, r);
                    s.seats[0].board = [s1, s2].iter().map(|&c| PermSpec { card: c, exerted: sup_exerted, ..PermSpec::default() }).collect();
                    if seat == ME {
                        s.seats[1].board = vec![PermSpec::ready(o1), PermSpec::ready(o2)];
                    }
                    for i in 0..k {
                        let p = match (short && i == k - 1, alt) {
                            (true, Some(t)) => f2.perm(t, true),
                            (true, None) => f2.perm(m, false),
                            (false, _) => f2.perm(m, true),
                        };
                        s.seats[seat as usize].board.push(p);
                    }
                    s
                }),
                counted: alt.map(|t| (m, t)),
                cards: vec![("counted".into(), ctx.cat.name(m))],
            })
        }
        "count" => {
            if tok(bag, "condition.left.zone") != Some("discard") || side != "own" {
                return Err("a count outside the mover's discard".into());
            }
            let f = Filter::parse(bag, "condition.left.", &["kind", "side", "zone"])?;
            let yes: Vec<u16> = ctx.cat.cards.iter().filter(|x| f.matches(x)).map(|x| x.id).collect();
            let no: Vec<u16> = ctx.low.iter().copied().filter(|&x| !f.matches(ctx.card(x))).collect();
            let m = pick(rng, &yes).ok_or("no card the count takes")?;
            let other = pick(rng, &no).ok_or("no card outside the count")?;
            let desc = f.describe();
            let (mn, on) = (ctx.cat.name(m), ctx.cat.name(other));
            Ok(Counted {
                recipe: "discard",
                describe: Box::new(move |k| format!("{} {desc} in the mover's discard in A ({on} instead of one {mn}), {k} in B", k - 1)),
                make: Box::new(move |r: &mut Rng, k: usize, short: bool| {
                    let mut s = arena(ctx, r);
                    let o1 = pick(r, &ctx.small).expect("vanilla");
                    let o2 = pick(r, &ctx.small).expect("vanilla");
                    s.seats[1].board = vec![PermSpec::ready(o1), PermSpec::ready(o2)];
                    for i in 0..k {
                        s.seats[0].discard.push(if short && i == k - 1 { other } else { m });
                    }
                    s
                }),
                counted: None,
                cards: vec![("counted".into(), ctx.cat.name(m)), ("not_counted".into(), ctx.cat.name(other))],
            })
        }
        _ => {
            if side != "own" {
                return Err("a history count of the opponent's".into());
            }
            let f = Filter::parse_any(bag, "condition.left.", &["kind", "side", "event"], true)?;
            if f.identity() || f.state.is_some() {
                return Err("a history count with a card filter".into());
            }
            let (ev, recipe): (&'static str, &'static str) = match tok(bag, "condition.left.event").unwrap_or_default() {
                "discard_entered" => ("discard_entered", "history_discard_entered"),
                "quested" => ("quested", "history_quested"),
                "played" => ("played", "history_played"),
                other => return Err(format!("history event {other}")),
            };
            let what = match ev {
                "discard_entered" => "cards put into the mover's discard this turn",
                "quested" => "characters that quested this turn",
                _ => "characters played this turn",
            };
            Ok(Counted {
                recipe,
                describe: Box::new(move |k| format!("{} {what} in A, {k} in B (this turn's history rows; every zone is the same)", k - 1)),
                make: Box::new(move |r: &mut Rng, k: usize, short: bool| {
                    let mut s = arena(ctx, r);
                    let o1 = pick(r, &ctx.small).expect("vanilla");
                    let o2 = pick(r, &ctx.small).expect("vanilla");
                    s.seats[1].board = vec![PermSpec::ready(o1), PermSpec::ready(o2)];
                    let rows = if short { k - 1 } else { k };
                    for i in 0..k {
                        let card = pick(r, &ctx.low).expect("vanilla");
                        if ev == "discard_entered" {
                            s.seats[0].discard.push(card);
                            if i < rows {
                                s.history.push(HistSpec { event: ev, player: ME, perm: None, card: Some(card) });
                            }
                        } else {
                            let idx = s.seats[0].board.len();
                            s.seats[0].board.push(PermSpec { card, exerted: ev == "quested", damage: 0, drying: ev == "played" });
                            if i < rows {
                                s.history.push(HistSpec { event: ev, player: ME, perm: Some((ME, idx)), card: Some(card) });
                            }
                        }
                    }
                    s
                }),
                counted: None,
                cards: Vec::new(),
            })
        }
    }
}

/// Builds A (one short) and B for k = 1 ..= n + 1 with `fact`, `add` putting the recipe's cards into both, until
/// `check` returns the pair's moves (None: the condition made no difference at this k).
#[allow(clippy::type_complexity)]
fn search_count(ctx: &Ctx, rng: &mut Rng, n: usize, fact: &mut Counted, add: &dyn Fn(&mut Spec),
                check: &dyn Fn(&Built, &Built) -> Result<Option<(Vec<Move>, Vec<Move>)>, String>)
                -> Result<(Built, Built, usize, Vec<Move>, Vec<Move>), String> {
    let base_seed = rng.next_u64();
    for k in 1..=n + 1 {
        // both positions draw their fillers from the same stream
        let mut r = Rng::new(crate::tasks::mix64(base_seed ^ k as u64));
        let mut r2 = r;
        let mut a = (fact.make)(&mut r, k, true);
        let mut b = (fact.make)(&mut r2, k, false);
        add(&mut a);
        add(&mut b);
        b.seed = a.seed;
        fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
        let (ga, gb) = build_pair(ctx.cat, &a, &b)?;
        if let Some((x, y)) = check(&ga, &gb)? {
            return Ok((ga, gb, k, x, y));
        }
    }
    Err("the condition never changed what the card does".into())
}

fn counted_threshold(bag: &[String]) -> Result<usize, String> {
    let n = tok(bag, "condition.right").and_then(|v| v.parse::<usize>().ok()).ok_or("threshold not a number")?;
    if n > 4 {
        return Err("threshold above 4".into());
    }
    Ok(n)
}

fn counted_use(ctx: &Ctx, rng: &mut Rng, c: &CardFacts, bag: &[String]) -> Result<Scenario, String> {
    let n = counted_threshold(bag)?;
    let (alt, role) = play_alternative(ctx, c).ok_or("no plain alternative")?;
    if c.cost > 6 || ctx.card(alt).cost > 6 {
        return Err("costs more than 6".into());
    }
    let mut fact = counted_fact(ctx, rng, bag)?;
    let ready = c.cost.max(ctx.card(alt).cost);
    let add = |s: &mut Spec| {
        s.seats[0].hand.extend([c.id, alt]);
        s.seats[0].ready = ready;
        s.seats[0].ink = s.seats[0].ink.max(ready);
    };
    let check = |ga: &Built, gb: &Built| -> Result<Option<(Vec<Move>, Vec<Move>)>, String> {
        let (xa, xb) = (cast_move(&ga.game, c.id).ok_or("the card can't be played")?, cast_move(&gb.game, c.id).ok_or("the card can't be played")?);
        let (ya, yb) = (cast_move(&ga.game, alt).ok_or("the alternative can't be played")?, cast_move(&gb.game, alt).ok_or("the alternative can't be played")?);
        if xa != xb || ya != yb {
            return Err("the moves differ".into());
        }
        Ok((effect_of(&ga.game, xa) != effect_of(&gb.game, xb)).then(|| (vec![xa], vec![ya])))
    };
    let (ga, gb, k, x, y) = search_count(ctx, rng, n, &mut fact, &add, &check)?;
    let mut cards = vec![("source".to_string(), c.label.clone()), (role.replace(' ', "_"), ctx.cat.name(alt))];
    cards.extend(fact.cards.clone());
    Ok(Scenario {
        id: format!("counted/use_{}/{}", fact.recipe, c.label),
        family: Family::Counted,
        recipe: format!("use/{}", fact.recipe),
        held_out: false,
        cards,
        fact: (fact.describe)(k),
        expect: format!("playing the card (X) over its {role} (Y) is preferred more at the threshold (B) than one short of it (A)"),
        me: ME,
        a: ga.game,
        b: gb.game,
        x,
        y,
        x_side: 1,
        flip: false,
        sight: RefSight::Oracle,
        combo: None,
    })
}

/// The state of the permanent in `slot` as the rules show it: its stats and keywords, and its statuses.
fn perm_state(g: &Game, slot: u8) -> ((i16, i16, i16, u16, i16, i16, i16), u16) {
    (g.encode_character(slot), g.encode_status(slot))
}

fn counted_cross(ctx: &Ctx, rng: &mut Rng, c: &CardFacts, bag: &[String]) -> Result<Scenario, String> {
    let n = counted_threshold(bag)?;
    if matches!(tok(bag, "condition.left.side"), Some("opponent")) {
        return Err("counts the opponent's characters".into());
    }
    let mut fact = counted_fact(ctx, rng, bag)?;
    let (m, twin) = fact.counted.ok_or("not a count of a printed property")?;
    let ready = ctx.card(m).cost.max(ctx.card(twin).cost);
    if ready > 6 {
        return Err("the counted character costs more than 6".into());
    }
    let add = |s: &mut Spec| {
        s.seats[0].board.insert(0, PermSpec::ready(c.id));
        s.seats[0].hand.extend([m, twin]);
        s.seats[0].ready = ready;
        s.seats[0].ink = s.seats[0].ink.max(ready);
    };
    let check = |ga: &Built, gb: &Built| -> Result<Option<(Vec<Move>, Vec<Move>)>, String> {
        let src = ga.slots[0][0];
        if gb.slots[0][0] != src {
            return Err("the slots differ".into());
        }
        let (xa, xb) = (cast_move(&ga.game, m).ok_or("the counted card can't be played")?, cast_move(&gb.game, m).ok_or("the counted card can't be played")?);
        let (ya, yb) = (cast_move(&ga.game, twin).ok_or("the twin can't be played")?, cast_move(&gb.game, twin).ok_or("the twin can't be played")?);
        if xa != xb || ya != yb {
            return Err("the moves differ".into());
        }
        let (sa, sb) = (perm_state(&ga.game, src), perm_state(&gb.game, src));
        if sa == sb {
            return Ok(None);
        }
        // playing the counted card in A must give the source B's state, and the twin must not
        let after_x = after(&ga.game, xa);
        let after_y = after(&ga.game, ya);
        let (px, py) = (perm_state(&after_x, src), perm_state(&after_y, src));
        if px != sb || py == sb {
            return Err("playing the counted card doesn't cross the threshold".into());
        }
        Ok(Some((vec![xa], vec![ya])))
    };
    let (ga, gb, k, x, y) = search_count(ctx, rng, n, &mut fact, &add, &check)?;
    let mut cards = vec![("source".to_string(), c.label.clone()), ("played_counted".into(), ctx.cat.name(m)), ("played_twin".into(), ctx.cat.name(twin))];
    cards.extend(fact.cards.clone());
    Ok(Scenario {
        id: format!("counted/cross_{}/{}", fact.recipe, c.label),
        family: Family::Counted,
        recipe: format!("cross/{}", fact.recipe),
        held_out: false,
        cards,
        fact: (fact.describe)(k),
        expect: format!(
            "playing {} (X, counted: it turns on {}'s ability) over its twin {} (Y) is preferred more one short of the threshold (A) than at it (B)",
            ctx.cat.name(m),
            c.label,
            ctx.cat.name(twin)
        ),
        me: ME,
        a: ga.game,
        b: gb.game,
        x,
        y,
        x_side: 0,
        flip: false,
        sight: RefSight::Oracle,
        combo: None,
    })
}

// ------------------------------------------------------------------ ability on a particular copy
/// Characters with an ability triggered by their own quest (`listen.events=quested` with `listen.self=true`) or own
/// challenge (`listen.events=challenges`, `listen.self=true`), or an activated ability with an exert cost and no
/// other cost. The carrier K and a stat twin V (no ability, or only on-play abilities: inert once in play) are both
/// ready; an exerted opposing defender D that either
/// banishes without being banished. A holds K in the first slot and V in the second, B the other way round. X uses the
/// first slot's character as K should be used (its own quest or challenge, or kept ready for its ability) and the other
/// for the rest; Y the reverse. X is preferred in A, Y in B (a flip).
fn copy(ctx: &Ctx, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let mut out = Vec::new();
    for k in &ctx.cat.cards {
        if !k.is_character() {
            continue;
        }
        let kind = k.abilities.iter().find_map(|a| {
            if has_tok(a, "trigger=event") && has_tok(a, "listen.self=true") && has_tok(a, "listen.events=quested") {
                Some("quest_trigger")
            } else if has_tok(a, "trigger=event") && has_tok(a, "listen.self=true") && has_tok(a, "listen.events=challenges") {
                Some("challenge_trigger")
            } else if has_tok(a, "trigger=activate") && has_tok(a, "cost.exert=true") && !a.iter().any(|t| t.starts_with("cost.ink") || t.starts_with("cost.extra")) {
                Some("activated")
            } else {
                None
            }
        });
        let Some(kind) = kind else { continue };
        st.matched += 1;
        match copy_pair(ctx, rng, k, kind) {
            Ok(s) => out.push(s),
            Err(e) => st.reject(&format!("copy: {e}"), &k.label),
        }
    }
    out
}

fn copy_pair(ctx: &Ctx, rng: &mut Rng, k: &CardFacts, kind: &str) -> Result<Scenario, String> {
    if k.has_keyword("Reckless") || k.strength < 1 {
        return Err("the carrier can't quest or challenge freely".into());
    }
    let v = *ctx.cat.inert_twins(k).first().ok_or("no stat twin whose abilities are all on-play")?;
    let defenders: Vec<u16> = ctx
        .low
        .iter()
        .copied()
        .filter(|&d| {
            let c = ctx.card(d);
            c.willpower <= k.strength && c.strength < k.willpower && c.lore >= 1
        })
        .collect();
    let d = pick(rng, &defenders).ok_or("no defender both copies banish and survive")?;
    let mut specs: Vec<Spec> = Vec::new();
    let mut r = Rng::new(rng.next_u64());
    let mut base = arena(ctx, &mut r);
    base.seats[0].hand.push(pick(&mut r, &ctx.high).expect("high vanilla"));
    base.seats[1].board = vec![PermSpec::exerted(d)];
    for (first, second) in [(k.id, v), (v, k.id)] {
        let mut s = base.clone();
        s.seats[0].board.splice(0..0, [PermSpec::ready(first), PermSpec::ready(second)]);
        specs.push(s);
    }
    let (sa, sb) = specs.split_at_mut(1);
    fix_pools(ctx, &mut r, &mut [&mut sa[0], &mut sb[0]]);
    let (ga, gb) = build_pair(ctx.cat, &specs[0], &specs[1])?;
    let (s1, s2, ds) = (ga.slots[0][0], ga.slots[0][1], ga.slots[1][0]);
    if (gb.slots[0][0], gb.slots[0][1], gb.slots[1][0]) != (s1, s2, ds) {
        return Err("the slots differ".into());
    }
    let (g, gbg) = (&ga.game, &gb.game);
    let la = legal(g);
    let ch = |a: u8| Move::Challenge { attacker: a, defender: ds };
    for m in [Move::Quest(s1), Move::Quest(s2), ch(s1), ch(s2)] {
        if !la.contains(&m) || !legal(gbg).contains(&m) {
            return Err(format!("{} is not legal", g.describe(m)));
        }
    }
    let (x, y) = match kind {
        "quest_trigger" => {
            if effect_of(g, Move::Quest(s1)) == effect_of(g, Move::Quest(s2)) {
                return Err("the quest trigger changes nothing here".into());
            }
            (vec![Move::Quest(s1), ch(s2)], vec![Move::Quest(s2), ch(s1)])
        }
        "challenge_trigger" => {
            if effect_of(g, ch(s1)) == effect_of(g, ch(s2)) {
                return Err("the challenge trigger changes nothing here".into());
            }
            (vec![ch(s1), Move::Quest(s2)], vec![ch(s2), Move::Quest(s1)])
        }
        _ => {
            let acts: Vec<Move> = la.iter().copied().filter(|m| matches!(m, Move::Activate { slot, .. } if *slot == s1)).collect();
            if acts.is_empty() {
                return Err("the activated ability can't be used here".into());
            }
            // beyond exerting the carrier (one exerted character more), the ability must change a public count
            let exert_only = |e: &Vec<i32>| e.iter().enumerate().all(|(i, &v)| if i == 13 { v == 1 } else { v == 0 });
            if acts.iter().all(|&m| exert_only(&effect_of(g, m))) {
                return Err("the activated ability changes nothing here".into());
            }
            let mut x = acts;
            x.extend([ch(s2), Move::Quest(s2)]);
            (x, vec![ch(s1), Move::Quest(s1)])
        }
    };
    let use_k = match kind {
        "quest_trigger" => "quest with the carrier and challenge with the twin",
        "challenge_trigger" => "challenge with the carrier and quest with the twin",
        _ => "keep the carrier for its ability and act with the twin",
    };
    Ok(Scenario {
        id: format!("copy/{kind}/{}", k.label),
        family: Family::Copy,
        recipe: kind.to_string(),
        held_out: false,
        cards: vec![("carrier".into(), k.label.clone()), ("twin".into(), ctx.cat.name(v)), ("defender".into(), ctx.cat.name(d))],
        fact: format!("which of two characters with the same stats carries {}'s ability: the first slot in A, the second in B", k.label),
        expect: format!("{use_k}: X (first slot as carrier) in A, Y in B"),
        me: ME,
        a: ga.game,
        b: gb.game,
        x,
        y,
        x_side: 0,
        flip: true,
        sight: RefSight::Oracle,
        combo: None,
    })
}

// ------------------------------------------------------------------ state links
/// An ability operation whose selector needs a damaged character an opponent may control (`op:<kind>.selector.state=
/// damaged` with `op:<kind>.selector.side` opponent or any), at the top of an on-play (character) or action ability.
fn payoff_op(c: &CardFacts) -> Option<String> {
    let trig = if c.is_character() { "trigger=played" } else if c.ctype == CType::Action { "trigger=action" } else { return None };
    for a in &c.abilities {
        if !has_tok(a, trig) {
            continue;
        }
        for t in a {
            if let Some(op) = t.strip_prefix("op:").and_then(|r| r.strip_suffix(".selector.state=damaged")) {
                if !op.contains('/') && matches!(tok(a, &format!("op:{op}.selector.side")), Some("opponent" | "any")) {
                    return Some(op.to_string());
                }
            }
        }
    }
    None
}

/// An on-play or action ability dealing a fixed 1 to 3 damage to a chosen character an opponent may control
/// (`op:damage` with `op:damage.selector.side` opponent or any and no selector state): (amount).
fn creator_damage(c: &CardFacts) -> Option<u8> {
    let trig = if c.is_character() { "trigger=played" } else if c.ctype == CType::Action { "trigger=action" } else { return None };
    for a in &c.abilities {
        if has_tok(a, trig)
            && has_tok(a, "op:damage")
            && matches!(tok(a, "op:damage.selector.side"), Some("opponent" | "any"))
            && tok(a, "op:damage.selector.state").is_none()
            && !a.iter().any(|t| t.starts_with("condition.") || t.starts_with("cost."))
        {
            if let Some(n) = tok(a, "op:damage.amount").and_then(|v| v.parse::<u8>().ok()) {
                if (1..=3).contains(&n) {
                    return Some(n);
                }
            }
        }
    }
    None
}

/// An unconditional on-play or action ability exerting a chosen opposing character (`op:exert` with `op:exert.selector`
/// opposing, or a selector side opponent or any on characters), with no cost or condition.
fn creator_exert(c: &CardFacts) -> bool {
    let trig = if c.is_character() { "trigger=played" } else if c.ctype == CType::Action { "trigger=action" } else { return false };
    c.abilities.iter().any(|a| {
        has_tok(a, trig)
            && has_tok(a, "op:exert")
            && (has_tok(a, "op:exert.selector=opposing")
                || (matches!(tok(a, "op:exert.selector.side"), Some("opponent" | "any")) && has_tok(a, "op:exert.selector.type=Character")))
            && tok(a, "op:exert.selector.state").is_none()
            && !a.iter().any(|t| t.starts_with("condition.") || t.starts_with("cost.") || t.contains("/op:"))
    })
}

/// Help (exerted): a card exerting a chosen opposing character (`creator_exert`) and its alternative in hand, ink for
/// one; the opponent's ready character D, and the mover's character R that banishes D in a challenge and survives
/// (only exerted characters can be challenged). R is dry in A and was played this turn in B (it can't challenge).
/// X = play the exerting card, Y = the alternative, preferred more in A (a shift).
fn state_exert(ctx: &Ctx, rng: &mut Rng, e: &CardFacts) -> Result<Scenario, String> {
    if e.cost > 6 {
        return Err("costs more than 6".into());
    }
    let t = alternative(ctx, rng, e).ok_or("no alternative card")?;
    let attackers: Vec<u16> = ctx.low.iter().copied().filter(|&r| ctx.card(r).strength >= 2).collect();
    let r_card = pick(rng, &attackers).ok_or("no attacker")?;
    let rc = ctx.card(r_card).clone();
    let ds: Vec<u16> = ctx
        .low
        .iter()
        .copied()
        .filter(|&d| ctx.card(d).willpower <= rc.strength && ctx.card(d).strength < rc.willpower && ctx.card(d).lore >= 1)
        .collect();
    let d = pick(rng, &ds).ok_or("no defender the attacker banishes and survives")?;
    let mut r = Rng::new(rng.next_u64());
    let mut a = arena(ctx, &mut r);
    a.seats[0].hand.extend([e.id, t]);
    let ready = e.cost.max(ctx.card(t).cost);
    a.seats[0].ready = ready;
    a.seats[0].ink = a.seats[0].ink.max(ready);
    a.seats[1].board = vec![PermSpec::ready(d)];
    let mut b = a.clone();
    a.seats[0].board.insert(0, PermSpec::ready(r_card));
    b.seats[0].board.insert(0, PermSpec { card: r_card, drying: true, ..PermSpec::default() });
    fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
    let (ga, gb) = build_pair(ctx.cat, &a, &b)?;
    let x = cast_move(&ga.game, e.id).ok_or("the exerting card can't be played")?;
    let y = cast_move(&ga.game, t).ok_or("the alternative can't be played")?;
    if cast_move(&gb.game, e.id) != Some(x) || cast_move(&gb.game, t) != Some(y) {
        return Err("the moves differ".into());
    }
    let (rs, dsl) = (ga.slots[0][0], ga.slots[1][0]);
    let ch = Move::Challenge { attacker: rs, defender: dsl };
    let (aa, ab) = (after(&ga.game, x), after(&gb.game, x));
    if !legal(&aa).contains(&ch) || legal(&ab).contains(&ch) {
        return Err("exerting the defender doesn't open the challenge in A only".into());
    }
    Ok(Scenario {
        id: format!("state/help_exerted/{}", e.label),
        family: Family::State,
        recipe: "help_exerted".into(),
        held_out: false,
        cards: vec![("creator".into(), e.label.clone()), ("alternative".into(), ctx.cat.name(t)), ("attacker".into(), rc.label.clone()),
                    ("target".into(), ctx.cat.name(d))],
        fact: format!("the mover's {} is dry in A and was played this turn in B (it can't challenge the {} exerted by {})", rc.label, ctx.cat.name(d), e.label),
        expect: "exerting the opposing character (X) over the alternative (Y) is preferred more when a character can then challenge it (A)".into(),
        me: ME,
        a: ga.game,
        b: gb.game,
        x: vec![x],
        y: vec![y],
        x_side: 0,
        flip: false,
        sight: RefSight::Oracle,
        combo: None,
    })
}

/// The card to hold instead of `c` (the alternative use of the same ink): for a character `play_alternative`, for an action a
/// vanilla character of the same cost.
fn alternative(ctx: &Ctx, rng: &mut Rng, c: &CardFacts) -> Option<u16> {
    if c.is_character() {
        return play_alternative(ctx, c).map(|x| x.0);
    }
    let same: Vec<u16> = ctx.cat.vanilla_characters(c.cost, c.cost);
    pick(rng, &same)
}

/// Help: a payoff P (`payoff_op`) and its alternative T in hand, ink for one; the opponent's character D is damaged in
/// A, undamaged in B. X = play P, Y = play T, preferred in A (a shift: in B P has no target).
/// Prepare: a creator C (`creator_damage`) and its alternative T in hand with ink for one, the payoff P in hand in A
/// but too dear this turn (affordable next turn), a vanilla card of the same cost instead in B; D undamaged and able to
/// survive C's damage. X = play C, Y = play T, preferred in A (a shift).
fn state(ctx: &Ctx, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let mut out = Vec::new();
    for e in &ctx.cat.cards {
        if !creator_exert(e) {
            continue;
        }
        st.matched += 1;
        match state_exert(ctx, rng, e) {
            Ok(s) => out.push(s),
            Err(err) => st.reject(&format!("state exert: {err}"), &e.label),
        }
    }
    let creators: Vec<(u16, u8)> = ctx.cat.cards.iter().filter_map(|c| creator_damage(c).map(|n| (c.id, n))).filter(|&(c, _)| ctx.card(c).cost <= 6).collect();
    for p in &ctx.cat.cards {
        let Some(op) = payoff_op(p) else { continue };
        st.matched += 1;
        match state_help(ctx, rng, p, &op) {
            Ok(s) => out.push(s),
            Err(e) => st.reject(&format!("state help: {e}"), &p.label),
        }
        match state_prepare(ctx, rng, p, &op, &creators) {
            Ok(s) => out.push(s),
            Err(e) => st.reject(&format!("state prepare: {e}"), &p.label),
        }
    }
    out
}

fn state_help(ctx: &Ctx, rng: &mut Rng, p: &CardFacts, op: &str) -> Result<Scenario, String> {
    if p.cost > 6 {
        return Err("the payoff costs more than 6".into());
    }
    let t = alternative(ctx, rng, p).ok_or("no alternative card")?;
    // a target worth removing that the payoff removes: any for a banish, one the damage finishes (it has 1 already)
    let lethal = |d: u16| -> bool {
        match op {
            "banish" | "batch_banish" => true,
            "damage" | "batch_damage" => p
                .abilities
                .iter()
                .find_map(|a| tok(a, &format!("op:{op}.amount")).and_then(|v| v.parse::<i8>().ok()))
                .is_some_and(|n| ctx.card(d).willpower <= n + 1),
            _ => false,
        }
    };
    let targets: Vec<u16> = ctx.low.iter().copied().filter(|&d| ctx.card(d).willpower >= 2 && ctx.card(d).lore >= 2 && lethal(d)).collect();
    let d = pick(rng, &targets).ok_or("no valuable target the payoff removes")?;
    let mut r = Rng::new(rng.next_u64());
    let mut a = arena(ctx, &mut r);
    a.seats[0].hand.extend([p.id, t]);
    let ready = p.cost.max(ctx.card(t).cost);
    a.seats[0].ready = ready;
    a.seats[0].ink = a.seats[0].ink.max(ready);
    let mut b = a.clone();
    a.seats[1].board = vec![PermSpec { card: d, damage: 1, ..PermSpec::default() }];
    b.seats[1].board = vec![PermSpec::ready(d)];
    fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
    let (ga, gb) = build_pair(ctx.cat, &a, &b)?;
    let xa = cast_move(&ga.game, p.id).ok_or("the payoff can't be played in A")?;
    let y = cast_move(&ga.game, t).ok_or("the alternative can't be played")?;
    if cast_move(&gb.game, t) != Some(y) {
        return Err("the alternative's move differs".into());
    }
    let eb = cast_move(&gb.game, p.id).map(|m| effect_of(&gb.game, m));
    if eb.as_ref() == Some(&effect_of(&ga.game, xa)) {
        return Err("the payoff does the same with and without a damaged target".into());
    }
    Ok(Scenario {
        id: format!("state/help/{}", p.label),
        family: Family::State,
        recipe: "help".into(),
        held_out: false,
        cards: vec![("payoff".into(), p.label.clone()), ("alternative".into(), ctx.cat.name(t)), ("target".into(), ctx.cat.name(d))],
        fact: format!("the opponent's {} has 1 damage in A, none in B ({}'s {op} needs a damaged character)", ctx.cat.name(d), p.label),
        expect: "playing the payoff (X) over the alternative (Y) is preferred more when it has a damaged target (A)".into(),
        me: ME,
        a: ga.game,
        b: gb.game,
        x: vec![xa],
        y: vec![y],
        x_side: 0,
        flip: false,
        sight: RefSight::Oracle,
        combo: None,
    })
}

fn state_prepare(ctx: &Ctx, rng: &mut Rng, p: &CardFacts, op: &str, creators: &[(u16, u8)]) -> Result<Scenario, String> {
    let ok: Vec<(u16, u8)> = creators.iter().copied().filter(|&(c, _)| c != p.id).collect();
    if ok.is_empty() {
        return Err("no creator".into());
    }
    let (cr, dmg) = ok[rng.gen_index(ok.len())];
    let crf = ctx.card(cr).clone();
    let t = alternative(ctx, rng, &crf).ok_or("no alternative to the creator")?;
    let ready = crf.cost.max(ctx.card(t).cost);
    if crf.cost + p.cost <= ready || p.cost > 7 {
        return Err("creator and payoff both affordable now, or the payoff out of reach next turn".into());
    }
    let instead: Vec<u16> = ctx.cat.vanilla_characters(p.cost, p.cost);
    let pv = pick(rng, &instead).ok_or("no vanilla card of the payoff's cost")?;
    let targets: Vec<u16> = ctx.low.iter().copied().filter(|&d| i16::from(ctx.card(d).willpower) > i16::from(dmg) && ctx.card(d).lore >= 1).collect();
    let d = pick(rng, &targets).ok_or("no target surviving the creator")?;
    let mut r = Rng::new(rng.next_u64());
    let mut a = arena(ctx, &mut r);
    a.seats[0].ready = ready;
    a.seats[0].ink = ready.max(p.cost.saturating_sub(1)).max(5);
    a.seats[1].board = vec![PermSpec::ready(d)];
    let mut b = a.clone();
    a.seats[0].hand.extend([cr, t, p.id]);
    b.seats[0].hand.extend([cr, t, pv]);
    fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
    let (ga, gb) = build_pair(ctx.cat, &a, &b)?;
    let x = cast_move(&ga.game, cr).ok_or("the creator can't be played")?;
    let y = cast_move(&ga.game, t).ok_or("the alternative can't be played")?;
    if cast_move(&gb.game, cr) != Some(x) || cast_move(&gb.game, t) != Some(y) {
        return Err("the moves differ".into());
    }
    let e = effect_of(&ga.game, x);
    if e[16] <= 0 {
        return Err("the creator doesn't damage the target here".into());
    }
    Ok(Scenario {
        id: format!("state/prepare/{}", p.label),
        family: Family::State,
        recipe: "prepare".into(),
        held_out: false,
        cards: vec![("payoff".into(), p.label.clone()), ("creator".into(), crf.label.clone()), ("alternative".into(), ctx.cat.name(t)),
                    ("instead_of_payoff".into(), ctx.cat.name(pv)), ("target".into(), ctx.cat.name(d))],
        fact: format!("the mover holds {} (its {op} needs a damaged character; not affordable together with the creator this turn) in A, {} in B", p.label, ctx.cat.name(pv)),
        expect: "damaging the target now (X: the creator) over the alternative (Y) is preferred more when the payoff is in hand (A)".into(),
        me: ME,
        a: ga.game,
        b: gb.game,
        x: vec![x],
        y: vec![y],
        x_side: 0,
        flip: false,
        sight: RefSight::Oracle,
        combo: None,
    })
}

// ------------------------------------------------------------------ pending discounts
/// Programs with a payment_modifier operation of a fixed amount on character cards (`op:...payment_modifier.amount=N`,
/// a character filter, not Shift only): "the next character you play this turn costs N less". A has that discount
/// pending (`load_reduction`), B none. In hand: a plain character Z costing N more than the ready ink (affordable only
/// with the discount) and a vanilla character W costing the ready ink. X = play Z, Y = play W, preferred in A (a flip:
/// in B, Z can't be played).
fn discount(ctx: &Ctx, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let mut out = Vec::new();
    for c in &ctx.cat.cards {
        let found = c.abilities.iter().find_map(|a| {
            let prefix = a.iter().find_map(|t| {
                let p = t.strip_suffix(".shift_only=false")?;
                p.ends_with("op:payment_modifier").then(|| p.to_string())
            })?;
            let amount = tok(a, &format!("{prefix}.amount")).and_then(|v| v.parse::<u8>().ok())?;
            Some((prefix, amount, a.clone()))
        });
        let Some((prefix, amount, bag)) = found else { continue };
        st.matched += 1;
        match discount_pair(ctx, rng, c, &prefix, amount, &bag) {
            Ok(s) => out.push(s),
            Err(e) => st.reject(&format!("discount: {e}"), &c.label),
        }
    }
    out
}

fn discount_pair(ctx: &Ctx, rng: &mut Rng, src: &CardFacts, prefix: &str, amount: u8, bag: &[String]) -> Result<Scenario, String> {
    let f = Filter::parse(bag, &format!("{prefix}."), &["amount", "shift_only"])?;
    if f.state.is_some() || amount == 0 {
        return Err("a discount on a state".into());
    }
    let zs: Vec<u16> = ctx
        .cat
        .cards
        .iter()
        .filter(|z| z.is_plain() && f.matches(z) && z.cost >= amount + 2 && z.cost <= 7 && z.cost - amount <= 6)
        .map(|z| z.id)
        .collect();
    let z = pick(rng, &zs).ok_or("no plain character the discount takes")?;
    let zc = ctx.card(z).cost;
    let ready = zc - amount;
    let ws: Vec<u16> = ctx.cat.vanilla_characters(ready, ready).into_iter().filter(|&w| w != z).collect();
    let w = pick(rng, &ws).ok_or("no vanilla character costing the ready ink")?;
    let mut r = Rng::new(rng.next_u64());
    let mut a = arena(ctx, &mut r);
    a.seats[0].hand.extend([z, w]);
    a.seats[0].ready = ready;
    a.seats[0].ink = a.seats[0].ink.max(ready);
    if src.ctype == CType::Action {
        a.seats[0].discard.push(src.id);
    }
    let mut b = a.clone();
    fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
    // the discount takes every character of the game the filter takes
    let mut all: Vec<u16> = Vec::new();
    for s in &a.seats {
        all.extend(s.hand.iter().chain(&s.discard).chain(&s.pool));
        all.extend(s.board.iter().map(|p| p.card));
    }
    all.sort_unstable();
    all.dedup();
    let matching: Vec<u16> = all.into_iter().filter(|&c| f.matches(ctx.card(c))).collect();
    a.discount = Some(DiscountSpec { player: ME, amount, matching });
    let (ga, gb) = build_pair(ctx.cat, &a, &b)?;
    let x = cast_move(&ga.game, z).ok_or("the discounted card can't be played in A")?;
    if cast_move(&gb.game, z).is_some() {
        return Err("the card is affordable without the discount".into());
    }
    let y = cast_move(&ga.game, w).ok_or("the alternative can't be played")?;
    if cast_move(&gb.game, w) != Some(y) {
        return Err("the alternative's move differs".into());
    }
    Ok(Scenario {
        id: format!("discount/next_play/{}", src.label),
        family: Family::Discount,
        recipe: "next_play".into(),
        held_out: false,
        cards: vec![("source".into(), src.label.clone()), ("discounted".into(), ctx.cat.name(z)), ("alternative".into(), ctx.cat.name(w))],
        fact: format!("{}'s discount ({amount} off the next {}) is pending this turn in A, not in B", src.label, f.describe()),
        expect: "playing the card the discount makes affordable (X) over the cheaper card (Y): in A; in B X can't be played".into(),
        me: ME,
        a: ga.game,
        b: gb.game,
        x: vec![x],
        y: vec![y],
        x_side: 0,
        flip: true,
        sight: RefSight::Oracle,
        combo: None,
    })
}

// ------------------------------------------------------------------ known opponent hand
/// Characters with Rush (`kw=Rush`), and action cards whose only ability returns a chosen character to its player's
/// hand (`op:return_hand`, any side). On turn T the mover returns the opponent's Rush character X to their hand with
/// the action (A: the engine's knowledge record then holds X in that hand), or X was dealt into that hand unseen and
/// the action is already in the discard (B); both players pass turn T+1; on T+2 the mover inks a spare card and decides.
/// The two positions hold the same cards everywhere (as multisets); only the mover's knowledge differs. The mover has a
/// character X banishes in a challenge and survives (weak) and one X can't banish (strong), which has already quested
/// this turn; questing exerts (only exerted characters can be challenged), and the opponent can pay for X next turn.
/// The opponent leads 9 to 6 with two small characters that can't banish the weak one. X = quest with the weak
/// character, Y = end the turn: X is preferred less in A, where the threat is known (a shift: knowing the threat raises
/// the cost of exposing the character; whether it reverses the choice depends on the position).
fn known_hand(ctx: &Ctx, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let bounces: Vec<(u16, Option<u8>)> = ctx
        .cat
        .cards
        .iter()
        .filter(|c| c.ctype == CType::Action && c.abilities.len() == 1)
        .filter_map(|c| {
            let a = &c.abilities[0];
            let ops: Vec<&String> = a.iter().filter(|t| t.starts_with("op:") && !t.contains('.') && !t.contains('/')).collect();
            if ops.len() != 1 || ops[0] != "op:return_hand" || !has_tok(a, "trigger=action") {
                return None;
            }
            let any = has_tok(a, "op:return_hand.selector=character")
                || (matches!(tok(a, "op:return_hand.selector.side"), Some("any" | "opponent")) && has_tok(a, "op:return_hand.selector.type=Character"));
            if !any {
                return None;
            }
            let below = if tok(a, "op:return_hand.selector.filter.stat") == Some("cost") && tok(a, "op:return_hand.selector.filter.comparison") == Some("less") {
                tok(a, "op:return_hand.selector.filter.value").and_then(|v| v.parse::<u8>().ok())
            } else {
                None
            };
            if a.iter().any(|t| t.starts_with("op:return_hand.selector.filter.") && !t.contains(".stat=") && !t.contains(".comparison=") && !t.contains(".value=")) {
                return None;
            }
            Some((c.id, below))
        })
        .collect();
    let mut out = Vec::new();
    for x in &ctx.cat.cards {
        if !(x.is_character() && x.has_keyword("Rush")) {
            continue;
        }
        st.matched += 1;
        let ok: Vec<u16> = bounces.iter().filter(|(_, below)| below.is_none_or(|v| x.cost < v)).map(|(b, _)| *b).collect();
        let Some(bc) = pick(rng, &ok) else {
            st.reject("known_hand: no action returns it to hand", &x.label);
            continue;
        };
        match known_pair(ctx, rng, x, bc) {
            Ok(s) => out.push(s),
            Err(e) => st.reject(&format!("known_hand: {e}"), &x.label),
        }
    }
    out
}

fn known_pair(ctx: &Ctx, rng: &mut Rng, x: &CardFacts, bc: u16) -> Result<Scenario, String> {
    if !(2..=6).contains(&x.cost) || x.strength < 2 {
        return Err("cost outside 2-6 or strength below 2".into());
    }
    // the weak character: the Rush character banishes it in a challenge and survives; the strong one survives it
    let weak: Vec<u16> =
        ctx.low.iter().copied().filter(|&c| ctx.card(c).willpower <= x.strength && ctx.card(c).strength < x.willpower && ctx.card(c).lore >= 1).collect();
    let strong: Vec<u16> = ctx.low.iter().copied().filter(|&c| ctx.card(c).willpower > x.strength && ctx.card(c).lore >= 1).collect();
    // prefer a strong character that can banish the Rush character once it is exerted (the line that punishes it)
    let punish: Vec<u16> = strong.iter().copied().filter(|&c| ctx.card(c).strength >= x.willpower).collect();
    let w = pick(rng, &weak).ok_or("no character it banishes for free")?;
    let s = pick(rng, if punish.is_empty() { &strong } else { &punish }).ok_or("no character it can't banish")?;
    // the opponent's board: two characters that can't banish the weak one, so only the Rush character threatens it
    let small: Vec<u16> = ctx.low.iter().copied().filter(|&c| ctx.card(c).strength < ctx.card(w).willpower && ctx.card(c).lore >= 1).collect();
    let (o1, o2) = (pick(rng, &small).ok_or("no small opposing character")?, pick(rng, &small).ok_or("no small opposing character")?);
    let bcost = ctx.card(bc).cost;
    let mut r = Rng::new(rng.next_u64());
    let mut a = arena(ctx, &mut r);
    a.seats[0].board = vec![PermSpec::ready(w), PermSpec::ready(s)];
    a.seats[0].ready = bcost.max(1);
    a.seats[0].ink = a.seats[0].ink.max(bcost);
    a.seats[0].hand.push(pick(&mut r, &ctx.high).expect("high vanilla"));
    a.seats[1].ink = x.cost - 1;
    a.seats[1].ready = x.cost - 1;
    // the opponent leads the lore race, so the game is not decided either way
    a.seats[1].lore = 9;
    a.seats[1].board = vec![PermSpec::ready(o1), PermSpec::ready(o2)];
    let mut b = a.clone();
    a.seats[0].hand.push(bc);
    a.seats[1].board.push(PermSpec::ready(x.id));
    b.seats[0].discard.push(bc);
    b.seats[1].hand.push(x.id);
    fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
    // the mover's deck holds only cards it can't play with the ink of turn T+2 (its draw then adds no move)
    let spare = a.seats[0].hand[0];
    let high = pool(&mut r, &ctx.high, &[spare, a.seats[0].hand[1]], 24);
    a.seats[0].pool = high.clone();
    b.seats[0].pool = high;
    let (ba, bb) = build_pair(ctx.cat, &a, &b)?;
    let (mut ga, mut gb) = (ba.game, bb.game);
    // turn T: A returns X with the action; both end the turn
    let m = cast_move(&ga, bc).ok_or("the action can't be played")?;
    ga.apply(m);
    let xs = ba.slots[1][2];
    for _ in 0..20 {
        if ga.is_settled() {
            break;
        }
        let ms = legal(&ga);
        let pickm = if ms.contains(&Move::Choose(u16::from(xs))) { Move::Choose(u16::from(xs)) } else { ms[0] };
        ga.apply(pickm);
    }
    if ga.know_hand_facts(ME, OPP) != vec![x.id] {
        return Err("the mover doesn't know the returned card".into());
    }
    for g in [&mut ga, &mut gb] {
        for _ in 0..3 {
            // the mover's turn T, the opponent's turn T+1
            if !legal(g).contains(&Move::EndTurn) {
                return Err("can't end the turn".into());
            }
            g.apply(Move::EndTurn);
            settle(g, g.to_move(), 20);
            if g.to_move() == ME {
                break;
            }
        }
        if g.to_move() != ME || g.outcome() != Outcome::Ongoing {
            return Err("the mover isn't to move on turn T+2".into());
        }
        // the mover inks its spare card (vanilla, the costliest in hand)
        let hand = g.encode_hand(ME).to_vec();
        let i = (0..hand.len()).max_by_key(|&i| (ctx.card(hand[i]).cost, std::cmp::Reverse(i))).ok_or("empty hand")?;
        let ink = Move::Ink(i as u8);
        if !legal(g).contains(&ink) {
            return Err("can't ink the spare card".into());
        }
        g.apply(ink);
    }
    let (sw, ss) = (ba.slots[0][0], ba.slots[0][1]);
    if (bb.slots[0][0], bb.slots[0][1]) != (sw, ss) {
        return Err("the slots differ".into());
    }
    // the strong character quests first in both (so ending the turn gives up only the weak character's quest)
    for g in [&mut ga, &mut gb] {
        if !legal(g).contains(&Move::Quest(ss)) {
            return Err("the strong character can't quest".into());
        }
        g.apply(Move::Quest(ss));
        settle(g, ME, 20);
        if g.to_move() != ME || !g.is_settled() {
            return Err("the strong character's quest left a decision".into());
        }
    }
    for m in [Move::Quest(sw), Move::EndTurn] {
        if !legal(&ga).contains(&m) || !legal(&gb).contains(&m) {
            return Err("a quest is not legal on turn T+2".into());
        }
    }
    if legal(&ga) != legal(&gb) {
        return Err("the two positions offer different moves".into());
    }
    Ok(Scenario {
        id: format!("known_hand/rush/{}", x.label),
        family: Family::KnownHand,
        recipe: "rush_returned".into(),
        held_out: false,
        cards: vec![("returned".into(), x.label.clone()), ("bounce".into(), ctx.cat.name(bc)), ("weak".into(), ctx.cat.name(w)),
                    ("strong".into(), ctx.cat.name(s))],
        fact: format!("the mover saw {} returned to the opponent's hand two turns ago (A) or never saw it (B: the same card reached that hand unseen)", x.label),
        expect: format!("questing with {} (X: exposes it to the Rush character) over ending the turn (Y) is preferred less when the Rush card is known (A)", ctx.cat.name(w)),
        me: ME,
        a: ga,
        b: gb,
        x: vec![Move::Quest(sw)],
        y: vec![Move::EndTurn],
        x_side: 1,
        flip: false,
        sight: RefSight::Known,
        combo: None,
    })
}

// ------------------------------------------------------------------ Shift bases
/// Shift characters (`kw:Shift=k` with a `shift_name`) and a base: a character with that name, cheaper, without
/// Shift. The base is in play, ready; an exerted opposing character D trades with it (each banishes the other); ready
/// ink one short of the Shift cost (the Shift is possible next turn). A holds the Shift card, B a vanilla character of
/// the same cost. X = challenge D with the base (trade it away), Y = end the turn with the base kept ready (a ready
/// character can't be challenged); X is preferred less in A (a shift: the base is worth more with a Shift card for it).
fn shift(ctx: &Ctx, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let mut out = Vec::new();
    for s in &ctx.cat.cards {
        if !(s.is_character() && s.has_keyword("Shift")) {
            continue;
        }
        let names = s.header_values("shift_name");
        let (Some(k), [name]) = (s.keyword_value("Shift"), names.as_slice()) else { continue };
        st.matched += 1;
        match shift_pair(ctx, rng, s, k, name) {
            Ok(x) => out.push(x),
            Err(e) => st.reject(&format!("shift: {e}"), &s.label),
        }
    }
    out
}

fn shift_pair(ctx: &Ctx, rng: &mut Rng, s: &CardFacts, k: i32, name: &str) -> Result<Scenario, String> {
    if !(1..=7).contains(&k) {
        return Err("Shift cost outside 1-7".into());
    }
    let bases: Vec<u16> = ctx
        .cat
        .cards
        .iter()
        .filter(|b| b.is_character() && b.id != s.id && !b.has_keyword("Shift") && b.cost < s.cost && b.header_values("name").contains(&name))
        .filter(|b| !b.has_keyword("Reckless") && b.strength >= 1)
        .map(|b| b.id)
        .collect();
    let base = pick(rng, &bases).ok_or("no base with its name")?;
    let bf = ctx.card(base).clone();
    let trades: Vec<u16> = ctx.low.iter().copied().filter(|&d| ctx.card(d).willpower <= bf.strength && ctx.card(d).strength >= bf.willpower).collect();
    // a trade worth making without a Shift card: the opposing character costs at least as much and brings more lore
    let better: Vec<u16> = trades.iter().copied().filter(|&d| ctx.card(d).cost >= bf.cost && ctx.card(d).lore >= bf.lore.max(1) + 1).collect();
    let fair: Vec<u16> = trades.iter().copied().filter(|&d| ctx.card(d).cost >= bf.cost).collect();
    let d = pick(rng, if !better.is_empty() { &better } else if !fair.is_empty() { &fair } else { &trades }).ok_or("no opposing character trading with the base")?;
    let ready = (k - 1) as u8;
    let mut costly: Vec<u16> = ctx.cat.vanilla_characters(s.cost, s.cost);
    if costly.is_empty() {
        costly = ctx.high.clone();
    }
    let instead = pick(rng, &costly).ok_or("no vanilla card of its cost")?;
    let mut r = Rng::new(rng.next_u64());
    let mut a = arena(ctx, &mut r);
    a.seats[0].board.insert(0, PermSpec::ready(base));
    a.seats[1].board = vec![PermSpec::exerted(d)];
    a.seats[0].ready = ready;
    a.seats[0].ink = ready.max(1);
    let mut b = a.clone();
    a.seats[0].hand.push(s.id);
    b.seats[0].hand.push(instead);
    fix_pools(ctx, &mut r, &mut [&mut a, &mut b]);
    let (ga, gb) = build_pair(ctx.cat, &a, &b)?;
    let (bs, ds) = (ga.slots[0][0], ga.slots[1][0]);
    let x = Move::Challenge { attacker: bs, defender: ds };
    let y = vec![Move::EndTurn];
    for g in [&ga.game, &gb.game] {
        let l = legal(g);
        if !l.contains(&x) || !y.iter().all(|m| l.contains(m)) {
            return Err("the base can't challenge or quest".into());
        }
        if l.iter().any(|m| matches!(m, Move::Play { .. })) {
            return Err("a card is playable now".into());
        }
    }
    let e = effect_of(&ga.game, x);
    if !(e[11] < 0 && e[12] < 0) {
        return Err("the challenge is not a trade".into());
    }
    Ok(Scenario {
        id: format!("shift/base/{}", s.label),
        family: Family::Shift,
        recipe: "keep_base".into(),
        held_out: false,
        cards: vec![("shift".into(), s.label.clone()), ("base".into(), bf.label.clone()), ("trade".into(), ctx.cat.name(d)),
                    ("instead".into(), ctx.cat.name(instead))],
        fact: format!("the mover holds {} (Shift {k} onto {name}, affordable next turn) in A, {} in B", s.label, ctx.cat.name(instead)),
        expect: format!("trading {} away in a challenge (X) over keeping it ready and ending the turn (Y) is preferred less when the Shift card is in hand (A)", bf.label),
        me: ME,
        a: ga.game,
        b: gb.game,
        x: vec![x],
        y,
        x_side: 1,
        flip: false,
        sight: RefSight::Oracle,
        combo: None,
    })
}

// ------------------------------------------------------------------ the held-out meta line
/// A famous meta line, by name, held out (docs/CARDNET.md 6: "known meta lines (Karnage -> Phillip) only as held-out
/// checks, never for training or selection"): Don Karnage - Debonair Pirate shifted onto Don Karnage - Khan's
/// Courier deals 1 damage to each opposing character; Prince Phillip - Vanquisher of Foes, shifted onto a Prince
/// Phillip, banishes every damaged opposing character. Reported only.
pub fn held_out(cat: &Catalog, seed: u64) -> Vec<Scenario> {
    let ctx = Ctx::new(cat);
    let rng = Rng::new(seed ^ fnv("held_out"));
    let mut out = Vec::new();
    let (Some(courier), Some(pirate), Some(vanq), Some(warden)) = (
        cat.by_name("Don Karnage - Khan's Courier"),
        cat.by_name("Don Karnage - Debonair Pirate"),
        cat.by_name("Prince Phillip - Vanquisher of Foes"),
        cat.by_name("Prince Phillip - Warden of the Woods"),
    ) else {
        return out;
    };
    let foes: Vec<u16> = ctx.low.iter().copied().filter(|&c| ctx.card(c).willpower >= 2 && ctx.card(c).lore >= 1).collect();
    // help: Vanquisher's payoff with damaged targets (A) or none (B)
    let attempt = || -> Result<Scenario, String> {
        let mut r = Rng::new(rng.clone().next_u64());
        let (f1, f2) = (pick(&mut r, &foes).ok_or("foes")?, pick(&mut r, &foes).ok_or("foes")?);
        let t = pick(&mut r, &cat.vanilla_characters(6, 6)).ok_or("no vanilla 6")?;
        let mut a = arena(&ctx, &mut r);
        a.seats[0].board = vec![PermSpec::ready(warden.id)];
        a.seats[0].hand.extend([vanq.id, t]);
        a.seats[0].ready = 6;
        a.seats[0].ink = 6;
        let mut b = a.clone();
        a.seats[1].board = vec![PermSpec { card: f1, damage: 1, ..PermSpec::default() }, PermSpec { card: f2, damage: 1, ..PermSpec::default() }];
        b.seats[1].board = vec![PermSpec::ready(f1), PermSpec::ready(f2)];
        fix_pools(&ctx, &mut r, &mut [&mut a, &mut b]);
        let (ga, gb) = build_pair(cat, &a, &b)?;
        let ws = ga.slots[0][0];
        let x = shift_move(&ga.game, vanq.id, ws).ok_or("can't shift Vanquisher")?;
        let y = cast_move(&ga.game, t).ok_or("can't play the alternative")?;
        if shift_move(&gb.game, vanq.id, ws) != Some(x) {
            return Err("moves differ".into());
        }
        Ok(Scenario {
            id: "held_out/karnage_phillip/help".into(),
            family: Family::State,
            recipe: "held_out_help".into(),
            held_out: true,
            cards: vec![("payoff".into(), vanq.label.clone()), ("base".into(), warden.label.clone()), ("alternative".into(), cat.name(t))],
            fact: "both opposing characters have 1 damage in A, none in B".into(),
            expect: "shifting Prince Phillip - Vanquisher of Foes (X) over the alternative (Y) is preferred more in A".into(),
            me: ME,
            a: ga.game,
            b: gb.game,
            x: vec![x],
            y: vec![y],
            x_side: 0,
            flip: false,
            sight: RefSight::Oracle,
            combo: None,
        })
    };
    if let Ok(s) = attempt() {
        out.push(s);
    }
    // prepare: Karnage's damage now, Vanquisher in hand (A) or a vanilla card instead (B)
    let attempt2 = || -> Result<Scenario, String> {
        let mut r = Rng::new(rng.clone().next_u64() ^ 2);
        let (f1, f2) = (pick(&mut r, &foes).ok_or("foes")?, pick(&mut r, &foes).ok_or("foes")?);
        let t = pick(&mut r, &cat.vanilla_characters(4, 4)).ok_or("no vanilla 4")?;
        let pv = pick(&mut r, &ctx.high).ok_or("no vanilla 7+")?;
        let mut a = arena(&ctx, &mut r);
        a.seats[0].board = vec![PermSpec::ready(courier.id), PermSpec::ready(warden.id)];
        a.seats[0].ready = 4;
        a.seats[0].ink = 5;
        a.seats[1].board = vec![PermSpec::ready(f1), PermSpec::ready(f2)];
        let mut b = a.clone();
        a.seats[0].hand.extend([pirate.id, t, vanq.id]);
        b.seats[0].hand.extend([pirate.id, t, pv]);
        fix_pools(&ctx, &mut r, &mut [&mut a, &mut b]);
        let (ga, gb) = build_pair(cat, &a, &b)?;
        let cs = ga.slots[0][0];
        let x = shift_move(&ga.game, pirate.id, cs).ok_or("can't shift Debonair Pirate")?;
        let y = cast_move(&ga.game, t).ok_or("can't play the alternative")?;
        if shift_move(&gb.game, pirate.id, cs) != Some(x) || cast_move(&gb.game, t) != Some(y) {
            return Err("moves differ".into());
        }
        Ok(Scenario {
            id: "held_out/karnage_phillip/prepare".into(),
            family: Family::State,
            recipe: "held_out_prepare".into(),
            held_out: true,
            cards: vec![("creator".into(), pirate.label.clone()), ("base".into(), courier.label.clone()), ("payoff".into(), vanq.label.clone()),
                        ("instead_of_payoff".into(), cat.name(pv)), ("alternative".into(), cat.name(t))],
            fact: "the mover holds Prince Phillip - Vanquisher of Foes (Shift 6 onto its Warden next turn) in A, a vanilla card in B".into(),
            expect: "shifting Don Karnage - Debonair Pirate onto Khan's Courier (X) over the alternative (Y) is preferred more in A".into(),
            me: ME,
            a: ga.game,
            b: gb.game,
            x: vec![x],
            y: vec![y],
            x_side: 0,
            flip: false,
            sight: RefSight::Oracle,
            combo: None,
        })
    };
    if let Ok(s) = attempt2() {
        out.push(s);
    }
    out
}

/// One family's pairs (every card matching its pattern; `generate` samples).
pub fn generate_family(cat: &Catalog, f: Family, rng: &mut Rng, st: &mut GenStats) -> Vec<Scenario> {
    let ctx = Ctx::new(cat);
    match f {
        Family::Counted => counted(&ctx, rng, st),
        Family::Copy => copy(&ctx, rng, st),
        Family::State => state(&ctx, rng, st),
        Family::Discount => discount(&ctx, rng, st),
        Family::KnownHand => known_hand(&ctx, rng, st),
        Family::Shift => shift(&ctx, rng, st),
    }
}

/// For tests: the pair's positions must hold the same moves as `Game` does now.
pub fn moves_of(g: &Game) -> Vec<Move> {
    legal(g)
}
