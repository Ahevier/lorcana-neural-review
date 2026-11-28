//! Public, read-only runtime effects for the live CardNet and its records.
//! Definitions are the exact executable semantics, not runtime effect numbers.
use super::*;
use serde_json::Value;
use std::collections::BTreeSet;

#[derive(Clone, Debug, PartialEq)]
pub struct CardnetEffectBinding {
    pub role: &'static str,
    pub card: Option<u16>,
    pub slot: Option<u8>,
}
#[derive(Clone, Debug, PartialEq)]
pub struct CardnetPublicEffect {
    pub family: &'static str,
    pub controller: Option<u8>,
    pub bindings: Vec<CardnetEffectBinding>,
    pub tokens: Vec<String>,
    pub values: Vec<(String, f32)>,
}
impl CardnetPublicEffect {
    fn new(family: &'static str, controller: Option<u8>) -> Self {
        Self { family, controller, bindings: Vec::new(), tokens: vec![format!("family={family}")], values: Vec::new() }
    }
    fn n(&mut self, key: &str, n: impl Into<f32>) { self.values.push((key.to_string(), n.into())); }
    fn t(&mut self, key: &str, value: impl std::fmt::Display) { self.tokens.push(format!("{key}={value}")); }
    fn definition(&mut self, prefix: &str, v: &Value) { facts(prefix, v, &mut self.tokens, &mut self.values); }
}
/// JSON object keys are sorted; arrays preserve exact order and nesting. No hashing or truncation.
fn facts(path: &str, v: &Value, tokens: &mut Vec<String>, values: &mut Vec<(String,f32)>) {
    match v {
        Value::Object(m) => {
            let mut keys: Vec<_> = m.keys().collect(); keys.sort();
            if keys.is_empty() { tokens.push(format!("{path}={{}}")); }
            for k in keys { facts(&format!("{path}.{k}"), &m[k], tokens, values); }
        },
        Value::Array(a) => {
            if a.is_empty() { tokens.push(format!("{path}=[]")); }
            for (i,x) in a.iter().enumerate() { facts(&format!("{path}[{i}]"), x, tokens, values); }
        },
        Value::Number(n) => values.push((path.to_string(), n.as_f64().expect("JSON number") as f32)),
        Value::String(s) => tokens.push(format!("{path}={s}")),
        Value::Bool(b) => tokens.push(format!("{path}={b}")),
        Value::Null => tokens.push(format!("{path}=null")),
    }
}

pub fn cardnet_effect_vocabulary(db: &CardDb) -> Vec<String> {
    let mut tokens = BTreeSet::new();
    for (prefix,defs) in [("definition",&db.lab.effect_defs),("static",&db.lab.static_defs),
        ("filter",&db.lab.filter_defs),("match",&db.lab.match_defs)] {
        for d in defs {
            let (mut ts,mut ns) = (Vec::new(),Vec::new()); facts(prefix,d,&mut ts,&mut ns);
            tokens.extend(ts); tokens.extend(ns.into_iter().map(|(k,_)|format!("numeric:{k}")));
        }
    }
    for (card,c) in db.cards.iter().enumerate() {for i in 0..c.ability_len {
        let (mut ts,mut ns)=(Vec::new(),Vec::new()); facts("native",&native_definition(db,card as u16,i),&mut ts,&mut ns);
        tokens.extend(ts);tokens.extend(ns.into_iter().map(|(k,_)|format!("numeric:{k}")));
    }}
    for role in ["source","subject","location"] {for key in ["strength","willpower","lore","damage","under","exerted","at_location","played_drop","shifted","exerted_here"] {
        tokens.insert(format!("numeric:{role}_lki_{key}"));
    }}
    for &family in EFFECT_FAMILIES { tokens.insert(format!("family={family}")); }
    for &key in NUMERIC_FIELDS { tokens.insert(format!("numeric:{key}")); }
    for i in 0..8 { tokens.insert(format!("numeric:stack[{i}].resume")); tokens.insert(format!("numeric:stack[{i}].end")); }
    for &v in ["strength","willpower","lore","challenger","resist","singer","singing_bonus"].iter() { tokens.insert(format!("stat={v}")); }
    for &v in ["this_turn","until_start","during_next_turn","native","temporary_return","pending","resolving","target_next_ready","this_challenge"].iter() { tokens.insert(format!("duration={v}")); }
    for &(bit,name) in KEYWORD_BITS { let _ = bit; tokens.insert(format!("keyword={name}")); }
    for name in ["Shift","Sing Together","Boost"] {tokens.insert(format!("keyword={name}"));}
    for &(bit,name) in RESTRICT_BITS { let _ = bit; tokens.insert(format!("restriction={name}")); }
    for v in [Kind::Any,Kind::Character,Kind::Item,Kind::Action,Kind::Song,Kind::Location] { tokens.insert(format!("kind={v:?}")); }
    for (name,_) in db.names.iter() { tokens.insert(format!("name={name}")); tokens.insert(format!("used_name={name}")); }
    for (name,_) in db.classes.iter() { tokens.insert(format!("classification={name}")); }
    tokens.into_iter().collect()
}

