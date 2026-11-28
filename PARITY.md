# Rust engine parity with the Python engine

The goal is to make this engine the project's main game engine (user's request, Nov 17).
The Python engine stays the reference until this one matches it. Where the two disagree,
the pinned official rules (`references/rules-2026-10.txt`) and card text decide
(`AGENTS.md`, "Rust engine, engine only").

## Checkpoints

1. **Same legal moves.** Done for what rebuilt positions can show (below).
2. **Same result for every move.** Both engines play the same recorded games from the
   first move and are compared after every step. In progress: 1,089 of 1,428 games are
   identical from start to finish (below). This also covers what checkpoint 1 can't see:
   turn history and timed effects. The latest numbers, for the merged build, are under
   "Merged-build checkpoints" at the end of this file.
3. **Callable from Python, and measured.** A C-ABI library and a ctypes wrapper. Not
   started.
4. **v4's turn search and board score in Rust,** with identical decisions. Not started.

## Checkpoint 1: legal moves (`planner/engine_check.py`)

Every decision of both players in 1,428 recorded games (114,132 decisions) is sent to this
engine's adapter with self-check on. The adapter rebuilds the position from what that player
can see and compares its legal moves with the Python engine's list.

| Run | Differences | Decisions with a difference |
|---|---|---|
| Engine as delivered (`engine-check-1`) | 716 | 684 (0.60%) |
| After the fixes below (`engine-check-3`) | 560 | 527 (0.46%) |

### Fixed (each pinned by a test in `crates/engine/tests/parity.rs` or `restrictions.rs`)

| Card | What was wrong | Fix |
|---|---|---|
| Boo - In Disguise | "Can't be challenged while you have an exerted Sulley" applied always: `lab_forbids` never checked a restriction's condition | Check `st.cond` as every other static does |
| Next Stop, Olympus | "If you have a character with 5 ¤ or more" counted every character: a count's `stat_test` (a sibling of its filter) was dropped | `parse_count_filt` folds `stat_test` into the count's filter |
| Pongo - Determined Father, Rapunzel - Escaping the Tower | "You may pay 2 ⬡ to …" and "you may discard a card to …" were treated as costs of using the ability | They are paid while the effect resolves; if impossible the effect does nothing (rules 6.1.4.1, 6.1.5.1). Only costs before the dash (Jasmine - Fearless Princess) are required. An unaffordable "pay?" step now offers only "decline", as the Python engine does |
| Scar - Eerily Prepared | At most 4 cards could be under a permanent (Boost, Shift stacks) | `MAX_UNDER = 16`, used everywhere the literal 4 was |
| Miguel Rivera - Street Musician; Sing Together | Singer granted by card text was ignored; a Singer below the cost replaced the cost; Sing Together summed printed costs | `sing_value` = max(cost, Singer from print, card text or this turn), also summed by Sing Together, as the Python engine's `singing_value` |

Two existing tests asserted the old Pongo and Rapunzel behaviour and were corrected.
`every_static_restriction_is_honored` now covers only unconditional restrictions. Its stand-in
attacker and target skip cards with conditional ones.

### Remaining differences: not rules bugs, visibility gaps of the check

Each one was checked against the Python engine's own state. These come from rebuilding a
position from what one player can see:

- **Turn history** the position doesn't carry:
  - once-per-turn abilities already used this turn (Rapunzel - Escaping the Tower 201,
    HeiHei - At the Crosswalk 171, Pongo 72, Angel - Experiment 624 40);
  - "unless you got an ink drop this turn" (Baloo - Delivery Pilot 63).
- **Timed effects the protocol doesn't export:**
  - an opponent's "can't play actions or items" (Rafiki's Bakora Staff, Focused Search,
    Under the Sea, Wipe Out!; for example a timed `play_forbidden` row until turn 11);
  - Attack of the Vine!'s "can challenge ready characters this turn" (The Headless
    Horseman - Cursed Rider).

Checkpoint 2 doesn't rebuild positions, so these disappear there unless they're real.

### Rules question, resolved November 17

- **Sing Together and Singer.** Singer counts. Singer N lets a character pay "the alternate
  cost of a song card as though they had cost N instead of their normal ink cost" (8.11.1),
  only to sing songs and only while playing a card (8.11.2). Sing Together is an alternate
  cost of a song card (8.12.1), and 8.12.2 doesn't cancel the substitution. One character
  alone can pay Sing Together when its singing value reaches N ("one or more", 8.12.1). Both
  engines already did this; `sing_together_adds_singing_values` and
  `one_character_alone_can_pay_sing_together` pin it. (Raised by the user with the rules
  text; checked against `references/rules-2026-10.txt`.)

### Known limits to test in checkpoint 2

- A single effect stops after 80 interpreter steps (`run_lab`), and there is a recursion
  guard (`recurse_enter`). A long effect could be cut short without notice.
- Fixed capacities: 40 permanents, 32 waiting abilities, 8 cost reductions, 24 referee effects,
  16 quoted payments, 32 once-per-turn records, 60 cards per zone.
- Resist granted by card text is now counted (`lab_aura_sum`); for our cards the native
  `StaticFx` list is empty, so nothing is counted twice. Challenger granted by card text still
  needs the same treatment where challenges compute strength.
