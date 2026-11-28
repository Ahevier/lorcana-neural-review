//! Which cards each seat used in a game: the count behind bin selfplay `--card-usage`, which
//! ranks the engine's known rules issues by how many games they touch.
//!
//! Per game and seat, four lists of card indexes (this build's `CardDb`, as `deck_ids` in a
//! self-play record), each card once:
//!
//! * `deck`: the cards in the seat's decklist.
//! * `played`: the cards the seat played from its hand: characters, items, locations, actions and
//!   songs, paid or for free, cast, shifted (Shift, Duo and Combo Shift: the shifting card), sung
//!   (one singer, several, Sing Together), whether by a play move or by an effect that plays a
//!   card from hand ("play a character for free").
//! * `played_elsewhere`: the cards the seat played from another zone: from its discard or from
//!   under an item by a permission (`Move::PlayRule` zones 1 and 2), from the top of its deck by an
//!   effect (a reveal that plays the card). Kept apart because (b) above is "played from hand";
//!   a card here was played all the same, and counts as touched.
//! * `in_play`: the cards that were ever in play on the seat's board: every permanent that entered
//!   play (in this engine every entry is a play: `place` is reached only through `enter_fresh`),
//!   the card on top after a Shift, and every card seen on the board after any move. Actions and
//!   songs never are (rule 5.4.1: an action is in the Play zone only while it resolves). Cards
//!   under a permanent (a Shift's base, Boost and put-under cards) count only for having been in
//!   play themselves before.
//!
//! # How the lists are taken ([`Tracker`])
//!
//! The engine notes every card played as a "played" row in this turn's history (read through the
//! read-only accessors of crates/engine/src/game/planner_usage.rs). The tracker reads the new rows
//! after every move, with the board, and puts each played card in `played` or `played_elsewhere`:
//!
//! * a `Move::Play` names the card at that index of the active player's hand: the first row for
//!   that player and card is that play, from hand. A `Move::PlayRule` names its zone (0 hand,
//!   1 discard, 2 under an item) the same way. The row comes in the same move, or in the move that
//!   settles the decision the play opened: how many ink drops pay (`Pending::Drops`), or, for
//!   Sing Together (`How::Together`), which characters sing (`Pending::Singers`);
//! * any other row was played by an effect. It is from hand if that card left the player's hand
//!   during the move ([`removed_from_hand`]), otherwise from elsewhere.
//!
//! What a plain replay of the moves can't show is counted in [`Notes`]. Every permanent's entry
//! has a number (`Perm::seq`), so an entry whose played row the history no longer holds (rows
//! noted in the move that also passes the turn are emptied with the turn) is still found: the
//! numbers handed out during a move that are neither on the board nor in a row are looked up in
//! the cards that left play, and listed in `Notes::unseen_entries`.
//!
//! # The check ([`replayed`], [`compare`])
//!
//! [`replayed`] replays a game's moves (record::replay) and takes the lists the moves alone show:
//! the card each `Move::Play` / `Move::PlayRule` names (Sing Together: if the song left the hand
//! in the next move), by zone, and every card on either board after every move, through the
//! engine's public accessors only (`hand_card`, `play_rule_card`, `board_slots`, `test_card_at`),
//! not the history. [`compare`] requires those lists to be inside the tracker's, with the same
//! decks, and counts what the tracker has beyond them (plays made by effects, permanents that
//! entered and left play within one move).

use std::collections::BTreeSet;
use std::sync::Arc;

use lorcana_engine::{CardDb, Game, How, Move, MAX_SLOTS};
use serde_json::{json, Value};

use crate::record::{self, ParsedGame};

pub const FORMAT: &str = "lorcana-card-usage/1";
pub const CARD_IDS_FORMAT: &str = "lorcana-card-ids/1";

/// One seat's lists (card indexes, each once).
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct SeatUsage {
    pub deck: BTreeSet<u16>,
    pub played: BTreeSet<u16>,
    pub played_elsewhere: BTreeSet<u16>,
    pub in_play: BTreeSet<u16>,
}

impl SeatUsage {
    pub fn new(deck: &[u16]) -> SeatUsage {
        SeatUsage { deck: deck.iter().copied().collect(), ..SeatUsage::default() }
    }

    pub fn to_json(&self) -> Value {
        let v = |s: &BTreeSet<u16>| s.iter().copied().collect::<Vec<u16>>();
        json!({"deck": v(&self.deck), "played": v(&self.played), "played_elsewhere": v(&self.played_elsewhere),
               "in_play": v(&self.in_play)})
    }