impl Game {
    /// Every rule-relevant public lasting/scheduled effect. Reads only; no RNG or mutation.
    pub fn cardnet_public_effects(&self, viewer: u8) -> Vec<CardnetPublicEffect> {
        let viewer=viewer & 1;
        let mut out = Vec::new();
        for f in &self.trail.floats {
            if !self.float_live(f) { continue; }
            let mut e = CardnetPublicEffect::new("floating",Some(f.owner & 1));
            e.definition("definition", &self.db.lab.effect_defs[f.effect as usize]);
            e.n("once",f.once); e.n("this_turn",f.this_turn);
            e.bindings.push(self.effect_binding("source",f.source,Some(f.source_seq)));
            self.effect_lki(&mut e,"source",f.source,f.source_seq);
            e.bindings.push(self.effect_binding("target",f.bound,Some(f.bound_seq)));
            out.push(e);
        }
        for g in &self.trail.grants {
            if g.copies==0 || g.slot as usize>=MAX_SLOTS || !self.occupied[g.slot as usize] || self.slots[g.slot as usize].seq!=g.seq {continue;}
            for i in 0..g.n {
                let mut e=CardnetPublicEffect::new("granted",Some(self.slots[g.slot as usize].owner));
                e.definition("definition",&self.db.lab.effect_defs[(g.eff+u16::from(i)) as usize]);
                e.n("copies",g.copies); e.t("duration","this_turn");
                e.bindings.push(self.effect_binding("target",g.slot,Some(g.seq))); out.push(e);
            }
        }
        for a in &self.trail.timed {
            let mut e=CardnetPublicEffect::new("timed",None);
            e.bindings.push(self.effect_binding("target",a.slot,None));
            if a.stat!=0 {e.t("stat",stat_name(a.stat));} e.n("amount",f32::from(a.amt));
            keywords(&mut e,a.kw); e.n("keyword_amount",f32::from(a.kw_n));
            e.n("until_phase",a.phase); e.n("until_me",u8::from(a.who & 1==viewer));
            e.n("start_offset",f32::from(a.start)-f32::from(self.clock)); e.n("active",u8::from(a.in_force()));
            out.push(e);
        }
        for r in &self.reductions[..self.red_len as usize] {
            let mut e=CardnetPublicEffect::new("reduction",Some(r.player & 1));
            e.n("amount",r.amt);e.n("shift_only",u8::from(r.shift_only));e.t("kind",format!("{:?}",r.kind));
            e.definition("filter",&self.db.lab.filter_defs[r.filt as usize]);
            if r.name!=0 {e.t("name",self.db.names.lookup(r.name));}
            e.t("duration","this_turn");out.push(e);
        }
        for f in &self.ref_fx[..self.ref_n as usize] {
            if f.on==0 {continue;}
            let mut e=CardnetPublicEffect::new("referee",None);
            e.bindings.push(self.effect_binding("target",f.slot,None));
            e.bindings.push(self.effect_binding("while",f.while_slot,None));
            e.n("active",u8::from(self.ref_live(f)));e.n("start_offset",f32::from(f.from_turn)-f32::from(self.clock));
            e.n("end_offset",f32::from(f.until_turn)-f32::from(self.clock));e.n("until_phase",f.until_phase);
            restrictions(&mut e,f.restrict);keywords(&mut e,f.keywords);
            e.n("strength",f32::from(f.d_str));e.n("willpower",f32::from(f.d_wp));e.n("lore",f32::from(f.d_lore));
            e.n("challenger",f32::from(f.challenger));e.n("resist",f32::from(f.resist));e.n("singer",f32::from(f.singer));
            e.n("singing_bonus",f32::from(f.sing_bonus));e.n("challenge_ready",u8::from(f.permit & PERMIT_CHALLENGE_READY!=0));
            if f.class!=0 {e.t("classification",self.db.classes.lookup(f.class));}out.push(e);
        }
        for p in &self.play_perms {
            let mut e=CardnetPublicEffect::new("play_permission",Some(p.owner));
            e.bindings.push(self.effect_binding("source",p.source,Some(p.source_seq)));
            if let Some(b)=e.bindings.last_mut() {if b.card.is_none() && (p.source_card as usize)<self.db.cards.len() {b.card=Some(p.source_card);}}
            e.n("zone",p.zone);e.n("forced",u8::from(p.forced));e.n("name_lock",u8::from(p.name_lock));
            e.definition("match",&self.db.lab.match_defs[p.filter as usize]);e.t("duration","this_turn");
            for &name in &p.used {e.t("used_name",self.db.names.lookup(name));}out.push(e);
        }
        for f in &self.trail.forbid {
            if f.until<=self.clock {continue;}
            let mut e=CardnetPublicEffect::new("forbidden",Some(f.owner));
            e.definition("match",&self.db.lab.match_defs[f.cm as usize]);e.n("end_offset",f32::from(f.until-self.clock));out.push(e);
        }
        for f in &self.trail.entry {
            if f.on==0 || f.turn!=self.clock {continue;}
            let mut e=CardnetPublicEffect::new("next_entry",Some(f.owner));
            e.definition("filter",&self.db.lab.filter_defs[f.filt as usize]);e.n("exerted",f.exerted);keywords(&mut e,f.kw);
            e.n("keyword_amount",f32::from(f.kw_n));e.t("duration",duration_name(f.dur));e.n("copies",1u8);out.push(e);
        }
        for owner in 0..2 {
            if self.trail.ready_cap_at[owner]!=0 {
                let mut e=CardnetPublicEffect::new("ready_cap",Some(owner as u8));
                e.n("amount",self.trail.ready_cap[owner]); e.n("start_offset",f32::from(self.trail.ready_cap_at[owner])-f32::from(self.clock));out.push(e);
            }
            if self.trail.ink_extra[owner]!=0 {
                let mut e=CardnetPublicEffect::new("ink_allowance",Some(owner as u8));e.n("amount",self.trail.ink_extra[owner]);out.push(e);
            }
        }
        // Quoted payments contain hidden hand identities. Only the hand's owner receives them.
        for q in &self.pays[..self.pay_n as usize] {
            if q.on==0 || q.player & 1!=viewer {continue;}
            let mut e=CardnetPublicEffect::new("quoted_payment",Some(q.player));
            e.bindings.push(CardnetEffectBinding{role:"origin",card:Some(q.card),slot:None});
            e.n("shift_only",q.shift);e.n("amount",q.cost);out.push(e);
        }
        for slot in 0..MAX_SLOTS {
            if !self.occupied[slot] {continue;}
            let p=&self.slots[slot];let owner=p.owner & 1;
            let binding=self.effect_binding("target",slot as u8,Some(p.seq));
            let mut add_mod=|stat:&str,amount:i8,duration:&str,until:Option<u8>| {
                if amount==0 {return;}
                let mut e=CardnetPublicEffect::new("modifier",Some(owner));e.bindings.push(binding.clone());
                e.t("stat",stat);e.t("duration",duration);e.n("amount",f32::from(amount));
                if let Some(who)=until {e.n("until_me",u8::from(who==viewer));}out.push(e);
            };
            for (name,n) in [("strength",p.str_mod),("willpower",p.wp_mod),("lore",p.lore_mod),
                ("challenger",p.challenger_turn),("resist",p.resist_turn),("singer",p.singer_turn),("singing_bonus",p.sing_bonus_turn)] {
                add_mod(name,n,"this_turn",None);
            }
            for who in 0..2 {for (name,n) in [("strength",p.str_long[who]),("willpower",p.wp_long[who]),("lore",p.lore_long[who]),
                ("challenger",p.challenger_long[who]),("resist",p.resist_long[who])] {add_mod(name,n,"until_start",Some(who as u8));}}
            add_mod("challenger",p.challenger_next,"during_next_turn",Some(owner));
            for (bits,duration,until) in [(p.grant_turn,"this_turn",None),(p.grant_next,"during_next_turn",Some(owner)),
                (p.grant_long[0],"until_start",Some(0)),(p.grant_long[1],"until_start",Some(1))] {
                if bits==0 {continue;}
                let mut e=CardnetPublicEffect::new("keyword",Some(owner));e.bindings.push(binding.clone());keywords(&mut e,bits);
                e.t("duration",duration);if let Some(who)=until {e.n("until_me",u8::from(who==viewer));}out.push(e);
            }
            for (classes,duration,until) in [(p.class_turn,"this_turn",None),(p.class_long[0],"until_start",Some(0)),(p.class_long[1],"until_start",Some(1))] {
                for class in classes {if class==0 {continue;}
                    let mut e=CardnetPublicEffect::new("classification",Some(owner));e.bindings.push(binding.clone());
                    e.t("classification",self.db.classes.lookup(class));e.t("duration",duration);
                    if let Some(who)=until {e.n("until_me",u8::from(who==viewer));}out.push(e);
                }
            }
            for (key,n) in [("cant_quest",p.cant_quest),("cant_quest_next",p.cant_quest_next),("cant_ready",p.cant_ready),
                ("cant_challenge",p.cant_challenge),("challenge_ready",p.may_challenge_ready),("temporary_shift",p.temp_shift),
                ("played_this_turn",p.played_this_turn),("played_with_drop",p.played_drop),("activation_uses",self.activations[slot])] {
                if n==0 {continue;}
                let mut e=CardnetPublicEffect::new("native_state",Some(owner));e.bindings.push(binding.clone());e.n(key,n);out.push(e);
            }
            if p.prevent!=0 {let mut e=CardnetPublicEffect::new("barrier",Some(owner));e.bindings.push(binding.clone());
                e.n("end_offset",f32::from(p.prevent)-f32::from(self.clock));e.n("copies",1u8);out.push(e);}
            if p.ref_lock!=0 {let mut e=CardnetPublicEffect::new("restriction",Some(owner));e.bindings.push(binding.clone());restrictions(&mut e,p.ref_lock);out.push(e);}
            if p.end_banish!=0 {let mut e=CardnetPublicEffect::new("delayed_banish",Some(owner));e.bindings.push(binding.clone());
                e.definition("definition",&self.db.lab.effect_defs[(p.end_banish-1) as usize]);out.push(e);}
            for i in 0..p.under_len as usize {if p.temp_under & (1u64<<i)!=0 {
                let mut e=CardnetPublicEffect::new("temporary_under",Some(owner));e.bindings.push(binding.clone());
                // A temporary card under a stack was played faceup. Unknown facedown cards never enter this path.
                if p.under_down & (1u64<<i)==0 {e.bindings.push(CardnetEffectBinding{role:"origin",card:Some(p.under[i]),slot:None});}
                e.n("depth",i as f32);e.t("duration","temporary_return");out.push(e);
            }}
            let lab=self.db.lab.cards.get(self.db.cards[p.card as usize].lab_ix as usize);
            for i in 0..8 {if p.once_used & (1u8<<i)!=0 {
                let mut e=CardnetPublicEffect::new("ability_use",Some(owner));e.bindings.push(binding.clone());e.n("uses",1u8);
                e.definition("native",&native_definition(&self.db,p.card,i as u8));out.push(e);
            }}
            for (i,&n) in p.pay_used.iter().enumerate() {if n!=0 {
                let mut e=CardnetPublicEffect::new("payment_use",Some(owner));e.bindings.push(binding.clone());e.n("uses",n);
                if let Some(lab)=lab.filter(|lab|i<lab.n_statics as usize) {e.definition("static",&self.db.lab.static_defs[lab.statics as usize+i]);}out.push(e);
            }}
        }
        for r in &self.trail.lims[..self.trail.lim_n as usize] {
            let Some((slot,depth))=self.lim_where(r.card) else {continue;};
            let mut e=CardnetPublicEffect::new("limited_use",None);e.bindings.push(self.effect_binding("target",slot,None));
            e.n("depth",depth);e.n("uses",r.uses);
            if r.effect & 0x8000!=0 {e.definition("static",&self.db.lab.static_defs[(r.effect & 0x7fff) as usize]);}
            else {e.definition("definition",&self.db.lab.effect_defs[r.effect as usize]);}out.push(e);
        }
        for i in 0..self.once_n as usize {
            let slot=self.once_slot[i];let fx=self.once_fx[i];
            let mut e=CardnetPublicEffect::new("once_use",None);e.bindings.push(self.effect_binding("target",slot,None));e.n("uses",1u8);
            e.definition("definition",&self.db.lab.effect_defs[fx as usize]);out.push(e);
        }
        self.cardnet_bag(|p| {
            let mut e=self.public_pending_effect("bag",&p);
            // Event amounts and exact public event location are part of the waiting effect.
            let i=out.iter().filter(|e|e.family=="bag").count();
            let b=&self.bag[i];
            if b.ability<181 {if let Some(card)=p.card {e.definition("native",&native_definition(&self.db,card,b.ability));}}
            e.n("event_amount",b.amount);e.n("event_under",b.ev_under);e.n("location_lore",f32::from(b.ev.loc_lore));
            if b.ev_player!=EMPTY {e.n("event_mine",u8::from(b.ev_player & 1==viewer));}
            e.bindings.push(self.effect_binding("location",b.ev.loc,Some(b.ev.loc_seq)));
            self.effect_lki(&mut e,"source",b.slot,b.src_seq);
            self.effect_lki(&mut e,"location",b.ev.loc,b.ev.loc_seq);
            self.effect_lki(&mut e,"subject",b.ctx_player,b.ev.subj_seq);
            out.push(e);
        });
        if let Some(p)=self.cardnet_resolving() {
            let mut e=self.public_pending_effect("resolving",&p);let fr=&self.frame;
            if !fr.lab {if let Some(card)=p.card {
                if let Some((i,_))=self.db.cards[card as usize].abilities[..self.db.cards[card as usize].ability_len as usize]
                    .iter().enumerate().find(|(_,ab)|fr.ip>=ab.ip && fr.ip<=ab.ip+ab.len) {
                    e.definition("native",&native_definition(&self.db,card,i as u8));
                }
            }}
            let root=p.effect.map(|i|self.db.lab.effects[i as usize].ops).unwrap_or(0);
            e.n("program_step",f32::from(fr.ip)-f32::from(root));e.n("program_end",f32::from(fr.end)-f32::from(root));
            for i in 0..fr.sp as usize {e.n(&format!("stack[{i}].resume"),f32::from(fr.stack[i].0)-f32::from(root));
                e.n(&format!("stack[{i}].end"),f32::from(fr.stack[i].1)-f32::from(root));}
            self.effect_lki(&mut e,"source",fr.source,fr.src_seq);
            self.effect_lki(&mut e,"location",fr.ev.loc,fr.ev.loc_seq);
            self.effect_lki(&mut e,"subject",fr.subject,fr.ev.subj_seq);
            for (key,n) in [("picks_left",fr.picks_left),("multi",fr.multi),("success",fr.success),("group_index",fr.group_i),
                ("removed",fr.removed),("look_stage",fr.lk_stage),("look_count",fr.lk_count),("look_take",fr.lk_take),
                ("look_offset",fr.lk_offset),("look_quota_me",fr.lk_quota[viewer as usize]),("look_quota_opp",fr.lk_quota[1-viewer as usize]),
                ("lost",fr.lost),("discarded_actions",fr.disc_actions),("milled_items",fr.milled_items),("event_amount",fr.ev_amount),("event_under",fr.ev_under)] {e.n(key,n);}
            for (role,slot,seq) in [("location",fr.moved_loc,Some(fr.moved_loc_seq)),
                ("location",fr.ev.loc,Some(fr.ev.loc_seq))] {e.bindings.push(self.effect_binding(role,slot,seq));}
            if let Some((card,slot))=self.cardnet_effect_last_target() {e.bindings.push(CardnetEffectBinding{role:"target",card:Some(card),slot});}
            if fr.revealed_name!=0 {e.t("name",self.db.names.lookup(fr.revealed_name));}
            if fr.cost_card!=u16::MAX {e.bindings.push(CardnetEffectBinding{role:"cost",card:Some(fr.cost_card),slot:None});}
            // Current selected public cards are viewer-filtered by the existing perfect-memory accessor.
            self.cardnet_picked(viewer,|p|e.bindings.push(CardnetEffectBinding{role:"selected",card:Some(p.card),slot:p.slot}));
            out.push(e);
        }
        out
    }
    fn public_pending_effect(&self,family:&'static str,p:&CardnetPending)->CardnetPublicEffect {
        let mut e=CardnetPublicEffect::new(family,Some(p.controller));
        if let Some(effect)=p.effect {e.definition("definition",&self.db.lab.effect_defs[effect as usize]);}
        else if let Some(keyword)=p.keyword {e.t("keyword",keyword);}
        e.bindings.push(CardnetEffectBinding{role:"source",card:p.card,slot:p.source});
        e.bindings.push(CardnetEffectBinding{role:"subject",card:p.subject,slot:p.subject_slot});e
    }
    fn effect_lki(&self,e:&mut CardnetPublicEffect,role:&str,slot:u8,seq:u16) {
        if slot==EMPTY || slot as usize>=MAX_SLOTS || seq==u16::MAX {return;}
        if self.occupied[slot as usize] && self.slots[slot as usize].seq==seq {return;}
        if let Some((_,snap))=self.departed_of(slot,seq) {
            for (key,n) in [("strength",f32::from(snap.strength)),("willpower",f32::from(snap.willpower)),
                ("lore",f32::from(snap.lore)),("damage",f32::from(snap.damage)),("under",f32::from(snap.under))] {
                e.n(&format!("{role}_lki_{key}"),n);
            }
            for (key,bit) in [("exerted",SNAP_EXERTED),("at_location",SNAP_AT),("played_drop",SNAP_DROP),("shifted",SNAP_SHIFTED),("exerted_here",SNAP_EXERTED_HERE)] {
                e.n(&format!("{role}_lki_{key}"),u8::from(snap.flags&bit!=0));
            }
        }
    }
    fn effect_binding(&self, role: &'static str, slot: u8, seq: Option<u16>) -> CardnetEffectBinding {
        if slot == EMPTY || slot as usize >= MAX_SLOTS { return CardnetEffectBinding {role,card:None,slot:None}; }
        let i=slot as usize;
        if self.occupied[i] && seq.map_or(true,|q|q==u16::MAX || self.slots[i].seq==q) {
            CardnetEffectBinding{role,card:Some(self.slots[i].card),slot:Some(slot)}
        } else {
            let card=seq.and_then(|q|self.departed_of(slot,q).map(|(c,_)|c));
            CardnetEffectBinding{role,card,slot:None}
        }
    }
}

