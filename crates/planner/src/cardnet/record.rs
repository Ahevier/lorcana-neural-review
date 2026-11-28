//! CardNet training records (docs/CARDNET.md 4): one record per searched decision of a finished game, the
//! observation and moves exactly as the network reads them, with the search's visit counts and the game's result.
//!
//! A file is a sequence of records, each `u32` payload length then the payload, little-endian:
//! ```text
//! u64 game | u32 ply | u8 mover | u16 legal | f32 root_value | f32 z | u16 played | u8 origin
//! scalars: u16 n, sparse (below)
//! entities: u16 n, then per entity: u16 card, u8 mine, u16 at, u16 n_under, n_under x u16 card, sparse dyn
//! zones: for each of N_ZONES: u16 distinct, then (u16 card, u8 copies) per distinct card, cards ascending
//! known: u16 n, then per card: u16 card, u8 mine, u8 zones, u8 position, u16 entity
//! pending: u16 n, then per ability: pending (below); resolving: u8 present, then a pending if 1
//! picked: u16 n, then per pick: u8 order, u8 role, u16 card, u16 entity
//! moves: u16 n, then per move: u8 kind, MOVE_CARDS x u16 card, u16 actor, u16 target, u16 visits, u16 n_nums,
//!        sparse nums
//! pending: u16 card, u8 ability, u8 keyword, u8 mine, u16 source, u16 subject, u16 subject_entity
//! sparse: u16 nonzeros, then (u16 index, u16 f16 bits) per nonzero, indexes ascending
//! ```
//! Numbers are stored as half floats (the inputs are scaled into a few units, as the champion's records store
//! them); `read` gives back exactly the half-float values. About 2 KB a decision, like the champion's records.
//! Format 4 (contract v3) added a known card's entity (the permanent a known facedown card is under), a pending
//! ability's keyword, and each pick's order and role.
//!
//! Format 5 (Nov 24, 2026; docs/CARDNET.md 9.7, interface 6) reads the byte after `played`, format 4's `assisted`
//! (0 or 1), as the record's `origin` (`Origin`): 0 self-play, 1 assisted (forced practice chose the move played), 2
//! practice (a teacher-labelled position, crate::teacher: the policy target is the teacher's visits with its forced
//! visits removed, `z` and `root_value` the teacher's value), 3 practice value-only (the teacher was unsure: the trainer
//! uses its value alone). Nothing else changed, so every format 4 file reads as format 5 with origins 0 and 1; a byte
//! above 3 is an error.
//! Format 6 adds a PFX1 trailer: u32 JSON byte length followed by the exact typed public
//! effects snapshot. Its numeric values stay f32 (not f16), every binding is retained,
//! and no trailer explicitly reads as `effects: None`, never as a known empty list.
//! New live producers require Some; effects-enabled training refuses None and requires
//! replay reconstruction of older records.
use std::io::{self, Read, Write};

use super::{CardIx, Entity, KnownCard, MoveObs, Obs, Pending, Pick, ENTITY_DYN, MOVE_CARDS, N_ZONES};
use crate::az::f16_bits;
use crate::pycompat::f16_to_f32;

pub const FORMAT: &str = "lorcana-cardnet-records/6";
pub const LEGACY_FORMAT: &str = "lorcana-cardnet-records/5";
/// V6 uses this unchanged sparse wire format with an explicit exact move width.
/// Tail participant masks are integral <=255 and survive f16 exactly. Model/run
/// metadata stamps `cardnet::MOVE_CONTRACT_V6`; old-width records cannot train V6.
pub const MOVE_CONTRACT_V6: &str = super::MOVE_CONTRACT_V6;

/// Where a record came from (format 5's origin byte; format 4's `assisted` byte gives 0 or 1).
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash, PartialOrd, Ord)]
#[repr(u8)]
pub enum Origin {
    /// A searched decision of a self-play game.
    #[default]
    SelfPlay = 0,
    /// A searched decision of a self-play game whose move played forced practice chose (docs/CARDNET.md 8): the policy
    /// target is still the search's visits and the value target the game's result; this only records how the move was
    /// chosen.
    Assisted = 1,
    /// A practice position the teacher labelled reliably (crate::teacher): a policy and a value example.
    Practice = 2,
    /// A practice position the teacher was unsure of: a value example only.
    PracticeValueOnly = 3,
}

impl Origin {
    pub const ALL: [Origin; 4] = [Origin::SelfPlay, Origin::Assisted, Origin::Practice, Origin::PracticeValueOnly];