    /// Reads [`SeatUsage::to_json`]'s output.
    pub fn from_json(v: &Value) -> Result<SeatUsage, String> {
        let set = |k: &str| -> Result<BTreeSet<u16>, String> {
            v[k].as_array()
                .ok_or(format!("seat without {k}"))?
                .iter()
                .map(|c| c.as_u64().and_then(|c| u16::try_from(c).ok()).ok_or(format!("{k}: not a card index")))
                .collect()
        };
        Ok(SeatUsage { deck: set("deck")?, played: set("played")?, played_elsewhere: set("played_elsewhere")?, in_play: set("in_play")? })
    }
}

/// What the tracker saw that the moves alone don't show, and what it could not see.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Notes {
    /// Plays from hand made by an effect rather than by a play move (rows matched to no move).
    pub effect_plays_from_hand: u32,
    /// Plays from another zone made by an effect (a reveal that plays the card, ...).
    pub effect_plays_elsewhere: u32,
    /// Songs played by Sing Together (their row comes in the move that chooses the singers).
    pub sung_together: u32,
    /// (card, entry number) of permanents that entered play during a move whose played row the
    /// history no longer held and that had left play when the move ended (found among the cards
    /// that left play). Each is added to the `in_play` list of the one seat whose deck holds
    /// that card, if exactly one does.
    pub unseen_entries: Vec<(u16, u16)>,
    /// Entry numbers handed out during a move with no card found for them (should stay 0).
    pub unknown_entries: u32,
    /// Play moves (and the move after a Sing Together) with no played row for their card in that
    /// move: a play the engine refused, or a row the history lost (should stay 0).
    pub moves_without_row: u32,
    /// The history was shorter than already read while the turn had not changed (should stay 0).
    pub history_resets: u32,
}

impl Notes {
    pub fn to_json(&self) -> Value {
        json!({"effect_plays_from_hand": self.effect_plays_from_hand, "effect_plays_elsewhere": self.effect_plays_elsewhere,
               "sung_together": self.sung_together, "unseen_entries": self.unseen_entries,
               "unknown_entries": self.unknown_entries, "moves_without_row": self.moves_without_row,
               "history_resets": self.history_resets})
    }

    /// True when something the tracker cannot account for happened (see the fields).
    pub fn anything_unseen(&self) -> bool {
        !self.unseen_entries.is_empty() || self.unknown_entries > 0 || self.moves_without_row > 0 || self.history_resets > 0
    }
}

/// The cards that left a hand during a move, given the hand before and after (each in the
/// engine's order). This engine keeps a hand in order: a card leaving takes nothing else with it
/// and the rest keep their order, and a card entering goes last (`push_hand`, `take_hand`; see
/// `Game::encode_hand`). So `after` is `before` less the cards that left, in order, followed by
/// the cards that came in; matching `after` against `before` from the front, each card at the
/// earliest place it can be, finds the cards that left even when another copy of a card came in
/// (play a card, draw another of it). One case stays ambiguous and counts as nothing left: the
/// last card of the hand left and a copy of it came in (and nothing after it changed).
pub fn removed_from_hand(before: &[u16], after: &[u16]) -> Vec<u16> {
    let mut removed = Vec::new();
    let mut i = 0usize;
    for &c in after {
        match before[i..].iter().position(|&b| b == c) {
            Some(k) => {
                removed.extend_from_slice(&before[i..i + k]);
                i += k + 1;
            }
            None => break,
        }
    }
    removed.extend_from_slice(&before[i..]);
    removed
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Zone {
    Hand,
    Elsewhere,
}

/// A card a play move names, waiting for its "played" row.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Direct {
    player: u8,
    card: u16,
    zone: Zone,
    /// Sing Together: the row comes once the singers are chosen.
    together: bool,
    /// Moves made since the play move while its row has not come.
    waited: u8,
}

/// How many decisions a play move's row may wait behind (an ink-drops payment, the singers);
/// one is all the engine asks for.
const MAX_WAIT: u8 = 4;

/// Takes one game's lists while it is played: [`Tracker::new`] on the dealt game, then
/// [`Tracker::before`] and [`Tracker::after`] around every move applied.
#[derive(Clone, Debug)]
pub struct Tracker {
    seats: [SeatUsage; 2],
    notes: Notes,
    /// The turn whose history rows `seen` counts.
    clock: u16,
    seen: usize,
    next_seq: u16,
    hands: [Vec<u16>; 2],
    /// The card the last play move named, until its "played" row comes: in the same move, or
    /// after the decisions the play opens (`Pending::Drops`, how many ink drops pay; Sing
    /// Together's `Pending::Singers`).
    direct: Option<Direct>,
    rows: Vec<(usize, u8, u8, u16, u16)>,
    board: Vec<(u8, u8, u16, u16)>,
    /// Moves seen ([`Tracker::after`] calls).
    moves: u64,
}