const EFFECT_FAMILIES: &[&str]=&["floating","granted","timed","reduction","referee","play_permission","forbidden","next_entry",
    "ready_cap","ink_allowance","quoted_payment","modifier","keyword","classification","native_state","barrier","restriction",
    "delayed_banish","temporary_under","ability_use","payment_use","limited_use","once_use","bag","resolving"];
const NUMERIC_FIELDS: &[&str]=&["once","this_turn","copies","amount","keyword_amount","until_phase","until_me","start_offset","end_offset","active",
    "shift_only","strength","willpower","lore","challenger","resist","singer","singing_bonus","challenge_ready","zone","forced","name_lock",
    "exerted","duration_code","hand_index","cant_quest","cant_quest_next","cant_ready","cant_challenge","temporary_shift","played_this_turn",
    "played_with_drop","activation_uses","depth","uses","native_ability_index","event_amount","event_under","location_lore","event_mine",
    "program_step","program_end","picks_left","multi","success","group_index","removed","look_stage","look_count","look_take","look_offset",
    "look_quota_me","look_quota_opp","lost","discarded_actions","milled_items"];
const KEYWORD_BITS: &[(u16,&str)]=&[(KW_BODYGUARD,"Bodyguard"),(KW_EVASIVE,"Evasive"),(KW_RECKLESS,"Reckless"),(KW_RUSH,"Rush"),
    (KW_WARD,"Ward"),(KW_SUPPORT,"Support"),(KW_VANISH,"Vanish"),(KW_ALERT,"Alert"),(KW_ADVENTUROUS,"Adventurous"),
    (KW_VOICELESS,"Voiceless"),(1<<10,"Challenger"),(1<<11,"Resist"),(KW_SINGER_BIT,"Singer")];
