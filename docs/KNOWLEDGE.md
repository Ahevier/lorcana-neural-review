# What each player knows about hidden cards (perfect memory)

Design November 21, 2026; built the same day (unit knowledge_v1, branch knowledge-v1 from engine main d15d9b6), and
revised the same day after review round 1 (see "Corrections": hand and inkwell facts have positions, and Roz's faceup
top is seen only before and after cards that move together) and round 2 (the careful-opponent hand rule). Extended
November 23, 2026 to facedown cards under permanents and facedown `play_rest` cards (unit cardnet_complete, branch
cardnet-complete; "Facedown cards" below), which v1 forgot. The decision is Alex's, recorded in the lab's AGENTS.md
("Perfect memory, approved November 21, 2026"): "If a human could memorize it, it is ok for the bot to memorize it. It
is ok if writing it is against the rules, because bot's memories are words. For perfect play, we will just assume the
bot has a photographic memory."

Rules references are to references/rules-2026-10.txt. If anything here is wrong to the rules, the rules govern. This
document describes what was built; where the build differs from the first design, the difference is said.

## What it is for

A search copy re-deals the cards its player can't see (determinization). Before this unit the copies were wrong both
ways:

- They read cards nobody saw. The AZ pilot's re-deal (`search_redeal_with(me, rng, false, false)` on planner-az) copies
  every inkwell card and every facedown card under a permanent as they really are. That includes a card ramped from
  the top of a deck and Boost's facedown card, which nobody may look at (7.5.4, 8.4.2).
- They forgot cards the player legitimately saw: a character bounced to the opponent's hand, a card the player looked
  at and put back on top, the cards it saw in a search, the opponent's turn-action inks (revealed, 4.2.1.1).

This unit makes the engine record what each player knows, and adds a re-deal that keeps exactly that.

## What changes and what doesn't

- `Game::know` (crates/engine/src/knowledge.rs, `include!`d into game.rs like lab_exec.rs) records each player's
  knowledge. No rule reads it. It is a field of `Game`, not of `Player` or `Perm`, so it is in no `summary`,
  `fingerprint`, `loop_parts`, `position_rest`, `key_players` or derived `Hash`, and it draws nothing from the
  engine's RNG. Every existing cargo test passes unchanged (974 of them, after engine main 3069ecd was merged in).
- `Game::redeal_known(viewer, rng)` re-deals by it. planner-az's `search_redeal_with` is untouched (v4 is the frozen
  benchmark). The AZ pilot gets a switch later, on planner-az.
- The Python engine is untouched: knowledge isn't a rule, and lockstep doesn't compare it.
- Tracking can be switched off (`set_know_tracking(false)`); every hook then returns at once. A `redeal_known` copy has
  it off and empty; so does `determinize`'s copy and the cost probe `drops_split` makes. Game constructors (`begin`,
  `from_visible`, `from_setup`) start it on and empty. A `redeal_known_tracked` copy (November 23, 2026, below) has it
  on, carrying what the viewer knows.
- The record is shared between copies of a game until one of them changes it (`Arc`), so cloning a `Game` copies none
  of it.

## The model

Each owner `p` has hidden zones: deck (ordered; the array is bottom card first), hand, inkwell, the facedown cards under
`p`'s permanents, and facedown `play_rest` cards. For each viewer `v` (both seats, the owner included) the record holds:

- **Facts** (`KnowData::pos[zone][v][p][i]`): `v` knows the card at index `i` of `p`'s deck (bottom-first), hand or
  inkwell. The index follows every insertion and removal below it, wherever in the engine it happens. An owner has no
  facts on their own hand.