impl Tracker {
    /// Starts on the dealt game `g`, before any move; `decks` are the two decklists.
    pub fn new(g: &Game, decks: &[Vec<u16>; 2]) -> Tracker {
        let mut t = Tracker::empty(decks);
        t.clock = g.usage_clock();
        t.next_seq = g.usage_next_seq();
        // Whatever the deal already put in play or noted (nothing, for a dealt opening).
        t.read(g, false);
        t
    }

    /// A tracker that has seen nothing but the decks (for a game that failed before it was dealt).
    pub fn empty(decks: &[Vec<u16>; 2]) -> Tracker {
        Tracker {
            seats: [SeatUsage::new(&decks[0]), SeatUsage::new(&decks[1])],
            notes: Notes::default(),
            clock: 0,
            seen: 0,
            next_seq: 0,
            hands: [Vec::new(), Vec::new()],
            direct: None,
            rows: Vec::new(),
            board: Vec::new(),
            moves: 0,
        }
    }

    /// Call with the game and the move just before applying it.
    pub fn before(&mut self, g: &Game, mv: Move) {
        for seat in 0..2u8 {
            self.hands[seat as usize].clear();
            self.hands[seat as usize].extend_from_slice(g.encode_hand(seat));
        }
        let p = g.active();
        let named = match mv {
            Move::Play { hand, how } => g.zone_card(p, 0, hand).map(|c| (c, Zone::Hand, how == How::Together)),
            Move::PlayRule { zone, index, perm, how, .. } => {
                g.play_rule_card(p, zone, index, perm).map(|c| (c, if zone == 0 { Zone::Hand } else { Zone::Elsewhere }, how == How::Together))
            }
            _ => None,
        };
        if let Some((card, zone, together)) = named {
            if self.direct.take().is_some() {
                // A new play move while an earlier one's row never came.
                self.notes.moves_without_row += 1;
            }
            self.direct = Some(Direct { player: p, card, zone, together, waited: 0 });
        }
    }

    /// Call with the game just after applying the move [`Tracker::before`] saw.
    pub fn after(&mut self, g: &Game) {
        self.moves += 1;
        self.read(g, true);
    }

    /// Moves seen so far.
    pub fn moves(&self) -> u64 {
        self.moves
    }

    fn read(&mut self, g: &Game, moved: bool) {
        let (clock, len) = (g.usage_clock(), g.usage_history_len());
        if clock != self.clock {
            self.clock = clock;
            self.seen = 0;
        } else if len < self.seen {
            self.notes.history_resets += 1;
            self.seen = 0;
        }
        self.rows.clear();
        g.usage_plays_from(self.seen, &mut self.rows);
        self.seen = len;
        let mut left: [Vec<u16>; 2] = if moved {
            [removed_from_hand(&self.hands[0], g.encode_hand(0)), removed_from_hand(&self.hands[1], g.encode_hand(1))]
        } else {
            [Vec::new(), Vec::new()]
        };
        let mut seqs: Vec<u16> = Vec::new();
        let mut direct = self.direct.take();
        for &(_, player, slot, card, seq) in &self.rows {
            let p = (player as usize).min(1);
            let take_left = |left: &mut [Vec<u16>; 2]| -> bool {
                match left[p].iter().position(|&c| c == card) {
                    Some(i) => {
                        left[p].swap_remove(i);
                        true
                    }
                    None => false,
                }
            };
            let zone = if direct.is_some_and(|d| d.player == player && d.card == card) {
                let d = direct.take().expect("checked");
                if d.zone == Zone::Hand {
                    take_left(&mut left);
                }
                if d.together {
                    self.notes.sung_together += 1;
                }
                d.zone
            } else if take_left(&mut left) {
                self.notes.effect_plays_from_hand += 1;
                Zone::Hand
            } else {
                self.notes.effect_plays_elsewhere += 1;
                Zone::Elsewhere
            };
            let seat = &mut self.seats[p];
            match zone {
                Zone::Hand => seat.played.insert(card),
                Zone::Elsewhere => seat.played_elsewhere.insert(card),
            };
            if slot != 255 {
                seat.in_play.insert(card);
                seqs.push(seq);
            }
        }
        if let Some(mut d) = direct {
            // Its row may come after a decision the play opened; none comes once the position
            // is settled again (a play the engine refused, a Sing Together declined, a row lost).
            if moved && !g.is_settled() && d.waited < MAX_WAIT && g.outcome() == lorcana_engine::Outcome::Ongoing {
                d.waited += 1;
                self.direct = Some(d);
            } else {
                // A declined Sing Together leaves the song in hand: nothing was played.
                let copies = |hand: &[u16]| hand.iter().filter(|&&c| c == d.card).count();
                let declined = d.together && copies(g.encode_hand(d.player)) >= copies(&self.hands[d.player as usize]);
                if !declined {
                    self.notes.moves_without_row += 1;
                }
            }
        }
        self.board.clear();
        g.usage_board(&mut self.board);
        for &(_, owner, card, seq) in &self.board {
            self.seats[(owner as usize).min(1)].in_play.insert(card);
            seqs.push(seq);
        }
        let next = g.usage_next_seq();
        let mut s = self.next_seq;
        while s != next {
            if !seqs.contains(&s) {
                match (0..MAX_SLOTS as u8).find_map(|slot| g.usage_departed(slot).filter(|&(_, q)| q == s)) {
                    Some((card, _)) => {
                        self.notes.unseen_entries.push((card, s));
                        let holders: Vec<usize> = (0..2).filter(|&k| self.seats[k].deck.contains(&card)).collect();
                        if let [k] = holders[..] {
                            self.seats[k].in_play.insert(card);
                        }
                    }
                    None => self.notes.unknown_entries += 1,
                }
            }
            s = s.wrapping_add(1);
        }
        self.next_seq = next;
    }