const RESTRICT_BITS: &[(u8,&str)]=&[(RESTRICT_QUEST,"quest"),(RESTRICT_CHALLENGE,"challenge"),
    (RESTRICT_BE_CHALLENGED,"be_challenged"),(RESTRICT_READY,"ready"),(RESTRICT_MOVE,"move"),(RESTRICT_SING,"sing"),
    (RESTRICT_CHALLENGE_DAMAGE,"challenge_damage"),(RESTRICT_DAMAGE_CHALLENGING,"damage_challenging")];
fn keywords(e:&mut CardnetPublicEffect,bits:u16) {for &(bit,name) in KEYWORD_BITS {if bits&bit!=0 {e.t("keyword",name);}}}
fn restrictions(e:&mut CardnetPublicEffect,bits:u8) {for &(bit,name) in RESTRICT_BITS {if bits&bit!=0 {e.t("restriction",name);}}}
fn stat_name(stat:u8)->&'static str {match stat {1=>"strength",2=>"willpower",3=>"lore",_=>panic!("unknown public effect stat {stat}")}}

fn duration_name(dur:u8)->&'static str {match dur {0=>"this_turn",1=>"until_start",2=>"during_next_turn",3=>"target_next_ready",4=>"this_challenge",_=>panic!("unknown effect duration {dur}")}}