    /// The origin byte `b` (None above 3).
    pub fn from_byte(b: u8) -> Option<Origin> {
        Origin::ALL.get(usize::from(b)).copied()
    }

    /// A self-play decision's origin: `Assisted` when forced practice chose its move.
    pub fn of_selfplay(assisted: bool) -> Origin {
        if assisted {
            Origin::Assisted
        } else {
            Origin::SelfPlay
        }
    }

    /// A practice position (origin 2 or 3).
    pub fn is_practice(self) -> bool {
        matches!(self, Origin::Practice | Origin::PracticeValueOnly)
    }

    pub fn name(self) -> &'static str {
        match self {
            Origin::SelfPlay => "selfplay",
            Origin::Assisted => "assisted",
            Origin::Practice => "practice",
            Origin::PracticeValueOnly => "practice_value_only",
        }
    }
}

/// `ObsRecord::played` when the move played is not among the recorded moves.
pub const NO_MOVE: u16 = u16::MAX;

/// One searched decision.
#[derive(Clone, Debug, PartialEq)]
pub struct ObsRecord {
    pub game: u64,
    /// Moves played in the game before this decision.
    pub ply: u32,
    pub mover: u8,
    /// Legal moves at the decision (the record keeps at most `az::MAX_RECORDED_MOVES`, the most visited first).
    pub legal: u16,
    /// The search's value at the root, mover's side.
    pub root_value: f32,
    /// The game's result for the mover: 1 won, -1 lost, 0 otherwise.
    pub z: f32,
    /// The move actually played, as an index into `moves` (`NO_MOVE` if it is not among them; always for practice).
    pub played: u16,
    /// Where the record came from (`Origin`): self-play, assisted self-play, or practice (policy and value, or value
    /// only).
    pub origin: Origin,
    pub obs: Obs,
    pub moves: Vec<MoveObs>,
    /// Visits per recorded move, in `moves` order.
    pub visits: Vec<u16>,
}

impl ObsRecord {
    /// Forced practice chose the move played (`Origin::Assisted`).
    pub fn assisted(&self) -> bool {
        self.origin == Origin::Assisted
    }
}

/// `x` rounded to half precision, as a record stores it.
pub fn half(x: f32) -> f32 {
    f16_to_f32(f16_bits(x))
}

fn put_u16(b: &mut Vec<u8>, v: u16) {
    b.extend_from_slice(&v.to_le_bytes());
}

fn put_sparse(b: &mut Vec<u8>, xs: &[f32]) {
    let nz: Vec<(usize, u16)> =
        xs.iter().enumerate().map(|(i, &x)| (i, f16_bits(x))).filter(|&(_, h)| h != 0 && h != 0x8000).collect();
    put_u16(b, nz.len() as u16);
    for (i, h) in nz {
        put_u16(b, i as u16);
        put_u16(b, h);
    }
}

fn put_pending(b: &mut Vec<u8>, x: &Pending) {
    put_u16(b, x.card);
    b.push(x.ability);
    b.push(x.keyword);
    b.push(u8::from(x.mine));
    put_u16(b, x.source);
    put_u16(b, x.subject);
    put_u16(b, x.subject_entity);
}