    pub fn seats(&self) -> &[SeatUsage; 2] {
        &self.seats
    }

    pub fn notes(&self) -> &Notes {
        &self.notes
    }
}

/// The lists a replay of `game`'s moves shows without the engine's history (see the module docs):
/// the decks, the card each play move names, every card on a board after every move. Also checks
/// that the replay ends as the record says (winner and turn), as selfplay's own verify does.
pub fn replayed(db: Arc<CardDb>, game: &ParsedGame) -> Result<[SeatUsage; 2], String> {
    let mut seats = [SeatUsage::new(&game.decks[0]), SeatUsage::new(&game.decks[1])];
    // A Sing Together started by the previous move: (player, song, copies in hand then).
    let mut together: Option<(u8, u16, usize)> = None;
    let count = |g: &Game, p: u8, c: u16| (0..g.hand_len(p)).filter(|&i| g.hand_card(p, i) == c).count();
    let last = record::replay(db, game, |_ply, before, mv, after| {
        if let Some((p, c, n)) = together.take() {
            if count(after, p, c) < n {
                seats[p as usize].played.insert(c);
            }
        }
        let p = before.active();
        match mv {
            Move::Play { hand, how: How::Together } if hand < before.hand_len(p) => {
                let c = before.hand_card(p, hand);
                together = Some((p, c, count(before, p, c)));
            }
            Move::Play { hand, .. } if hand < before.hand_len(p) => {
                seats[p as usize].played.insert(before.hand_card(p, hand));
            }
            Move::PlayRule { how: How::Together, .. } => {}
            Move::PlayRule { zone, index, perm, .. } => {
                if let Some(c) = before.play_rule_card(p, zone, index, perm) {
                    if zone == 0 {
                        seats[p as usize].played.insert(c);
                    } else {
                        seats[p as usize].played_elsewhere.insert(c);
                    }
                }
            }
            _ => {}
        }
        for seat in 0..2u8 {
            for s in after.board_slots(seat) {
                if let Some(c) = after.test_card_at(s) {
                    seats[seat as usize].in_play.insert(c);
                }
            }
        }
    })?;
    let winner = match last.outcome() {
        lorcana_engine::Outcome::Win(w) => Some(w),
        _ => None,
    };
    if winner != game.winner || u64::from(record::python_turn(&last)) != game.turns {
        return Err(format!(
            "replay ends with winner {winner:?} turn {}, the game had {:?} turn {}",
            record::python_turn(&last),
            game.winner,
            game.turns
        ));
    }
    Ok(seats)
}

/// How the tracker's lists compare with what the replay shows.
#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub struct Comparison {
    /// Card entries (seat, card) the tracker has beyond the replay's, per list.
    pub beyond_played: u32,
    pub beyond_played_elsewhere: u32,
    pub beyond_in_play: u32,
}

