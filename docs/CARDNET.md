# CardNet: a network that reads the cards (design, Nov 23, 2026)

Alex, Nov 23: "We need to show them abilities and how to use them. I don't want to come back to this and have the bot
not trained on something because it is missing a very basic piece of information that a human player would have."
And: "If the network is not 'taking' to the idea that certain cards have certain abilities that do certain things,
that is a failure on the design of the network, not proof that the information is useless." And: "if building it in
python slows it down, do not build it in python."

## Why a new network

The champion's network (az-scale encoder, 1,000 inputs, MLP 256/128) sees each card as 134 coarse tags: capped counts
of 40 of the 120 operation kinds and 10 of the 20 static kinds, no amounts, targets, conditions, costs or durations.
Characters in play are stat lines with no card identity; abilities appear only as per-zone totals; its own discard is
a count. Example: Don Karnage - Debonair Pirate reads as "Shift 4, an on-play ability, a continuous ability" and
Prince Phillip - Vanquisher of Foes as "Shift 6, Evasive, an on-play ability": "deal 1 damage to each opposing
character" and "banish all opposing damaged characters" are not in its vocabulary.

Last night's evidence blocks (T12, T14, T20) and effect preview (T24) were bolted onto that trained MLP at zero weight
and screened briefly; their nulls measured that design, not the information. CardNet is built around the cards
instead, and trained from data, not widened.

## Everything runs in Rust

Observation, network, training, self-play, matches and re-encoding are Rust (crates/planner/src/cardnet/). The one
Python piece is offline: `planner/card_tokens.py export` writes the card token table once per catalog (lab branch
py-abilities). Its programs are the engine's own: data/executable.min.json and the catalog's executable graph agree on
all 1,227 cards (checked Nov 23).

## 1. Card reader (static per card)

- Tokens (card_tokens.py): a header (type, cost, stats, move cost, inks, inkable, song, classifications, keywords with
  values, names, Shift names) and one bag per ability: every non-null leaf of the compiled program as `path=value`,
  bound to its operation (`op:draw.amount=1`, `listen.filter.max_cost=2`, `op:batch_banish.selector.state=damaged`).
  The input representation must preserve operation instances, sequence positions, repeats, branch membership and
  each parameter/selector's binding to its operation. Adjacent kind tokens (`order:draw>discard`) alone do not meet
  that contract: `draw 1; discard 1; draw 2` and `draw 2; discard 1; draw 1` otherwise have the same leaf bag and
  kind pairs. Use instance/sequence paths or explicit structured operations before claiming complete abilities.
  Printed text, nonsemantic ids and rulings may be omitted only where their semantics are already in the program.
  Done (py-abilities d92a12c): beside the position-free tokens (shared across cards, with order tokens), every
  ability also carries fully indexed tokens, each operation's sequence position at every nesting level
  (`op[0]:draw.amount=1`, `op[2]:draw.amount=2`, `op[0]:discard_payment/op[0]:return_hand.selector=character`).
  5,231 tokens. **Frozen for CardNet training:** crates/planner/data/card-tokens.json sha256 b02f94f2a2f36bbd7d8a738af500c80f2fe3ad0bbdaccf5247c7c8fbd3021ead.
- Card embedding: `e_h = sum E_h[t]` over header tokens (repeats counted); per ability `e_a = relu(W_a sum E_a[t] +
  b_a)`; `c = relu(W_c [e_h; sum_a e_a; n_abilities] + b_c)`, `d_card` = 48. Shared everywhere a card appears; `e_a`
  is also read on its own for a pending ability.
- Inference precomputes every table that depends only on the card (the embedding, and each first-layer product with
  it). Training computes them for the cards in the batch and backpropagates into the token embeddings.

## 2. Observation (`Obs`, from the mover's side)