/// Legacy/native instructions use the same structured semantic path, with references expanded.
/// These are catalog facts, not the secret state of a live game.
fn native_definition(db:&CardDb, card:u16, index:u8)->Value {
    let c=&db.cards[card as usize];
    let Some(a)=c.abilities.get(index as usize).filter(|_|index<c.ability_len) else {panic!("invalid native ability {card}/{index}")};
    let mut ops=serde_json::to_value(&db.program[a.ip as usize..(a.ip+a.len) as usize]).expect("native program serializes");
    fn expand(v:&mut Value,db:&CardDb,start:u16) {
        match v {
            Value::Object(m)=>{
                if let Some(id)=m.get("class_id").and_then(|n|n.as_u64()) {m.insert("classification".into(),Value::String(db.classes.lookup(id as u16).into()));m.remove("class_id");}
                if let Some(bits)=m.get("types").and_then(|n|n.as_u64()) {
                    m.insert("types".into(),serde_json::json!([ (TYPE_CHAR,"Character"),(TYPE_ITEM,"Item"),(TYPE_LOC,"Location") ].iter()
                        .filter(|(bit,_)|bits & u64::from(*bit)!=0).map(|(_,n)|*n).collect::<Vec<_>>()));
                }
                if let Some(bits)=m.get("flags").and_then(|n|n.as_u64()) {
                    m.insert("flags".into(),serde_json::json!([(F_DAMAGED,"damaged"),(F_OTHER,"other"),(F_EXERTED,"exerted"),
                        (F_READY,"ready"),(F_SELF,"self"),(F_REQUIRED,"chosen_required")].iter()
                        .filter(|(bit,_)|bits & u64::from(*bit)!=0).map(|(_,n)|*n).collect::<Vec<_>>()));
                }
                if let Some(side)=m.get("side").and_then(|n|n.as_u64()) {m.insert("side".into(),Value::String(match side {0=>"any",1=>"your",2=>"opposing",_=>panic!("native side {side}")}.into()));}
                for key in ["else_ip","Goto"] {if let Some(ip)=m.get(key).and_then(|n|n.as_u64()) {m.insert(key.into(),serde_json::json!(ip as i32-i32::from(start)));}}
                if let Some(id)=m.get("NamedCharInPlay").and_then(|n|n.as_u64()) {m.insert("NamedCharInPlay".into(),Value::String(db.names.lookup(id as u16).into()));}
                for x in m.values_mut() {expand(x,db,start);}
            },Value::Array(a)=>for x in a {expand(x,db,start);},_=>{}
        }
    }
    expand(&mut ops,db,a.ip);
    serde_json::json!({"trigger":a.trigger,"cost":a.cost,"once":a.once,"operations":ops})
}