- **Facts on facedown cards** (November 23, 2026): `KnowData::pile` (`PileFact { viewer, slot, index, card }`: `v`
  knows the facedown card at `index` of the pile under the permanent in `slot`, owned by that permanent's owner) and
  `KnowData::rest` (`RestFact { viewer, owner, index, card }`: `v` knows `p`'s facedown `play_rest[index]`). Lists, not
  arrays: most games have none. A pile fact moves with every card taken out of the pile below it, every merge (a Shift
  onto the stack puts the covered card first; a Duo or Combo Shift's second base brings its pile) and goes with the
  pile when its stack leaves play; `play_rest` cards never leave, so a rest fact lasts the game. Faceup cards under a
  permanent are public and have none.
- **Floats** (`KnowRow { viewer, owner, card, mask }`): one row per physical copy `v` remembers among `p`'s hidden cards
  at a place it doesn't know. `mask` is a set of zones (`KNOW_DECK`, `KNOW_HAND`, `KNOW_INK`, and since November 23
  `KNOW_UNDER`, under one of `p`'s permanents, and `KNOW_REST`, facedown in `p`'s Play zone out of play): the card is in
  one of them. A deck-only float `{DECK}` is "somewhere in that deck" (what a shuffle leaves). Every fact and every
  float names a different physical copy.
- **Implicit**: an owner always knows their own hand. It isn't recorded, and an owner's floats never name their own hand.
- **Never recorded**: a facedown card nobody saw (Boost's or Scrooge McDuck - Reformed Ebenezer's top card that nobody
  knew, a card ramped from an unknown top): nobody may look at it (5.1.1.10, 8.4.2), so it stays unknown to everyone,
  its owner included, and is re-dealt.

Hand and inkwell facts have indices, as deck facts do, but only so the search's moves line up with the real game's: a
move names a hand or inkwell index (`Move::Play { hand }`, `Choose(i)`), so a re-deal keeps every card the viewer
knows where it really is (see the re-deal). An index never tells the viewer which copy of a card left or was shown
(the careful-opponent hand rule, below): what a viewer knows of a hand or an inkwell is the multiset of its facts there.

**The careful-opponent hand rule** (Alex, November 21, 2026: "Yes, add it"). A player may rearrange their hand at any
time (7.3.2), and a careful opponent does, so a viewer must never learn which copy of a card left a hand from the index
it left from. When a card X leaves a hand publicly from index i: a fact at i goes with it; otherwise, if the viewer
has facts naming X at other indices of that hand, exactly one of them goes, the one on the lowest index (a fixed choice
among known indices only); otherwise no fact changes, and as before one float for X that may be in the hand goes.
Whichever copy really left, the viewer keeps knowing at least its known X count minus one copies of X, which is what a
viewer facing a hand-shuffling opponent can know. The same holds for a card shown where it is (Rapunzel - Outgoing
Artist's "reveal a character card in your hand"): it is learned only if the viewer knows no copy of it in that hand,
since the copy shown may be one it already knows. Inkwells follow the same rule, for consistency. A private departure
is unchanged (every fact on that zone becomes a float), and a player's own hand stays implicit.

Every fact and float is about a real card; `know_audit` and `redeal_known` check them against the real cards.

## Three principles

1. **Knowledge comes only from what the player observed.** Granting knowledge needs an explicit annotation at the
   site that moves or shows the card. A path with no annotation, or one the implementer was unsure about, forgets: the
   player knows less, never more. There is no default that grants knowledge.
2. **When a player can't tell which card moved, the player loses certainty about every card that might have moved.**
   A fact must never follow a card through a choice the player didn't see.
3. **A fact that doesn't match the real cards is a bug: drop it and count it** (`know_errors`). Tests require zero.

## How the record is kept

Every helper that takes a card out of a deck, hand or inkwell takes how it is seen, and every helper that puts one in
takes who knows it. The compiler made every caller choose:

| Helper | Knowledge argument |
|---|---|
| `pop_deck(p, out) -> Option<(card, Kn)>`, `dk_take(p, i, out) -> (card, Kn)` | `Out` |
| `put_bottom(p, card, kn)`, `put_top(p, card, kn)`, `dk_insert(p, i, card, kn)` | `Kn` |
| `take_hand(p, i, out)`, `take_hand_ser(p, i, out)` | `Out` (`discard_from_hand` is always public) |
| `push_hand(p, card, kn)`, `push_hand_ser(p, card, ser, kn)` | `Kn` |
| `take_ink(p, i, out)` (new; replaces the two direct inkwell removals) | `Out` |
| `push_ink(p, card, exerted, kn)`, `rv_to_ink(p, card, exerted, kn)` | `Kn` |
| `draw_one`, `draw_n`, `draw_bottom` | internal: the owner sees the card drawn |
| `shuffle_deck`, the mulligan's and `OpKind::ShuffleDeck`'s direct shuffles, `load_deck` | `know_shuffle` after |

- `Out { seen, to }`: `seen` are the viewers who see which card it is as it leaves (`Out::PUBLIC` is both); for the
  other viewers `to` is the zones it may be going to (every hidden zone when the site doesn't know). A viewer with a
  deck fact on the card's position follows it anyway (the position's movement is observed; inside a private look the
  other player has no facts on the window, see below). A hand or inkwell card that leaves unseen isn't followed even by
  a viewer with a fact on its index: that viewer doesn't see which index left.
- `Kn` (who knows the card) is returned by the removal and passed to the insertion, so a card is remembered at its
  destination only by those who could follow it there. Cards from a public zone are `Kn::BOTH`; a facedown card from a
  pile is `Kn::NONE` (to a deck or inkwell) or its owner (to their hand).

The updates, per viewer `v`:

- **Seen leaving** (or learned where `v` had no fact): a fact at that index goes with the card. Without one, from a
  hand or an inkwell, a fact naming that card at another index goes, the lowest (the careful-opponent rule,
  `KnowData::copy_left`); without any, of `v`'s floats for that card that may be in that zone, the most constrained one
  (fewest zones) is removed and the others that may be in that zone widen by its zones (`KnowData::consume`). Soundness: the floats matched distinct real copies
  before. If the copy that left was the one matched to the removed float, the rest keep their copies. If it was matched
  to another float `r`, `r` takes the removed float's copy, which lies in the removed float's zones, which `r` now
  includes. Either way the floats left still name distinct copies where they say. Dropping a fact on another index
  instead is sound too: a float that named the copy that left takes the copy whose fact went.
- **Unseen leaving zone Z for `to`**: every float of `v`'s that may be in Z gains `to` (`KnowData::widen`). From a deck
  the index that leaves is seen (the top, the bottom, a look's window), so the facts above it just move down. From a
  hand or an inkwell it isn't: every fact `v` has on that zone becomes a float over Z and `to` (`KnowData::float_pos`).
  A card gone where no float can follow (`KNOW_GONE`: under a permanent in v1, an engine-only look) instead drops every
  float that may be it.
- **Arrival known to `v`**: a fact at the new index. An owner sees every card that enters their hand: if they didn't
  know it as it left, one of their floats that may be it goes (`know_hand_in`).
- **Reveal in place**: `know_look` (deck windows), `know_look_all` (a search), `know_zone_exact` (a whole hand or
  inkwell seen, in order), `know_learn_at` (one card seen where it is; in a hand or an inkwell only if `v` knows no copy
  of it there, the careful-opponent rule). A whole zone seen gives a fact on every index;
  of each card's floats that may be in that zone, those beyond the copies newly learned there keep their other zones.
- **Shuffle**: every deck fact on that deck becomes a float `{DECK}` for its viewer.
- **Faceup top** (Roz - Always Watching: "Each opponent plays with the top card of their deck faceup"): both viewers
  learn the top card before every change to that deck and after every move (`know_public_top(s)`), except:
  - while a look at that deck is under way (`know_in_look`): the looked-at cards are in the engine's deck but in the
    looking player's hands at the table, so the engine's top isn't the faceup top then, and granting it would let a
    player follow a looked-at card through the private choices (found by the choice-independence test);
  - while a block of cards put on that deck is being ordered (`ZS_ORDER`, 7.2.3), and while Scrooge McDuck - Reformed
    Ebenezer's top cards go under the characters, one pick at a time (`PU_ORDER`): the engine moves those cards one at a
    time, but at the table none of them is the faceup top until they are placed;
  - while several cards go onto or off the top together (`know_together`): a stack put on top (Kevin - Flightless
    Bird's BACK TO THE NEST, The Family Scattered), cards from a hand put on top (zone_transform), the top 2 cards into
    the inkwell (Power Surge), the engine-only looks. The top is seen once before they move and once the move is over;
    no card in between was ever the faceup top (found by the review; see "Corrections").

### Looks and reveals

- **Private looks** (the cards aren't revealed to the other player): at the look's start the chooser learns every card
  of the window, and the other player's facts on the window become floats over DECK plus the zones the effect can send
  a card to, before any card moves. `look` (LK_TAKE, LK_REST), `reveal_look` (RV_TAKE, RV_PLACE, the look half of
  RV_ORDER), `reveal_partition` (RV_PART_INK, RV_PART_TOP), a `private` reveal_top (Monterey Jack's and Simba's declined
  "may reveal"), a search (RV_SEARCH, the whole deck; the searcher's floats then lose DECK, since every deck card is now a
  fact), and Fairy Godmother - Magical Benefactor's declined reveal (`PT_REVEAL` answered `Decline`: its player still
  decides about the card, so they look at it alone).
- **Revealed** (6.1.14.1): both learn the cards. reveal_many, reveal_top, reveal_both, reveal_name, playrule_top
  (Kristoff's Lute, Dash Parr; Fairy Godmother when the reveal is accepted).
- **A look's taken card**: `look` reads `RevealSpec.reveal`; `reveal_look` reads `RevealSpec.reveal_take` (see
  "Corrections"); a card played is public. A search's found card has no catalog mark and counts as unrevealed.
- **Deck moves within a look** (looked-at cards stay in the deck while a look resolves, lab_reveal.rs): the chooser's
  facts follow the cards through `dk_take`, `dk_insert`, `put_bottom`, `put_top`; the other player was pre-floated and
  follows nothing. Index maintenance: a removal at `a` takes the facts at `a` with the card and moves the facts above
  down one; an insertion at `a` moves the facts at `a` and above up one.

## Who learns what

Codes: owner = the card's owner. Opponent = the other seat. Chooser = the player an effect directs to look (7.1.3).
Both = everyone. Every row has a scenario test with real Core cards (tests/knowledge_rows.rs).

| Event | Owner | Opponent | Test (card) |
|---|---|---|---|
| Draw (1.12.1, 7.3.2) | implicit (hand) | knew the top card: a hand fact; otherwise its floats on that deck gain HAND | `draw_is_seen_by_its_owner_only`, `a_draw_widens_the_opponents_floats_on_that_deck` (Genie - Supportive Friend) |
| Colors of the Wind's revealed draw; Roz's faceup top, whatever moves it | Both | Both | `colors_of_the_wind_shows_both_top_cards`, `a_faceup_top_card_drawn_is_known_to_both`, `a_faceup_top_card_ramped_and_a_character_inked_are_known_to_both`, `a_shuffle_floats_facts_and_a_faceup_top_is_seen_again` (Roz - Always Watching) |
| Roz's faceup top when cards move onto or off the top together (a stack put on top and ordered, the top 2 into the inkwell) | Both: the top before and the top once the move is over, nothing in between | Both | `roz_does_not_reveal_a_facedown_card_put_on_top_with_its_stack` (the review's probe: Scrooge McDuck - Reformed Ebenezer, Kevin - Flightless Bird), `roz_shows_no_card_of_a_stack_until_its_order_is_chosen`, `power_surge_with_roz_shows_only_the_faceup_top_card` |
| A copy of a card leaves a hand publicly (played, discarded) while the other player knows a copy of it there | implicit (hand) | one known copy fewer, whichever copy left (the careful-opponent rule) | `a_copy_played_from_a_hand_never_tells_which_copy_it_was` (Mother Knows Best, Pepita - Sweet Kitty) |
| Turn-action ink from hand (4.2.1.1-4.2.1.3) | ink fact | ink fact; the card's public departure from the hand | `the_turn_action_ink_is_known_to_both` |
| Ink from hand by an effect, unrevealed (4.2.3.2, 7.5.6) | ink fact | private departure from HAND to INK | `an_effect_ink_from_hand_is_known_to_its_owner_only` (Daisy Duck - Savvy Investor; choice independence) |
| Top of deck to inkwell, facedown (ramp) | carried | carried; unknown: floats with DECK gain INK | `a_ramped_known_card_is_carried_into_the_inkwell`, `a_ramped_unknown_card_widens_the_floats_on_that_deck` (One Jump Ahead) |
| Top of deck facedown under a permanent (Boost, under_top, Scrooge McDuck - Reformed Ebenezer's put-under-each) | carried: whoever knew the top card remembers it at its place in the pile | carried; unknown: its floats with DECK gain UNDER | `boost_carries_a_known_top_card_under`, `boost_of_an_unknown_card_widens_the_floats_on_that_deck` (Pete - Ghost of Christmas Future) |
| A public card put facedown under a permanent (Roo - Little Helper's HOPPING IN) | Both | Both | `a_public_card_put_facedown_under_is_known_to_both_and_followed` |
| Discard cards put facedown under a permanent (Mickey Mouse - Bob Cratchit's A GIVING HEART) | Both: they were faceup in the discard | Both | `cards_from_a_discard_put_facedown_under_are_known_to_both` |
| A stack leaves play with a facedown card: to its owner's hand | implicit (hand) | followed into the hand by whoever knew it; else its floats that may be under gain HAND | `a_public_card_put_facedown_under_is_known_to_both_and_followed` (Mother Knows Best) |
| A stack leaves play with a facedown card: into a deck (bottom, top, shuffled), freely ordered (7.2.3.1) | at its place, if they knew it (they order the cards) | a float {DECK} if it knew it (a careful owner orders facedown cards out of sight); faceup cards: both, at their places (7.2.3) | `a_known_facedown_card_put_into_a_deck_is_placed_by_its_owner_only` (Above the Crowd) |
| A stack or a pile card into the inkwell (banish to the inkwell, Visiting Christmas Past, take-under to ink) | followed by whoever knew it (7.5.4) | followed by whoever knew it | random games (test 2, facedown pool) |
| A facedown card to the discard with its stack | Both see it (7.6.2) | Both | random games (test 2) |
| A pile left in the Play zone out of play (a Temporary card returns alone, 8.10.8.5) | its facts stay with the cards (`play_rest`) | same; its floats that may be under gain REST | `a_known_facedown_card_left_in_the_play_zone_is_remembered` (Meilin Lee - Popular Red Panda) |
| Come Out and Fight!'s random bottom order | a float {DECK} for each card it knew | same | random games (test 2, facedown pool) |
| Mill, reveal then discard, play from the top (public) | Both see it leave | its fact goes, or one float for that card | `a_milled_card_is_seen_by_both` (Chernabog - Unnatural Force, Though I Have to Say Goodbye) |
| Look at the top N (chooser only) | chooser: facts on the window | pre-float over DECK and the effect's zones | `a_private_look_shows_the_chooser_and_floats_the_other` (Develop Your Brain; choice independence) |
| Reveal | Both: facts | Both | `revealed_cards_are_known_to_both` (Russell - Finding Adventure), `a_revealed_take_is_known_to_both` (Focused Search), `monterey_jacks_reveal_is_public_and_its_declined_reveal_private` |
| Search a deck | searcher: facts on every card, then the shuffle floats them | pre-float, then the shuffle | `a_search_shows_the_searcher_the_whole_deck` (Don't Be Nervous) |
| Shuffle | every fact on that deck becomes a float {DECK}; a faceup top is seen again | same | `a_shuffle_floats_facts_and_a_faceup_top_is_seen_again`, `a_milled_card_is_seen_by_both` |
| Mulligan (2.2.2.1, 2.2.2.3) | deck facts at the bottom, then the shuffle | private departure | `a_mulligan_is_known_to_its_owner_only` |
| Hand reveal | | those shown it: a fact on every index (a `private` one shows only the chooser); one card shown: a hand fact at its index, unless a copy of it is known there already | `a_revealed_hand_is_known_exactly` (Copper - Hound Pup), `a_card_revealed_from_a_hand_is_known` (Rapunzel - Outgoing Artist) |
| Public to hidden: bounce, discard to hand, discard/play/limbo to a deck's top or bottom, play/discard to inkwell | Both, at the destination | Both | `a_bounced_card_is_known_in_the_hand` (Mother Knows Best), `public_cards_put_into_hidden_zones_are_known_there` (Bruno's Return, Gazelle - Ballad Singer, Above the Crowd), the Sudden Scare test |
| Cards put on a deck "in any order" when any was faceup (7.2.3) | Both, faceup cards' positions | Both | `faceup_cards_ordered_onto_a_deck_are_followed_by_both` (Under the Sea) |
| Facedown pile cards carried by a stack | owner: to their own hand (implicit); else unknown | unknown | `a_facedown_card_carried_to_a_hand_stays_unknown_to_the_opponent` |
| Inkwell to hand (Minnie Mouse - Urban Visionary) | after choosing to look: the whole inkwell exactly; the card returned is seen as it reaches the hand | private departure from INK to HAND | `minnie_looks_at_the_inkwell_and_returns_a_card` |
| Cards from a hand onto a deck, unrevealed (Aladdin & Genie, zone_card, zone_transform) | fact at the destination | private departure | `cards_put_from_a_hand_on_the_bottom_are_known_to_their_owner` (Aladdin & Genie - Mischievous Pals) |

### Departures from a hand or an inkwell

- **Public** (played, discarded, revealed, turn-action ink): every other viewer sees which card leaves, but not which
  copy (the careful-opponent rule): a fact at that index goes; otherwise a fact naming that card at another index of
  the zone, the lowest; otherwise one float for that card that may be in that zone (the most constrained).
- **Private** (only the owner or the chooser sees which card leaves): the other viewer doesn't see the index, so every
  fact it has on that zone becomes a float over that zone and the destination zones (all hidden zones when the site
  doesn't know), and its floats that may be in that zone widen the same way.
- A departure's visibility is never decided from the real card's identity.

## Where it was annotated: the sites

Every site that moves a card into or out of a deck, hand or inkwell (and, since unit cardnet_complete, into or out of a
pile under a permanent) carries an explicit annotation, in 62 functions of
game.rs, lab_exec.rs, lab_reveal.rs and view.rs (the compiler listed 148 call sites when the helper signatures
changed). The annotations, counted in the source:

Recounted after unit cardnet_complete (November 23, 2026), which gave the pile helpers their knowledge arguments and
replaced v1's `face_kn` (faceup: both; facedown: nobody):

| Annotation | Count | What |
|---|---|---|
| `Out::PUBLIC` (seen leaving by both) | 30 | plays, discards, mills, revealed cards, the turn-action ink, cards played from a deck's top, a stack to the discard, a faceup card played from under an item |
| `Kn::BOTH` (known to both on arrival) | 32 | cards from a discard or from play into a hidden zone, bounces, the action going to the bottom (`pop_limbo`), discard cards put facedown under (Mickey Mouse - Bob Cratchit) |
| `Out::unseen(zone)` (followed only by whoever knew the card) | 41 | ramp, look and reveal stage moves, ZS_ORDER blocks, the mulligan's bottom, Aladdin & Genie, top cards put facedown under (`KNOW_UNDER`: Boost, under_top, put-under-each), stacks and pile cards into a deck, an inkwell or under another permanent |
| `Out::seen_by(owner or chooser, zone)` | 12 | draws, Minnie's return, zone_card / zone_transform from a hand, a stack or pile card into its owner's hand |
| `Kn::only(owner or chooser)` | 24 | the same arrivals, a facedown card into its owner's hand, effect inks from a hand |
| `push_under(…, kn)` (who knows a card put under; a faceup one is public) | 9 | Boost, under_top, put-under-each, zone_card to under, Roo - Little Helper, Mickey Mouse - Bob Cratchit, the loader's piles, `test_put_under` |
| `remove_under(…, out)` | 3 | a covered Temporary card returning, Visiting Christmas Past, a card played from under an item |
| `know_stack_out` (a stack leaving play: each card with who knows it) | 10 | banish (discard or inkwell), bounce, `to_inkwell`, `to_deck_bottom`, `lab_bottom_slot`, `top_deck`, `mass_bottom`, zone_source_move to the bottom, the linked shuffle, Roo |
| Pile bookkeeping | 8 | `know_pile_out` 1 (take-under), `know_pile_to_rest` 1 (the Temporary return), `know_pile_move` 1 and `know_pile_shift` 2 (merges), `know_pile_take` 1 (`lift_under`), `know_pile_clear` 2 (`vacate`, `take_all_under`) |
| Reveal or look in place | 15 | `know_look` 9 (each look and reveal start), `know_look_all` 2 (a search), `know_zone_exact` 3 (hand reveals, Minnie's look), `know_learn_at` 1 (Rapunzel - Outgoing Artist) |
| `know_together` (cards onto or off a deck's top together: no faceup-top grant in between) | 6 | `top_deck`, zone_transform to the top, `ramp_deck`, the engine-only looks (two removals, one put-back) |
| `know_shuffle` | 4 | `shuffle_deck`, `OpKind::ShuffleDeck`, the mulligan, `load_deck` |
| `know_float_in` | 1 | Come Out and Fight!'s cards (faceup ones for both, facedown ones for whoever knew them) |
| Forget | 20 | `Out::unseen(KNOW_GONE)` 2, `Kn::NONE` 11, `know_forget` 4, tracking off 2, `know_reconcile` 1: below |

**Every site that forgets** (knowing less, never more):

- (Until November 23, 2026: Boost, `lab_under`, Scrooge McDuck - Reformed Ebenezer's put-under-each and zone_card to
  under facedown forgot the card and dropped the floats that might be it, `KNOW_GONE`. They now carry it: "Facedown
  cards".)
- A pile that leaves by a path no site annotated (`know_pile_clear`, run by `vacate` and `take_all_under`): nobody
  follows its facedown cards and every float that may be one of them is dropped (`KNOW_GONE`). Every Core path is
  annotated (`know_stack_out`, `know_pile_out`, `know_pile_move`, `know_pile_to_rest`), so this is the default, not a
  path a game takes; test 2's audit would count a float an unannotated exit left behind.
- A facedown card of a stack put into a deck, for the player who doesn't own it: a float {DECK} in place of its place
  (7.2.3.1: facedown cards are freely ordered; a careful owner orders them out of sight).
- zone_card from an inkwell to anywhere but its owner's hand: unseen by both (no Core card).
- Come Out and Fight! (`lab_take_under`, `ZoneUnderRandom`): the cards go to the bottom in a random order, so no
  position is known; the faceup ones become floats {DECK} for both, a facedown one for whoever knew it.
- The engine's own non-lab looks (`look`, `look_top_rest_bottom`, `revealed_to_bottom`, `InkwellSelf`; no Core card runs
  them): their cards are held outside the deck and aren't followed.
- zone_transform from a hand whose destination, read again after the cards move, differs from the one read before
  (`know_forget` on that owner; never reached in Core: only Cinderella - Dream Come True takes from a hand, with a fixed
  destination).
- Test helpers that rewrite zones (`test_ink`, `test_empty_hand`, `test_put_under`): `know_forget` on that owner.
- Copies: `drops_split`'s probe and `determinize`'s copy switch tracking off.
- `set_zone_cards` (the lockstep harness copying the Python engine's order after a random step): the deck's and the
  hand's facts become floats, and what no longer fits the cards is dropped without counting (`know_reconcile`).

## Facedown cards (unit cardnet_complete, November 23, 2026)

Alex's requirement for CardNet (docs/CARDNET.md): "Lack of tracking does not make it unknowable to a human." A card a
player saw before it went facedown (a public card put under; a top card the player knew, Boosted) stays known to that
player (perfect memory, AGENTS.md; 7.4.2.1 makes facedown cards private information, but remembering is allowed), and
the re-deal keeps it where it is. A facedown card nobody saw stays unknown to everyone, its owner included (5.1.1.10,
8.4.2). The three principles hold as for the other zones:

1. **Annotated at each site.** `push_under(slot, card, facedown, kn)` takes who knows the card (the compiler made every
   caller choose, as the deck and hand helpers did); `remove_under(slot, i, out) -> (card, facedown, Kn)` takes how a
   facedown card is seen as it leaves; a stack leaving play goes through `know_stack_out(slot, out, deck)`, a pile
   emptied with its permanent staying through `know_pile_out(slot, out)`, a pile left in the Play zone through
   `know_pile_to_rest`; merges move the facts (`know_pile_shift` for a Shift onto the stack, `know_pile_move` for a Duo
   or Combo Shift's second base), and a card taken out moves the facts above it (`know_pile_take`, in `lift_under`).
2. **Default forget.** `vacate` and `take_all_under` run `know_pile_clear`: a pile no site took care of forgets its
   facedown cards (`KNOW_GONE`: the floats that may be one of them are dropped).
3. **Checked.** `know_check` checks every pile fact against the facedown card at its place (an emptied slot holds none)
   and every rest fact against `play_rest`, and Hall's condition runs over the five zones; `know_audit` counts what
   fails.

The sites:

| Site | Who knows the card |
|---|---|
| Boost (`do_boost`), under_top (`lab_under`), put-under-each (`lab_put_under_each`): the deck's top card | `pop_deck(Out::unseen(KNOW_UNDER))`: whoever knew the top card; others' deck floats gain UNDER |
| zone_card to under facedown | whoever saw it leave its zone (`to` = `KNOW_UNDER`) |
| Roo - Little Helper (`lab_source_under`): the card and its pile go facedown under another permanent | Both for the card and the pile's faceup cards (public); a facedown card of its pile, whoever knew it |
| Mickey Mouse - Bob Cratchit (`lab_under_departed`): discard cards go facedown under | Both (from the discard) |
| A stack to its owner's hand (`bounce_quiet`, a Temporary card covered) | `Out::seen_by(owner, HAND)`: its owner sees it; the other player follows it if it knew it |
| A stack into the inkwell (`to_inkwell`, banish to the inkwell), Visiting Christmas Past (`ui_take`), take-under to ink | `Out::unseen(KNOW_INK)`: whoever knew it |
| A stack to the discard (banish) | `Out::PUBLIC`: both see it |
| A stack into a deck (`to_deck_bottom`, `lab_bottom_slot`, `top_deck`, `mass_bottom`, zone_source_move, the linked shuffle) | `Out::unseen(KNOW_DECK)`; the owner keeps its place if it knew it (it orders them, then `dk_order_pick` follows its picks), the other player a float {DECK} |
| Take-under to the hand / random bottom (`lab_take_under`) | the owner sees it reach the hand / a float {DECK} for whoever knew it |
| A Temporary card returns alone over a facedown card (`resolve_temp_shift`) | `know_pile_to_rest`: the facts stay with the cards in `play_rest`; others' floats that may be under gain REST |
| A faceup card played from under an item | public (`Out::PUBLIC`); the facts above it move down |

## The re-deal: `Game::redeal_known(viewer, rng) -> Game`

1. Copy the viewer's knowledge; a faceup top card is learned in the copy if it wasn't yet; check it against the real
   cards (`know_check`): a fact that isn't the card at its index, and floats the real copies can't satisfy (per card,
   Hall's condition over the zones: for every set of zones, no more floats can be only there than real copies are at
   indices the viewer has no fact on), are dropped and counted. The count is the copy's `know_errors()`.
2. For each owner `p` in turn, the positions unknown to the viewer, in canonical order: the opponent's hand indices
   without a fact; deck indices without a fact, bottom up (a faceup top card, not during a look at that deck or an
   ordering onto it, counts as known); inkwell indices without a fact; facedown under cards without a fact, slot by
   slot in pile order; facedown `play_rest` cards without a fact.
3. The pool is the real cards at those positions. Under the open-decklist assumption below, this multiset is exactly
   what the viewer can deduce.
4. Floats first, most constrained first (fewest allowed positions, then card id): each goes to a random unassigned
   position in its zones (deck, hand, inkwell, under a permanent, the Play zone out of play), among the zones that keep
   every later float placeable (Hall's condition over the free positions per zone), and one copy leaves the pool. If none fits, it is dropped and counted (never happens once step 1
   has passed: the real deal is a witness).
5. The rest of the pool, sorted by card id, is shuffled with `rng` and fills the remaining positions in canonical order.
6. Every card the viewer knows stays at its real index, a hand card with its own discard trip (`hand_ser`), a facedown
   card under the same permanent at the same place in its pile, a `play_rest` card at its place; a dealt hand card has
   none (`hand_ser` 0). So a move that names a hand or inkwell index names the same card in the copy as in the
   game wherever the viewer knows that card, and the copy offers the viewer the game's moves (test 9). The viewer's own
   hand is never touched.
7. `random_hint` and `shuffle_hint` are dropped, the copy's RNG is reseeded from `rng`, the slots past the length of each
   hand, deck and inkwell are zeroed (they hold the real cards that last left those places, such as a drawn card in the
   deck's array; no rule reads them), and the copy's tracking is off and empty. The piles' and `play_rest`'s slots past
   their lengths are kept: the loop key (`loop_parts`, rule 6.1.10) hashes them, and a copy must refuse the free moves
   the game refuses.

The copy doesn't depend on where the viewer's unknown cards really are: two games that differ only by a permutation of
them (consistent with what the viewer knows) give identical copies for the same `rng` (test 5).

### A copy that carries the viewer's knowledge: `redeal_known_tracked` (November 23, 2026)

The planner's card evidence block (crates/planner encode.rs `evidence2_names`) gives the network the opponent's hand
cards the mover knows, in every position a search encodes. A search plays moves on the copy, and those moves reveal,
draw and play cards, so the copy must keep the record up to date. `Game::redeal_known_tracked(viewer, rng)` makes
`redeal_known`'s copy (the same deal from the same draws of `rng`) with tracking on, carrying:

- **the viewer's knowledge**: its facts and floats on both players' cards (facedown cards included), as step 1 checked
  them. They hold in the copy: every known card stays at its index, and every float's card is dealt into one of its
  zones. The copy's `know_view(viewer)` is the game's.
- **the other player's facts on the viewer's hand**: cards the viewer holds. Such a fact arises only from events the
  viewer watched or can work out: a public card put into the hand (`Kn::BOTH`), a draw of a deck card the other player
  had a fact on (the viewer saw that player look at that position, or the card arrive there in public; a shuffle turns
  deck facts into floats, so no hand fact comes through one), a reveal of the hand (the viewer knows its own hand). Which
  facts survive later departures follows the careful-opponent rule, which reads facts and the public departures only.
  So carrying them shows the viewer no card it hasn't seen, and nothing it couldn't work out.
- **nothing else.** The other player's floats (for instance "an X I saw on top of your deck before the shuffle is in
  your deck or your hand": an X the viewer never saw), its facts on facedown cards, and its facts on any other zone (its
  own deck, the viewer's deck or inkwell, where a private look may have shown it cards the viewer never saw) are left
  out: inside the search that player knows less than it really does.

No rule reads the record and the record draws nothing from the engine's RNG, so a game played on this copy is the same
game as on `redeal_known`'s (the planner's tests play the same games with and without it). From the copy on, the hooks
keep the record as they keep a game's: a simulated bounce teaches the viewer the card, a simulated play of a known card
removes it. Cost: tracking's `apply` overhead (above), and the first change to the record in each simulation copies it
(`Arc::make_mut`).

Tested in crates/planner/tests/encode_evidence2.rs on 160 random Core games: at every decision the copy is
`redeal_known`'s deal, `know_view(mover)` equals the game's, the other player's record is exactly its hand facts on the
mover's hand, and every copy passes `know_audit`; for every third decision, twin games whose mover's unknown cards are
permuted give identical copies, records and encoded positions, and stay identical through 30 random moves played on
both, with `know_audit` passing after each.

**Open decklists.** The pool is the real unknown cards, so a re-deal assumes the viewer knows the opponent's decklist.
That is what every re-deal in the lab already does (v4's, the AZ pilot's). A human could memorize a decklist shown to
them, and nothing else is workable: the lab has no prior over decks, and AGENTS.md forbids meta data.

## API

- `Game::redeal_known(&self, viewer, &mut Rng) -> Game`.
- `Game::redeal_known_tracked(&self, viewer, &mut Rng) -> Game` (the same deal, carrying the viewer's knowledge; above).
- `Game::encode_known_hand(viewer, out) -> (known, maybe)` (game/planner_encode.rs): the cards `viewer` knows are in
  the other player's hand (its facts there and its floats that can be nowhere else, sorted by card id), and how many
  of its other floats may be there. Nothing when tracking is off.
- `Game::know_audit(&mut self) -> u32`: check every fact and float against the real cards, drop and count what fails
  (`know_errors`); returns how many now. Never panics. `know_problems(&self) -> Vec<String>` describes what it would drop.
- `Game::know_tracking()`, `set_know_tracking(on)` (either way the record starts empty), `know_errors()`.
- Reading the record: `know_deck_fact(viewer, owner, from_top)`, `know_hand_fact(viewer, owner, index)`,
  `know_ink_fact(viewer, owner, index)`, `know_under_fact(viewer, slot, index)`, `know_rest_fact(viewer, owner, index)`,
  `know_floats(viewer, owner)` (card, zones; `know_rows` is the same, every row being a float now), the sorted
  multisets `know_hand_facts` and `know_ink_facts`, the sorted lists `know_under_facts(viewer, owner)` (slot, index,
  card) and `know_rest_facts(viewer, owner)` (index, card); `know_view(viewer)` (one canonical text, with positions,
  facedown facts included), `know_fits(other, viewer)` (this game's knowledge checked against another game's cards),
  `know_visible_top(player)`.
- `KNOW_DECK`, `KNOW_HAND`, `KNOW_INK`, `KNOW_UNDER`, `KNOW_REST` (lib.rs).
- CardNet's reading (game/planner_cardnet.rs `cardnet_known`): every fact and float, a facedown card under a permanent
  with that permanent's slot.
- Test helpers: `test_private_choice`, `test_permute_unknown` (positions the viewer knows stay, facedown ones included),
  `test_hidden_cards`, `test_hand_with_sers`, `test_hidden_key`, `test_replace_facedown` (test 8's twin),
  `test_facedown_knowers` (who knows a facedown card: test 8 compares only the others), `test_shuffle_hand` and
  `test_hand_reveal_choice` (test 10's twin).

For planner-az: `search_redeal_with` copies keep tracking on (they are plain clones) and then pay for it on every move
of the search; a copy that doesn't need it can call `set_know_tracking(false)`. A pilot switching to `redeal_known` gets
copies with tracking off.

## Tests

All in crates/engine/tests/knowledge_*.rs (helpers in knowledge_common/mod.rs).

1. **One scenario per table row** (knowledge_rows.rs, 36 tests: 27 from the build, 3 from review round 1, 1 from
   round 2, 5 from unit cardnet_complete, whose two Boost rows replace v1's; real Core cards): both viewers' facts and
   floats after the event, an audit with zero errors after each, choice independence where the event has a private
   choice.
2. **Random games with `know_audit()` after every step** (knowledge_random.rs,
   `random_core_games_keep_every_fact_true_and_redeals_fit`): decks of 60 drawn from the whole Core pool (1,500+
   cards, at most 4 copies), random legal moves, half the games with a mulligan. Every 7th step it also checks test 6
   for both viewers. Default 3,000 games; `KNOW_GAMES=n` changes it. `random_facedown_games_keep_every_fact_true_and_redeals_fit`
   does the same on decks from the facedown pool (knowledge_common `FACEDOWN_POOL`: Boost, put-under and take-under
   cards, Roz, stacks that move, Temporary Shift), default 600 games, checking test 6 every 5th step.
3. **Lockstep with tracking on**: tracking is on by default, so every lockstep run is one. The main session compares
   summaries with the baseline (planner/runs/lockstep-c84ff1b-chk*). The audit option is below.
4. **Choice independence** (`random_core_games_private_choices_teach_the_other_player_nothing`, default 1,500 games):
   at every private decision (`test_private_choice`: a look stage whose cards aren't revealed, an unrevealed card put
   from a hand into a deck or an inkwell, a card returned from an inkwell), every two answers that leave the same public
   position leave the other player's knowledge identical. "Public position" is the summary with hidden zones as counts,
   the faceup tops, who is to move, and the visible part of the answer (top or bottom, exerted). Also in the Daisy Duck
   and Develop Your Brain scenarios.
5. **Re-deal invariance** (`random_core_games_redeals_ignore_where_unknown_cards_really_are`, default 1,500 games):
   every 5th step, for both viewers, the cards the viewer doesn't know are permuted within each zone, and across zones
   when the result still fits what the viewer knows; the two copies are identical (hidden cards, discard trips, RNG,
   public position).
6. **The re-deal keeps every fact in place (deck, hand and inkwell; a kept hand card with its discard trip, a dealt one
   with none; a known facedown card under the same permanent at the same place, a known `play_rest` card at its
   place), fits every float, never changes the viewer's own hand, keeps every zone's size and each player's hidden
   multiset, and changes nothing public** (`check_redeal`, inside test 2).
7. **Cost** (knowledge_cost.rs, ignored by default): `cargo test --release --offline --test knowledge_cost -- --ignored
   --nocapture`.
8. **A facedown card teaches nobody anything** (knowledge_observed.rs, review round 1). The audit only asks whether a
   fact is true, and test 4 only looks at private choices; neither sees a true fact the player never observed. Here a
   twin game differs from the real one in a single facedown card under a permanent (nobody may look at it, 8.4.2),
   replaced by a card in neither deck (a "ghost", `test_replace_facedown`). Every 3rd step, for each such card, both
   games are played on with the same random moves for up to 40 moves; while they look the same to a player (public
   position, faceup tops, that player's own hand), that player's knowledge (`know_view`) must be identical in both.
   Since unit cardnet_complete a player who saw the card before it went facedown remembers it (`test_facedown_knowers`):
   the twin contradicts what that player saw, so only the players who never saw it are compared.
   `a_facedown_card_teaches_nobody_anything` draws decks from 42 cards that put cards facedown, move stacks into hidden
   zones or make a top card faceup (Roz, Kevin, Scrooge, the Boost cards, The Family Scattered, Power Surge, …);
   `a_facedown_card_teaches_nobody_anything_core_pool` from the whole Core pool. Default 100 and 400 games. It failed on
   the Roz leak before the fix; with the leak put back on purpose, the first failure came at game 7 of the facedown
   pool.
9. **A re-dealt copy offers the mover the game's moves** (knowledge_observed.rs,
   `a_redealt_copy_offers_the_movers_moves`, review round 1): at every decision with two or more moves,
   `redeal_known(mover)` offers exactly the moves of the game. Default 1,000 games, both opening kinds, the whole Core
   pool (every 4th game the facedown pool). With the earlier known-cards-first hand layout put back on purpose, the
   first failures came at games 341 and 358, hence the default.
10. **A hand's order teaches nobody which copy left** (knowledge_observed.rs, review round 2: the careful-opponent hand
    rule). A twin game holds the same cards in a player's hand in another order (`test_shuffle_hand`; each player's
    facts move with the cards). Every 6th settled position, for each player, both games are played on for up to 24
    moves, the twin with moves that do the same thing to the cards: the same move when it moves no card into or out of
    a hand; otherwise a move of the same kind whose result holds the same cards everywhere, hands as multisets, picked
    at random among them (another copy of the same card, often at another index); a card shown from a hand by its
    index (`test_hand_reveal_choice`) is answered with a copy of the same card. While the twins hold the same cards,
    each player's knowledge must be the same, its hand and inkwell facts as multisets of card ids (deck facts by
    position). `a_hands_order_teaches_nobody_which_copy_left` draws decks from the whole Core pool (default 80
    games); `..._few_cards` from 20 cards, among them cards that put cards back into hands and Rapunzel - Outgoing
    Artist (default 100). With round 1's departure rule put back on purpose both failed at once (game 1); with the
    reveal rule taken out the few-card test failed at game 23.

Results on this branch after review round 2 (release build): with `KNOW_GAMES=30000`, test 2 played 30,000 games and
3,867,809 audited steps with 0 errors, and every sampled re-deal fit, facts kept by index (records seen, summed over the
sampled steps: 980,479 deck facts, 107,334 hand facts, 13,782,848 ink facts, 1,209,325 floats); test 4 compared
106,605 answer pairs at 81,088 private decisions with no difference; test 5 made 1,575,650 within-zone and 1,574,161
cross-zone permutations with identical copies. With `KNOW_GAMES=2000`, test 8 made 6,137,613 comparisons on the
facedown pool and 615,927 on the Core pool with no difference; test 9 checked 236,017 decisions with no difference;
test 10 made 2,422,114 comparisons on the Core pool and 2,634,400 on the few-card pool with no difference (119,995
and 128,770 twin moves took another index than the game's). Round 1 had 112,634 hand facts: its departures removed
only the fact at their own index; the careful-opponent rule removes one known copy, as the first build's multiset did
(107,334). The ink facts went from 13,782,976 to 13,782,848 in round 1 (Power Surge with Roz in play no longer shows
its second card).
`cargo test --offline` (debug, default counts) passes: 1,013 tests, the 974 existing ones and the 39 new ones (1 more
ignored, the cost test).

Results of unit cardnet_complete (November 23, 2026; `--profile planner`, default counts): test 2 played 3,000 Core
games (386,402 audited steps) and 600 facedown-pool games (84,828 audited steps) with 0 errors and every sampled re-deal
fitting, known facedown cards kept in place (facts on facedown cards seen at the sampled steps: 370 and 5,454; floats
that may be under a permanent: 8,122 and 15,958; facedown cards nobody knew: 10,181 and 27,575); test 8 made 264,087
comparisons on the facedown pool and 125,570 on the Core pool with no difference; tracking on and off played 21,095
identical steps (cardnet_book.rs). The first run of test 8 failed, as it should: it replaced facedown cards a player
had seen (a known top card Boosted), and that player's knowledge rightly differed; the test now compares only the
players who never saw the card.

Bugs the tests found while building, both fixed: a deck float wasn't consumed when its card was learned in place (an
audit error, test 2); and the faceup-top grant during a look let a player follow a looked-at card (a leak, test 4). The
re-deal also learned to keep a faceup top's rule consistent with the grant during a look (test 2's re-deal check).

## Lockstep with the audit

The lockstep binary reads `LOCKSTEP_KNOW_AUDIT=1`: it then runs `know_audit()` after every move it makes (the first move
of a segment and every move of its search) and adds `"know": {"audited", "errors", "examples"}` to each game's result
line. Without it the output is byte-for-byte the format it was. The Python runner passes its environment to the binary,
so, from the lab root:

```
cd ~/Downloads/brain/lorcana-lab/worktrees/r-knowledge && cargo build --release --offline --bin lockstep
cd ~/Downloads/brain/lorcana-lab
LOCKSTEP_KNOW_AUDIT=1 python3 -B -m planner.lockstep --bin worktrees/r-knowledge/target/release/lockstep \
    --runs planner/runs/corpus-r1 planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok4-v4-20261117 \
    planner/runs/guest-grok-judge --outcomes 3 --workers 6 --out planner/runs/lockstep-knowledge-chk
LOCKSTEP_KNOW_AUDIT=1 python3 -B -m planner.lockstep --bin worktrees/r-knowledge/target/release/lockstep \
    --runs planner/runs/corpus-r2 --outcomes 3 --workers 6 --out planner/runs/lockstep-knowledge-chk-r2
LOCKSTEP_KNOW_AUDIT=1 python3 -B -m planner.lockstep --bin worktrees/r-knowledge/target/release/lockstep \
    --runs planner/runs/corpus-r3-94fe402 --outcomes 3 --workers 6 --out planner/runs/lockstep-knowledge-chk-r3
python3 -c "
import json, sys
for d in sys.argv[1:]:
    rows = [json.loads(l) for l in open(d + '/results.jsonl')]
    k = [r['know'] for r in rows if 'know' in r]
    print(d, 'games', len(rows), 'audited', sum(x['audited'] for x in k), 'errors', sum(x['errors'] for x in k),
          [e for x in k for e in x['examples']][:3])
" planner/runs/lockstep-knowledge-chk planner/runs/lockstep-knowledge-chk-r2 planner/runs/lockstep-knowledge-chk-r3
```

The run folders mirror the baseline's (lockstep-c84ff1b-chk: corpus-r1 and the three guest runs; -r2: corpus-r2; -r3:
corpus-r3-94fe402). Compare `summary.json` with the baseline's for identical play; `errors` must be 0. A smoke test on
this branch (30 synthetic games written from the Rust engine's own summaries, 1,713 segments) audited 11,574 moves with 0
errors, all games `ok`; the real corpora were not run here.

## Cost

Measured with knowledge_cost.rs, release build, Apple M-series laptop, 2,000 random Core games (257,086 moves) replayed
with the same moves, `apply` alone timed, fastest of five alternating runs; repeated three times:

| | off | on | overhead |
|---|---|---|---|
| `apply`, ns per move | 1,220-1,273 | 1,298-1,326 | +4% to +7% (about 55-85 ns per move) |
| the same after review round 1 (three runs) | 1,390-1,403 | 1,441-1,448 | +3.2% to +3.7% (about 45-52 ns per move) |

| unit cardnet_complete against its base (d01722c), `--profile planner`, alternating runs | 1,394-1,402 | base 1,452-1,467, this unit 1,446-1,472 | no difference measured (+3.5% to +5.1% on both) |

The two replays end in identical positions (the test asserts every fingerprint). The faceup-top check after every move
was about half of the first measured overhead (+9.5%); it now scans the board once per move against the database's
faceup-top cards, looked up once.

Per copy, at 9,320 positions sampled from the same games, both viewers each: `Game::clone` 0.82-0.97 µs,
`determinize` 1.30-1.37 µs, `redeal_known` 4.6-4.9 µs; after review round 1, `Game::clone` 0.93-1.03 µs,
`determinize` 1.35-1.38 µs, `redeal_known` 3.18-3.20 µs (the machine was slower on the round-1 runs, see `apply`
off). Unit cardnet_complete, against its base on the same machine and profile (`--profile planner`, alternating runs):
`redeal_known` 4.39-4.44 µs against 4.22-4.59 µs. Its Hall's condition runs over five zones but checks only the sets
within the union of the floats' zones, which is every set that can bind (a first version that checked all 31 cost about
0.4 µs more). planner-az's `search_redeal_with` isn't on this branch; it is a clone plus a sort and shuffle per side,
comparable to `determinize`. A `redeal_known` copy has tracking off, so a
search on it pays nothing per move.

## Corrections to the survey and the first design

- **reveal_look's taken card has a catalog flag.** The survey said whether a reveal_look take is revealed "is only in the
  card text". The catalog marks it: `reveal_take: true`, parsed into `RevealSpec.reveal_take` (lab.rs), on exactly the
  eight Core reveal_look cards whose text reveals the card taken: Focused Search, Charles Muntz - Obsessive Explorer,
  Héctor Rivera - Worldwide Sensation, Might Solve a Mystery, Never Too Far Apart, The Cold Never Bothered Me, Closet
  Door Portal, Powerline - World's Greatest Rock Star (each text checked: "You may reveal …"). This build reads it. The
  unmarked reveal_look cards (Develop Your Brain, Dig a Little Deeper, Intense Research, Kida - Crystal Scion, Priscilla,
  What Else Can I Do?, Pete - Ghost of Christmas Future, Bruno Madrigal - Oasis Oracle, Hen Wen's Visions, Cinderella -
  Unintentional Icon) don't reveal. reveal_search's found card (Don't Be Nervous, Christopher Robin - Hunny Sage) has no
  mark though both texts reveal it; it counts as unrevealed, as asked (knowing less).
- **Fairy Godmother's declined reveal is visible.** The survey said the engine doesn't record whether the reveal was
  declined; it does, at the moment it matters: `PT_REVEAL` is answered `Choose(1)` (reveal) or `Decline`. The look is
  recorded then (both, or its player alone).
- **Top or bottom is an action everyone sees.** Putting a looked-at card on the top or the bottom of a deck (RV_PLACE,
  LK_REST "either", reveal_look's `deck_either`) is a public action: the other player sees a card go under the deck, so
  the positions of the cards it knows there move with it. Only which card it is stays private. Choice independence (test
  4) therefore compares answers that look the same, the top-or-bottom flag included.
- **A faceup top during a look.** "A public faceup top counts as known to both whenever it is read or moved" holds except
  while a look at that deck is under way: rules 7.1.3 and Roz's text make the deck's top card faceup, and during a look
  the engine's top card is one of the looked-at cards, in the looking player's hands at the table. Granting it then was a
  leak (test 4 found it). The grant waits until the look is over, and a re-deal during a look re-deals that card.
  Knowing less: the card under the looked-at ones, which would be faceup at the table, isn't recorded.

### Review round 1 (November 21, 2026)

- **Roz: a stack put on top of a deck showed its facedown cards** (found by the independent review; its probe
  `probe_roz_top_deck_leaks_a_facedown_card` is the regression test
  `roz_does_not_reveal_a_facedown_card_put_on_top_with_its_stack`, extended to both orders). `top_deck` put the stack's
  cards on top one at a time (`put_top`), and the faceup-top grant ran before each insertion, so each card of the stack
  was granted as the "top" while the next one went over it: a card that went under Kevin facedown (Scrooge McDuck -
  Reformed Ebenezer, 8.4.2) became known to both players. The grant during the ordering (`ZS_ORDER`) also showed the
  owner's first pick before the order was done (the review's third probe); that card does end up the faceup top, so it
  was early rather than a leak. Fixed: cards that move onto or off a top together move without grants
  (`know_together`; the old top is seen once, before), an ordering is treated like a look until it ends, and the final
  top is seen once the move is over. Checked at every multi-card placement onto a deck's top (`dk_insert` and
  `put_top` loops, `order_block`) and every multi-card removal from one: `top_deck`, zone_transform to the top,
  `ramp_deck` and the engine-only looks are fixed; Scrooge's put-under-each (`PU_ORDER`, one card per pick) is treated
  like an ordering; a draw of several cards is one draw at a time (1.12.2), so each new top is seen; a mill is public;
  the looks' own moves were already covered; `put_bottom` loops put a faceup card first, which stays the top of an
  empty deck. The probe failed before the fix and passes after, as do the reviewer's three other probes.
- **The re-deal moved known hand and inkwell cards** (found while integrating `redeal_known` into the AZ pilot). Hand
  and inkwell facts were a multiset ("this zone holds at least these cards"), and the re-deal laid each hand and
  inkwell out with its known cards first. A move names a hand or inkwell index, so a copy could offer different moves
  than the game, and a search maps its moves back by equality. The suggested fix kept the multiset and put each known
  card at the lowest real index holding that card. That keeps the moves, but the copy then depends on where an unknown
  copy of the same card really is (a hand [X, X] where the viewer knows only one X), which breaks re-deal invariance
  (test 5). So hand and inkwell facts now have positions, like deck facts, and every known card stays at its real index,
  a kept hand card with its own discard trip. Round 1 also had a public departure remove the fact at its index only,
  since the move names the index; round 2 replaced that with the careful-opponent rule (below). Test 9 failed before
  the fix (6 decisions in 2,000 games) and passes after.
- **Stale slots.** A re-dealt copy kept the real cards in the slots past each hidden zone's length (a drawn card stays
  in the deck's array). No rule reads them, but whoever reads a copy could. The copy now zeroes them for hands, decks and
  inkwells. The piles' and `play_rest`'s are kept, because the loop key hashes them (see "Not in v1"); `fingerprint` is
  unchanged.

### Review round 2 (November 21, 2026)

- **The careful-opponent hand rule** (approved by Alex: "Yes, add it"). Round 1 let a public departure's index tell
  which copy left: a viewer who knew the copy of X a bounce put in a hand, and then saw the other, drawn copy of X
  played, still knew the bounced copy at its index. A player may rearrange their hand at any time (7.3.2), and a
  careful opponent does, so that viewer should know no X there. Now a fact at the index goes, else the fact naming X on
  the lowest other index, else (as before) one float for X (`KnowData::copy_left`), in hands and inkwells alike. A card
  shown where it is (`know_learn_at`, Rapunzel - Outgoing Artist) is learned only if no copy of it is known in that
  zone, for the same reason (the approved rule names departures; reveals were brought in line with it).
  Tested by `a_copy_played_from_a_hand_never_tells_which_copy_it_was` (it failed with round 1's rule) and test 10.

No disagreement with the rules was found in the design's table. Rules checked: 1.12.1, 2.2.2.1-2.2.2.3,
4.2.1.1-4.2.1.3, 4.2.3.1-4.2.3.2, 6.1.14.1, 7.1.3, 7.2.2, 7.2.3, 7.2.3.1, 7.3.2, 7.4.2.1, 7.5.4-7.5.6, 8.4.2.

## Not in v1: known limits (all knowing less, never more, unless noted)

- **Facedown cards under a permanent and facedown `play_rest` cards: built November 23, 2026** (unit cardnet_complete,
  "Facedown cards" above; it was v1's stretch goal). What is left knows less, never more: a player who doesn't own a
  facedown card it knew keeps only a float {DECK} when the card's stack goes into a deck (7.2.3.1, a careful owner
  orders facedown cards out of sight), and a pile leaving by a path no site annotated forgets its facedown cards (no
  Core path does). A facedown card nobody saw stays unknown to everyone, its owner included (8.4.2). The tests:
  knowledge_rows.rs `boost_carries_a_known_top_card_under`, `boost_of_an_unknown_card_widens_the_floats_on_that_deck`,
  `a_public_card_put_facedown_under_is_known_to_both_and_followed`, `cards_from_a_discard_put_facedown_under_are_known_to_both`,
  `a_known_facedown_card_put_into_a_deck_is_placed_by_its_owner_only`,
  `a_known_facedown_card_left_in_the_play_zone_is_remembered`, `the_redeal_keeps_known_facedown_cards_and_redeals_unseen_ones`;
  knowledge_random.rs `random_facedown_games_keep_every_fact_true_and_redeals_fit` (and `check_redeal`'s facedown
  checks in test 2); knowledge_observed.rs test 8 (compares the players who never saw the card); cardnet_book.rs
  `games_play_identically_with_knowledge_tracking_on_or_off`; the planner's tests/cardnet_obs.rs
  `row_remembered_facedown_cards` and `hidden_information_changes_nothing_with_facedown_cards`.
- **Merlin's Wand** ("Reveal 2 cards with the same name in your hand"): the engine records only the shared name, not
  which two cards, so nothing is learned.
- **A search's found card** (Don't Be Nervous, Christopher Robin - Hunny Sage): revealed by its text but unmarked in the
  catalog, so the other player doesn't learn it.
- **A faceup top during a look** is not recorded (see "Corrections"), nor during an ordering onto that deck or
  Scrooge's put-under-each, nor one that appears and disappears inside a single move with no deck change in between
  (Roz entering and leaving in the same move).
- **The careful-opponent hand rule** (Alex, November 21, 2026: "Yes, add it"; see "The model"). A player may rearrange
  their hand at any time (7.3.2), so hand and inkwell indices are used only so the search's moves line up with the real
  game's, never to tell which copy of a card left or was shown. A viewer therefore knows a little less than the
  engine's fixed hand order would allow: after a copy of X leaves, it knows one copy of X fewer even when the copy that
  left was one it didn't know.
- **The guest loader** (`from_visible`) has no history, so its positions start with no knowledge.
- **`Trail.snap` / `older` / `gone`** keep the real identities of cards that left a slot, facedown ones included. A rule
  that reads them inside a search copy reads real cards the re-deal moved. Already so before this unit; a leak through
  rules, not through the re-deal, and rare.
- **The engine's own non-lab look instructions** (`Frame::revealed`), which no Core card runs, aren't followed, and the
  re-deal doesn't touch the cards they hold.
- **A float's discard trip.** A hand card the viewer knows only as a float is re-dealt, and the dealt card has no
  discard trip (`hand_ser` 0), even when the real card has one (rare; the trips matter only to "this turn" discard
  counts, 6.1.6).
- **The loop key and facedown `play_rest` cards.** `loop_parts` (rule 6.1.10) hashes `play_rest`, facedown cards
  included, and the piles' slots past their lengths. A copy re-deals facedown `play_rest` cards, so in a turn where
  such a card exists and a free move repeats a position, a copy could offer a free move the game refuses. Not seen in
  tests 2 and 9. The fix belongs in `loop_parts` (count facedown `play_rest` cards by number, as it already does the
  other hidden cards), a rules key, so it was left alone here.
- **Lockstep resync** (`set_zone_cards`) drops, without counting, what no longer fits after it copies the Python
  engine's order; that is the harness changing the cards, not the engine following them.
- **Encoder leak (not knowledge, but the same rule):** the deck-aware encoder's `library_me` reads the real composition
  of the player's own deck. By elimination it shows which unseen cards went to the inkwell or facedown under a
  permanent. Fix it with the training run's encoder change: `library_me` should be the viewer's unknown pool (deck plus
  unseen inkwell and under cards). Python's encoder needs the same change for parity.