/// The payload of `r` (without the length prefix).
pub fn encode(r: &ObsRecord) -> Vec<u8> {
    assert_eq!(r.moves.len(), r.visits.len(), "one visit count per recorded move");
    let mut b = Vec::with_capacity(2048);
    b.extend_from_slice(&r.game.to_le_bytes());
    b.extend_from_slice(&r.ply.to_le_bytes());
    b.push(r.mover);
    put_u16(&mut b, r.legal);
    b.extend_from_slice(&r.root_value.to_le_bytes());
    b.extend_from_slice(&r.z.to_le_bytes());
    put_u16(&mut b, r.played);
    b.push(r.origin as u8);
    put_u16(&mut b, r.obs.scalars.len() as u16);
    put_sparse(&mut b, &r.obs.scalars);
    put_u16(&mut b, r.obs.entities.len() as u16);
    for e in &r.obs.entities {
        put_u16(&mut b, e.card);
        b.push(u8::from(e.mine));
        put_u16(&mut b, e.at);
        put_u16(&mut b, e.under.len() as u16);
        for &c in &e.under {
            put_u16(&mut b, c);
        }
        put_sparse(&mut b, &e.dyn_);
    }
    for z in &r.obs.zones {
        let mut runs: Vec<(CardIx, u8)> = Vec::new();
        let mut sorted = z.clone();
        sorted.sort_unstable();
        for c in sorted {
            match runs.last_mut() {
                Some((last, n)) if *last == c && *n < u8::MAX => *n += 1,
                _ => runs.push((c, 1)),
            }
        }
        put_u16(&mut b, runs.len() as u16);
        for (c, n) in runs {
            put_u16(&mut b, c);
            b.push(n);
        }
    }
    put_u16(&mut b, r.obs.known.len() as u16);
    for k in &r.obs.known {
        put_u16(&mut b, k.card);
        b.push(u8::from(k.mine));
        b.push(k.zones);
        b.push(k.position);
        put_u16(&mut b, k.entity);
    }
    put_u16(&mut b, r.obs.pending.len() as u16);
    for x in &r.obs.pending {
        put_pending(&mut b, x);
    }
    match &r.obs.resolving {
        Some(x) => {
            b.push(1);
            put_pending(&mut b, x);
        }
        None => b.push(0),
    }
    put_u16(&mut b, r.obs.picked.len() as u16);
    for p in &r.obs.picked {
        b.push(p.order);
        b.push(p.role);
        put_u16(&mut b, p.card);
        put_u16(&mut b, p.entity);
    }
    put_u16(&mut b, r.moves.len() as u16);
    for (m, &v) in r.moves.iter().zip(&r.visits) {
        b.push(m.kind);
        for &c in &m.cards {
            put_u16(&mut b, c);
        }
        put_u16(&mut b, m.actor);
        put_u16(&mut b, m.target);
        put_u16(&mut b, v);
        put_u16(&mut b, m.nums.len() as u16);
        put_sparse(&mut b, &m.nums);
    }
    if let Some(effects) = &r.obs.effects {
        let payload=serde_json::to_vec(effects).expect("serialize public effects");
        let n=u32::try_from(payload.len()).expect("public effects record exceeds u32");
        b.extend_from_slice(b"PFX1"); b.extend_from_slice(&n.to_le_bytes()); b.extend_from_slice(&payload);
    }
    b
}

/// Writes `r` with its length prefix.
pub fn write(w: &mut impl Write, r: &ObsRecord) -> io::Result<()> {
    let p = encode(r);
    w.write_all(&(p.len() as u32).to_le_bytes())?;
    w.write_all(&p)
}

struct Cur<'a> {
    b: &'a [u8],
    i: usize,
}

impl Cur<'_> {
    fn take(&mut self, n: usize) -> io::Result<&[u8]> {
        if self.i + n > self.b.len() {
            return Err(io::Error::new(io::ErrorKind::InvalidData, "cardnet record: truncated"));
        }
        let s = &self.b[self.i..self.i + n];
        self.i += n;
        Ok(s)
    }
    fn u8(&mut self) -> io::Result<u8> {
        Ok(self.take(1)?[0])
    }
    fn u16(&mut self) -> io::Result<u16> {
        Ok(u16::from_le_bytes(self.take(2)?.try_into().unwrap()))
    }
    fn u32(&mut self) -> io::Result<u32> {
        Ok(u32::from_le_bytes(self.take(4)?.try_into().unwrap()))
    }
    fn u64(&mut self) -> io::Result<u64> {
        Ok(u64::from_le_bytes(self.take(8)?.try_into().unwrap()))
    }
    fn f32(&mut self) -> io::Result<f32> {
        Ok(f32::from_le_bytes(self.take(4)?.try_into().unwrap()))
    }
    fn pending(&mut self) -> io::Result<Pending> {
        Ok(Pending {
            card: self.u16()?,
            ability: self.u8()?,
            keyword: self.u8()?,
            mine: self.u8()? != 0,
            source: self.u16()?,
            subject: self.u16()?,
            subject_entity: self.u16()?,
        })
    }
    fn sparse_into(&mut self, out: &mut [f32]) -> io::Result<()> {
        out.fill(0.0);
        let n = self.u16()? as usize;
        let mut last = None;
        for _ in 0..n {
            let i = self.u16()? as usize;
            let h = self.u16()?;
            if i >= out.len() || last.is_some_and(|l| i <= l) {
                return Err(io::Error::new(io::ErrorKind::InvalidData, "cardnet record: bad sparse index"));
            }
            out[i] = f16_to_f32(h);
            last = Some(i);
        }
        Ok(())
    }
}