impl Comparison {
    pub fn to_json(&self) -> Value {
        json!({"played": self.beyond_played, "played_elsewhere": self.beyond_played_elsewhere, "in_play": self.beyond_in_play})
    }
}

/// Requires the replay's lists (`shown`) to be inside the tracker's (`tracked`), with the same
/// decks; returns what the tracker has beyond them, or what is missing.
pub fn compare(tracked: &[SeatUsage; 2], shown: &[SeatUsage; 2], db: &CardDb) -> Result<Comparison, String> {
    let name = |c: &u16| db.cards.get(*c as usize).map(|d| d.full_name.clone()).unwrap_or_else(|| format!("#{c}"));
    let mut missing = Vec::new();
    let mut out = Comparison::default();
    for k in 0..2 {
        let (t, s) = (&tracked[k], &shown[k]);
        if t.deck != s.deck {
            missing.push(format!("seat {k}: decks differ"));
        }
        for (what, tl, sl, beyond) in [
            ("played", &t.played, &s.played, &mut out.beyond_played),
            ("played_elsewhere", &t.played_elsewhere, &s.played_elsewhere, &mut out.beyond_played_elsewhere),
            ("in_play", &t.in_play, &s.in_play, &mut out.beyond_in_play),
        ] {
            let lost: Vec<String> = sl.difference(tl).map(name).collect();
            if !lost.is_empty() {
                missing.push(format!("seat {k} {what}: the replay shows {lost:?}, the tracker doesn't"));
            }
            *beyond += tl.difference(sl).count() as u32;
        }
    }
    if missing.is_empty() {
        Ok(out)
    } else {
        Err(missing.join("; "))
    }
}

/// The card index map written beside a usage file: every card of this build's `CardDb`, its
/// index (what usage lines and records hold), exact full name, cards.json id and type.
pub fn card_ids_json(db: &CardDb) -> Value {
    let cards: Vec<Value> = db
        .cards
        .iter()
        .enumerate()
        .map(|(i, c)| {
            json!({"id": i, "name": c.full_name, "source_id": c.id, "type": format!("{:?}", c.ctype), "song": c.is_song,
                   "implemented": c.implemented})
        })
        .collect();
    json!({"format": CARD_IDS_FORMAT, "engine": record::engine_identity(),
           "note": "id: the engine's card index (CardDb order; usage lines and self-play records' deck_ids); name: the exact full name (data/cards.json full_name); source_id: data/cards.json id",
           "cards": cards})
}

/// sha256 of a game's move indexes written as decimal text joined by commas ("3,0,12"), so a
/// record's `moves` can be matched to a usage line: Python
/// `hashlib.sha256(','.join(map(str, moves)).encode()).hexdigest()`.
pub fn moves_sha256(moves: &[u16]) -> String {
    let text: Vec<String> = moves.iter().map(|m| m.to_string()).collect();
    crate::net::sha256_hex(text.join(",").as_bytes())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn removed_from_hand_finds_what_left() {
        // Nothing changed; one left from the middle; one left and one came in.
        assert_eq!(removed_from_hand(&[1, 2, 3], &[1, 2, 3]), Vec::<u16>::new());
        assert_eq!(removed_from_hand(&[1, 2, 3], &[1, 3]), vec![2]);
        assert_eq!(removed_from_hand(&[1, 2, 3], &[1, 3, 9]), vec![2]);
        // Play X and draw another X: X left, though the counts are equal.
        assert_eq!(removed_from_hand(&[5, 7, 8], &[5, 8, 7]), vec![7]);
        assert_eq!(removed_from_hand(&[7, 5], &[5, 7]), vec![7]);
        // Several left, more came in.
        assert_eq!(removed_from_hand(&[1, 2, 3, 4], &[2, 4, 1, 1]), vec![1, 3]);
        // Everything left.
        assert_eq!(removed_from_hand(&[1, 2], &[]), vec![1, 2]);
        assert_eq!(removed_from_hand(&[], &[4]), Vec::<u16>::new());
        // The ambiguous case: the last card left and a copy came in reads as nothing left.
        assert_eq!(removed_from_hand(&[1, 7], &[1, 7]), Vec::<u16>::new());
    }

    #[test]
    fn moves_hash_is_of_the_decimal_text() {
        assert_eq!(moves_sha256(&[]), crate::net::sha256_hex(b""));
        assert_eq!(moves_sha256(&[3, 0, 12]), crate::net::sha256_hex(b"3,0,12"));
    }
}