- Sing Together structure: the Python engine starts singing, then picks singers one at a time.
  This engine starts singing too (`How::Together`), then picks the whole group in one choice
  (`Pending::Singers`). Every group whose total is enough is offered, extra singers included
  (8.12.1, 8.12.2), up to a move list's worth (512): a rules gap with 10 or more ready singers,
  where more groups can qualify (docs/RULES-CHECK-2026-11-17.md B38; the exact fix is Python's
  one-singer-at-a-time choice). A play instruction (Kristoff's Lute, Dash
  Parr - Super Fast) lists the same groups as options (`sing_masks`), each sung with Sing
  Together, as play_rules.py `_instruction_songs` does; until Nov 18 it listed only the smallest
  groups and sang a lone singer's group without Sing Together.

## Checkpoint 2: same result for every move (`planner/lockstep.py`, `src/bin/lockstep.rs`)

The Python side replays each recorded game and cuts it into segments: one free main-phase
move (ink, play, quest, challenge, move, activate, boost, sing, end) plus every choice and
triggered ability that followed it. After each segment it describes the position
(`summary`: lore, ink, both decks in order, hands, discards, inkwells, and every permanent's
ready/dry state, damage, location, cards under it and current strength, willpower and lore).
The Rust program starts from the same opening (`Game::from_setup`: both decks in order, both
hands after mulligans, the starting player), and for each segment tries every way of
finishing it in this engine. The segment passes if one of them ends in the same position.
Comparing results instead of moves means the two engines may split the same work into
different choices. Where the Python engine shuffled or chose at random, deck, hand and discard
are compared as one pool per player and this engine then takes the Python order. Only
characters are compared for dryness (items and locations act at once, rules 4.4.2,
5.1.1.11-5.1.1.12). A game stops at its first difference, because later positions would no
longer be comparable.

    python3 -B -m planner.lockstep --runs planner/runs/guest-grok4-v4-20261117 \
        planner/runs/guest-grok2-v4-20261117 planner/runs/guest-grok-judge --out planner/runs/lockstep-1
    LOCKSTEP_DEBUG=1 …   # also lists every way this engine tried to finish the failing segment

All 1,428 games take about 15 seconds.

| Run | Games identical start to end | Segments matched before each game's first difference |
|---|---|---|
| First run | 162 of 1,428 | 43,989 of 94,761 |
| Start-of-turn fix (`lockstep-1`) | 174 | 44,751 (median game 43%, first difference around turn 8) |
| Look/reveal family ported | 277 | 50,994 |
| Conditions, quantities, entry rules, Support | 419 | 59,506 |
| Discard for damage, zone moves, optional player choice, Boost events | 512 | 63,750 |
| Location tests, quantity discounts, Resist from text, discard payment (`lockstep-2`) | 582 | 67,134 (median game 79%, first difference around turn 10) |
| Play rules, recover choice | 613 | 68,960 |
| Opponent choices, event-linked banish, temporary triggers, trigger requirements | 719 | 72,268 |
| Heal and move-damage amounts | 764 | 73,994 |
| Activation discard cost, conditions at resolution, shuffle-in, banish-to-draw, granted Support, history scoped to the turn | 857 | 77,139 |
| Free moves, source-under, keyword tests on numbers, card filters, computed draws | 899 | 78,938 |
| History event fix, rule classifications, timed restrictions, zone transforms | 981 | 81,526 |
| One discard announcement, victim type, "this card" after leaving play, refusal draw, damage payment, group move, "another" recover (`lockstep-3`) | **1,089** | **84,691** (median game identical, first difference around turn 11) |

### Every card, and both directions (November 17, evening)

The recorded games use a few decks and reach only 391 of the 1,227 cards. `planner/trace_corpus.py`
records games from random legal decks (one or two inks, `search.random_deck`), random mulligans and
pilots that mix the transparent baseline with uniformly random moves (so optional effects get
declined, odd targets chosen and turns ended early). `planner/runs/corpus-1` holds 10,000 such
games: every card is in some deck and every card is played at least 3 times (median 106). Nothing
in it learns or selects anything; it only tests the engines.

The comparison now also checks the other direction. At every free-move point both engines list
the moves they offer, as `kind|card|source|target` (`option` in `planner/lockstep.py` and in
`src/bin/lockstep.rs`), and the sets must be equal: "python only" is a legal move this engine
lacks, "rust only" a move it allows that Python does not. Plays through permissions count as free
moves (`play_rule`, with the zone they come from), and so do Shift variants (`shift_variant`).
Choices inside a segment are still compared by their results only.

Fixing ran as rounds: the differences are grouped by the card or mechanism behind them, one
agent per group works in its own copy of `engine-rs` with a 1,000-game regression sample that
must not get worse, and the fixes are merged by hand (several groups turned out to share a
mechanism, so duplicate implementations were dropped in favour of one).

| Run (11,428 games: `corpus-1` and the recorded games) | Games identical start to end | Segments matched before each game's first difference |
|---|---|---|
| Card names as our catalog spells them, offered-moves check (`lockstep-c2`) | 5,502 | 560,884 of 755,789 |
| Play permissions, ink-drop choices, random discards, first fixes of round 1 | 6,744 | 612,198 |
| Round 1 merged | **8,312** | **671,032** |

### What the card-effect interpreter got wrong, and what is fixed

Our catalog uses 120 kinds of operation and 20 kinds of static ability. This engine reads the
same programs, but ran many of them through generic routines that dropped their details. The
port replaces those routines with the Python engine's logic, family by family, most frequent
first, using this comparison as the test. The engine's core (turn steps, ink, costs, questing,
challenges, keywords) held up much better. Each fix below is pinned by a test in
`tests/lockstep_fixes.rs` or shown by the comparison counts above.