/// Reads one payload (without its length prefix).
pub fn decode(payload: &[u8]) -> io::Result<ObsRecord> {
    let mut c = Cur { b: payload, i: 0 };
    let game = c.u64()?;
    let ply = c.u32()?;
    let mover = c.u8()?;
    let legal = c.u16()?;
    let root_value = c.f32()?;
    let z = c.f32()?;
    let played = c.u16()?;
    let origin = c.u8()?;
    let origin = Origin::from_byte(origin)
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, format!("cardnet record: origin {origin} (0 to 3)")))?;
    let mut scalars = vec![0f32; c.u16()? as usize];
    c.sparse_into(&mut scalars)?;
    let n_ent = c.u16()? as usize;
    let mut entities = Vec::with_capacity(n_ent);
    for _ in 0..n_ent {
        let card = c.u16()?;
        let mine = c.u8()? != 0;
        let at = c.u16()?;
        let n_under = c.u16()? as usize;
        let under = (0..n_under).map(|_| c.u16()).collect::<io::Result<Vec<_>>>()?;
        let mut dyn_ = [0f32; ENTITY_DYN];
        c.sparse_into(&mut dyn_)?;
        entities.push(Entity { card, mine, at, under, dyn_ });
    }
    let mut zones: [Vec<CardIx>; N_ZONES] = Default::default();
    for z in zones.iter_mut() {
        let runs = c.u16()? as usize;
        for _ in 0..runs {
            let card = c.u16()?;
            let n = c.u8()?;
            z.extend(std::iter::repeat(card).take(n as usize));
        }
    }
    let n_known = c.u16()? as usize;
    let mut known = Vec::with_capacity(n_known);
    for _ in 0..n_known {
        let card = c.u16()?;
        let mine = c.u8()? != 0;
        let zones = c.u8()?;
        let position = c.u8()?;
        let entity = c.u16()?;
        known.push(KnownCard { card, mine, zones, position, entity });
    }
    let n_pending = c.u16()? as usize;
    let pending = (0..n_pending).map(|_| c.pending()).collect::<io::Result<Vec<_>>>()?;
    let resolving = if c.u8()? == 1 { Some(c.pending()?) } else { None };
    let n_picked = c.u16()? as usize;
    let mut picked = Vec::with_capacity(n_picked);
    for _ in 0..n_picked {
        let order = c.u8()?;
        let role = c.u8()?;
        let card = c.u16()?;
        let entity = c.u16()?;
        picked.push(Pick { order, role, card, entity });
    }
    let n_moves = c.u16()? as usize;
    let mut moves = Vec::with_capacity(n_moves);
    let mut visits = Vec::with_capacity(n_moves);
    for _ in 0..n_moves {
        let kind = c.u8()?;
        let mut cards = [0u16; MOVE_CARDS];
        for x in cards.iter_mut() {
            *x = c.u16()?;
        }
        let actor = c.u16()?;
        let target = c.u16()?;
        visits.push(c.u16()?);
        let mut nums = vec![0f32; c.u16()? as usize];
        c.sparse_into(&mut nums)?;
        moves.push(MoveObs { kind, cards, actor, target, nums });
    }
    let effects = if c.i==payload.len() { None } else {
        if payload.get(c.i..c.i+4)!=Some(&b"PFX1"[..]) { return Err(io::Error::new(io::ErrorKind::InvalidData,"unknown public effects record extension")); }
        c.i+=4;
        let len=c.u32()? as usize;
        let end=c.i.checked_add(len).filter(|&x|x==payload.len()).ok_or_else(||io::Error::new(io::ErrorKind::InvalidData,"invalid effects extension length"))?;
        let e:Vec<super::effects::Effect>=serde_json::from_slice(&payload[c.i..end]).map_err(|e|io::Error::new(io::ErrorKind::InvalidData,e))?;
        super::effects::validate(&e,&entities,usize::from(super::NO_CARD)).map_err(|e|io::Error::new(io::ErrorKind::InvalidData,e))?;
        c.i=end; Some(e)
    };
    Ok(ObsRecord { game, ply, mover, legal, root_value, z, played, origin, obs: Obs { scalars, entities, zones, known, pending, resolving, picked, effects }, moves, visits })
}

/// Reads the next record, `None` at the end of the stream.
pub fn read(r: &mut impl Read) -> io::Result<Option<ObsRecord>> {
    let mut len = [0u8; 4];
    match r.read_exact(&mut len) {
        Ok(()) => {}
        Err(e) if e.kind() == io::ErrorKind::UnexpectedEof => return Ok(None),
        Err(e) => return Err(e),
    }
    let mut p = vec![0u8; u32::from_le_bytes(len) as usize];
    r.read_exact(&mut p)?;
    decode(&p).map(Some)
}