#[cfg(test)]
mod tests {
    use super::*;
    fn setup()->(Game,u8,u8) {
        let db=crate::db();
        let card=db.cards.iter().position(|c|c.full_name=="Sergeant Tibbs - Courageous Cat").expect("Core vanilla character") as u16;
        let deck=[card;8];let mut g=Game::from_setup(db,[&deck,&deck],[&[],&[]],0);g.test_main(0);
        let a=g.test_spawn(0,card,false,false).unwrap();let b=g.test_spawn(0,card,false,false).unwrap();(g,a,b)
    }
    fn floating(g:&Game,source:u8,target:u8)->Float {
        Float{effect:0,owner:0,source,source_seq:g.slots[source as usize].seq,bound:target,
            bound_seq:if target==EMPTY {u16::MAX}else{g.slots[target as usize].seq},once:1,this_turn:1}
    }
    fn vocabulary_covers(g:&Game) {
        let vocab: BTreeSet<_>=cardnet_effect_vocabulary(&g.db).into_iter().collect();
        for v in 0..2 {for e in g.cardnet_public_effects(v) {
            for t in e.tokens {assert!(vocab.contains(&t),"missing token {t}");}
            for (k,n) in e.values {assert!(n.is_finite());assert!(vocab.contains(&format!("numeric:{k}")),"missing numeric {k}");}
            for b in e.bindings {if let Some(slot)=b.slot {assert!(g.occupied[slot as usize]);assert_eq!(b.card,Some(g.slots[slot as usize].card));}}
        }}
    }
    #[test]
    fn public_effect_catalog_alignment_and_vocabulary() {
        let (mut g,a,b)=setup();let lab=&g.db.lab;
        assert_eq!(lab.effect_defs.len(),lab.effects.len());assert_eq!(lab.static_defs.len(),lab.statics.len());
        assert_eq!(lab.filter_defs.len(),lab.filts.len());assert_eq!(lab.match_defs.len(),lab.cmatch.len());
        assert!(lab.effect_defs.len()>1000);
        assert!(lab.filter_defs.iter().skip(1).all(|v|!v.is_null()));
        g.trail.floats.push(floating(&g,a,b));
        g.trail.grants[0]=Grant{copies:3,slot:b,seq:g.slots[b as usize].seq,eff:0,n:1};
        g.trail.timed.push(Aura{slot:b,stat:1,amt:2,kw:KW_RUSH,kw_n:0,phase:3,who:1,start:g.clock+1});
        g.reductions.put(0,Reduction{player:0,amt:2,kind:Kind::Character,filt:1,shift_only:true,name:0});g.red_len=1;
        g.add_referee_row(RefereeEffect{slot:Some(b),restrict:RESTRICT_READY,keywords:KW_WARD,active:false,
            from_turn:g.clock+1,until_turn:g.clock+2,until_phase:UNTIL_END,while_slot:Some(a),..RefereeEffect::default()});
        g.play_perms.push(PlayPerm{owner:0,zone:2,source:a,source_card:g.slots[a as usize].card,source_seq:g.slots[a as usize].seq,
            filter:0,forced:false,name_lock:false,used:Vec::new()});
        g.trail.forbid.push(Forbid{owner:0,cm:0,until:g.clock+2});
        g.trail.entry.push(EntryMod{on:1,owner:0,filt:1,exerted:1,kw:KW_RUSH,kw_n:0,dur:0,turn:g.clock});
        g.trail.ready_cap[0]=2;g.trail.ready_cap_at[0]=g.clock+2;g.trail.ink_extra[0]=1;
        g.slots[a as usize].str_mod=3;g.slots[a as usize].str_long[1]=2;g.slots[a as usize].grant_next=KW_WARD;
        g.slots[a as usize].ref_lock=RESTRICT_QUEST;g.slots[a as usize].prevent=g.clock+2;
        g.slots[a as usize].end_banish=1;g.slots[a as usize].cant_quest_next=1;
        let fp=g.fingerprint();let hidden=g.test_hidden_key();let legal=g.legal().as_slice().to_vec();
        vocabulary_covers(&g);
        assert_eq!(fp,g.fingerprint());assert_eq!(hidden,g.test_hidden_key());assert_eq!(legal,g.legal().as_slice());
        let families:BTreeSet<_>=g.cardnet_public_effects(0).into_iter().map(|e|e.family).collect();
        for f in ["floating","granted","timed","reduction","referee","play_permission","forbidden","next_entry",
            "ready_cap","ink_allowance","modifier","keyword","restriction","barrier","delayed_banish","native_state"] {
            assert!(families.contains(f),"missing family {f}");
        }
    }
    #[test]
    fn public_effect_bindings_preserve_duplicates_and_no_limit_truncation() {
        let (mut g,a,b)=setup();let f=floating(&g,a,a);
        for _ in 0..35 {g.trail.floats.push(f);}
        let x=g.cardnet_public_effects(0);assert_eq!(x.iter().filter(|e|e.family=="floating").count(),35);
        g.trail.floats[34].bound=b;g.trail.floats[34].bound_seq=g.slots[b as usize].seq;
        let y=g.cardnet_public_effects(0);assert_ne!(x,y);
        assert_eq!(y.iter().filter(|e|e.family=="floating").last().unwrap().bindings.iter().find(|b|b.role=="target").unwrap().slot,Some(b));
        vocabulary_covers(&g);
    }
    #[test]
    fn public_effect_old_source_never_links_replacement_and_still_has_lki() {
        let (mut g,a,_)=setup();let card=g.slots[a as usize].card;
        g.trail.floats.push(floating(&g,a,EMPTY));
        g.test_banish(a);let replacement=g.test_spawn(0,card,false,false).unwrap();assert_eq!(a,replacement);
        let rows=g.cardnet_public_effects(0);let f=rows.iter().find(|e|e.family=="floating").unwrap();
        let source=f.bindings.iter().find(|b|b.role=="source").unwrap();assert_eq!(source.slot,None);assert_eq!(source.card,Some(card));
        assert!(f.values.iter().any(|(k,_)|k=="source_lki_strength"));vocabulary_covers(&g);
    }
    #[test]
    fn public_effect_hidden_quoted_payments_are_owner_only_and_no_raw_hand_position() {
        let (mut g,a,_)=setup();let card=g.slots[a as usize].card;
        g.pays.put(0,PayFix{on:1,player:1,hand:3,card,shift:0,cost:2});g.pay_n=1;
        let before=g.cardnet_public_effects(0);
        assert!(!before.iter().any(|e|e.family=="quoted_payment"));
        let own=g.cardnet_public_effects(1);let quote=own.iter().find(|e|e.family=="quoted_payment").unwrap();
        assert!(quote.bindings.iter().any(|b|b.card==Some(card)));
        assert!(!quote.values.iter().any(|(k,_)|k=="hand_index"));
        g.pays[0].card=card.wrapping_add(1);g.pays[0].hand=7;assert_eq!(before,g.cardnet_public_effects(0));
    }
    #[test]
    fn public_effects_expire_with_existing_rules_state() {
        let (mut g,a,b)=setup();g.trail.floats.push(floating(&g,a,b));g.slots[a as usize].str_mod=2;
        g.trail.grants[0]=Grant{copies:2,slot:b,seq:g.slots[b as usize].seq,eff:0,n:1};
        assert!(g.cardnet_public_effects(0).iter().any(|e|e.family=="floating"));g.clear_this_turn();
        let out=g.cardnet_public_effects(0);assert!(!out.iter().any(|e|matches!(e.family,"floating"|"granted"|"modifier")));
    }
    #[test]
    fn public_effect_json_preserves_sequence_branch_and_numeric_binding() {
        let a=serde_json::json!({"operations":[{"op":"draw","amount":1},{"op":"discard","amount":2}]});
        let b=serde_json::json!({"operations":[{"op":"draw","amount":2},{"op":"discard","amount":1}]});
        let mut x=CardnetPublicEffect::new("floating",None);let mut y=x.clone();x.definition("definition",&a);y.definition("definition",&b);
        assert_ne!(x,y);assert!(x.values.contains(&("definition.operations[0].amount".to_string(),1.0)));
        assert!(x.tokens.contains(&"definition.operations[1].op=discard".to_string()));
    }
}