Everything a player may know under the rules and AGENTS.md's perfect memory: anything the player saw stays known as
far as the player can still know where it is; nothing else. Hidden-zone contents come from the engine's knowledge
record (docs/KNOWLEDGE.md: facts with positions, floats with possible zones), never from where cards really are: a
card ramped facedown or moved between hidden zones unseen is unseen. The opponent's remaining cards use the project's
approved open-decklist assumption (their decklist less everything known). The checklist below is the contract: every
row has an input and a test that changing that fact changes the observation, and facts the player cannot know
(unknown deck order, the opponent's unknown hand cards) must not change it while known positions must.

**Entities**: every permanent in play, both sides (characters, items, locations), each with its card, the public
cards under it (Shift bases), `ENTITY_DYN` numbers, and for a character at a location the index of that particular
location entity (its own damage and statuses). Encoder: one shared MLP over `[dyn; c(card); sum c(under); dyn and
c(card) of its location entity, or zeros]` -> 64, pooled per side by sum and max.

**Zones** (multisets, each pooled as the sum of card embeddings; sizes in the scalars): own hand; own discard;
opponent's discard; own unseen cards (own cards in no public zone, not in hand and not known by the record); the
opponent's unseen cards (their decklist less everything of theirs the player saw where it is or remembers).

**Known hidden cards** (`Obs::known`): each fact or float of the player's knowledge record: the card, whose it is, the
hidden zones it may be in (deck / hand / inkwell / under a permanent / Play zone out of play bits: `KZ_DECK`, `KZ_HAND`,
`KZ_INK`, `KZ_UNDER`, `KZ_PLAY_REST`), for a deck fact its position from the top, and for a facedown card known under a
permanent that permanent's entity (`KnownCard::entity`). This holds the opponent's hand cards the player knows (after a
bounce, a reveal), cards the player looked at and put back, the player's own and the opponent's turn-action inks
(revealed), facedown cards the player saw before they went facedown (a public card put under, a known top card Boosted,
a pile a Temporary card left in the Play zone), and remembered cards whose place is uncertain.

**Pending abilities** (`Obs::pending`, the bag, and `Obs::resolving`, the one the decision resolves): the source card
and which of its abilities, the keyword whose ability it is (`Pending::keyword`, an index into `KEYWORDS`, the token
table's keyword names: Support, printed or granted, which has no ability of its own in the table; Shift for a Temporary
Shift's delayed return, whose `ability` is its card's Temporary Shift static), the controller, the source permanent's
entity (the particular copy) and the card and entity the triggering event concerns (the character played, the one
banished). **Picked** (`Obs::picked`, `Pick { order, role, card, entity }`): what the current decision has already
chosen, in the order picked, each with its role, the decision bucket (`az::CTX` code) in force when it was picked, its
card and entity: "move damage from this character to that one" and the reverse differ. The order is engine bookkeeping
no rule reads (`CardnetBook::picks`); a zone instruction's picks from a discard are public, from a hand seen only by that
hand's player and the chooser.

**Scalars**: the 58 v4 scalars, the 15 board-evidence scalars (ink drops, threats by the rules, items ready/exerted,
locations' willpower left, characters at locations, bag size), this turn's history counts per side (played characters
/ actions / songs / items / locations, quested, challenged, banished, cards entered the discard, drew, inked, healed,
damage dealt, moved, sang, shifted, boosted, exerted, readied, returned to hand), the previous turn's same counts,
pending cost changes and play permissions, mulligan counts, the step, the decision kind, zone sizes and hidden-zone
sizes (deck, hand, inkwell, facedown under), and the songs in the own discard.

**Moves** (policy): kind, the card embeddings of the move's cards (source, destination, pick, about, aux), the entity
it acts with and the entity it acts on (their encodings, so "quest with this copy"), the v4 numbers, the challenge
preview (v3), and optionally the effect preview (v5, 22 counters after minus before; off in v1: +61% CPU last night).

### Information checklist

Tests in crates/planner/tests/cardnet_obs.rs unless named otherwise; the network's reading of the facts that the outside
review of November 23 found missing is tests/cardnet_model.rs `picks_keywords_and_known_facedown_cards_reach_the_network`.

| Fact a player may know | Where in Obs | Status in the champion | Test |
|---|---|---|---|
| Lore, turn, who started, whose turn, step | scalars | yes (step: no) | `row_lore_turn_starter_whose_turn_step` |
| Inkwell size, ready ink, ink drops banked | scalars | drops: no | `row_inkwell_ready_ink_and_drops` |
| Hand / deck / discard / inkwell / facedown-under sizes, both | scalars | partly | `row_sizes_both_players` |
| Mulligan counts | scalars | no | `row_mulligan_counts` |
| Every card's full text (abilities, amounts, targets, conditions, costs, timing, order, repeats, branches) | card reader | coarse tags only | `the_ability_index_is_the_token_tables`; tokens.rs `builtin_table_reads_the_whole_catalog` |
| Which permanent carries which card | entity card embedding | no | `row_every_card_and_which_permanent_carries_it` |
| Current strength / willpower / lore / damage / ready / dry | entity dyn | yes (no identity) | `row_current_stats` |
| Keywords in force incl. granted, Challenger / Resist / Singer values | entity dyn | partly | `row_keywords_in_force` |
| Restrictions and timed statuses (13 bits) | entity dyn | no | `row_status_bits` |
| Public cards under a permanent; facedown count | entity under + dyn | no | `row_cards_under` |
| Which particular location a character is at, with that copy's state | entity location link | yes/no bit only | `row_location_a_character_is_at` |
| Items and locations individually, with ready/exerted, damage, willpower left | entities | counts only | `row_items_and_locations` |
| Printed cost of each character (singing, Shift) | entity dyn | no | `row_printed_cost` |
| Threats by the rules (could be banished if exerted; free kill) | entity dyn + scalars | totals only | `row_threats_by_the_rules` |
| Own hand, by card | zone | feature sum | `row_own_hand` |
| Own discard, by card (e.g. four vs five songs) | zone + songs scalar | count only | `row_own_discard` |
| Opponent's discard, by card | zone | mean vector | `row_opponents_discard` |
| Own unseen cards, from the knowledge record | zone | true library mean | `row_own_unseen_cards` |
| Opponent's unseen cards (open decklist), from the knowledge record | zone | no | `row_opponents_unseen_cards` |
| Opponent's hand cards the player knows | known | no | `row_known_opponent_hand_after_a_bounce` |
| Known deck positions (looked at and put back), both decks | known | no | `row_known_deck_positions` |
| Own and opponent's turn-action inks (revealed) | known | no | `row_turn_action_inks` |
| Remembered cards whose hidden zone is uncertain | known | no | `row_remembered_floats` |
| Facedown cards the player saw before they went facedown: under which particular permanent, or left in a Play zone out of play | known (`KZ_UNDER` + entity, `KZ_PLAY_REST`) | no | `row_remembered_facedown_cards`, `hidden_information_changes_nothing_with_facedown_cards`; engine: tests/knowledge_rows.rs (seven rows, docs/KNOWLEDGE.md) |
| This turn's and last turn's events per side | scalars | inked only | `row_this_turns_events`, `row_last_turns_events` |
| Pending cost changes and play permissions | scalars | no | `row_pending_cost_changes_and_permissions` |
| Abilities waiting to resolve: source copy, ability or keyword, controller, the event's card | pending | count only at a bag choice | `row_pending_abilities`, `pending_keyword_abilities_name_their_keyword` |
| The decision being made: its ability and source copy, what is picked so far, in order, each pick's role | resolving + picked | kind and source | `row_the_decision_its_ability_source_and_picks`, `picks_keep_their_order_and_roles`; engine: tests/cardnet_book.rs `picks_are_listed_in_order_with_their_roles` |
| Each move's cards, the copies it acts with and on, its numbers | moves | cards as tags; v3/v4 numbers | `row_each_moves_cards_actor_target_and_numbers` |

Unknown cards change nothing, known ones do: `hidden_information_changes_nothing` (Core decks) and
`hidden_information_changes_nothing_with_facedown_cards` (decks built around facedown cards) re-deal and permute every
card the seat can't place, never-seen facedown cards included, and the observation never changes; the rows above show
each known fact, a known facedown card included, changing it.

The native tracking gap the review of November 23 named is closed: the knowledge record follows facedown cards under a
permanent and facedown `play_rest` cards, keeping a fact exactly when the player legitimately saw the card, and the
re-deal keeps them where they are (docs/KNOWLEDGE.md, "Facedown cards"). Never filled from true hidden identities:
never-seen cards stay unknown, to their owner too (8.4.2). What remains knows less, never more: a player who doesn't own
a facedown card it knew keeps only a float over the deck when the card's stack goes into a deck (7.2.3.1), and a pile
leaving by a path no site annotated forgets its facedown cards (no Core path does).

## 3. Network

Trunk input = scalars + entity pools (my sum, my max, their sum, their max) + zone sums + known-card pools (an MLP over
`[c(card); mine; deck, hand, inkwell, under and Play-zone bits; position known; position; the encoding of the entity a
facedown card is under, or 0]`, summed per owner) + pending pool and resolving (an MLP over `[e_a, else the header token
embedding E_h[kw=<keyword>] of a keyword's ability, else 0; c(card); mine; source entity encoding or 0; c(subject);
subject entity encoding or 0]`) + picks (an MLP over `[order one-hot (the first 4, then "later"); role one-hot; c(card);
entity encoding or 0]`, summed: a layer per pick keeps each pick's order and role bound to its card and copy, which a
plain sum of the parts would lose) -> 256 -> 128 (ReLU) -> value (tanh). Policy: late fusion as today, `logit(m) = w .
relu(U_m m + U_h h2 + b)`, with `m = [kind; c(cards); nums; actor and target entity encodings]` and each card part of
`U_m` precomputed per card at inference. Sizes are settings in the network file (d_pick 32). Network file format
`lorcana-cardnet/2` (the pick layer `wpick`/`bpick`, the known layer's two zone bits and entity part, a pending keyword's
token; format 1 files are refused), then `lorcana-cardnet/3` (the card reader in the header, 9.1; `/2` files load with
the token reader); records `lorcana-cardnet-records/4` (each pick's order and role, a known card's entity, a pending
ability's keyword).

## 4. Training, budget and throughput

The Rust trainer (bin az_train's machinery): Adam, the loop recipe of the run, hand-written gradients checked against
finite differences for every parameter block. Self-play writes observation records (cards as ids, numbers as f16)
with the search's visit counts and the game's result.

1. **Bootstrap (diagnostic only).** The champion line's stored self-play games are replayed (as combo_trace does) and
   re-encoded with their original targets; CardNet is trained on them from scratch and matched against the champion.
   Those targets mostly teach the old policy, so this screen judges nothing about the representation; it checks the
   pipeline and gives the fresh phase a starting point.
2. **Fresh-learning phase, fixed budget, judged only at its end.** 16 generations of 8,000 self-play games
   (128,000 games) from the bootstrap network, the P4 recipe (256/64 simulations, full-prob 0.25, cpuct 1.5, lr 1e-4,
   window 8, 4 passes, q-weight 0.5). Milestones after generations 4, 8, 12 and 16, each reported and none used to
   stop or select: the network against the champion on random decks (2,000 pairs, 64 simulations, cpuct 0.75), the
   distinction and scenario suite (section 5), the use counts (section 6). It stops early only for a defect (errors,
   divergence, a broken invariant). The representation is judged at generation 16, against the champion at equal
   simulations and at equal time.
3. **Throughput, measured before the phase is scheduled.** Completed self-play games per hour and training examples
   per hour on this Mac, observation construction and training included, not only the forward pass; the cached-table
   speed-up is measured, not assumed. The budget's wall-clock estimate comes from those figures (AGENTS.md: declare the
   budget, benchmark throughput first).

## 5. Acceptance criteria (Alex, Nov 23, 2026)

1. **Complete abilities**: effects, quantities, targets, conditions, costs, timing and relationships, not more category
   flags. The token table holds every leaf of every program, bound to its operation, with order, repeats and branch
   membership. Relationships: what an ability refers to (names, classifications, types, costs, states) is in its tokens
   and what a card is in its header, through one shared reader; particular copies are linked by entity (a character's
   location, a pending ability's source and subject, a move's actor and target). If the scenario tests show the network
   does not connect a selector to the cards it matches, the engine's own evaluation of each ability's current targets
   (and the consequence preview) goes in as relationship evidence.
2. **Relevant known state**: individual cards (each permanent with its card), discard contents, remembered
   information (the knowledge record's facts and floats, known positions, revealed inks), pending discounts, the turn
   history card conditions read, all within the existing privacy boundary (the invariance test).
3. **Usable distinctions**: the inputs distinguish what a condition distinguishes (four versus five songs in the
   discard; two versus three cards put into the discard this turn; and each checklist row), tested on observations;
   and fresh rules-derived scenarios show the pilot using the corresponding payoff, at the fresh phase's milestones.
4. **Deck explanations backed by evidence**: each final deck gets its cards' roles and its winning lines from its
   games (section 6), not one tidy theme. A convincing story is not proof of strength, and a flexible winning deck can
   have several plans.

## 6. Diagnostics of understanding and roles (reported beside win rates, never gates by themselves)

- Ability contribution: a card against the same card without its ability (a blank twin in a separate engine build)
  measures that ability's contribution in this pilot's hands, not whether the card belongs in the deck (Khan's
  Courier earns its place as a Shift base with no ability at all). A finite-search pilot can misuse extra options and
  measurements carry uncertainty, so a negative contribution is a diagnostic to investigate, not a failed gate.
- Card place in a deck: legal card-replacement comparisons (the card against other legal cards of its inks that could
  take its slot), on paired deals.
- Observed roles: how often each card is drawn, played and its abilities fire, what it enables (Shift bases, singers,
  discard fuel), and the lines seen in won games (combo_trace).
- Scenario tests generated from rules data (a card that creates a state with a card that needs it; thresholds such as
  four versus five songs), never from meta decks; known meta lines (Karnage -> Phillip) only as held-out checks, never
  for training or selection.
- Combo and hub use counts (T29/T31/T33 tools) before and after.

## 7. Build order

1. Card token table export (py-abilities `card_tokens.py export`).
2. `cardnet::obs`: `observe(&Game, me, ...) -> Obs` and the moves with their actor/target entities, engine read-only
   accessors for anything missing, a test per checklist row, the invariance test (unknown order ignored, known
   positions seen), determinism, speed.
3. `cardnet::model`: parameters, forward, backward, Adam, save/load, inference tables; gradient checks; inference
   equals training forward.
4. Records, trainer bin, AzPilot evaluator, self-play and eval_games flags, re-encoder.
5. Throughput measurement; the bootstrap (diagnostic); the fixed fresh-learning phase with its milestones; sections 5
   and 6. Freeze the experience mixture and end-of-phase decision criteria before launch (section 8).
6. Connect the resulting CardNet pilot to the existing Rust-backed deck league and practice loop; run the authorized
   bounded discovery phase and deliver the live dashboard evidence, decklists, combinations and player guides in
   section 8. The pilot build/training alone is not the complete project milestone.


## 8. Governing delivery requirements: learning through deck discovery

Alex's intended outcome is strong independently generated Core decks and useful interactions, with learning visible
and strategies understandable enough to practise for human tournament play. Complete card semantics and legitimate
known state are fixed requirements; a null learning result does not make omitted information unnecessary. Preserve
operations/conditions/targets together and connect abilities to the particular cards that carry them.

**Experience mixture and decision rule (decided Nov 23 before any launch; Claude):**
- Stage R, generations 1 to 8 (64,000 games): broad generated decks, both seats a random legal two-ink deck, the 15
  pairs drawn uniformly. Unassisted self-play.
- Stage P, generations 9 to 16 (64,000 games): half the deals give seat 0 a rules-derived package deck (combo_packages'
  three link kinds plus generic state links from the card tokens: a card whose effect creates a state, such as damage,
  exerted, a card under or a card in the discard, with a card whose effect or condition needs it), packages spread over
  all 15 pairs where the pool allows, the rest random; the other half broad random decks. In half of the package-deck
  games both seats are assisted as T34's forced practice (a known link's line is played when available). Records mark
  every assisted move; the policy target is still the search's visit counts and the value target the game's result
  mixed with the search value (q-weight 0.5), so an assisted line that loses teaches the value to avoid it.
- Decision at generation 16, recorded before launch: CardNet-16 is the discovery pilot if it is not WEAKER than the
  champion on random decks at equal simulations (2,000 pairs; the 95% interval's upper end at or above 50%) and its
  expected-direction rate on the information-dependent scenario families is above the champion's (bootstrap lower end
  of the difference above 0). Otherwise the failure and the fix are published; no extra tuning block starts by itself.

Before the fixed fresh-learning phase, name the actual experience mixture: broad generated decks and generic
rules-derived interaction/package practice, with meaningful exposure across all 15 ink pairs. If these are separate
stages, name their budgets and handoff explicitly. Do not assume that the P4 settings alone supply a combo curriculum.
For assisted actions record the executed action and how its policy/value targets are formed. Human decklists and
known meta lines remain evaluator-only, outside training, proposals, seeding and selection.

At generation 16 report the declared result and which pilot is usable and why. Then connect that pilot to the
existing deck/practice loop when the recorded criterion is met; otherwise publish the concrete failure and required
fix. Extra tuning blocks do not start automatically. Preserve packages while evolving support, retain counters and
historical opponents, and keep per-pair allocated/completed candidate and practice counts. Compare deck changes under
an unchanged assessment pilot and identify later pilot revisions.

During the authorized bounded discovery phase emit observer/TELEMETRY.md: progress, checkpoint, games, budget/time,
throughput, errors, exact decklists and ancestry, comparable matchups, card coverage, per-pair experience, combo
opportunities/attempts/legal executions and supported benefits, including failures. Codex's dashboard presents the
card pictures and evidence; Claude supplies the telemetry rather than a second dashboard. Final outputs include
replay-backed card roles, winning lines and concise player guides for leading decks. A theme or co-occurrence alone
is not proof of synergy. This section records the existing goal, not extra compute authorization.

Shared project handoff and this review: ../../../DISCOVERY_HANDOFF.md, "CardNet vision alignment, reviewed
November 23, 2026".

## 9. Shared meaning, generated practice, transfer (proposed Nov 24, 2026 after T36; Codex's review relayed by Alex)

**Why.** T36: CardNet-16 beat the champion (56.9%, 54.4% at equal time) but missed the information gate. On the
held-out Karnage -> Phillip line its prior for Prince Phillip - Vanquisher of Foes fell from 18% (bootstrap) to 6%.
At 64 simulations it never played it; at 1,024 simulations it did, 72% with the foes damaged against 1% without
(`planner/runs/cardnet-fresh-20261123/RESULT_NOTE.md`). Codex's review: section 1's reader keeps every rule field,
which fixed information loss. But each whole string is its own learned ID, so the network gets no shared meaning from
the text inside the labels:
- The 3,368 position-free tokens split into 120 operation words, 476 field paths and 1,076 values.
- `side=opponent` sits inside 56 different tokens, `Character` inside 174, `banish` inside 68 and `damaged` inside 12.
  Each is learned separately.
- Vanquisher's `op:batch_banish.selector.state=damaged` is on one card only.

Three contributors are known and not separated:
- the situation is rare in random-deck games;
- a 64-simulation search keeps skipping low-prior moves, and the targets then lower the prior further;
- the reader shares no meaning between tokens. Shared layers after the token lookup still allow some transfer.

The fix is general. "Make Phillip work" is not the goal: Phillip stays a reported example.

**Scope correction (after 9.9's baseline):** the Phillip finding above is one hand-built position. On 48 generated
`help` positions of the same combination, T36 chose the payoff 65% of the time (the champion 46%); the setup
(`prepare`, 9 positions) stays weak. Those networks saw the excluded cards, so this is not transfer.

**9.1 Reader with shared parts (requirement 1: one meaning per concept across the whole rules language, structure
kept).**
- **Decompose each leaf** (position-free and indexed) deterministically into parts:
  - the operation chain along its path, each segment canonicalised to a verb and a quantifier (`batch_banish` ->
    banish + every matching; `damage_all` -> damage + every; `group` -> apply + every matching), with its depth;
  - the field's role (selector, filter, condition, listen, cost, changes, duration...);
  - its attribute (state, side, type, amount, classification...);
  - its value (`damaged`, `opponent`, `Character`, numbers also as a scalar);
  - its sequence position (from the indexed tokens).
- **Parts share embeddings across all cards.**
- **Compose each leaf nonlinearly, keeping its structure** (amended after Codex's second review; the first draft summed
  the verbs along a path and lost their order). Paths nest at most four operations deep (measured over the token table:
  1,611 tokens with no operation, 2,021 with one, 1,232 with two, 319 with three, 48 with four).
  - Each operation segment keeps its verb, quantifier, sequence position at its level and branch index together:
    `s_k = relu(W_s [E_verb; E_quant; E_pos; E_branch] + b_s)`.
  - Segments fill four ordered depth slots (empty slots are zero), so which operation sits at which depth, position
    and branch is kept, not summed: `e_leaf = relu(W_l [s_0; s_1; s_2; s_3; E_role; E_attr; E_value; num] + b_l)`.
  - A leaf's value stays bound to its operation and role. Summing parts across leaves would make a loose bag of words
    and lose the bindings T36's tokens fixed. The residual below is not needed to recover any of this structure.
- **Keep the whole-string embedding as a residual initialised at zero:** `e_leaf += E_full[token]`. A card keeps its
  own nuance where data supports it; by default its meaning comes from the shared parts. So the residual can't become
  the easy route back to memorising opaque tokens:
  - it carries weight decay (the other embeddings don't);
  - whole residuals are dropped for a share of each batch's cards;
  - every milestone reports its size against the shared part's.
  
  Correction (Codex, Nov 24): residuals belong to whole-string tokens, not cards. A card never seen in training can
  therefore inherit residuals its tokens learned on other cards. The shared-meaning diagnostic switches the residual
  channel off explicitly and reports the result with the residual both on and off.
- **The canonicalisation table** (120 operation words to verb + quantifier) is rules-level and reviewed before use.
  The roles and attributes come from the path grammar.
- **Play-time cost: none expected,** because card embeddings stay precomputed tables. Training throughput and
  complete-game throughput are both measured and reported before any launch. Rust; Python only for the one-time
  export.
- **Tests:**
  - finite-difference gradient checks;
  - every token decomposes;
  - abilities that differ only in which operation a selector binds to get different embeddings ("damage each
    opposing, banish chosen damaged" vs "banish each opposing, damage chosen damaged").
- **Built (lab py-parts, engine-rs cardnet-parts, Nov 24).**
  - `planner/card_parts.py export` writes crates/planner/data/card-parts.json (`lorcana-card-parts/1`, interface 1 of
    9.7): 11,125 leaves of 1,183 abilities (0 to 4 operations deep: 5,921 / 3,965 / 997 / 212 / 30), vocabularies of 57
    verbs, 14 quantifiers, 3 positions, 13 branches, 94 roles, 200 attributes and 297 values. `CANON` (in the module,
    every entry reviewed against the programs and the engine) is one-to-one, so a leaf's parts alone rebuild its token
    string (tested for every leaf against the frozen token table). **Frozen for CardNet training:**
    crates/planner/data/card-parts.json sha256 e4f993c0080815a5533b827600ed65b72f184d4cf6a8d6d6b2c5ce9d1dd89354 (made
    from the token table pinned in section 1).
  - Network file `lorcana-cardnet/3` carries the reader: `tokens` (section 1) or `parts` (this section, part embeddings
    16 wide, segments 16, a leaf's number scaled by 0.1, the part vocabularies in the header); `/2` files load with the
    token reader. `cardnet_train --new --reader parts|tokens` (tokens by default).
  - The residual: E_full starts at zero. `cardnet_train --residual-decay L` shrinks it by lr x L x value each step,
    decoupled from its gradient (inside Adam an L2 term pulls every row a batch lacks towards zero by about lr whatever
    L, so it would act as on or off rather than as a strength); `--residual-drop P` leaves each card's whole residual
    out of a batch with probability P (drawn per card per batch from a stream of its own, so the batches are unchanged).
    The training record gives the mean norm of a leaf's shared encoding and of its residual row, before and after
    (`reader.leaf_norms_start`, `leaf_norms_end`).
  - The off switch: with `CARDNET_RESIDUAL=off` in the environment, every CardNet loaded as a pilot
    (crate::cardnet_pilot `CardNetPilot::load`: eval_games, az_selfplay, scenario_suite) reads the shared parts alone;
    `on` or unset keeps the residual. Run records state the reader and the switch (`reading`). It changes nothing for
    the token reader and does not apply to training.
  - Throughput (Nov 24, this Mac shared with another job using about 3 cores, so absolute figures are noisy; same
    records, seeds and settings for both readers). Training, 4 threads, batches of 512 drawn from
    cardnet-fresh-20261123's generation-16 records (173,934), 170 steps, 6 runs each: tokens median 25,600 decisions/s
    (92 million an hour), parts 23,500 (84 million): the parts reader trains about 8% slower (each batch encodes its
    distinct leaves and segments on one thread). Self-play, az_selfplay on the first 200 tasks of generation 1, fresh
    networks, 4 workers, 256/64 simulations, full-prob 0.25: both readers did identical work (2,554,005 network
    calls, 5,266 recorded decisions) at 28,600 and 38,700 games an hour (tokens) against 29,600 and 33,000 (parts);
    the spread is the machine's load. The inference tables have the same shape for either reader (built in about 7
    ms for parts), so play costs the same by construction.

**9.2 Practice generated from the rules language (requirement 2: no named combos).**
- **Rules-level schema of writes and reads:**
  - what each effect writes: damaged/damage counters, exerted, ready, cards in discard, cards under, banished, lore,
    ink, cost changes;
  - what each selector or condition reads: state filters, counts, comparisons, history.
  
  It generalises cardnet_tasks.py's four STATE_PRODUCERS/CONSUMERS to the whole language.
- **Generator (Rust, the scenario builders' machinery):**
  - for each reader card: paired legal positions where its condition holds or does not (when it helps, when to
    abandon it);
  - for each writer -> reader pair the schema links: positions where the writer now enables the reader this turn or
    next, paired with the reader absent (when to prepare it).
  
  Sampling is uniform over mechanism pairs, not named cards.
- **Targets: the bot's own deep search, treated as a fallible teacher.** At 1,024 simulations T36's network found the
  Phillip payoff 72% of the time and missed the setup, so more simulations alone don't guarantee good labels.
  - Every candidate a pair compares gets a guaranteed share of root visits, so a low prior can't hide it.
  - Several independent searches (seeds) per position give each candidate's value and its standard error.
  - A position becomes a policy example only when the teacher's preference is reliable: the gap exceeds twice its
    standard error. Otherwise it is recorded as "teacher unsure", kept out of the policy target, and counted per
    mechanism. The setup family is expected to have many.
  - After the first measurement (9.8), three more value-only labels:
    - `saturated`: the position is nearly decided (|value| > 0.9), and its consistent gaps of about 0.02 said little;
    - `small_gap`: a consistent gap below 0.05;
    - `target_disagrees`: the pruned visit target doesn't favour the preferred side, which happened in 26 of 98
      reliable positions.
    
    So the policy is never pushed by a vanishing or contradicted preference.
  
  Records are in self-play format and marked as practice, at a fixed share of each batch.
- **Exclusions:** no decklists and no named lines. The reader cards of every held-out combination, and Prince
  Phillip - Vanquisher of Foes (the payoff of the reported Karnage -> Phillip line), never appear in practice, decks or
  bootstrap games, so the named line itself never appears. Don Karnage's cards stay ordinary training cards.

**9.3 Transfer tests (requirement 3: unseen combinations of familiar mechanisms, not only unseen names).**
- **Hold out whole combinations, fixed before training:** combinations of writer property x reader verb/quantifier x
  timing are split into train and held out. One example of a held-out combination is "spread damage -> act on every
  damaged opposing character": it contains Karnage -> Phillip but is not defined by it.
  - Several held-out combinations across states (exerted, discard, under, counts) and timings (now, next turn).
  - Each held-out combination's parts stay in training through their other combinations. This is checked before
    launch: every part appears on several training cards.
  - **The boundary covers the whole experiment, not just practice.** A combination is unseen only if it never appears
    anywhere. So the cards that carry a held-out reader mechanism are left out of everything: bootstrap games that
    dealt them are dropped, and the random decks, package decks and practice never include them. Where that is
    impossible for a combination, its result is labelled "transfer to practice-held-out combinations", never
    "unseen".
- **Measured on fresh positions of the held-out combinations:**
  - blind spots: deep search prefers the play while the prior gives it under 10%;
  - the expected-direction and decision rates at 64 simulations;
  - at least 150 pairs and 32 seeds, with statistics fixed in advance.
  
  Held-out cards are a secondary check. Karnage -> Phillip is reported as one example.
- **Strength against the champion on random decks must not be WEAKER.**
- **The split, made testable (py-abilities 79e97c3, seed 20261124, sha256 prefix 9f9b1326a570dc48).** The first draw
  (291d2b0) held combinations the generator can't build (locations, damage-dealt triggers) or whose pairs the reference
  rarely keeps. So two filters now apply. Both only decide which combinations can be tested (the reference is the
  champion's deep search on the oracle); no pilot's result enters.
  - A held-out combination must build in at least 3 of the 4 kinds
    (`scenario_suite --combos --list`, every link, no exclusions: 1,359 combinations build, 677 in at least 3 kinds).
  - It must keep at least 3 of 16 attempts (4 per kind) under the champion's reference check. Candidates are
    screened in the seeded order the chooser follows (`combo_split.candidate_order`): 80 screened, 46 passing.
  - The result: validation 8, final 7, reported 2 (Karnage -> Phillip, both timings), 26 excluded cards.
  - Validation includes "spread damage -> banish a chosen damaged opposing character" (Cruella De Vil - Judgmental
    Traveler, Education or Elimination, Shere Khan - Fearsome Tiger), the reported line's nearest relative.
  - 73.8% of T36's bootstrap games dealt an excluded card, so the shared bootstrap is fresh champion self-play on
    decks without them: T39a, `planner/runs/cardnet-boot-20261124`.
- **Development and final evidence are kept apart.**
  - Once a transfer suite helps choose the reader or the curriculum, it is validation data.
  - A second set of held-out combinations and fresh positions, excluded from the whole experiment in the same way, is
    opened only for the final claim.
  - Named meta examples stay reporting-only.
  - After any restricted-pool experiment, the full eligible Core pool is restored for the selected loop and for
    discovery.

**9.4 Order, each step pre-registered before any game, with fixed budgets and decision rules declared first.**
1. **One matched comparison: reader x practice, four arms.** Section 1's reader and 9.1's, each with and without 9.2's
   practice.
   - Every arm gets the same filtered bootstrap data and the same fixed budget of fresh generations, games and
     training examples. That gives both readers the same opportunity to learn from relevant experience.
   - A bootstrap-only screen is a diagnostic at most: old targets mainly teach the old policy, so it can't decide
     between the readers.
   - Judged on transfer (primary) and strength (not WEAKER). A null result for the shared reader is a design failure
     to fix, not evidence that shared meaning is unnecessary.
2. **The fresh loop** with the selected reader and practice, then a new adoption gate (strength + transfer), then deck
   discovery.

Phillip remains a reported example throughout. These diagnostics guide a general system; they are not a series of
fixes aimed at passing one example.

**9.5 Permanent checks (Codex, Nov 24). These go in every milestone report, as part of the workflow, not as a
separate audit.**
1. **A teacher can be confidently wrong.** Agreeing searches show consistency, not correctness.
   - A small fixed sample of labelled practice positions per mechanism is checked against engine-verifiable outcomes,
     or against continuations played out to the end of the game by an independent pilot (the champion), with
     re-deals.
   - Agreement is reported per mechanism. Mechanisms where the teacher and the check disagree are flagged, and their
     labels are held back.
   - The "teacher unsure" rejections are reported per mechanism, so hard setups can't quietly drop out of training.
2. **Useful information must get useful experience.** Per mechanism, counted every generation:
   - opportunities;
   - attempts, successful and failed;
   - retained training examples;
   - unassisted use in ordinary self-play.
   
   Earlier-learned skills are re-checked at every milestone against their best earlier reading, since T36 showed
   ordinary training can erase one. Practice includes the cases where the ability is available but using it is
   wrong: it wastes resources, misses lethal, or exposes the player to counterplay.
3. **Ordinary game skills count too:** mulligans, inking, drawing enough, sequencing, conserving resources, racing
   versus controlling the board. Winning stays the objective, and practice stays a capped share of training, so
   self-play games dominate. A combination earns its place through results.
4. **Deck strength depends on the pilot and the field.**
   - One common assessment pilot within each generation.
   - Fair practice for unfamiliar decks.
   - Matchup results and historical counters are retained; no single score hides "A beats B, B beats C, C beats A".
5. **Simulator success must survive scrutiny.**
   - The important winning lines are checked against the official rules.
   - Errors and safety-limit stops are recorded apart from wins.
   - Reports state the approved open-decklist assumption, because real opponents' lists are hidden.

**9.6 The learning-chain trace.** For each mechanism and each held-out combination, every milestone prints one row
following the chain: did the bot

| receive the fact | represent the relationship | explore the action | get a useful target | learn the decision | improve the deck |
|---|---|---|---|---|---|

with the measured quantity behind each step:

| Step | Measured as |
|---|---|
| receive the fact | the observation checklist |
| represent the relationship | value and prior differences between paired positions |
| explore the action | search visits at opportunities |
| get a useful target | teacher labels and their verified agreement |
| learn the decision | the 64-simulation prior and choice on fresh positions |
| improve the deck | win-rate change when the deck's use of the mechanism is allowed versus forbidden, replayed in the engine |

T36's Phillip line, read this way:
- fact received;
- relationship seen by the evaluation at depth (72% at 1,024 simulations);
- exploration failed (0 visits at 64);
- the target pushed the prior down (18% to 6%);
- decision failed.

The trace locates a failure directly instead of leaving a night of guessing which layer is responsible.

**9.7 Build plan and interfaces (Nov 24, Alex: "Yes, start building").** One writer per branch. Every branch keeps
all existing tests green (`cargo test -p planner -- --test-threads=2`), checks new gradients by finite differences,
and commits as Alex with the co-author line.

Branches:

| Branch | Base | Owns |
|---|---|---|
| engine-rs `cardnet-parts` (9.1) | planner-cards | `src/cardnet/parts.rs` (new); the reader in `model.rs`/`tokens.rs`; the model format `lorcana-cardnet/3` with a reader kind (`tokens` = section 1, `parts` = 9.1; `/2` files still load as `tokens`); the residual's decay, drop and off switches; their updates in `cardnet_train.rs` (model side only); `data/card-parts.json` |
| lab `py-parts` | py-abilities | `planner/card_parts.py`, the one-time parts export, with its tests |
| lab `py-mechanisms` | py-abilities | `planner/mechanisms.py` (the write/read schema, giving `mechanisms.json`); `planner/combo_split.py` (combinations, the split, exclusions, part coverage, the bootstrap drop); `cardnet_tasks.py --exclude-cards` |
| engine-rs `cardnet-positions` | planner-cards | `src/scenarios/combos.rs` (new; generic paired positions from `mechanisms.json`), plus additive helpers in `harness.rs` |
| engine-rs `cardnet-practice` | planner-cards | `src/teacher.rs` (new); `src/bin/cardnet_practice.rs` (new); record origin codes in `record.rs`; the data side of `cardnet_train.rs`/`cardnet_loop.rs` |
| engine-rs `cardnet-transfer` (later) | the merged result | the transfer test runner (9.3), experience counts and the trace (9.5.2, 9.6) |

Interfaces:

1. **`data/card-parts.json` (`lorcana-card-parts/1`).**
   - Vocabularies: `verb`, `quant`, `pos`, `branch`, `role`, `attr`, `value`.
   - `canon`: operation word -> `[verb, quant]`, reviewed before use. Every operation word maps; one with no clear
     quantifier gets `none`.
   - Cards are listed in card-tokens.json's order. Per ability, a list of leaves:
     `{seg: [[verb, quant, pos, branch], ... at most 4, outermost first], role, attr, value, num, token}`.
     `num` is the numeric value, or null. `token` is the position-free whole-string index in card-tokens.json (the
     residual's key).
   - Every program leaf appears once, repeats kept. Order tokens are dropped, because positions carry the order.
   - Pinned by sha256 like the token table.
2. **`data/mechanisms.json` (`lorcana-mechanisms/1`).** Per card ability:
   - `use`: cast, shift, sing, activate, quest, static, or another trigger;
   - `writes`: `[{prop, side, type, quant, verb}]`;
   - `reads`: `[{prop, side, type, quant, verb, via: selector|condition|cost}]`;
   - unrecognised fields, listed so coverage is reported and nothing is silently dropped.
   
   Properties start with damaged, exerted, ready, banished, discard, under, hand, lore, ink, cost change, stat
   change and keyword granted, extended as more are recognised.
3. **`split.json` (`lorcana-combo-split/1`, in the experiment folder, seeded).**
   - Combinations (writer mechanism, property, side, reader mechanism, timing) with their cards.
   - Sets: `train`, `validation`, `final`, and `reported` (named meta examples such as Karnage -> Phillip).
   - `excluded_cards`: the reader cards of every combination not in `train`, plus `reported`.
   - A part-coverage report.
   - The bootstrap games that dealt excluded cards, and the fraction dropped. Whether the comparison starts from a
     filtered bootstrap or from scratch is decided from that measurement.
4. **Scenarios from `combos.rs`.** Kinds: `help`, `prepare`, `waste` and `lethal` (counterplay later). Each is a legal
   A/B pair with X/Y move sets; `family` is the combination and `recipe` the kind, with the mechanism keys attached.
   Deterministic per (combination, cards, kind, seed).
5. **The teacher (`teacher.rs`).**
   - Per position: S independent searches of N simulations, with every candidate in X and Y guaranteed at least M
     root visits.
   - Each candidate's mean value and standard error. The label is `reliable` if and only if the X-versus-Y gap exceeds
     twice its standard error; otherwise `unsure`.
   - Policy target: the visits with the guaranteed extra visits removed. Value target: the mean root value.
   - Verification: a fixed sample per mechanism is played to the end by the champion (both seats, 64 simulations,
     re-deals) for each candidate. Agreement is reported per mechanism.
6. **Records `lorcana-cardnet-records/5`.**
   - The `assisted` byte becomes `origin`: 0 self-play, 1 assisted, 2 practice, 3 practice value-only (teacher unsure).
   - For practice, `z` is the teacher's value.
   - Trainer: `--practice DIR... --practice-share F` (a fixed share of each batch; 0 by default). Loop:
     `--practice-dir`.

**9.8 The teacher and practice records as built (branch `cardnet-practice`, Nov 24, 2026).** Code:
`crates/planner/src/teacher.rs` (module notes are the full definitions), `az.rs` (`RootForce`, `Search::run_forced`),
`cardnet/record.rs` (format 5), `cardnet_train.rs` (`train_mixed`, `Practice`, `as_trained`), bins `cardnet_practice`,
`cardnet_train`, `cardnet_loop`; tests in `tests/teacher.rs`.

- **Searches.** Per position, S independent searches of N simulations (defaults N 1,024, S 4, cpuct 0.75, fpu 0.2, no
  root noise). Search r has its own knowledge re-deal of what the mover can't see (as the pilot makes it for that
  network) and its own move-order seed; both sides of a pair share the seeds.
- **Forced candidates.** An opt-in root option, `RootForce { moves, min_visits }` through `Search::run_forced`: after
  the root is expanded, a candidate (a legal move of X or Y) below M visits is searched next (fewest visits first);
  otherwise PUCT selects. A visit given while PUCT would have chosen another root move is counted as forced. With no
  forced move, `run_forced` equals `run_sims` bit for bit; `run`, `run_sims` and `run_gumbel` are untouched
  (`az_unchanged` stays green). N must be at least M x candidates + 1.
- **Per candidate.** Its Q in each search (the mover's mean backed-up value, at least M visits), their mean and standard
  error (sample sd / sqrt S).
- **Label.** d_r = (best Q in X) - (best Q in Y) in search r: one tree, one re-deal, so paired. gap = mean d_r,
  se = sample sd of d_r / sqrt S. **Reliable iff S >= 2 and |gap| > 2 se** (strict; equal nonzero d_r give se 0 and a
  reliable label; a gap of 0 never is). The preference is X when gap > 0, else Y. Otherwise **unsure**. A position
  where X or Y has no legal move is **one-sided** (nothing to compare). Reliable positions are written as origin 2,
  unsure and one-sided as origin 3.
- **Policy target: KataGo's policy target pruning, adapted to a fixed minimum.** In each search, c* is the most visited
  root move (ties: the higher Q, then root order). Every other move with forced visits loses visits one at a time, at
  most its forced count, while PUCT with its final Q would still rank it below c*:
  Q_c + cpuct P_c sqrt(N_root) / (1 + n - 1) < Q_c* + cpuct P_c* sqrt(N_root) / (1 + n_c*). A move reduced to one
  visit or none is set to 0. The target is the kept visits summed over the S searches.
- **Value target.** The mean over the searches of the root value of the kept visits (sum of kept x Q over the kept
  visits): the root value without the forced exploration's pull. The plain root value is reported as
  `searched_value`.
- **Records `lorcana-cardnet-records/5`.** The byte after `played` is `origin` (`Origin`: 0 self-play, 1 assisted,
  2 practice, 3 practice value-only); format 4 files read with origins 0 and 1, a byte above 3 is an error. A practice
  record holds the position as the trainee reads it (observation on a fixed-seed knowledge re-deal), the moves by
  target visits (at most 64), `z` = `root_value` = the value target, `played` = 65535, `ply` 0, and a game id that is
  the pair's key x 2 + side, so a split by pair keeps both sides together.
- **Trainer.** `--practice PATH... --practice-share F`: every batch draws round(F x batch) practice examples with
  replacement from their own stream (default_rng(seed ^ "practice")) and the rest from the self-play records exactly as
  before; the step count stays passes x self-play training decisions / batch, so practice displaces self-play examples
  and arms train equal numbers of examples. An origin-3 example keeps its first move with one visit: its policy loss and
  gradient are exactly 0 (a softmax over one move), and the value, which reads the observation alone, trains as usual.
  Practice records are split by pair like self-play (one in `held_out_every`, never trained on) and their held-out
  statistics are reported before training and after every pass, reliable and value-only apart. Self-play data holding
  a practice record is refused. With F = 0 the network is bit for bit the one trained without practice. Loop:
  `--practice-dir DIR` (repeatable) and `--practice-share F`, settings that cannot change on a resume (since 9.9 they
  can: a practice refresh).
- **`cardnet_practice`.** Positions are both sides of the scenario families' pairs (any `Scenario` generator fits),
  balanced first (the mover's lore where a network judges the pair closest to even; `--balance-net`, default the
  teacher). The meta boundary: the held-out line is taught for the report only, never written; a pair holding any Don
  Karnage or Prince Phillip card anywhere, or a card of `--exclude-cards` (a split.json's `excluded_cards`), is left out
  (superseded in 9.9: only the listed holdouts are left out).
  Output: `practice-<family>.cnr`, `positions.jsonl`, `summary.json` (per family and per family/recipe: positions,
  reliable, unsure, one-sided, their shares, the mean gap signed and absolute, the mean se, the X-side and other-side
  preferences, how often a reliable position's target follows its label, saturated positions with |value| > 0.9, the
  held-out report, throughput).
- **Verification (9.5.1).** `--verify K`: K comparable positions per family, sampled with the seed. Each candidate is
  played R times (`--verify-playouts`, default 8) by the champion on both seats (64 simulations, cpuct 0.75, fpu 0.2,
  knowledge re-deal, value mulligan, no noise) from a knowledge re-deal of the position from the mover's side; playout
  r uses the same re-deal and pilot seeds for every candidate. Agreement: the paired mean of (result after the
  teacher's best X - after its best Y) has the gap's sign (0 is a tie). A reliable label is contradicted when the
  playouts disagree by more than twice their standard error. A family with a contradiction, or with at least 3 decisive
  reliable checks of which fewer than half agree, is flagged and its labels are held back (every record written as
  origin 3).
- **Measured, Nov 24 (commit 98c6805; reporting only, nothing trained).** CardNet net-016 (T36's generation 16) teaching
  the six existing families (at most 40 pairs each, seed 20261124), balanced with its own value, N 1,024, S 4, M 64,
  cpuct 0.75, fpu 0.2, 4 threads, on a shared machine (load about 6).
  - Throughput: 178 positions in 8.7 s, **1,226 a minute** (729,088 network evaluations, about 84,000 a second); a
    second run gave 1,604 a minute; the champion teaching, 1,170 a minute.
  - Pairs: 113 generated, **26 left out by the Karnage/Phillip rule**, 23 of them only because such a card was dealt
    into a deck or inkwell as filler (2 named it); 87 kept, 174 positions.
  - Labels (reliable / unsure / one-sided): copy 22/8/0, counted 16/14/0, discount 7/0/7, known_hand 17/13/0, shift
    28/32/0, state 8/2/0; overall **98 (56%) / 69 (40%) / 7 (4%)**. 28 positions are saturated (|value| > 0.9; copy 22
    of 30), where reliable labels rest on tiny gaps (copy's mean |gap| 0.021). In 72 of the 98 reliable positions the
    pruned target's most visited move is in the preferred set.
  - Verification (10 positions a family, 7 for discount; 48 champion playouts a candidate; 105 s): reliable labels agree
    with the playouts in **23 of 27** decisive checks, unsure ones in 7 of 16, and 14 checks tie (every playout ends
    alike). One contradiction: known_hand, Copper - On the Scent, side A: the teacher prefers questing (gap +0.616, se
    0.018), the playouts prefer ending the turn (-0.750, se 0.141), the direction the pair was built for. known_hand is
    flagged: its 30 records are written value-only.
  - Held-out `help` (reported only): side A (damaged foes) is **reliable and prefers X, the Vanquisher shift**, but by
    +0.014 (se 0.002) at a value of +0.98, and the target keeps only 8% of its visits there; side B prefers X too
    (+0.077). Balanced by the champion instead (lore 10): A +0.124 (se 0.007) with 82% of the target on Vanquisher, B
    +0.203. Either way the gap does not fall from A to B as the pair expects; the champion teaching gives A +0.379
    (reliable) and B +0.097 (unsure).

**9.9 Transfer measurements, experience counts, regressions and the trace as built (branch `cardnet-transfer`, Nov
24, 2026).** Code: `crates/planner/src/transfer.rs`, `src/experience.rs`; bin `scenario_suite` (additive options), bins
`transfer_compare`, `transfer_regress`, `cardnet_counts`; `tools/cardnet_trace.py`; tests in `tests/transfer.rs` and
`tools/test_cardnet_trace.py`.

- **The transfer run is the scenario suite's** (`scenario_suite --combos MECH --split SPLIT --set validation|reported
  --per-kind N --sims 0,64 --seeds 32 --transfer`): the same generation, balancing, reference check (the champion at
  4,096 simulations on the oracle) and pilots. Added, all optional:
  - `kept.json` (`lorcana-transfer-kept/1`) lists the pairs the pilots ran on with the lore each side was balanced to,
    a fingerprint and the reference verdict, and the source (files by sha256); `--kept FILE` rebuilds exactly those
    pairs, without balancing or the reference, and refuses a pair that changed or a source file whose hash changed.
  - `--reference-held-out`: a held-out pair (the reported set, the families' meta line) is kept only when the
    reference keeps it, like every other.
  - `--cardnet NAME=NET` names a network; `--residual both` runs a parts-reader network with its residual on and off.
  - `--set final` needs `--open-final`.
  - `--transfer` joins, per network, the runs at 0 and 64 simulations with the teacher on both sides of every kept pair
    (`--teacher own`, the network's own; or one NET for all) into `transfer-<network>.jsonl`, `transfer.json` and
    `transfer.md`.
- **Per pair:** expected direction and decision at 64 simulations (the suite's definitions); each side's prior on X
  (the network alone); the A minus B differences of the network's value and of its prior on X (relationship); the
  teacher's label, gap and value per side. **Blind spot:** the teacher reliably prefers X on the X side while the prior on
  X there is under 10%. "Reliably prefers X": label `reliable` or `target_disagrees` (|gap| > 2 se over at least two
  searches, |gap| >= 0.05, |value| <= 0.9) with a positive gap; the pruned target's direction is not required, since a
  starved move's visits are what a blind spot is.
- **Intervals by pair and by combination.** Pairs of one combination are correlated, so every rate has a bootstrap
  interval over pairs and one over combinations (resampling combinations with replacement and pooling their pairs).
  The one by combination needs at least 4 combinations: with k of them a share k^(1-k) of the resamples repeats a
  single combination (1/2 for 2, 1/9 for 3, 1/64 for 4), so below 4 its ends are single combinations' means.
- **`transfer_compare`:** two networks' files on the same kept pairs; per pair A - B for expected direction, decision,
  the prior on X and blind spots; the bootstrap of the mean by pair and by combination (2,000 resamples, a fixed seed,
  the percentile interval by linear interpolation as compare_scenarios.py); ABOVE, BELOW or NOT SHOWN for each (NOT
  SHOWN with fewer than 2 pairs, or 4 combinations); overall and per kind.
- **`transfer_regress` (9.5.2):** one arm's files in time order. For every group (overall, each combination) and metric
  (expected direction, decision, prior on X: higher is better; blind spots: lower), the best earlier milestone's value
  against the current one on the pairs both hold; flagged when the mean paired drop exceeds twice its standard error:
  by pair within a combination (at least 2 pairs), by combination overall (at least 4). The best earlier value is a
  maximum over milestones, so it is biased upwards: a flag prompts a re-check, it is not a verdict.
- **`cardnet_counts` (9.5.2):** per reader mechanism (a read of mechanisms.json keyed `prop:side>verb.quant.via`, the
  reads combo_split links: no negated, only, ubiquitous, printed or tied flag, no event read), from a generation's
  records, per origin: opportunities (a recorded move uses a card ability with that read, by its use: cast or static
  by playing the card, shift, sing, quest, a challenge trigger by challenging, activate, Boost; and the property holds
  on the observation before the move: damage counters, exerted, ready, cards under, in play, at a location, cards in
  a discard or the own hand, with the read's side, type, printed filter and threshold; history reads by this turn's
  history counts), attempts (the move played was one of them), the visit share on them, and the decisions where such
  a move was available but the property absent. Every read not counted is listed with its reason. Success and
  failure are "not yet measured": records hold only the full searches, so a game's next record is generally not the
  position after the move.
- **`tools/cardnet_trace.py` (9.6):** one row per held-out combination and per reader mechanism: fact (the checklist
  row of its property), relationship (value and prior A - B), explored (the counts of the read sides that meet the
  combination's side), useful target (cardnet_practice's label shares and verification where its summary holds the
  key; a held-out combination never has practice), decision (the 64-simulation rates, blind spots, the prior on X),
  deck ("n/a until discovery").
- **Baseline, measured Nov 24** (split py-abilities 79e97c3, sha256 9f9b1326...; `--per-kind 24 --seed 20261124 --sims 0,64
  --seeds 32 --reference-held-out --transfer`; outputs outside the lab's runs). The champion (T11-b3-net-008), T36
  (cardnet-fresh net-016) and T37 (net-020), all token readers. **Not a transfer result:** all three were trained before
  the split, on games that dealt its excluded cards (T36's generation 16 alone holds 104 opportunities for Shere Khan -
  Fearsome Tiger's read), so these numbers are the pre-exclusion reference the four arms are measured against.
  - Validation: 768 attempts, 574 built, 401 kept by the reference (all 8 combinations; help 137, lethal 146, waste
    98, prepare 20). Expected direction / decision / blind spots / prior on X at the X side: champion 67% / 47% /
    94 / 21%; T36 70% / 51% / 12 / 29%; T37 77% / 54% / 15 / 30%. By combination, the expected-direction intervals
    are [58, 75], [59, 82] and [63, 87]. T37 above T36 in expected direction (+7.0 points, ABOVE by pair and by
    combination); both CardNets have fewer blind spots than the champion (BELOW by pair and by combination); T37's
    +9.7 points over the champion are ABOVE by pair, NOT SHOWN by combination.
  - Reported (Karnage -> Phillip, both timings): 192 attempts, 163 built, 153 kept (2 combinations: no interval by
    combination). Champion 95% / 27% / 0 / 51%; T36 92% / 65% / 0 / 31%; T37 93% / 65% / 0 / 29%: the CardNets choose
    the payoff more often at 64 simulations (decision +37 points, ABOVE by pair); expected direction NOT SHOWN.
  - Experience (cardnet_counts on T36's generation 16, 173,934 records, 408 assisted): damaged 2,779 opportunities,
    attempted 27%, visit share 24% (absent 3,487, attempted 21%); exerted 742, 18%, 18% (absent 1,392, attempted 28%:
    used more where the property is absent); discard 3,868, 28%, 25% (absent 6,693, 20%); under 803, 25%, 21% (absent
    4,442, 25%: no contrast). Prince Phillip - Vanquisher of Foes' read had 0 opportunities: castable at 3 recorded
    decisions, never with a damaged opposing character.

**9.10 Combination practice and the practice refresh as built (branch `cardnet-practice2`, Nov 24, 2026).** Code:
bins `cardnet_practice` (`--combos`) and `cardnet_loop` (the refresh); tests in `tests/teacher.rs`.

- **`cardnet_practice --combos MECHANISMS.json --split SPLIT.json --balance-net AZNET [--per-kind 8]
  [--kinds help,prepare,waste,lethal] [--max-combinations N]`.**
  - Positions: `combos::practice` (train combinations only; `--max-combinations` samples them with `--seed`), both sides
    of each pair, balanced with `harness::balance_combo` and `--balance-net`, which must be an AzNet (the champion). A
    pair whose candidates need more than `--sims` simulations for the minimum is skipped and listed. No held-out line.
  - Groups are the properties: `--verify K` samples K positions per property; a flagged property (9.8's rule) has every
    record written value-only; records go to `practice-<property>.cnr`.
  - summary.json: label tallies per kind (the recipe), property, property/kind, and the 30 combinations with the most
    positions (`combinations.json`: every attempted combination, its generation counts and labels); `source` states the
    mechanisms and split files with the sha256 of the bytes read, `per_kind`, the kinds, the seed and the sample size.
    Every tally now lists all six final labels (`labels`, `label_shares`; they add up to the positions).
- **Holdouts (Codex's correction, Nov 24).** The blanket rule for every Don Karnage and Prince Phillip card is gone on
  both paths; only the experiment's listed holdouts stay out.
  - Families: the cards of `--exclude-cards FILE` (a split.json's `excluded_cards`, or a list), anywhere in either
    position. The `families::held_out` line stays reported-only.
  - Combinations: the split's `excluded_cards` (Prince Phillip - Vanquisher of Foes is among them, through the reported
    set and `rules.always_excluded`), applied by the generator (`Split::banned`). Every built pair is also checked for a
    holdout anywhere; the holdouts' card pairs that were never built are counted per card. `--exclude-cards` is refused
    with `--combos`.
  - Don Karnage - Debonair Pirate, Don Karnage - Khan's Courier and Prince Phillip - Warden of the Woods are ordinary
    practice cards. A52 is fixed (engine d15d9b6): Prince Charming - Protector of the Realm leaves combos.rs's
    `ALWAYS_SKIPPED` on planner-cards.
- **`--hold-back GROUP,...`** (either path) holds back named families or properties without a check, as a review's
  verdict; summary.json lists the held-back groups, flagged and requested apart.
- **Practice refresh (`cardnet_loop`).** On a resume, `--practice-dir` (repeatable) and `--practice-share` may change.
  - The folders given replace the old ones (without `--practice-dir` they stay), and the share applies, for every
    generation trained from then on: the one after the last finished generation, even if its self-play is done.
  - Checked as for a new loop; the new folders must hold record files. Other settings still can't change on a resume.
  - History: loop.json's `practice_history` gives each setting's first generation (`from_gen`), folders and share (a
    refresh also lists its record files with bytes and sha256), and `resumed` notes the change. Each generation's line
    in gens.jsonl gives the folders, share and records it trained with (`train.practice`). A loop never refreshed
    writes loop.json exactly as before.
- **Measured, Nov 24 (commit 127a602; reporting only, nothing trained).** T36's bootstrap CardNet
  (`cardnet-fresh-20261123/boot/net.json`) teaching; the champion (az-loop-v4 b3 net-008, az-scale encoder) balancing
  and verifying. Inputs: py-abilities `mechanisms.json` (sha256 17aba43f…) and `split.json` as redrawn at 13:00 (sha256
  9f9b1326…; 1,789 combinations, 1,772 train, 26 excluded cards). 300 train combinations sampled with seed 20261124, one
  attempt per kind, N 1,024, S 4, M 64, 8 threads, `--verify 6` (8 playouts a candidate). Shared machine, load about
  120 to 140.
  - Generation: 1,200 attempts gave 223 pairs (557 unsupported, 188 failed, 232 excluded). In 58 of the 300
    combinations every pair holds a holdout. The holdouts kept 1,051 card pairs from being built, 59 of them the
    Vanquisher's (in 9 combinations). No built pair held a holdout. Don Karnage - Debonair Pirate is a named card in 8
    positions.
  - Throughput: 446 positions in 28.4 s, **943 a minute** (1.65 million evaluations, 58,000 a second). Generation and
    balancing took under a second, verification 16 s, the run 45 s.
  - Labels, as shares of reliable / unsure / small gap / saturated / target disagrees (none one-sided):
    - help 74.1 / 15.2 / 5.7 / 5.1 / 0%, prepare 80.0 / 8.8 / 2.5 / 6.2 / 2.5%, waste 78.9 / 13.2 / 5.3 / 2.6 / 0%;
    - lethal 31.1 / 10.6 / 3.8 / 54.5 / 0%: a lethal pair's B side is won by a quest, so it is saturated by
      construction;
    - overall **63.2% reliable**, 12.3 / 4.5 / 19.5 / 0.4%.
    - Reliable by property: ready 100% (4 positions), under 83.3% (18), discard_left 81.2% (16), damaged 72.7% (88),
      exerted 68.2% (22), stat 62.5% (24), hand 62.1% (66), discard 60.6% (132), keyword 58.8% (34), played 56.2% (16),
      board 23.1% (26; 38.5% saturated).
    - 262 of the 282 reliable targets put their most visits on the preferred set.
  - Verification (64 positions, 6 per property, 4 for ready): reliable labels agree with the playouts in **21 of 22**
    decisive checks and unsure ones in 2 of 4; 38 checks tie. No contradiction, no property flagged, nothing held back.
    The one disagreement is discard/help (gap +0.150, se 0.051; playouts −0.25, se 0.25).

**9.11 The backward curriculum's kinds, playout labels and practice counted per kind (branch `cardnet-curriculum`, Nov
24, 2026).** For the coupled loop's curriculum (lab py-coupled `planner/COUPLED_LOOP.md` 5, stages S3 and S4). Code:
`src/scenarios/combos.rs` (module notes: the kinds), `src/teacher.rs` (module notes, "Playout labels"), bins
`cardnet_practice`, `cardnet_train`, `cardnet_loop`; tests in `tests/curriculum.rs` and `tests/teacher.rs`.

- **Four new kinds, generic for a writer -> reader combination** (`Kind::CURRICULUM`; `Kind::ALL`, the default, stays
  help, prepare, waste, lethal, whose generation is byte-identical to planner-cards'). Each pair is legal with X and Y
  checked on both sides, deterministic per seed and tagged with its combination; what can't be built is
  `Unsupported(reason)` or `Failed(reason)`, counted per kind, property, combination and reason.
  - `disrupt` (S3): prepare's construction with the reader held on both sides and the payoff next turn whatever the
    combination's timing. The setup piece (the reader in play, else its Shift base or singer, else the one character of
    the mover's the writer damages) is exerted and dry on both sides. B: the opponent has a ready vanilla character
    able to challenge and banish it; A: one of the nearest cost and lore that can't. X uses the writer now, preferred
    more in A. Engine checks: prepare's, the setup lasts through an undisturbed opponent turn, and on the opponent's
    turn after X a challenge banishes the piece in B and none does in A.
  - `keep` (S4): the mover's ink spent, nothing inked this turn; its hand the writer, the reader (A) or a vanilla card
    of its cost (B), and a vanilla card of the writer's cost. X inks that vanilla card, Y inks the writer. Only the
    inkwell choice is built (another discard-like choice needs a card that offers one).
  - `ink` (S4), defined apart from keep: both pieces in hand on both sides; the reader's property already holds in A,
    not in B; once a card is inked, the reader's use is affordable. X inks the writer, Y inks the reader: inking the
    writer is preferred more in A, where the reader's payoff is reachable without it. Keep varies whether the partner
    is in hand; ink varies whether a piece is redundant.
  - `dig` (S4): a dig card from mechanisms.json (a draw, or a look, reveal or search of the deck, able to find the
    reader); the mover's pool 20 cards with 4 copies of the reader. A: the reader missing from hand, its copies
    unseen; B: one copy in hand, the same decklist. X uses the dig. The reference sees it by the knowledge re-deal.
  - keep, ink and dig are built only for pieces that work together in the engine (prepare builds for the same cards).
- **Playout labels** (`teacher::teach_by_playouts`, `playout_verdict`): every candidate of X and Y is played out R
  times to the end by a continuation pilot (a CardNet or an AzNet through `verify`'s playout machinery, paired seeds);
  value = mean result, se = sample sd / sqrt R; the gap is the paired difference of the best X and the best Y
  candidate. Reliable iff |gap| > 2 se, |gap| >= min_gap and |value target| <= saturation; otherwise unsure, one-sided,
  small gap or saturated (value-only). Policy target: all its mass on the preferred set's candidates in proportion to
  softmax(mean / tau), tau 0.1. Value target: the mean result of the preferred move. `stable_from`: the least n from
  which every label made of the first m playouts (m from n to R) is reliable with the final sign.
- **`cardnet_practice`**: `--kinds` takes the eight kinds; `--label search|playout|auto` (auto: search for help,
  prepare, waste and lethal, playouts for disrupt, keep, ink and dig), `--playouts R`, `--continuation NET
  [--continuation-encoder ENC]` (default the teacher's network), `--playout-sims`, `--playout-tau`; `--no-split`
  practises every combination mechanisms.json links (the full Core pool, after T39; with `--split`, train only).
  Records go to `practice-<kind>-<property>.cnr`; verification and holding back stay per property. Every position's
  line names its label source and, for a playout label, the continuation pilot (file and sha256); summary.json's
  `kinds` give each kind's `labelling` (source, continuation pilot, playouts, cost, the distribution of `stable_from`).
- **Trainer** (`cardnet_train`, `cardnet_loop`): the training record's `practice.by_file` counts, per practice file, the
  draws and value-only draws, the training and held-out records by origin, and gives the held-out statistics before
  and after training (reliable and value-only apart); `practice.by_kind` is one object per kind (the kind is in the
  file's name; older files are `unsplit`) with `top1_reliable_end`, the held-out top-1 agreement on reliable positions
  (the curriculum's advance statistic), and their number. gen-NNN/train.json holds both, gens.jsonl's
  `train.practice.by_kind` the essentials. Counting changes no draw.
- **Measured, Nov 24 (commit 1cd2aa6; reporting only, nothing trained).** py-abilities `mechanisms.json` (sha256
  17aba43f…) and `split.json` (9f9b1326…), train combinations only, seed 20261124. The champion (az-loop-v4 b3 net-008,
  az-scale encoder) balances, verifies (4 positions a property, 8 playouts a candidate) and is the reference (4,096
  simulations, 6 seeds; 12 for dig's knowledge re-deal); T36's net-016 is the continuation pilot (R 64, 64 simulations a
  move). 4 threads, nice, on a machine shared with another experiment (load 50 to 90). Outputs outside the lab's runs.
  - Generation (attempts / built / unsupported / failed / excluded) and the reference's keeps:
    - disrupt, 3 attempts on all 1,772 combinations: 5,316 / 56 / 4,079 / 335 / 846; kept 16 of 56 (29%). Unsupported
      mostly: the reader played from hand with no helper or carrier (778), properties no kind sets up (location 405,
      ink 258), a history read next turn (306). Pieces: the reader 31, a helper 24, a carrier 1.
    - keep, 1 attempt on 700 sampled: 700 / 60 / 366 / 150 / 124; kept 11 of 60 (18%). Failed mostly in the pieces'
      check (the writer doesn't write the property, 65) or on a writer with no inkwell symbol (26).
    - ink, 1 attempt on all: 1,772 / 55 / 1,018 / 417 / 282; kept 28 of 55 (51%).
    - dig, 1 attempt on 700: 700 / 48 / 373 / 155 / 124; kept 0 of 48: the reference's A - B shift has median -0.007
      (largest +0.078), within its noise.
    - The reference's main drop: it doesn't prefer X on side A (disrupt 31, keep 41, ink 11, dig 29).
  - Playout labels (reliable / unsure / saturated; no small gap, one-sided or target_disagrees), and the pair's
    direction, the mean over pairs of (gap on A - gap on B) with its standard error over pairs:
    - disrupt, 112 positions: 40 / 38 / 21%; reliable labels prefer Y on both sides (A 17 of 20, B 18 of 25); direction
      -0.025 (se 0.064): net-016's playouts show no effect of the disruptor, though the reference keeps 29%.
    - keep, 120: 38 / 54 / 8%; reliable labels prefer inking the writer (A 18 of 25, B 16 of 20); direction +0.027 (se
      0.027).
    - ink, 110: 65 / 16 / 19%; reliable labels prefer inking the writer (A 27 of 35, B 27 of 36); direction +0.149 (se
      0.057), positive in 35 of 55 pairs: the expected direction.
    - dig, 96: 36 / 42 / 22%; reliable labels prefer the alternative (A 14 of 18, B 13 of 17); direction 0.000 (se
      0.022).
  - Cost: 9.3 (disrupt), 13.4 (keep), 15.2 (ink) and 13.4 (dig) positions a minute on 4 threads, 128 playouts a position
    of about 40 moves. Playouts a reliable label needed (`stable_from`, median, p75, p90 of R 64): disrupt 14, 32, 48;
    keep 36, 51, 56; ink 11, 20, 47; dig 16, 42, 50. Reliable share with the first 8 / 16 / 32 / 64 playouts (labels
    re-derived from positions.jsonl, reproducing all 438 labels at 64): disrupt 18 / 29 / 36 / 40%, keep 18 / 18 / 22 /
    38%, ink 33 / 49 / 55 / 65%, dig 15 / 25 / 25 / 36%.
  - Verification (the champion's playouts against the playout labels): decisive reliable checks agree in 2 of 3
    (disrupt), 8 of 11 (keep), 16 of 17 (ink) and 11 of 12 (dig); one contradiction (dig, exerted: flagged, held back).
  - Reading: only ink's labels carry its pair's intended contrast; disrupt, keep and dig positions are legal and
    labelled, but net-016's playouts (and for dig the reference too) don't separate A from B. Dig's chance of finding
    the piece (4 copies among 20 unseen cards, the inkwell included) is too small a fact; disrupt's and keep's
    continuation pilot rarely values the setup at all. A fallible teacher, as COUPLED_LOOP.md 5 warns: these labels say
    what net-016 can execute, not what the setups are worth.

## 10. The coupled deck-and-pilot loop (next phase; draft)

After T39 and its final test, CardNet's next phase is the coupled deck-and-pilot loop agreed by Alex and Codex on Nov 24:
a persistent pilot trained on the decks the league builds, judged each round by a frozen copy. Draft design for review:
lab branch py-coupled `planner/COUPLED_LOOP.md`.