/// Every record of a file.
pub fn read_file(path: impl AsRef<std::path::Path>) -> io::Result<Vec<ObsRecord>> {
    let mut f = io::BufReader::new(std::fs::File::open(path)?);
    let mut out = Vec::new();
    while let Some(r) = read(&mut f)? {
        out.push(r);
    }
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::cardnet::{KZ_DECK, KZ_HAND, KZ_UNDER, NO_ABILITY, NO_CARD, NO_ENTITY, NO_KEYWORD, NO_POSITION};

    fn sample(seed: u64) -> ObsRecord {
        let mut s = seed.wrapping_mul(0x9e37_79b9_7f4a_7c15) | 1;
        let mut next = move || {
            s ^= s << 13;
            s ^= s >> 7;
            s ^= s << 17;
            s
        };
        let mut f = |p: u64| if next() % 100 < p { (next() % 4000) as f32 / 1000.0 - 1.0 } else { 0.0 };
        let scalars: Vec<f32> = (0..140).map(|_| f(40)).collect();
        let entities = (0..7)
            .map(|k| {
                let mut dyn_ = [0f32; ENTITY_DYN];
                for x in dyn_.iter_mut() {
                    *x = f(30);
                }
                Entity { card: k as u16 * 13, mine: k % 2 == 0, at: if k == 3 { 5 } else { NO_ENTITY }, under: if k == 2 { vec![40, 41] } else { vec![] }, dyn_ }
            })
            .collect();
        let mut zones: [Vec<CardIx>; N_ZONES] = Default::default();
        zones[0] = vec![5, 5, 7, 1200];
        zones[3] = (0..45).map(|i| (i % 20) as u16).collect();
        zones[3].sort_unstable();
        let known = vec![KnownCard { card: 8, mine: true, zones: KZ_DECK, position: 0, entity: NO_ENTITY },
                         KnownCard { card: 9, mine: false, zones: KZ_DECK | KZ_HAND, position: NO_POSITION, entity: NO_ENTITY },
                         KnownCard { card: 11, mine: false, zones: KZ_UNDER, position: NO_POSITION, entity: 4 }];
        let pend = Pending { card: 77, ability: 1, keyword: NO_KEYWORD, mine: true, source: 2, subject: 13, subject_entity: 1 };
        let moves: Vec<MoveObs> = (0..9)
            .map(|k| MoveObs { kind: k as u8, cards: [k as u16, NO_CARD, 3, NO_CARD, NO_CARD], actor: if k == 2 { 3 } else { NO_ENTITY }, target: NO_ENTITY, nums: (0..110).map(|_| f(15)).collect() })
            .collect();
        ObsRecord {
            game: seed,
            ply: 17,
            mover: 1,
            legal: 31,
            root_value: 0.25,
            z: -1.0,
            played: 2,
            origin: Origin::Assisted,
            obs: Obs { scalars, entities, zones, known,
                       pending: vec![pend.clone(), Pending { ability: NO_ABILITY, keyword: 8, source: NO_ENTITY, ..pend.clone() }],
                       resolving: Some(pend),
                       picked: vec![Pick { order: 0, role: 10, card: 13, entity: 1 }, Pick { order: 1, role: 8, card: 500, entity: NO_ENTITY }] , effects: None },
            visits: (0..9).map(|k| 64 - k as u16).collect(),
            moves,
        }
    }

    fn halved(mut r: ObsRecord) -> ObsRecord {
        for x in r.obs.scalars.iter_mut() {
            *x = half(*x);
        }
        for e in r.obs.entities.iter_mut() {
            for x in e.dyn_.iter_mut() {
                *x = half(*x);
            }
        }
        for m in r.moves.iter_mut() {
            for x in m.nums.iter_mut() {
                *x = half(*x);
            }
        }
        r
    }

    #[test]
    fn round_trip_keeps_every_field_at_half_precision() {
        let mut buf = Vec::new();
        let rs: Vec<ObsRecord> = (1..5).map(sample).collect();
        for r in &rs {
            write(&mut buf, r).unwrap();
        }
        let mut cur = io::Cursor::new(buf);
        for r in &rs {
            let got = read(&mut cur).unwrap().unwrap();
            assert_eq!(got, halved(r.clone()));
        }
        assert!(read(&mut cur).unwrap().is_none());
    }

    #[test]
    fn size_is_about_two_kilobytes() {
        let n = encode(&sample(9)).len();
        assert!(n < 4000, "{n} bytes");
    }

    #[test]
    fn truncated_payload_is_an_error() {
        let p = encode(&sample(3));
        assert!(decode(&p[..p.len() - 1]).is_err());
    }

    /// The byte after `played`: format 4's `assisted`, format 5's `origin`.
    const ORIGIN_AT: usize = 8 + 4 + 1 + 2 + 4 + 4 + 2;

    #[test]
    fn format_5_round_trips_every_origin() {
        let mut buf = Vec::new();
        let rs: Vec<ObsRecord> = Origin::ALL.iter().enumerate().map(|(k, &o)| ObsRecord { origin: o, ..sample(20 + k as u64) }).collect();
        for r in &rs {
            assert_eq!(encode(r)[ORIGIN_AT], r.origin as u8, "the origin byte is where format 4 kept `assisted`");
            write(&mut buf, r).unwrap();
        }
        let mut cur = io::Cursor::new(buf);
        for r in &rs {
            let got = read(&mut cur).unwrap().unwrap();
            assert_eq!(got.origin, r.origin);
            assert_eq!(got, halved(r.clone()));
        }
        assert!(read(&mut cur).unwrap().is_none());
        assert!(Origin::Practice.is_practice() && Origin::PracticeValueOnly.is_practice());
        assert!(!Origin::SelfPlay.is_practice() && !Origin::Assisted.is_practice());
    }

    #[test]
    fn format_4_bytes_read_as_origins_0_and_1() {
        // Format 4 wrote `u8::from(assisted)` in this byte and nothing else differs: its records read with origin 0 (not
        // assisted) or 1 (assisted), every other field as before.
        let r = sample(31);
        let mut p = encode(&r);
        for (byte, want) in [(0u8, Origin::SelfPlay), (1, Origin::Assisted)] {
            p[ORIGIN_AT] = byte;
            let got = decode(&p).unwrap();
            assert_eq!(got.origin, want);
            assert_eq!(got.assisted(), byte == 1);
            assert_eq!(ObsRecord { origin: r.origin, ..got }, halved(r.clone()));
        }
        for byte in [4u8, 7, 255] {
            p[ORIGIN_AT] = byte;
            assert!(decode(&p).is_err(), "origin byte {byte} is refused");
        }
    }

    /// A real format 4 file (T36's generation 16 self-play, `lorcana-cardnet-records/4` in its run.json) reads: every
    /// record decodes, with origins 0 and 1 only, and as many assisted records as the generation's games counted. Skipped
    /// where the lab's files are not on this machine (`CARDNET_RECORDS_V4` overrides the folder).
    #[test]
    fn a_real_format_4_generation_reads() {
        let dir = std::env::var("CARDNET_RECORDS_V4").unwrap_or_else(|_| {
            "/Users/alexhevier/Downloads/brain/lorcana-lab/planner/runs/cardnet-fresh-20261123/loop/gen-016/selfplay".into()
        });
        let dir = std::path::Path::new(&dir);
        let Ok(run) = std::fs::read_to_string(dir.join("run.json")) else {
            eprintln!("skipped: no {}", dir.display());
            return;
        };
        assert!(run.contains("lorcana-cardnet-records/4"), "{}: not a format 4 generation", dir.display());
        let path = dir.join("obs-00.cnr");
        let Ok(f) = std::fs::File::open(&path) else {
            eprintln!("skipped: no {} (pruned)", path.display());
            return;
        };
        let mut f = io::BufReader::new(f);
        let (mut n, mut assisted) = (0usize, 0usize);
        while let Some(r) = read(&mut f).unwrap() {
            assert!(matches!(r.origin, Origin::SelfPlay | Origin::Assisted), "record {n}: origin {:?}", r.origin);
            assisted += usize::from(r.assisted());
            n += 1;
        }
        let games = std::fs::read_to_string(dir.join("games-00.jsonl")).unwrap();
        let said: usize = games
            .lines()
            .filter_map(|l| serde_json::from_str::<serde_json::Value>(l).ok())
            .map(|g| g["assisted"].as_u64().unwrap_or(0) as usize)
            .sum();
        assert!(n > 1000, "{n} records");
        assert_eq!(assisted, said, "the assisted records are the ones the games counted");
        eprintln!("{}: {n} records, {assisted} assisted", path.display());
    }
}