| Area | Python engine (reference) | This engine before | Now |
|---|---|---|---|
| Start of turn | "At the start of your turn" fires once (3.2.1.4) | Once per permanent the player had | Fixed |
| Look/reveal (`look`, `reveal_top`, `reveal_look`, `reveal_many`, `reveal_both`, `reveal_hand`, `reveal_search`, `reveal_name`, `reveal_partition`, `reveal_inkwell`, `reveal_name_pair`; 77 uses) | Cards stay in the deck while looked at; filters, "highest cost", one on top, top or bottom, both players, search, name a card | One routine: top cards out, one to hand, rest to the bottom | Ported (`src/lab_reveal.rs`) |
| Card filters on cards outside play | Any-of, type, classification, keyword, colour, exact/min/max cost, printed names, not-type | Type, class, name, max cost, song | Ported (`CardMatch`; printed names now exported from our catalog) |
| Entry rules | "Enters play with N damage", opposing entry damage (Lady Tremaine), entry reward only when chosen (Merida) | Damage ignored; reward always given | Fixed (`apply_entry`) |
| "Has a card under it", cards-under counts | Shift and Boost cards both | Shift only | Fixed |
| "Highest cost" (Duchess) | Highest over every character in play | The owner's characters only | Fixed |
| Event filters | "Pay 2 or less" (Jessie); action plays announced; filters on played actions | Parsed, never checked; actions never announced | Fixed |
| Inkwell, Boost and "put under" events | Announced | Never announced | Fixed (inking, ramp from reveals, Boost) |
| Milling | Enters the discard, not "discarded" | Also announced as discarded | Fixed |
| Quantities in stat changes | "+¤ equal to their ⛉" (Ranger Team-Up) | The quantity's id added as a number (+25) | Fixed; target quantities read the chosen character |
| Support | Kept on every card with the keyword | Lost when another ability didn't compile natively (Judy Hopps) | Fixed |
| "Each player may draw" (`player_draw`) | A choice per player; active/non-active sides | Drew with no choice; "non-active" read as own | Ported |
| Discard to deal damage, discard payment | Choose the card, discard it, then the damage or bonus | Damage without discarding; bonus never ran | Ported |
| `zone_card`, `zone_source_move` (Broken Pod, Kevin) | Choose the zone owner and card; top or bottom of the deck in the chosen order | First matching card to hand; moved to hand | Ported |
| `choice_optional_player` (Laugh Canister) | The named player may accept | Always done | Ported |
| "N or more", nested stat filters | Inclusive; a selector's inner filter keeps its stat test | "more" meant strictly more; inner stat dropped | Fixed |
| Location tests | "At a location" and "at this location" differ; counts "here" | Merged into one flag nothing checked | Fixed |
| Discounts that count (Jumba Jookiba, Gramma Tala) | "1 less for each …" | Fixed amount only | Fixed |
| Resist from card text (Edgar Balthazar) | Adds to printed Resist | Ignored | Fixed |
| A rule's own "type" (Russell: +1 ¤ to characters at locations) | Narrows the rule | Ignored; also reached items and locations | Fixed |
| Play rules (`playrule_instruction`, `play_free`; Metamorphosis, Circle of Life) | Every legal way to play a matching card from hand, discard or deck top, free or paid, shift included | Played the first matching card from hand | Ported: this engine's own play rules list the ways, on a copy with the card moved to hand |
| `recover` | Choose which matching card returns; "another" excludes the source's own card (Alien) | First match to hand | Ported |
| Opponent choices (`player_choose`, `choose_group`; Sid Phillips) | The named player picks one (or up to N) from their side | The inner steps ran on every target | Ported |
| Event-linked banish (`linked_event_card`; Boo - Energetic Child) | Banish the other character of the triggering challenge | Nothing | Ported |
| Trigger requirements (`subject_stat`, `subject_state`, `other_requirements`, `other_type`, `victim_type`, `not_type`) | Checked | Parsed or ignored, never checked (Russell's lore, Pluto - Steel Champion on a location) | Fixed |
| Temporary triggers (`spawn_trigger`; Next Stop, Olympus, Medallion Weights) | A triggered ability for the rest of the turn, tied to the chosen character, once if so | Played a card from hand | Ported (a small table in `Trail`, expiring with "this turn") |
| Heal amounts, moving damage (Antonio Madrigal, Belle - Accomplished Mystic) | Choose any amount up to the number; move from one character to another | Always the maximum; moving only removed damage | Ported |
| Activated abilities | "Choose and discard a card —" is paid; the condition is checked when it resolves (Absorbing Bloom) | Discard never paid; condition never checked | Fixed (conditions now checked at resolution for every ability, as in Python) |
| Shuffle-in, banish-to-draw (`linked_shuffle`, `linked_banish_draw`; Genie, Time to Go!) | Done | Nothing | Ported |
| Support granted by card text (Nick Wilde - Providing Backup) | Counts like printed Support | Never fired | Fixed |
| Turn history ("this turn" conditions and counts) | This turn's events only | The last 64 events across turns; "played" (event 0) also meant "any event" | Fixed |
| Free moves, moving under (`move_free`, `move_group`, `zone_source_under`; Hyperia City Express, Roxanne - Concert Lover, Roo) | Choose the character(s) and location / host | Nothing, or a deck card put under | Ported |
| Keyword tests | Current keywords, numbered ones included (Singer, Challenger, Resist, Boost) | Only on/off keywords | Fixed |
| Draws of a computed number, lore lost (Scrooge McDuck - Ebenezer Scrooge) | 0 is possible; lore actually lost | At least 1; lore lost was 0 | Fixed |
| A rule's own classification (Hundred Acre Wood: "Hunny characters") | Narrows the rule | Ignored | Fixed |
| Timed restrictions (Tía Victoria, Chief Bogo, Cower Before Me!; 24 uses) | Last until the start of your next turn, during their next turn, or their next ready step | All ended with the current turn; "can't ready" was dropped | Fixed (timed rows; "can't ready" skips the next ready) |
| `zone_transform` (Jiminy Cricket, Ellie Fredricksen) | Pick up to N cards from hand or discard (or "this card") and move them together | Acted on cards in play | Ported (the forms with `played_this_turn`, `minimum_stat`, `destination_if`, `chooser_side`, `fallback_banish_source`, or "that card" keep the old code) |
| Cards entering a discard | Every card is announced (Lyle Tiberius Rourke counts them) | Announced from a few paths only | Fixed (announced once, in `push_discard`, with its card) |
| `choice_refusal_draw` (Hades - Looking for a Deal), `damage_payment` (The Robot Queen) | The opponent chooses to bottom the card or let you draw; pay, banish the item, deal the damage. The character is chosen once (`choice_refusal_target`; `damage_choices` with the payment), never an opposing one with Ward (8.15.1); The Robot Queen's "may" is only no when the payment can't be made (6.1.4.1) | Nothing; damage only; later the character was asked twice and the second step offered opposing Ward characters | Ported; one pick, Ward excluded (round 5 review) |
| Card names | Our catalog's spelling ("Let It Go", "Can't Hold It Back Anymore") | Two names spelled with other capitals | Fixed (names come from our catalog) |
| Stat auras with conditions (Monterey Jack - Hypnotized by Cheese) | Only rules that change the stat are evaluated | Every rule's condition evaluated, which counted characters by willpower while computing willpower: endless recursion | Fixed |
| Play permissions (`play_rule`: The Horned King, Remember Me, Pudge, Club Door, Buzz's Arm, Hand-in-the-Box) | Free moves to play from the discard or for free, entering exerted, name locks | No such moves; Remember Me played a hand card | Ported (`Move::PlayRule`); plays from under an item and `self_shift_free_cost` (FOOLS!) followed: FOOLS! from the hand b661c12, from the discard or under an item 6cab9f2, through play instructions 9016d53 (A36); a card's own free rule through a permission 0943c9a (N2) |
| Paying with ink drops | The player chooses how many drops to spend (rule 1.13.1.2); "drop removed" events (Madam Mim); "played with a drop" | Drops always spent first; no events; condition always false | Fixed (`Pending::Drops` when more than one split pays a move; inside an ability each split is its own move: "you may pay N ⬡" `Choose(1 + drops)`, "unless their player pays" `Choose(drops)`, The Robot Queen `Choose(target \| drops << 8)`, a paid play instruction one option per split) |
| "Unless their player pays" (`choice_unless_pay`: Source of the Vine) | The event's player pays in full or lets the effect happen | Effect always happened; payment never offered | Fixed (`UP_PAY` stage, the payer chooses) |
| Costs that deal damage (Shere Khan - Fierce and Furious) | Dealt as the ability is activated; not offered while the character can't be dealt damage | Never dealt | Fixed (`cost_extra` 4, `cost_amt`) |
| Random discards (The Headless Horseman, Dangerous Plan) | At random; each player 3 for the Horseman; damage per action discarded | The player chose one card; no damage | Fixed (random; the comparison passes Python's picks as a hint) |
| `play_unless` (Clawhauser, Escape Plan) | The card can't be played unless the condition holds | Ignored | Fixed |
| Action taxes (RC - Remote-Controlled Car) | Questing and challenging cost 1 ink | Ignored | Fixed |
| Opponent discards, discard-or-banish (Shere Khan, Meeko, Containment Unit) | The named player chooses | Approximations | Ported |
| `permissions` on statics (Dash Parr - Lava Runner: quest while drying) | Applied | Ignored | Fixed (partly) |
| Rule-modifier restrictions (Mor'du) | Their own key | Mixed with the card's own restrictions | Fixed |
| `ref: last_target` (Dinner Bell, Scar, Fragile as a Flower) | The previous op's target, or nothing | The ability's source | Fixed |
| Payment modifiers with a filter (Belle - Inventive Engineer, Mrs. Incredible) | Only matching cards, Shift only when so marked | Any card | Fixed |
| `refill_hand` (Demona, Goliath, Search for Clues) | Counts frozen at the start; draw up to or choose and discard down to | Drew to 7 | Ported |
| Counts "with a card under them" (Lena Sabrewing, Webby, Flintheart) | Only those with cards under; Boost cards count | Every permanent | Fixed |
| `damage_all` (Don Karnage) | Each opposing character | Every character | Fixed |
| A rule's state ("exerted", "damaged") | Limits the rule | Ignored | Fixed |
| Hand inkable (Madam Mim - Hummingbird) | Any card in hand can be inked | Ignored | Fixed |
| Shift observers (Ming Lee - Overprotective Parent) | The covered card sees the Shift onto it; `shifted_onto` listeners | Fired on every play | Fixed |
| Capped ready step (Marshmallow) | The player picks which characters ready | Ignored | Ported (`Pending::ReadyCap`) |
| Grants while the source is in play (The Magic Feather, Containment Unit) | Last while the source stays | Ended with the turn | Fixed |
| Listener keys (round 5, listen-fields): `alternatives`, `ordinal`, `origin_zone`/`detail_equals`, `defending`, `by_owner`, `choosing_source_types`, `damage_source_owner`, `by_source` | Every key tested (events.py `event_matches`, event_patterns.py `matches_extra_event`); floating abilities the same way | Dropped: Héctor Rivera fired on any quest, Mamá Coco on any discard, Lester when challenging | Fixed |
| Events Rust never announced: "chosen" for a plain target pick, "support_chosen", the discard batch ("cards_discard_entered") | `record_chosen`; Support's pick; one batch per `_to_discard` with its origin | Missing (Flynn Rider, Tod, Rapunzel - Ready for Adventure never fired) | Fixed |
| Target requirement (John Smith - Undaunted Protector) | Every choice an opponent makes for an action or ability offers only him while he is a legal choice (target_rules.py: `filter_required_targets` for one card, `required_group_choices` for "up to N"); `move_damage` first keeps the origins with another destination (1.9.2.4), then applies it to the origins and to each origin's destinations | Every target offered | Fixed (`required_ids`, `filter_required`, `required_group_choices`): single picks, both `move_damage` choices, `choose_group`/`player_choose`, damage groups, The Robot Queen's payment, Hades - Looking for a Deal, Rapunzel - Outgoing Artist, Support. Not needed: movement and zone picks (their pools are the chooser's own cards). Not ported: The Leviathan - Guardian of Atlantis (`damage_banish_group` is still approximated without a choice) |
| Roo - Little Helper (`zone_source_under`): one choice | One pick in the op's own stage (`ZSU_TARGET`), one "chosen" | Asked twice (a generic target pick, then the op's own), "chosen" announced twice | Fixed (`ensure_target` leaves it to its own stage, as it does Hades - Looking for a Deal's and The Robot Queen's: see the `choice_refusal_draw` / `damage_payment` row) |
| "chosen" from movement and under-pile picks | `record_chosen` at every pick (movement_rules.py `resume_movement`, zone_rules.py `resume_zone`; rule 1.7.3) | Never announced (Tod - Knows All the Tricks didn't ready when Touch the Sky or Hyperia City Express moved him) | Fixed (move_free, move_group, move_many, zone_source_under; a named `location_reference` is no choice) |
| This turn's history | Unbounded, emptied as each turn starts; rows name the card (`uid`) | A 128-row ring matched by slot; not part of `fingerprint` | A `Vec` emptied at turn start; rows carry the card's and location's `Perm::seq`; `trail_key` includes this turn's rows (as a set) |

### Still open (after round 1 of the card-coverage comparison)

- **3,116 of 11,428 games** still differ somewhere (`lockstep-c4`), in about 1,900 groups; round 2
  (16 groups by mechanism: Shift variants, Sing Together, challenge/quest/move/ink/play legality,
  zone transforms, inkwell, cards under, playing the top card, continuous statics, linked effects,
  damage, returns, lore, zone moves, costs) is in progress.
- **Choices inside a move.** The outcome-set check (`--outcomes`) compares every position each
  engine can reach after the same free move. On 25,446 sampled segments, 583 had positions only
  this engine reaches (it offers a choice Python doesn't: Mamá Imelda, Sprout, Chip, Honey Lemon,
  The Queen - Conceited Ruler, ...) and 242 positions only Python reaches.
- **Not ported yet:** nothing from this list. "Played" for a Duo/Combo Shift play is announced on main (game.rs
  `duo_enter`: EV_PLAYED and the "played" observers, at the chosen position since A34). Playing from under an item
  (The Black Cauldron) and `self_shift_free_cost` (Maleficent & Diablo) are ported since (A36, round 10); a two-base
  Shift through a discard or under-a-card permission is offered since engine 3504a16 (known issue A49, after the freeze).
- **Choice structure.** Several stages list moves in a different order or split a Python choice
  into two steps (ink-drop splits are a follow-up choice here, a separate move in Python). Results
  match; a move-list encoding for training should be defined once checkpoint 2 is done.

## Card data

`data/executable.min.json` is regenerated from the project's catalog by
`tools/export_cards.py`. It is the catalog minus `source_text`, `ontology_effect` and `ruling`,
in the same card order, plus each card's `printed_names` (the names "named …" filters test). Run
`--check` after any catalog change.

Printed stats, ink colours, classifications and costs come from this engine's own
`data/cards.json` (LorcanaJSON). Checked November 17 against our catalog for all 1,227 cards:
they match, except that 11 cards name a Shift variant differently ("Combo Shift", "Temporary
Shift", "[Classification] Shift"). Keyword tests on cards outside play now read our catalog's
keywords. To remove the second source entirely, export the printed fields too.

## Merged-build checkpoints

Alex asked for one merged, tested build before each new round of fixes. These are build checkpoints; the numbered "Checkpoints" at the top of this file are parity milestones.

### Round 12, 2026-11-20: engine `4b58d01`, lab `03b4761`

The last named Core defects, each reviewed independently, stacked on engine `f85f98a` / lab `0b455c5` and checked together once: a09_mode_source_left (A09's residual, both engines), a51_cauldron_identity (A51, Python), d07_cheap_limits (D07: u16 bag, referee and payment counters, the discount table, loud stops), d10_latents (D10's latent loader items), play_instruction_latents (D18, D19 and D20, whose float-source question is now open question B31), event_latents (D17, D23), d13_residuals (D13's residuals; new open question B30), timing_latents (D15, D21, D22), d05_part3_d16 (D16 and D05 part (3) sites 1-6), b29_this_character_stack (open question B29) and second_base_follow (a Duo or Combo Shift's second base). B26 and B29 are implemented as interim readings, not rulings (`docs/RULES-DECISIONS.md` section 26); the dispositions of A38, D07, D09, D10 part 5, D12 and D24 changed no engine code. `Game::fingerprint` values change for nearly every position (readied rows, named history rows, float source seqs), and comparisons should tell semantic equivalence apart from exact encoder or action-index equality (Rust's hand order, D12, and its single two-base Duo stacking order, D26, differ from Python's by index, not by result). `docs/known-issues.json` gives each status and the new items.

- **Tests (one combined check on engine `4b58d01`, lab `03b4761`):** `cargo test --release --offline` 949 passed, 0 failed, no warnings (one test-only commit came after it: fix_second_base_follow's granted-Support test); the Python suite ran 3,163 tests, OK (skipped=3: test_rust_learning's end-to-end class, which runs only with PLANNER_RUST_E2E=1).
- **Lockstep against the frozen `d158514` runs** (planner/runs/lockstep-4b58d01-chk, -chk-r2, -chk-r3): corpus-r1 with the three guest runs (11,428 games) 0 WORSE, 0 better (9,571 ok, 13 diverged, 1,844 python_error; 18,927 outcome checks compared, 0 one-sided); corpus-r2 (10,000 games) 0 WORSE, 0 better (8,451 ok, 11 diverged, 1,538 python_error; 16,725 compared, 0 one-sided); the freeze's fresh corpus-r3-94fe402 (10,000 games) 0 WORSE, 1 better: c04810, A50's fix at `f85f98a` (9,996 ok, 4 diverged, the same four harness limits; 19,784 compared, 0 one-sided). The game counts are identical to the `f85f98a` check: no recorded game reaches a behaviour this round changed.
- **After the handover, A53** (a Duo or Combo Shift onto the challenging character mid-challenge, as the second base) is fixed at engine `aa93eb0`, with a second combined check on engine `aa93eb0` / lab `ad0baad`: `cargo test --release --offline` 954 passed, 0 failed, no warnings; the Python suite 3,163 tests, OK (skipped=3); lockstep against the frozen `d158514` runs 0 WORSE on corpus-r1 (11,428 games), corpus-r2 (10,000) and corpus-r3-94fe402 (10,000), with the same game counts as above and c04810 the one better game (planner/runs/lockstep-aa93eb0-chk, -chk-r2, -chk-r3).

### After the freeze, 2026-11-19: engine `f5c7a23`, lab `f0606d1`

The four Core bugs left open at the freeze, fixed after an independent review each and one combined check on the final version (planner/runs/lockstep-1e42a8f-chk, -chk-r2 and -chk-r3, run on engine 1e42a8f, which has the same code as f5c7a23 (the final D05 commit only adds test points), and lab f0606d1): A50 (engine `cff77af`), A49 (engine `3504a16`), D05 parts (1) and (2) (engine `f5c7a23`) and D24's Python half (lab `f0606d1`). `docs/known-issues.json` has each status, and the new items A51 (Python) and B28 (an open question).

- **Tests:** `cargo test --release --offline` 853 passed, 0 failed, no warnings (with the D05 test points added after it: fix_d05_occupancy_reads 11 passed); the Python suite ran 3,116 tests, OK (skipped=3: test_rust_learning's end-to-end class, which runs only with PLANNER_RUST_E2E=1).
- **Lockstep against the frozen `d158514` runs:** corpus-r1 with the three guest runs (11,428 games) 0 WORSE, 0 better (9,571 ok, 13 diverged, 1,844 python_error; 18,927 outcome checks compared, 0 one-sided); corpus-r2 (10,000 games) 0 WORSE, 0 better (8,451 ok, 11 diverged, 1,538 python_error; 16,725 compared, 0 one-sided); the freeze's fresh corpus-r3-94fe402 (10,000 games, reused) 0 WORSE, 1 better: c04810 (9,996 ok, 4 diverged, the same four harness limits; 19,784 compared, 0 one-sided, down from 1).

### Round 10 rules fixes, 2026-11-19: engine `41468d8`, lab `b5b6c89`

Not a build checkpoint: the round-10 rules units, each merged on its own after review, its focused tests, the full `cargo test` and Python suite, and lockstep on both corpora. `docs/known-issues.json` gives each issue's status on this main, with its engine and lab commits; `docs/RULES-DECISIONS.md` gives each decision's status and adds sections 18 to 25.

- **Fixed in this round** (every unit merged by 13:43Z): A01-A48 (A09 except a `self_op` mode after its source left play; A38 in part: determinize and the loader, `observe()` still leaves out a public deck top), B01, B07 and B11 (decided by the rules text), D01-D04, D06, D08, D11, D14, F02-F04, N1, N2; in part D05, D07, D10 (part 5's first step: the loader refuses a mid-resolution message and the self-check reports every skip), D13 (items 1-9; open questions B22 and B23 and the residuals remain) and N3 (the quote half). Still open: A49 (found this round), the rest of A38, D05, D07, D10, D13 and N3, the latent items D15-D23, and D24 (what a player sees while deciding about an unrevealed card: Python's Fairy Godmother - Magical Benefactor case is on a reachable Core path); docs/known-issues.json lists every open item and open question. The first docs pass covered the units merged by 07:54Z (engine `0d97bd6`); this section is brought to the round's last merge.
- **Tests at `41468d8` / `b5b6c89`:** `cargo test --release --offline` 834 passed, 0 failed, no warnings; the Python suite ran 3,103 tests, OK (skipped=1) (at `0d97bd6`: 759 and 3,080).
- **Lockstep at `41468d8` / `b5b6c89`** (`planner/runs/lockstep-41468d8[-r2]`; at `0d97bd6` they were 9,748 / 4 / 1,676 and 8,611 / 3 / 1,386, at the round's baseline `2b44b04` 11,166 / 2 / 260 and 9,921 / 5 / 74):

| Run | ok | diverged | python_error | outcome checks: compared, one-sided | replayed as recorded |
|---|---|---|---|---|---|
| corpus-r1 plus the three guest runs (11,428 games) | 9,571 | 13 | 1,844 | 18,927, 0 | 175 |
| corpus-r2 (10,000 games) | 8,451 | 11 | 1,538 | 16,725, 0 | 152 |

- **Games that now replay to the end:** corpus-r1/c01264 (F03, A13); corpus-r2/c00190 (F04, A41: no one-sided outcome check); corpus-r1/c00444, c02460, c07206, c07231, c08476 and corpus-r2/c06435, c06876, c07651, c09408 (F02, A07: every bottom order is offered, so their Python-only positions are gone).
- **Games that became python_error by a rules correction** (the recording was made under the old behaviour; each run's `worse-explained.txt` names every game): A09's "choose one" modes 296 / 275 (port-A09) and 367 / 367 (choose_one_modes_residue); A11 and A12 (decision 6) 216 / 217; A17 (current printings) 313 / 232; A08 (Mamá Imelda) 132 / 135; A21 49 / 36; A19 7 / 15; A04 (Bruno's naming) 4 / 10; A01 4 / 4; A31 4 / 2; A18 2 / 0; A23 1 / 0; A20 0 / 1; D04 (c) 0 / 1; A05 and A06 22 / 17; B11 (a declined "you may reveal", `24bf7c6` / `6e038f1`) 168 / 152, corpus-r1/c01762 among them (r1 run / corpus-r2). Known issue F09 keeps this list.
- **Games that became diverged:** corpus-r1/c08942, where Sing Together's singers chosen one at a time (D06, `2607b11`) add a stage and the settle search exhausts `BUDGET` 60,000 (it replays at 200,000: `lockstep-0d97bd6/budget-check-c08942`); corpus-r1/c01762, recorded under A01's old program (p0 has 19 lore at the record's last move, not 20), until B11's correction made it python_error; and 10 games of the r1 run and 8 of corpus-r2 that won by the Set step's location lore before its bag (D13 item 2, `5fb8ce4` / `6e9fb39`): the corrected Python waits at the bag's first 'resolve', which the recording never made, while Rust resolves it and wins; every continuation the corrected Python allows is ok in Rust (28 of 28; known issue F10). The other diverged games are the budget's (F01).
- **Harness:** planner/lockstep.py replays a trace that answered A43's old "may" before its "if" as recorded (per-game `replay: may_before_if`; `replayed_as_recorded` in summary.json). The resync after a random step keeps discard serials (`disc_replace`, `98f15a7`; `bdf0241`), so a waiting ability keeps its card across a resync.
- **Where the engines now agree** (each was a difference or a gap in this file's tables): the Temporary Shift's end-of-turn removal is a healed event in Rust (A24) and Rust makes one return per Temporary card (A39); `Pred::UniqueName` and `Pred::NameInDiscard` compare names as Python's `pr_unique_event_name` and `pr_event_name_in_discard` do, checked as the ability resolves (A02, A03); a declined revealed card takes "Otherwise" (A11, A12); a choose_group's lone banish is one `banish_together` / `remove_batch` (A41; a non-choosing group, or another leave-play inner op, still runs one card at a time); Support after its supporter left play adds its last-known ¤, and a card that took its place is "another" character (A42); at Pending::MoveDiscount a move that costs 0 has only Choose(0) (A28); `rc_pool`'s "another" leaves out the source by its discard serial (D03); Morph takes every Shift variant (A35); the guest self-check keys a Shift onto an exerted card as one move (D14); a card's limited uses are keyed by a per-card identity, `Trail::lim_top` (a new one each time a card is put into its place or shifted on top, which no other card has; an ability keeps its card's identity from when it is put in the bag or starts resolving), which matches Python's `limit_key` (uid, instance, effect) (D01, D02 part 1); a Temporary card that returns alone over a facedown pile card leaves the pile in the Play zone (`Player::play_rest`, as Python's `s.limbo` entries with zone "play"; A48); The Leviathan - Guardian of Atlantis' IT'S A MACHINE! is a choice within its ¤ budget, no longer `DamageBanishGroup`'s 1 damage to every opposing character (A25); a two-base Duo or Combo Shift's second base passes its floats and singing bonus to the stack (D02 parts 2 and 3); "them" after a Temporary return is never the uncovered card (A46, both engines). Since A44 the export carries each program's `effect_chooses`. A play instruction can now offer FOOLS! (new PR_CHOICE options, then a mid-effect Pending::ShiftCost; A36), Sing Together as one option (D06), and a card's own "for free" rule (more PR_CHOICE options after the existing ones; A47).
- **New mid-effect decisions in Rust** (lockstep's settle explores them; Python offers the same outcomes, sometimes in another order, so nothing should map them by index): IT'S A MACHINE!'s picks, a series of Pending::Look Choose(slot) / Decline (stage BB_CHOICE; Rust offers slot order, Python uid order, the reachable sets are the same; A25); People Gonna Come Here's singer move, Choose(1) = move then Decline (stage PR_SINGER_MOVE; Python lists move False then True; A32); a two-base Shift onto bases at different positions, Pending::DuoAt Choose(255) for no location, then the locations, with the stack at no location until the answer (A34). The Set step now resolves its first bag ability before a location-lore win in both engines (D13 item 2).
- **Hidden zones:** Python records the faceup bottom order of FOOLS!'s cards (`known_bottom_order`, rule 7.2.3); Rust's determinize returns them to the hidden pool (known issue E05).
- **Catalog digest:** `b076cdd27096` → `75dc17429002` (A16, `c20f517` / `6d1320c`) → `57c1aab5b57d` (A17, A05-A07, `f01e4d9` / `37fbae8`, `e21a76e` / `cbc312f`) → `987e14fb15f3` (B11: Simba - King in the Making, Monterey Jack - Watchful Ranger and Dash Parr - Super Fast, `24bf7c6` / `6e038f1`).

### Checkpoint 2, 2026-11-18: commit `a213a83`

The 17 fix branches of this checkpoint are merged onto one base, after `b9707ce` (rules fixes B1-B3, regenerated corpora) and `6fddf00` (rules decision 1). Everything about it is in `docs/`:
- `docs/CHECKPOINT-2026-11-18.md`: the build and its binaries, the exact commands and their results, one line per commit since checkpoint 1, the rules decisions, the known issues, and the coverage gaps for later rounds.
- `docs/TESTED-2026-11-18.md`: which cards and conditions were tested. `docs/SCENARIO-CHECK-2026-11-18.md`: the Rust scenario check (unmerged tool, run at `9c499f0`).
- `docs/KNOWN-ISSUES-2026-11-18.md` (and `known-issues-2026-11-18.json`): 112 items, 45 of them Core cards that don't yet do what their text says and 12 open rules questions.
- `docs/RULES-DECISIONS.md` (decision 1 in section 1, decisions 2 to 10 in sections 6 to 14, and in sections 15 to 17 the three decisions a later docs-only commit, the docs correction, found the rules text makes) and `docs/RULES-CHECK-2026-11-17.md` (its status at checkpoint 2 is at its top).

Headline numbers:
- **Lockstep, on the corpora regenerated at `b9707ce`:**
  - corpus-r1 plus the 1,428 guest games: 11,166 of the 11,168 games Python can still replay are identical to the Python engine to the end; at the `b9707ce` baseline 10,443 were, and 786 games diverged.
  - corpus-r2: 9,921 of 9,926 (baseline 9,302, with 696 diverged and 2 hung).
  - The 7 games left stop where the comparison program's search budget runs out.
  - 334 recorded games no longer replay in the corrected Python engine and aren't compared.
- **Segments and outcome sets:** 1,393,983 of 1,394,174 segments match. 13 of 41,733 outcome-set checks find a position only one engine reaches; 11 of them are Aladdin & Genie - Mischievous Pals.
- **Tests:** 459 Rust tests pass (232 at checkpoint 1), with 0 build warnings. The Python suite, now with the 1,769 card-by-card audit tests, runs 2,883 tests, OK.
- **Position loader:** 4 legal-move differences in 58,678 decisions (7 at `b9707ce`).
  - That count needs the replay to accept the catalog the games were recorded with, as `planner/lockstep.py` does.
  - `planner/guest_judge.py` doesn't, so the plain `planner.loader_check` command now checks no decision (see the report; KNOWN-ISSUES E10). The 4 differences are Pluto - Determined Defender's Shift (D14).
- The build is merged and tested, not yet rules-exact for every Core card: 45 known card issues.

The "Pongo - Determined Father, Rapunzel - Escaping the Tower" row of the fixes table under "Checkpoint 1: legal moves" near the top of this file predates rules decision 1 (`b9707ce`, `6fddf00`). Those abilities' [A] is a cost and must be payable for the ability to be used (`docs/RULES-DECISIONS.md` section 1).

### Checkpoint 1, 2026-11-17: commit `9dcbeed` (docs `d51421e`)

Alex asked for one merged, tested build before any new round. It is commit `9dcbeed`. Everything about it is in `docs/`:
- `docs/CHECKPOINT-2026-11-17.md`: the build, exact commands and results, known issues, and the coverage gaps for later rounds.
- `docs/TESTED-2026-11-17.md`: every test and the per-card lockstep coverage.
- `docs/RULES-CHECK-2026-11-17.md`: every recorded rules disagreement, checked against the official rules.

Headline numbers:
- 10,626 of 11,428 corpus games are identical to the Python engine, against 10,510 at the base.
- 9,301 of 10,000 fresh games are identical.
- 232 tests pass.
- Position-loader differences fell from 439 to 4.

The build is not yet rules-exact. From here on, the official rules govern wherever the Python engine differs from them.
